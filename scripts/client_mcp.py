"""Client MCP synchrone du serveur de fraude (stdio), pour les scripts synchrones (script 90).

`OutilsMCP` lance `serveur_fraude.py` dans un sous-processus (thread + boucle asyncio dédiée),
récupère les schémas via `tools/list`, puis expose :
- `.outils` : schémas MCP (nom, description, inputSchema) ;
- `.appeler(nom, transaction_id)` : exécute un outil avec l'identifiant fourni par l'HÔTE.

Usage :
    with OutilsMCP() as mcp:
        mcp.outils
        mcp.appeler("historique_emetteur", 123)
"""
import asyncio
import json
import sys
import threading
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SCRIPT = Path(__file__).with_name("serveur_fraude.py")


def extraire_resultat(resultat):
    """Convertit un CallToolResult MCP en dict Python (le serveur renvoie du JSON)."""
    for contenu in getattr(resultat, "content", []) or []:
        texte = getattr(contenu, "text", None)
        if texte:
            try:
                return json.loads(texte)
            except ValueError:
                return {"texte": texte}
    structure = getattr(resultat, "structuredContent", None)
    if isinstance(structure, dict):
        return structure.get("result", structure)
    return {}


class OutilsMCP:
    """Session MCP persistante (un seul démarrage du serveur) avec appels synchrones."""

    def __init__(self, script=SCRIPT, timeout=360):
        self.script = Path(script)
        self.timeout = timeout
        self.outils = []
        self._boucle = None
        self._session = None
        self._stop = None
        self._thread = None
        self._pret = threading.Event()
        self._erreur = None
        self._arret_demande = False

    def __enter__(self):
        self._thread = threading.Thread(target=self._lancer, name="client-mcp", daemon=True)
        self._thread.start()
        if not self._pret.wait(self.timeout):
            raise TimeoutError("démarrage du serveur MCP trop long")
        if self._erreur is not None:
            raise RuntimeError(f"serveur MCP absent : {self._erreur}")
        return self

    def __exit__(self, *_exc):
        self.fermer()
        return False

    def fermer(self):
        self._arret_demande = True
        if self._boucle is not None and self._stop is not None:
            self._boucle.call_soon_threadsafe(self._stop.set)
        if self._thread is not None:
            self._thread.join(timeout=10)

    def _lancer(self):
        try:
            asyncio.run(self._principal())
        except BaseException as e:                      # erreur de démarrage ou arrêt propre
            if not self._arret_demande:
                self._erreur = e
            self._pret.set()

    async def _principal(self):
        params = StdioServerParameters(command=sys.executable, args=[str(self.script)])
        async with stdio_client(params) as (lecture, ecriture):
            async with ClientSession(lecture, ecriture) as session:
                await session.initialize()
                liste = await session.list_tools()
                self.outils = [{"name": o.name, "description": o.description or "",
                                "inputSchema": o.inputSchema} for o in liste.tools]
                self._session = session
                self._boucle = asyncio.get_running_loop()
                self._stop = asyncio.Event()
                self._pret.set()
                await self._stop.wait()

    async def _appeler(self, nom, transaction_id):
        resultat = await self._session.call_tool(nom, {"transaction_id": int(transaction_id)})
        return extraire_resultat(resultat)

    def appeler(self, nom, transaction_id):
        """Exécute l'outil MCP `nom` sur la transaction `transaction_id` (fournie par l'hôte)."""
        if self._session is None or self._boucle is None:
            raise RuntimeError("client MCP non démarré (utiliser `with OutilsMCP() as mcp`)")
        futur = asyncio.run_coroutine_threadsafe(self._appeler(nom, transaction_id), self._boucle)
        return futur.result(timeout=self.timeout)
