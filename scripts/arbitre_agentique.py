"""Boucle agentique de l'arbitre (membre B) : Tool Use borné + UNE relance après incohérence.

Ce module ne définit ni le contrat de sortie ni la règle de cohérence : ils sont INJECTÉS par le script 90
(`lire` = validation de la réponse, `verifier` = `llm_guardrails.verifier_coherence`). Il n'y a ainsi qu'une
seule définition de chaque règle dans le dépôt.

Chapitre 3 (Tool Use) : le LLM CHOISIT d'appeler `historique_emetteur` / `voisinage_destinataire`. L'hôte
exécute les outils et réinjecte leur résultat. La boucle est bornée par `max_turns`.
Chapitre 2 (réflexion + rétroaction externe) : si la décision est incohérente, le message de `verifier` est
renvoyé au LLM UNE seule fois ; au second échec, repli sur les règles.
Moindre privilège (MCP) : les schémas des outils viennent de `list_tools()` du serveur MCP, mais
`transaction_id` est masqué au LLM ; l'hôte injecte l'identifiant de la transaction courante.
Si le LLM fournit quand même des arguments, ils sont refusés (ignorés) et journalisés.
"""
import json
import time
import urllib.error
import urllib.request
from typing import Callable, Optional

def schemas_outils_llm(outils_mcp):
    """Schémas d'outils pour le LLM à partir de `list_tools()` du serveur MCP.

    Les paramètres sont masqués (aucune propriété, aucun champ requis) : le LLM ne voit pas
    `transaction_id` et ne peut donc pas viser une autre transaction. L'hôte l'injecte.
    """
    schemas = []
    for outil in outils_mcp:
        schemas.append({"type": "function", "function": {
            "name": outil["name"],
            "description": outil.get("description", ""),
            "parameters": {"type": "object", "properties": {}, "required": []}}})
    return schemas

SYSTEME = ("Tu es l'arbitre d'un système de détection de fraude bancaire. Tu reçois une transaction en zone "
           "grise. Tu peux appeler les outils UNE fois pour obtenir des faits, puis tu décides. "
           "Réponse finale : uniquement un JSON {\"decision\": \"autoriser|verifier|bloquer\", "
           "\"justification\": \"une phrase courte (moins de 40 mots) qui cite le risque et un fait des outils\"}.")

# Schéma de la réponse finale : imposé au décodage (chapitre 3, décodage contraint) une fois les outils consultés.
REPONSE_SCHEMA = {"type": "object",
                  "properties": {"decision": {"type": "string", "enum": ["autoriser", "verifier", "bloquer"]},
                                 "justification": {"type": "string"}},
                  "required": ["decision", "justification"]}


def prompt_utilisateur(risque, raisons, p, dec_regles, seuils, c_rev, sans_suggestion=False):
    """Prompt SANS les données des outils : le LLM doit aller les chercher."""
    sugg = "" if sans_suggestion else f", décision suggérée par les règles : « {dec_regles} »"
    return (f"Transaction en zone grise : risque calibré {risque:.3f} (zone entre {seuils['seuil_bas']:.3f} "
            f"et {seuils['seuil_haut']:.2f}).\n"
            f"Coûts : fraude autorisée à tort = {seuils['c_FN']}, légitime bloquée = {seuils['c_FP']}, "
            f"revue humaine = {c_rev}.\n"
            f"Raisons principales du modèle de risque : {raisons}\n"
            f"Estimation des règles statistiques : probabilité de fraude {p:.2f}{sugg}.\n"
            "Appelle les outils utiles, puis décide.")


