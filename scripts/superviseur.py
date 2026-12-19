"""Topologie superviseur (chapitre 5, tâche 10) : deux agents LLM spécialisés + un superviseur.

- Agent comportemental : prompt propre, contexte étanche, seul outil autorisé `historique_emetteur`.
- Agent graphe : prompt propre, contexte étanche, seul outil autorisé `voisinage_destinataire`.
  Chaque agent ne voit ni les faits de l'autre agent, ni son outil, ni son résultat.
- Superviseur (l'arbitre) : reçoit les deux avis (avis + justification), le risque calibré, les
  raisons du modèle et l'estimation des règles. Il décide (autoriser / verifier / bloquer) avec
  le même garde-fou assoupli que l'arbitre (`controler_decision`) et le même repli sur les règles.

Chaque agent suit une boucle bornée : il peut appeler SON outil une seule fois, puis répond
obligatoirement en JSON contraint (schéma `AVIS_SCHEMA`), validé par Pydantic (`Avis`).
"""
import json
import time

from pydantic import BaseModel, ValidationError, field_validator

import arbitre_agentique as agent
from llm_guardrails import controler_decision

AVIS = ("fraude", "legitime", "incertain")

OUTIL_AGENT = {"comportement": "historique_emetteur", "graphe": "voisinage_destinataire"}

SYSTEME_AGENT = {
    "comportement": (
        "Tu es l'agent comportemental d'un système de détection de fraude bancaire. La transaction est en "
        "zone grise. Tu ne vois QUE le comportement de l'émetteur : uniquement les faits passés de son "
        "compte, rien d'autre. Tu peux appeler ton outil `historique_emetteur` UNE fois pour obtenir les "
        "faits passés de l'émetteur. Donne ensuite ton avis : fraude, legitime ou incertain, avec une "
        "justification courte (moins de 40 mots) qui cite un fait de l'outil."),
    "graphe": (
        "Tu es l'agent graphe d'un système de détection de fraude bancaire. La transaction est en zone "
        "grise. Tu ne vois QUE le réseau autour du destinataire : uniquement l'activité passée de son "
        "compte, rien d'autre. Tu peux appeler ton outil `voisinage_destinataire` UNE fois pour obtenir "
        "les faits passés du destinataire. Donne ensuite ton avis : fraude, legitime ou incertain, avec une "
        "justification courte (moins de 40 mots) qui cite un fait de l'outil."),
}

PROMPT_AGENT = {
    "comportement": ("Transaction en zone grise. Appelle ton outil `historique_emetteur` si utile, puis "
                     "donne ton avis comportemental en JSON."),
    "graphe": ("Transaction en zone grise. Appelle ton outil `voisinage_destinataire` si utile, puis "
               "donne ton avis graphe en JSON."),
}

AVIS_SCHEMA = {
    "type": "object",
    "properties": {"avis": {"type": "string", "enum": list(AVIS)},
                   "justification": {"type": "string"}},
    "required": ["avis", "justification"],
}


