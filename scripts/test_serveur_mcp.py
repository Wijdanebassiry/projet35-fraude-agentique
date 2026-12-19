"""Test de plomberie du serveur MCP (sans données : tools/list, resources, prompts).
Si les vraies données sont présentes, teste aussi les 2 outils sur une transaction réelle.
Lancer : python scripts/test_serveur_mcp.py
"""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SCRIPT = Path(__file__).with_name("serveur_fraude.py")
sys.path.insert(0, str(Path(__file__).parent))


async def inspecter():
    params = StdioServerParameters(command=sys.executable, args=[str(SCRIPT)])
    async with stdio_client(params) as (lecture, ecriture):
        async with ClientSession(lecture, ecriture) as session:
            await session.initialize()
            outils = await session.list_tools()
            ressources = await session.list_resources()
            modeles = await session.list_resource_templates()
            prompts = await session.list_prompts()
            seuils = await session.read_resource("fraude://seuils.json")
            prompt = await session.get_prompt("expliquer", {"transaction_id": "1"})
            return outils, ressources, modeles, prompts, seuils, prompt


def test_serveur_mcp():
    outils, ressources, modeles, prompts, seuils, prompt = asyncio.run(inspecter())

    noms = {o.name for o in outils.tools}
    assert noms == {"historique_emetteur", "voisinage_destinataire",
                    "fraudes_connues_destinataire", "risque_calibre"}, noms
    for o in outils.tools:
        props = o.inputSchema.get("properties", {})
        assert "transaction_id" in props, (o.name, props)
        assert "transaction_id" in o.inputSchema.get("required", []), o.name

    uris = {str(r.uri) for r in ressources.resources}
    assert "fraude://seuils.json" in uris, uris
    assert {"seuil_bas", "seuil_haut", "c_FN", "c_FP"} <= set(json.loads(seuils.contents[0].text)), "seuils illisibles"

    uris_modeles = {m.uriTemplate for m in modeles.resourceTemplates}
    assert any("transaction" in u and "risque" in u for u in uris_modeles), uris_modeles

    assert {p.name for p in prompts.prompts} == {"expliquer"}
    assert prompt.messages and prompt.messages[0].content.text


def _transaction_reelle():
    """Transaction présente à la fois dans paysim_split et dans risque_calibre (la première
    ligne de risque_calibre), ou None si les données ne sont pas réelles (pointeur LFS).
    L'identifiant est lu dans un sous-processus séparé : sur Windows, ouvrir le parquet ici
    gardait un handle qui bloquait la lecture par le serveur dans son sous-processus."""
    data = SCRIPT.parent.parent / "data"
    fichier = data / "paysim_split.parquet"
    if not fichier.exists() or fichier.stat().st_size < 10_000_000:
        return None
    code = ("import pyarrow.parquet as pq; "
            f"t = pq.read_table(r'{data / 'risque_calibre.parquet'}', columns=['transaction_id']); "
            "print(t.column(0)[0].as_py())")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        return None
    return int(r.stdout.strip())


async def appeler_outils(tid):
    params = StdioServerParameters(command=sys.executable, args=[str(SCRIPT)])
    async with stdio_client(params, errlog=sys.stderr) as (lecture, ecriture):
        async with ClientSession(lecture, ecriture) as session:
            await session.initialize()
            print(f"appel des outils MCP sur la transaction {tid} (chargement des données)...", flush=True)
            resultats = []
            appels = [("historique_emetteur", tid, 60), ("voisinage_destinataire", tid, 60),
                      ("fraudes_connues_destinataire", tid, 60), ("risque_calibre", tid, 60),
                      ("historique_emetteur", -1, 60)]
            for nom, arg, delai in appels:
                try:
                    r = await asyncio.wait_for(session.call_tool(nom, {"transaction_id": arg}), delai)
                except BaseException as e:
                    print(f"ECHEC {nom}({arg}) : {type(e).__name__} : {e}", flush=True)
                    raise
                texte = r.content[0].text if r.content else ""
                print(f"{nom}({arg}) : isError={r.isError}, texte={texte[:150]}", flush=True)
                resultats.append(r)
            return tuple(resultats)


def _dict(resultat):
    for c in resultat.content:
        if getattr(c, "text", None):
            return json.loads(c.text)
    return resultat.structuredContent or {}


def test_outils_sur_donnees():
    tid = _transaction_reelle()
    if tid is None:
        return False
    h, v, f, r, inconnue = asyncio.run(appeler_outils(tid))
    h, v, f, r, inconnue = _dict(h), _dict(v), _dict(f), _dict(r), _dict(inconnue)
    assert {"transaction_id", "is_transfer", "log_amount", "hour", "orig_prev_tx",
            "orig_hours_since_last"} <= set(h), h
    assert {"transaction_id", "dest_in_count_past", "dest_in_distinct_senders_past",
            "dest_in_amount_past", "dest_in_count_24", "dest_age_steps", "dest_gap_last_in",
            "dest_out_count_past"} <= set(v), v
    assert {"transaction_id", "dest_known_fraud_count", "dest_known_fraud_share"} <= set(f), f
    assert {"transaction_id", "risque", "zone", "raisons"} <= set(r), r
    assert isinstance(r["raisons"], list), r["raisons"]
    assert "isFraud" not in h and "isFraud" not in v and "isFraud" not in f and "isFraud" not in r
    assert "erreur" in inconnue, inconnue
    return True


if __name__ == "__main__":
    print("1/3 plomberie MCP (tools/list, resources, prompt)...", flush=True)
    test_serveur_mcp()
    print("2/3 recherche d'une transaction réelle...", flush=True)
    reel = test_outils_sur_donnees()
    print("OK : serveur MCP (tools/list, resources, prompt)" + (", outils sur données réelles" if reel else
          " — outils non testés sur données (parquet absent ou pointeur LFS)"))