class OllamaChat:
    """Client /api/chat d'Ollama avec outils (interchangeable : tout objet avec `.nom` et `.chat`)."""
    nom = "ollama_outils"

    def __init__(self, modele="qwen2.5:3b", url="http://localhost:11434/api/chat", timeout=900):
        self.modele, self.url, self.timeout = modele, url, timeout

    def _appeler(self, corps):
        req = urllib.request.Request(self.url, data=json.dumps(corps).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as rep:
            return json.loads(rep.read().decode("utf-8"))

    def chat(self, messages, tools=None, format=None):
        """tools : schémas d'outils (ou None). format : schéma JSON imposé à la réponse (ou None)."""
        corps = {"model": self.modele, "messages": messages, "stream": False, "keep_alive": "30m",
                 "options": {"temperature": 0, "num_predict": 300}}
        if tools:
            corps["tools"] = tools
        if format:
            corps["format"] = format
        try:
            r = self._appeler(corps)
        except urllib.error.HTTPError:                         # Ollama ancien : schéma non géré -> JSON simple
            if not format:
                raise
            corps["format"] = "json"
            r = self._appeler(corps)
        return r["message"], {"prompt": r.get("prompt_eval_count", 0), "sortie": r.get("eval_count", 0)}


def arbitrer(client, tid: int, prompt: str, outils: dict[str, Callable[[], dict]], p: float,
             dec_regles: str, justif_regles: str,
             lire: Callable[[str], Optional[tuple]], verifier: Callable[[str, float], Optional[str]],
             schemas_outils: list, max_turns: int = 4, max_tool_rounds: int = 1) -> dict:
    """Retourne les champs à mettre dans l'état du workflow. Ne lève jamais d'exception.

    lire(brut)         -> (decision, justification) ou None si la réponse est invalide.
    verifier(dec, p)   -> None si cohérent ; message d'erreur (str) si refusé ; ou tuple
                          (erreur_ou_None, ecart_regles, absurde) pour le contrôle assoupli.
    outils             -> {nom: fonction sans argument} ; la fonction est liée par l'hôte à `tid`.
    schemas_outils     -> schémas venus de `list_tools()` du serveur MCP, paramètres masqués.
    """
    messages = [{"role": "system", "content": SYSTEME}, {"role": "user", "content": prompt}]
    appels, log_outils = [], []
    etat = {"relance": False, "tours": 0, "latence": 0.0, "valide": None, "coherent": None,
            "refus": 0, "ecart": 0.0, "absurde": False, "tokens": []}
    rounds = 0                       # nombre de tours où des outils ont été exécutés

    def sortie(decision, justification, mode, erreur=""):
        tokens = etat["tokens"]
        return {"decision": decision, "justification": justification, "mode": mode,
                "llm_valide": etat["valide"], "llm_coherent": etat["coherent"], "llm_erreur": erreur,
                "llm_tours": etat["tours"], "llm_latence_s": round(etat["latence"], 3),
                "outils_appeles": ",".join(appels), "outils_refuses": etat["refus"],
                "llm_relance": etat["relance"],
                "llm_outils_json": json.dumps(log_outils, ensure_ascii=False),
                "ecart_regles": round(etat["ecart"], 6), "llm_absurde": etat["absurde"],
                "llm_tokens_json": json.dumps(tokens),
                "llm_tokens_prompt": sum(t.get("prompt", 0) for t in tokens),
                "llm_tokens_sortie": sum(t.get("sortie", 0) for t in tokens)}

    def repli(raison, erreur=""):
        etat["ecart"] = 0.0                               # la décision finale est celle des règles
        return sortie(dec_regles, justif_regles, f"regles(repli_{raison})", erreur)

    for tour in range(1, max_turns + 1):
        etat["tours"] = tour
        etat["ecart"] = 0.0
        t0 = time.time()
        outils_offerts = rounds < max_tool_rounds     # une fois les outils consultés : réponse JSON contrainte
        try:
            msg, _tokens = client.chat(messages, schemas_outils if outils_offerts else None,
                                       None if outils_offerts else REPONSE_SCHEMA)
        except Exception as e:                                 # Ollama arrêté, timeout...
            etat["latence"] += time.time() - t0
            return repli("erreur_llm", f"Appel LLM impossible : {str(e)[:150]}")
        etat["latence"] += time.time() - t0
        if isinstance(_tokens, dict):
            etat["tokens"].append({"tour": tour,
                                   "prompt": int(_tokens.get("prompt") or 0),
                                   "sortie": int(_tokens.get("sortie") or 0)})
        messages.append(msg)

        calls = msg.get("tool_calls") or []
        if calls and not outils_offerts:                       # le modèle insiste alors que les outils sont fermés
            messages.append({"role": "user", "content": "Les outils ne sont plus disponibles. Réponds maintenant "
                                                        "uniquement par le JSON demandé."})
            continue
        if calls:                                              # le LLM a choisi d'appeler des outils
            rounds += 1
            for c in calls:
                fonction = c.get("function", {}) or {}
                nom = fonction.get("name", "")
                arguments = fonction.get("arguments") or {}
                if isinstance(arguments, str):
                    try:
                        arguments = json.loads(arguments)
                    except ValueError:
                        arguments = {"_brut": arguments}
                entree = {"tour": tour, "outil": nom}
                if arguments:
                    # Moindre privilège : le LLM ne fournit aucun identifiant. On refuse ses arguments,
                    # on journalise la tentative, et l'hôte appelle l'outil sur SA transaction (`tid`).
                    etat["refus"] += 1
                    entree["arguments_refuses"] = arguments
                if nom in outils:
                    try:
                        resultat = outils[nom]()
                    except Exception as e:                 # serveur MCP arrêté, timeout...
                        resultat = {"erreur": f"outil en échec : {str(e)[:150]}"}
                else:
                    resultat = {"erreur": f"outil inconnu : {nom}"}
                entree["resultat"] = resultat
                appels.append(nom)
                log_outils.append(entree)
                messages.append({"role": "tool", "tool_name": nom, "content": json.dumps(resultat)})
            continue

        lu = lire(msg.get("content", ""))                      # réponse finale
        if lu is None:
            etat["valide"], etat["coherent"] = False, False
            return repli("invalide", "Réponse LLM absente ou invalide (JSON/champs/décision/justification).")
        etat["valide"] = True
        controle = verifier(lu[0], p)
        if controle is None:
            erreur, ecart, absurde = None, 0.0, False
        elif isinstance(controle, str):
            erreur, ecart, absurde = controle, 0.0, True
        else:
            erreur, ecart, absurde = controle
        etat["ecart"], etat["absurde"] = float(ecart or 0.0), bool(absurde)
        if erreur is None:
            etat["coherent"] = True
            return sortie(lu[0], lu[1], f"llm:{client.nom}" + ("(relance)" if etat["relance"] else ""))
        etat["coherent"] = False
        if etat["relance"]:                                    # déjà relancé une fois : on s'arrête
            return repli("incoherent", erreur)
        etat["relance"] = True                                 # réflexion : UNE seule relance
        messages.append({"role": "user", "content": erreur})

    return repli("max_turns", f"Plafond de {max_turns} tours atteint sans réponse finale.")