class Avis(BaseModel):
    """Contrat de l'avis d'un agent spécialisé."""
    avis: str
    justification: str

    @field_validator("avis")
    @classmethod
    def _avis_autorise(cls, v):
        v = v.strip().lower().replace("é", "e")
        if v not in AVIS:
            raise ValueError(f"avis inconnu : {v!r}")
        return v

    @field_validator("justification")
    @classmethod
    def _justification_non_vide(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("justification vide")
        return v[:400]


def lire_avis(brut):
    """Valide la réponse d'un agent avec Pydantic : (avis, justification) ou None."""
    try:
        r = Avis.model_validate_json(brut)
    except (ValidationError, ValueError, TypeError):
        return None
    return r.avis, r.justification


def _schema_outil(schemas_mcp, nom):
    """Schéma masqué (paramètres vides) de l'outil `nom`, venu de `list_tools()` du serveur MCP."""
    for s in schemas_mcp or []:
        if s.get("function", {}).get("name") == nom:
            return [{"type": "function", "function": {"name": nom,
                    "description": s["function"].get("description", ""),
                    "parameters": {"type": "object", "properties": {}, "required": []}}}]
    return [{"type": "function", "function": {"name": nom,
            "description": f"Outil {nom}.", "parameters": {"type": "object", "properties": {}, "required": []}}}]


def _resume_agent(nom, valide, avis, justification, erreur, tours, appels, log_outils,
                  latence, tokens, relance, refus):
    return {"agent": nom, "avis": avis, "avis_justification": justification, "avis_valide": bool(valide),
            "avis_erreur": erreur, "avis_tours": tours, "avis_outils_appeles": ",".join(appels),
            "avis_outils_json": json.dumps(log_outils, ensure_ascii=False),
            "avis_outils_refuses": refus, "avis_relance": relance,
            "avis_latence_s": round(latence, 3), "avis_tokens_json": json.dumps(tokens),
            "avis_tokens_prompt": sum(t.get("prompt", 0) for t in tokens),
            "avis_tokens_sortie": sum(t.get("sortie", 0) for t in tokens)}


def interroger_agent(client, nom, outils, schemas_mcp, max_turns=3):
    """Boucle bornée d'un agent spécialisé. Ne lève jamais d'exception.

    outils : {nom_outil: fonction sans argument déjà liée à la transaction courante}.
    Seul l'outil de CET agent (OUTIL_AGENT[nom]) est offert au LLM ; tout autre appel est refusé.
    Retourne un dict préfixé `avis_*` (champs du journal).
    """
    outil_nom = OUTIL_AGENT[nom]
    schemas = _schema_outil(schemas_mcp, outil_nom)
    messages = [{"role": "system", "content": SYSTEME_AGENT[nom]},
                {"role": "user", "content": PROMPT_AGENT[nom]}]
    appels, log_outils, tokens = [], [], []
    tours, latence, rounds, refus = 0, 0.0, 0, 0

    def fin(valide, avis=None, justif="", erreur=""):
        return _resume_agent(nom, valide, avis, justif, erreur, tours, appels, log_outils,
                             latence, tokens, False, refus)

    for tour in range(1, max_turns + 1):
        tours = tour
        outils_offerts = rounds < 1                     # une seule consultation de l'outil
        t0 = time.time()
        try:
            msg, meta = client.chat(messages, schemas if outils_offerts else None,
                                    None if outils_offerts else AVIS_SCHEMA)
        except Exception as e:                          # Ollama arrêté, timeout...
            latence += time.time() - t0
            return fin(False, erreur=f"Appel LLM impossible : {str(e)[:150]}")
        latence += time.time() - t0
        if isinstance(meta, dict):
            tokens.append({"tour": tour, "prompt": int(meta.get("prompt") or 0),
                           "sortie": int(meta.get("sortie") or 0)})
        messages.append(msg)

        calls = msg.get("tool_calls") or []
        if calls and not outils_offerts:                # le modèle insiste alors que l'outil est fermé
            messages.append({"role": "user", "content": "Ton outil n'est plus disponible. Réponds maintenant "
                                                        "uniquement par le JSON d'avis demandé."})
            continue
        if calls:                                       # l'agent choisit d'appeler son outil
            rounds += 1
            for c in calls:
                fonction = c.get("function", {}) or {}
                nom_appele = fonction.get("name", "")
                arguments = fonction.get("arguments") or {}
                entree = {"tour": tour, "outil": nom_appele}
                if arguments:
                    refus += 1                          # moindre privilège : aucun argument accepté
                    entree["arguments_refuses"] = arguments
                if nom_appele == outil_nom:
                    try:
                        resultat = outils[outil_nom]()
                    except Exception as e:
                        resultat = {"erreur": f"outil en échec : {str(e)[:150]}"}
                else:
                    refus += 1                          # étanchéité : outil d'un autre agent refusé
                    resultat = {"erreur": f"outil non autorisé pour l'agent {nom} : {nom_appele}"}
                entree["resultat"] = resultat
                appels.append(nom_appele)
                log_outils.append(entree)
                messages.append({"role": "tool", "tool_name": nom_appele, "content": json.dumps(resultat)})
            continue

        lu = lire_avis(msg.get("content", ""))          # réponse finale de l'agent
        if lu is None:
            return fin(False, erreur="Avis absent ou invalide (JSON/champs/avis/justification).")
        return fin(True, avis=lu[0], justif=lu[1])

    return fin(False, erreur=f"Plafond de {max_turns} tours atteint sans avis.")


def prompt_superviseur(risque, raisons, p, dec_regles, avis_comportement, avis_graphe, seuils, c_rev,
                       sans_suggestion=False):
    """Prompt de l'arbitre superviseur : il reçoit les deux avis et les éléments de risque."""
    def bloc(av):
        if av.get("avis_valide"):
            return f"avis « {av['avis']} » — {av['avis_justification']}"
        return f"avis indisponible ({av.get('avis_erreur', 'erreur')})"
    sugg = "" if sans_suggestion else f", décision suggérée par les règles : « {dec_regles} »"
    return (f"Tu es le superviseur (l'arbitre) d'un système de détection de fraude bancaire. La transaction "
            f"est en zone grise. Deux agents spécialisés, chacun avec son propre outil et son propre contexte, "
            f"ont rendu leur avis :\n"
            f"- agent comportemental : {bloc(avis_comportement)}\n"
            f"- agent graphe : {bloc(avis_graphe)}\n\n"
            f"Risque calibré : {risque:.3f} (zone grise entre {seuils['seuil_bas']:.3f} et "
            f"{seuils['seuil_haut']:.2f}).\n"
            f"Coûts : fraude autorisée à tort = {seuils['c_FN']}, légitime bloquée = {seuils['c_FP']}, "
            f"revue humaine = {c_rev}.\n"
            f"Principales raisons du modèle de risque : {raisons}\n"
            f"Estimation des règles statistiques : probabilité de fraude {p:.2f}{sugg}.\n"
            "Décide : autoriser, verifier (escalade humaine) ou bloquer. Réponds uniquement par un JSON "
            '{"decision": "autoriser|verifier|bloquer", "justification": "une ou deux phrases"}.')


def arbitrer_topologie(client, tid, ctx, outils, schemas_mcp, p, dec_regles, justif_regles, seuils, c_rev,
                       lire_superviseur, max_turns_agent=3, max_turns_superviseur=3, sans_suggestion=False):
    """Exécute la topologie complète pour une transaction. Ne lève jamais d'exception.

    ctx : {"comportement": dict, "graphe": dict, "risque": float, "raisons": str}.
    outils : {nom_outil: fonction sans argument liée à `tid`}.
    lire_superviseur(brut) -> (decision, justification) ou None (contrat du script 90).
    Retourne un dict plat prêt pour le journal et la trace JSONL.
    """
    av_comportement = interroger_agent(client, "comportement", outils, schemas_mcp, max_turns_agent)
    av_graphe = interroger_agent(client, "graphe", outils, schemas_mcp, max_turns_agent)
    prompt = prompt_superviseur(ctx["risque"], ctx["raisons"], p, dec_regles, av_comportement, av_graphe,
                                seuils, c_rev, sans_suggestion)
    sup = agent.arbitrer(client, tid, prompt, {}, p, dec_regles, justif_regles, lire_superviseur,
                         lambda dec, proba: controler_decision(dec, proba, seuils), [],
                         max_turns=max_turns_superviseur, max_tool_rounds=0)   # aucun outil : réponse JSON contrainte
    sortie = {}
    # Champs explicites et stables pour le journal (préfixe comportement_ / graphe_) :
    for prefixe, av in (("comportement", av_comportement), ("graphe", av_graphe)):
        sortie[f"{prefixe}_avis"] = av.get("avis") if av.get("avis_valide") else None
        sortie[f"{prefixe}_justification"] = av.get("avis_justification", "")
        sortie[f"{prefixe}_valide"] = av.get("avis_valide")
        sortie[f"{prefixe}_erreur"] = av.get("avis_erreur", "")
        sortie[f"{prefixe}_outils"] = av.get("avis_outils_appeles", "")
        sortie[f"{prefixe}_tours"] = av.get("avis_tours", 0)
        sortie[f"{prefixe}_latence_s"] = av.get("avis_latence_s", 0.0)
        sortie[f"{prefixe}_tokens_json"] = av.get("avis_tokens_json", "[]")
        sortie[f"{prefixe}_tokens_prompt"] = av.get("avis_tokens_prompt", 0)
        sortie[f"{prefixe}_tokens_sortie"] = av.get("avis_tokens_sortie", 0)
        sortie[f"{prefixe}_outils_json"] = av.get("avis_outils_json", "[]")
    sortie.update(sup)
    return sortie
