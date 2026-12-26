"""Planification multi-agents (chapitre 5) : le superviseur PLANIFIE, l'hôte EXÉCUTE, le superviseur CONCLUT.

Ce module complète `planificateur.py` (plan d'OUTILS, étapes indépendantes) et `superviseur.py` (deux agents
fixes lancés dans un ordre codé en dur). Ici, comme au chapitre 5 §4.2, « le registre d'outils est remplacé par
un registre d'agents » : un appel LLM produit un plan JSON {step, description, agent, args}, validé par Pydantic ;
chaque étape délègue à UN agent spécialisé (prompt, outil et rôle propres) ; la sortie de l'étape k est
transmise à l'étape k+1 (figure 1 du chapitre) ; le superviseur conclut à partir des résultats accumulés.

Ce que ce module ajoute, point par point (critères du chapitre 5) :
- plan différent selon la demande de l'analyste (catalogue `DEMANDES`) ;
- contrôle métier du plan, déterministe (`controler_metier`) : agent obligatoire absent, agent interdit,
  étape en double ; les erreurs sont renvoyées au LLM pour UNE relance (réflexion avec rétroaction externe) ;
- exécution étape par étape avec transmission des résultats (`executer_une_etape`) ;
- contrôle déterministe de l'ancrage : la justification d'un agent doit citer un fait présent dans le résultat
  de son outil (`fait_cite_present`) ; sinon UNE relance de cet agent (retour en arrière borné) ;
- arrêt du plan à la première étape en échec, plafond d'étapes, budget de jetons ;
- confirmation humaine avant toute décision irréversible (`validation_requise`, `appliquer_validation`) :
  l'agent ne fait que PROPOSER ; la décision effective reste « verifier » tant que l'humain n'a pas validé.

Aucun nœud ne lit `isFraud`. Les clients LLM sont interchangeables : tout objet avec `.nom` et `.chat`.
"""
import json
import re
import time
from typing import Any, Callable, Literal, Optional

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

import arbitre_agentique as agent
import superviseur as sup
from llm_guardrails import controler_decision

# ------------------------------------------------------------------ registre d'agents
AGENTS = {
    "comportement": {
        "outil": "historique_emetteur",
        "description": "analyse le comportement passé de l'émetteur (type, montant, heure, historique).",
        "role": ("Tu es l'agent comportemental d'un système de détection de fraude bancaire. Tu ne vois QUE le "
                 "comportement de l'émetteur : uniquement les faits passés de son compte, rien d'autre."),
    },
    "graphe": {
        "outil": "voisinage_destinataire",
        "description": "analyse l'activité passée du destinataire (réceptions, émetteurs distincts, ancienneté).",
        "role": ("Tu es l'agent graphe d'un système de détection de fraude bancaire. Tu ne vois QUE le réseau "
                 "autour du destinataire : uniquement l'activité passée de son compte, rien d'autre."),
    },
    "evaluateur": {
        "outil": "risque_calibre",
        "description": "lit le risque calibré, la zone et les raisons principales du modèle, et les explique.",
        "role": ("Tu es l'agent évaluateur de risque d'un système de détection de fraude bancaire. Tu ne vois QUE "
                 "le risque calibré de la transaction, sa zone et les raisons principales du modèle de risque."),
    },
}
NOMS_AGENTS = tuple(AGENTS)
ORDRE_CANONIQUE = ("comportement", "graphe", "evaluateur")
_TOUS = frozenset(AGENTS)

# ------------------------------------------------------------------ demandes de l'analyste (règles métier)
# Les phrases sont vues par le LLM ; `obligatoires` / `autorises` ne sont connus que de l'hôte (contrôle métier).
DEMANDES = {
    "complet": {
        "phrases": ["Analyse complètement cette transaction en zone grise, puis conclus.",
                    "Examine l'émetteur et le destinataire de cette transaction avant de décider."],
        "obligatoires": frozenset({"comportement", "graphe"}), "autorises": _TOUS},
    "emetteur": {
        "phrases": ["Vérifie seulement le comportement de l'émetteur de cette transaction.",
                    "Regarde uniquement l'historique de l'émetteur, ne consulte pas le destinataire."],
        "obligatoires": frozenset({"comportement"}), "autorises": frozenset({"comportement"})},
    "destinataire": {
        "phrases": ["Vérifie seulement le destinataire de cette transaction.",
                    "Je ne veux que le réseau du destinataire, pas l'historique de l'émetteur."],
        "obligatoires": frozenset({"graphe"}), "autorises": frozenset({"graphe"})},
    "explication": {
        "phrases": ["Explique pourquoi cette transaction est à risque.",
                    "Résume les raisons du modèle de risque pour cette transaction."],
        "obligatoires": frozenset({"evaluateur"}), "autorises": _TOUS},
    "mixte": {
        "phrases": ["Compare l'émetteur et le destinataire, puis explique le risque.",
                    "Fais un tour complet : comportement, réseau et raisons du risque."],
        "obligatoires": _TOUS, "autorises": _TOUS},
}
# Jeu de VALIDATION : 10 nouvelles formulations, écrites avant toute modification du message de relance et jamais
# utilisées pour la mise au point. Les 10 phrases ci-dessus (jeu « dev ») ont servi à observer les échecs.
PHRASES_VALIDATION = {
    "complet": ["Fais une analyse complète de cette transaction suspecte avant toute décision.",
                "Étudie cette transaction en détail : tout ce qui concerne l'émetteur et le destinataire."],
    "emetteur": ["Je veux seulement savoir si le compte émetteur a un comportement habituel.",
                 "Ne regarde que l'émetteur de ce paiement."],
    "destinataire": ["Concentre-toi uniquement sur le compte destinataire de ce paiement.",
                     "Seul le destinataire m'intéresse ici : a-t-il reçu beaucoup de virements ?"],
    "explication": ["Pourquoi le modèle considère-t-il cette transaction comme risquée ?",
                    "Donne-moi les facteurs principaux du score de risque de cette transaction."],
    "mixte": ["Croise le comportement de l'émetteur, le réseau du destinataire et le score de risque.",
              "Je veux une vue d'ensemble : émetteur, destinataire et explication du risque."],
}
PHRASE_VERS_CLE = {p: cle for cle, d in DEMANDES.items() for p in d["phrases"]}
PHRASE_VERS_CLE.update({p: cle for cle, ps in PHRASES_VALIDATION.items() for p in ps})
LISTE_DEMANDES = [(cle, p) for cle, d in DEMANDES.items() for p in d["phrases"]]   # 10 demandes (jeu dev)
LISTE_VALIDATION = [(cle, p) for cle, ps in PHRASES_VALIDATION.items() for p in ps]  # 10 demandes (jeu validation)

SYSTEME_PLAN = (
    "Tu es le superviseur d'un système de détection de fraude bancaire. Tu reçois la demande d'un analyste et une "
    "transaction en zone grise. Tu produis un PLAN : une liste ordonnée d'étapes, chacune déléguée à UN agent "
    "spécialisé. Tu ne décides pas maintenant : l'hôte exécutera ton plan, transmettra le résultat de chaque étape "
    "à la suivante, puis te redonnera la parole pour conclure. Agents disponibles :\n"
    + "\n".join(f"- {nom} : {a['description']}" for nom, a in AGENTS.items()) + "\n"
    "Règles : respecte strictement la demande de l'analyste (n'ajoute pas un agent qu'elle exclut, n'omets pas un "
    "agent dont elle a besoin) ; chaque agent apparaît au plus une fois ; entre 1 et 3 étapes, numérotées 1, 2, 3 "
    "dans l'ordre d'exécution ; args.consigne est la question précise posée à l'agent. Réponds uniquement par un "
    "JSON {\"steps\": [{\"step\": 1, \"description\": \"...\", \"agent\": \"<un agent>\", "
    "\"args\": {\"consigne\": \"...\"}}]}. N'invente aucun autre agent ni aucun autre argument.")

PLAN_SCHEMA = {
    "type": "object",
    "properties": {"steps": {
        "type": "array", "minItems": 1, "maxItems": 4,
        "items": {"type": "object",
                  "properties": {"step": {"type": "integer"}, "description": {"type": "string"},
                                 "agent": {"type": "string", "enum": list(NOMS_AGENTS)},
                                 "args": {"type": "object", "properties": {"consigne": {"type": "string"}},
                                          "required": ["consigne"], "additionalProperties": False}},
                  "required": ["step", "description", "agent", "args"]}}},
    "required": ["steps"],
}


# ------------------------------------------------------------------ contrat du plan (Pydantic v2)
class EtapeAgent(BaseModel):
    step: int = Field(ge=1, le=4)
    description: str
    agent: Literal["comportement", "graphe", "evaluateur"]     # un agent inconnu est rejeté
    args: dict[str, Any]

    @field_validator("description")
    @classmethod
    def _description_non_vide(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("description vide")
        return v[:300]

    @field_validator("args")
    @classmethod
    def _args_consigne(cls, v):
        extras = set(v) - {"consigne"}
        if extras:
            raise ValueError(f"argument(s) non autorisé(s) : {sorted(extras)}")
        consigne = v.get("consigne")
        if not isinstance(consigne, str) or not consigne.strip():
            raise ValueError("args.consigne doit être un texte non vide")
        return {"consigne": consigne.strip()[:300]}


class PlanAgents(BaseModel):
    steps: list[EtapeAgent] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def _structure(self):
        attendus = list(range(1, len(self.steps) + 1))
        recus = [e.step for e in self.steps]
        if recus != attendus:
            raise ValueError(f"étapes attendues {attendus}, reçues {recus}")
        agents = [e.agent for e in self.steps]
        doublons = sorted({a for a in agents if agents.count(a) > 1})
        if doublons:
            raise ValueError(f"étape en double pour l'agent : {doublons} (un agent au plus une fois)")
        return self

    def agents(self):
        return [e.agent for e in self.steps]


def controler_metier(plan, cle_demande):
    """Contrôle métier déterministe d'un plan structurellement valide. Retourne la liste des violations."""
    regle = DEMANDES.get(cle_demande)
    if regle is None:
        return [f"demande inconnue : {cle_demande!r}"]
    presents = set(plan.agents())
    erreurs = []
    manquants = sorted(regle["obligatoires"] - presents)
    interdits = sorted(presents - regle["autorises"])
    if manquants:
        erreurs.append(f"agent obligatoire absent : {manquants}")
    if interdits:
        erreurs.append(f"agent non autorisé par la demande : {interdits}")
    return erreurs


def correction_explicite(plan, cle_demande):
    """Message de relance IMPÉRATIF construit par l'hôte à partir des violations (rétroaction externe déterministe).

    Variante « simple » (version 1) : « plan non conforme à la demande : agent obligatoire absent : [...] ».
    Variante « explicite » : dit quoi FAIRE (ajouter / retirer tel agent) et de garder le reste du plan.
    """
    regle = DEMANDES[cle_demande]
    presents = set(plan.agents())
    manquants = sorted(regle["obligatoires"] - presents)
    interdits = sorted(presents - regle["autorises"])
    parties = []
    if manquants:
        parties.append("Ajoute une étape pour chacun de ces agents manquants : " + ", ".join(manquants) + ".")
    if interdits:
        parties.append("Retire ces agents, que la demande exclut : " + ", ".join(interdits) + ".")
    parties.append("Garde les étapes déjà correctes, numérote toutes les étapes dans l'ordre et renvoie uniquement le JSON demandé.")
    return " ".join(parties)


def _resume_plan(valide, conforme, plan, tentatives, erreurs, tokens, latence, erreur=""):
    return {"plan_valide": bool(valide), "plan_conforme": bool(conforme),
            "plan": plan.model_dump() if plan is not None else None,
            "plan_agents": ",".join(plan.agents()) if plan is not None else "",
            "plan_tentatives": tentatives, "plan_erreurs": json.dumps(erreurs, ensure_ascii=False),
            "plan_erreur": erreur, "plan_tokens_prompt": sum(int(t.get("prompt") or 0) for t in tokens),
            "plan_tokens_sortie": sum(int(t.get("sortie") or 0) for t in tokens),
            "plan_latence_s": round(latence, 3)}


def prompt_plan(phrase, tid, risque, raisons, seuils):
    return (f"Demande de l'analyste : « {phrase} »\n"
            f"Transaction courante : identifiant {int(tid)}.\n"
            f"Risque calibré : {risque:.3f} (zone grise entre {seuils['seuil_bas']:.3f} et {seuils['seuil_haut']:.2f}).\n"
            f"Raisons principales du modèle de risque : {raisons}\n"
            "Produis le plan JSON des agents à solliciter.")


def generer_plan(client, cle_demande, prompt, max_tentatives=2, correction="simple"):
    """UN appel LLM, puis jusqu'à `max_tentatives - 1` relances si le plan est invalide (Pydantic) ou non conforme.

    correction : 'simple' (le message d'erreur seul) ou 'explicite' (consigne impérative : ajouter / retirer un agent).
    Ne lève jamais d'exception. `plan_valide` = structure ET règles métier respectées.
    """
    if correction not in ("simple", "explicite"):
        raise ValueError(f"correction inconnue : {correction!r}")
    messages = [{"role": "system", "content": SYSTEME_PLAN}, {"role": "user", "content": prompt}]
    tentatives, erreurs, tokens, latence = 0, [], [], 0.0
    for _ in range(max(1, int(max_tentatives))):
        tentatives += 1
        t0 = time.time()
        try:
            msg, meta = client.chat(messages, None, PLAN_SCHEMA)
        except Exception as e:
            latence += time.time() - t0
            return _resume_plan(False, False, None, tentatives, erreurs, tokens, latence,
                                f"Appel LLM impossible : {str(e)[:150]}")
        latence += time.time() - t0
        if isinstance(meta, dict):
            tokens.append({"tour": tentatives, "prompt": int(meta.get("prompt") or 0),
                           "sortie": int(meta.get("sortie") or 0)})
        contenu = msg.get("content", "") if isinstance(msg, dict) else ""
        consigne_relance = None
        try:
            plan = PlanAgents.model_validate_json(contenu)
        except (ValidationError, ValueError, TypeError) as e:
            texte = f"plan invalide : {str(e)[:500]}"
        else:
            violations = controler_metier(plan, cle_demande)
            if not violations:
                return _resume_plan(True, True, plan, tentatives, erreurs, tokens, latence)
            texte = "plan non conforme à la demande : " + " ; ".join(violations)
            if correction == "explicite":
                consigne_relance = correction_explicite(plan, cle_demande)
        erreurs.append(texte)
        messages.append({"role": "assistant", "content": contenu})
        messages.append({"role": "user", "content": consigne_relance or
                         f"{texte}. Corrige le plan et renvoie uniquement le JSON demandé."})
    return _resume_plan(False, False, None, tentatives, erreurs, tokens, latence, "Plan invalide ou non conforme après relance.")


# ------------------------------------------------------------------ contrôle d'ancrage (déterministe)
_NOMBRE = re.compile(r"-?\d+(?:[.,]\d+)?")


def _collecter(obj, nombres, noms):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str):
                noms.add(k.lower())
            _collecter(v, nombres, noms)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _collecter(v, nombres, noms)
    elif isinstance(obj, bool):
        return
    elif isinstance(obj, (int, float)):
        if obj == obj:                                  # ignore NaN
            nombres.add(float(obj))
    elif isinstance(obj, str) and len(obj) >= 4:
        noms.add(obj.lower())


def fait_cite_present(justification, resultat_outil):
    """La justification cite-t-elle au moins un fait présent dans le résultat de l'outil ?

    Un fait = un nom de variable ou une valeur textuelle (ex. `dest_gap_last_in`, `zone_grise`) de longueur >= 4,
    ou un nombre égal (à 2 % + 0,005 près) à une valeur numérique du résultat. Retourne (ok, faits_trouvés).
    Contrôle heuristique et déterministe : il remplace le juge LLM, qui ne détectait pas les inventions.
    """
    if not resultat_outil or not justification:
        return False, []
    nombres, noms = set(), set()
    _collecter(resultat_outil, nombres, noms)
    texte = justification.lower()
    trouves = sorted(n for n in noms if n in texte)
    for brut in _NOMBRE.findall(texte):
        x = float(brut.replace(",", "."))
        if any(abs(x - v) <= 0.02 * abs(v) + 0.005 for v in nombres):
            trouves.append(brut)
    return bool(trouves), trouves


# ------------------------------------------------------------------ un agent de l'étape
def interroger_agent(client, nom, consigne, transmis, outils, schemas_mcp, max_turns=3, correction=None):
    """Boucle bornée d'UN agent spécialisé pour une étape du plan. Ne lève jamais d'exception.

    `transmis` : texte des résultats des étapes précédentes (sortie k -> contexte de l'étape k+1).
    `outils`   : {nom_outil: fonction sans argument, déjà liée à la transaction courante par l'hôte}.
    Seul l'outil de CET agent est offert ; tout autre appel est refusé (étanchéité, moindre privilège).
    """
    outil_nom = AGENTS[nom]["outil"]
    schemas = sup._schema_outil(schemas_mcp, outil_nom)
    contenu = f"Consigne du superviseur : {consigne}\n"
    if transmis:
        contenu += f"Résultats des étapes précédentes :\n{transmis}\n"
    contenu += (f"Appelle ton outil `{outil_nom}` une fois, puis donne ton avis en JSON : avis (fraude, legitime ou "
                "incertain) et une justification courte (moins de 40 mots) qui cite un fait de l'outil "
                "(un nom de variable ou une valeur).")
    if correction:
        contenu += "\n" + correction
    messages = [{"role": "system", "content": AGENTS[nom]["role"]}, {"role": "user", "content": contenu}]
    sortie = {"agent": nom, "outil": outil_nom, "avis": None, "justification": "", "valide": False, "erreur": "",
              "tours": 0, "outils_appeles": [], "outil_resultat": None, "refus": 0, "latence_s": 0.0, "tokens": []}
    rounds = 0
    for tour in range(1, max_turns + 1):
        sortie["tours"] = tour
        outils_offerts = rounds < 1
        t0 = time.time()
        try:
            msg, meta = client.chat(messages, schemas if outils_offerts else None,
                                    None if outils_offerts else sup.AVIS_SCHEMA)
        except Exception as e:
            sortie["latence_s"] += time.time() - t0
            sortie["erreur"] = f"Appel LLM impossible : {str(e)[:150]}"
            return sortie
        sortie["latence_s"] += time.time() - t0
        if isinstance(meta, dict):
            sortie["tokens"].append({"tour": tour, "prompt": int(meta.get("prompt") or 0),
                                     "sortie": int(meta.get("sortie") or 0)})
        messages.append(msg)
        calls = msg.get("tool_calls") or []
        if calls and not outils_offerts:
            messages.append({"role": "user", "content": "Ton outil n'est plus disponible. Réponds maintenant "
                                                        "uniquement par le JSON d'avis demandé."})
            continue
        if calls:
            rounds += 1
            for c in calls:
                f = c.get("function", {}) or {}
                nom_appele, arguments = f.get("name", ""), f.get("arguments") or {}
                if arguments:
                    sortie["refus"] += 1                # moindre privilège : aucun argument accepté
                if nom_appele == outil_nom:
                    try:
                        resultat = outils[outil_nom]()
                        if sortie["outil_resultat"] is None:
                            sortie["outil_resultat"] = resultat
                    except Exception as e:
                        resultat = {"erreur": f"outil en échec : {str(e)[:150]}"}
                        if sortie["outil_resultat"] is None:
                            sortie["outil_resultat"] = resultat      # l'échec de l'outil arrête le plan
                else:
                    sortie["refus"] += 1                # étanchéité : outil d'un autre agent refusé
                    resultat = {"erreur": f"outil non autorisé pour l'agent {nom} : {nom_appele}"}
                sortie["outils_appeles"].append(nom_appele)
                messages.append({"role": "tool", "tool_name": nom_appele, "content": json.dumps(resultat)})
            continue
        lu = sup.lire_avis(msg.get("content", ""))
        if lu is None:
            sortie["erreur"] = "Avis absent ou invalide (JSON/champs/avis/justification)."
            return sortie
        sortie.update(avis=lu[0], justification=lu[1], valide=True)
        return sortie
    sortie["erreur"] = f"Plafond de {max_turns} tours atteint sans avis."
    return sortie


def _jetons(sortie):
    return sum(t.get("prompt", 0) + t.get("sortie", 0) for t in sortie.get("tokens", []))


def executer_une_etape(client, etape, outils, schemas_mcp, transmis, max_turns=3, relance=True):
    """Exécute UNE étape du plan (nœud `executer_etape` du graphe). Retourne l'entrée de résultat.

    Retour en arrière borné : si l'avis est invalide, ou si la justification ne cite aucun fait de l'outil, l'agent
    est relancé UNE seule fois avec un message correctif. L'entrée contient `echec` (étape inexploitable : le plan
    doit s'arrêter) et `ancre` (la justification cite un fait de l'outil).
    """
    nom, consigne = etape.agent, etape.args["consigne"]
    r = interroger_agent(client, nom, consigne, transmis, outils, schemas_mcp, max_turns)
    jetons, latence, relances = _jetons(r), r["latence_s"], 0
    ancre, faits = fait_cite_present(r["justification"], r["outil_resultat"]) if r["valide"] else (False, [])
    if relance and (not r["valide"] or not ancre):
        relances = 1
        if not r["valide"]:
            correction = ("Ta réponse précédente était inexploitable. Réponds uniquement par le JSON d'avis demandé.")
        else:
            correction = ("Ta justification précédente ne citait aucun fait du résultat de ton outil. "
                          "Cite explicitement un nom de variable ou une valeur de ce résultat.")
        r2 = interroger_agent(client, nom, consigne, transmis, outils, schemas_mcp, max_turns, correction)
        jetons += _jetons(r2)
        latence += r2["latence_s"]
        if r2["valide"] or not r["valide"]:
            r = r2
        ancre, faits = fait_cite_present(r["justification"], r["outil_resultat"]) if r["valide"] else (False, [])
    outil_en_erreur = isinstance(r["outil_resultat"], dict) and "erreur" in r["outil_resultat"]
    echec = (not r["valide"]) or outil_en_erreur         # étape inexploitable : le plan doit s'arrêter
    return {"step": etape.step, "agent": nom, "outil": r["outil"], "consigne": consigne, "avis": r["avis"],
            "justification": r["justification"], "valide": r["valide"], "ancre": bool(ancre), "faits_cites": faits,
            "relances": relances, "echec": bool(echec), "erreur": r["erreur"], "tours": r["tours"],
            "outils_appeles": r["outils_appeles"], "outils_refuses": r["refus"],
            "outil_resultat_json": json.dumps(r["outil_resultat"], ensure_ascii=False),
            "tokens": jetons, "latence_s": round(latence, 3)}


def resume_transmis(resultats):
    """Texte transmis à l'étape suivante : la sortie de chaque étape déjà exécutée."""
    lignes = []
    for e in resultats:
        if e["valide"]:
            lignes.append(f"- étape {e['step']} (agent {e['agent']}) : avis « {e['avis']} » — {e['justification']}")
    return "\n".join(lignes)


def executer_plan(client, plan, outils, schemas_mcp, max_turns=3, budget_jetons=8000, jetons_deja=0, relance=True):
    """Boucle d'exécution complète (utile hors LangGraph : tests, script 191). Retourne (résultats, arrêt, jetons).

    Le plan s'arrête à la première étape en échec ou quand le budget de jetons est dépassé :
    on ne propage pas une donnée fausse aux étapes suivantes.
    """
    resultats, arret, jetons = [], "", jetons_deja
    for etape in plan.steps:
        if jetons >= budget_jetons:
            arret = "budget_jetons"
            break
        e = executer_une_etape(client, etape, outils, schemas_mcp, resume_transmis(resultats), max_turns, relance)
        resultats.append(e)
        jetons += e["tokens"]
        if e["echec"]:
            arret = f"etape_{e['step']}_en_echec"
            break
    return resultats, arret, jetons


# ------------------------------------------------------------------ décision finale du superviseur
class ReponseDecision(BaseModel):
    decision: str
    justification: str

    @field_validator("decision")
    @classmethod
    def _decision_autorisee(cls, v):
        v = v.strip().lower().replace("é", "e")
        if v not in ("autoriser", "verifier", "bloquer"):
            raise ValueError(f"décision inconnue : {v!r}")
        return v

    @field_validator("justification")
    @classmethod
    def _justification_non_vide(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("justification vide")
        return v[:600]


def lire_decision(brut):
    try:
        r = ReponseDecision.model_validate_json(brut)
    except (ValidationError, ValueError, TypeError):
        return None
    return r.decision, r.justification


def prompt_final(phrase, risque, raisons, p, dec_regles, resultats, seuils, c_rev, sans_suggestion=False):
    lignes = []
    for e in resultats:
        if e["valide"]:
            note = "" if e["ancre"] else " [justification non ancrée dans les faits de l'outil]"
            lignes.append(f"- étape {e['step']}, agent {e['agent']} : avis « {e['avis']} » — {e['justification']}{note}")
        else:
            lignes.append(f"- étape {e['step']}, agent {e['agent']} : avis indisponible ({e['erreur'] or 'erreur'})")
    sugg = "" if sans_suggestion else f", décision suggérée par les règles : « {dec_regles} »"
    return (f"Tu es le superviseur (l'arbitre). Demande de l'analyste : « {phrase} ». La transaction est en zone "
            f"grise. Tu as planifié l'analyse ; les agents ont rendu, dans l'ordre :\n" + "\n".join(lignes) + "\n\n"
            f"Risque calibré : {risque:.3f} (zone grise entre {seuils['seuil_bas']:.3f} et {seuils['seuil_haut']:.2f}).\n"
            f"Coûts : fraude autorisée à tort = {seuils['c_FN']}, légitime bloquée = {seuils['c_FP']}, "
            f"revue humaine = {c_rev}.\n"
            f"Principales raisons du modèle de risque : {raisons}\n"
            f"Estimation des règles statistiques : probabilité de fraude {p:.2f}{sugg}.\n"
            "Décide : autoriser, verifier (escalade humaine) ou bloquer. Réponds uniquement par un JSON "
            '{"decision": "autoriser|verifier|bloquer", "justification": "une ou deux phrases"}.')


def decider_final(client, tid, prompt, p, dec_regles, justif_regles, seuils, max_turns=3):
    """Décision finale du superviseur, sans outil, avec le garde-fou assoupli et le repli sur les règles."""
    return agent.arbitrer(client, tid, prompt, {}, p, dec_regles, justif_regles, lire_decision,
                          lambda dec, proba: controler_decision(dec, proba, seuils), [],
                          max_turns=max_turns, max_tool_rounds=0)


# ------------------------------------------------------------------ confirmation humaine (chapitre 1 : HITL ; chapitre 5)
DECISIONS_IRREVERSIBLES = ("bloquer", "autoriser")      # « verifier » est déjà l'escalade vers l'humain


def validation_requise(decision):
    """Bloquer un client ou laisser passer un paiement est irréversible : confirmation humaine obligatoire."""
    return decision in DECISIONS_IRREVERSIBLES


def appliquer_validation(decision, mode):
    """Statut et décision EFFECTIVE selon la validation humaine.

    mode : 'file' (en attente : on reste prudent et on vérifie), 'approuver', 'refuser'.
    Retourne (statut, decision_effective). L'agent propose ; seul l'humain peut valider l'irréversible.
    """
    if not validation_requise(decision):
        return "non_requise", decision
    if mode == "approuver":
        return "approuvee", decision
    if mode == "refuser":
        return "rejetee", "verifier"
    return "en_attente", "verifier"


# ------------------------------------------------------------------ faux client (TEST DE PLOMBERIE UNIQUEMENT)
class FauxClient:
    """Simule le planificateur, les agents et le superviseur. Ne jamais citer ses résultats."""
    nom = "faux"

    def chat(self, messages, tools=None, format=None):
        systeme = messages[0]["content"]
        meta = {"prompt": 120, "sortie": 30}
        if systeme.startswith("Tu es le superviseur d'un système"):
            return self._plan(messages), meta
        if systeme.startswith("Tu es l'agent"):
            return self._agent(messages, tools), meta
        return self._decision(messages), meta

    @staticmethod
    def _plan(messages):
        utilisateur = messages[1]["content"]
        m = re.search(r"«\s*(.+?)\s*»", utilisateur)
        cle = PHRASE_VERS_CLE.get(m.group(1)) if m else None
        agents = [a for a in ORDRE_CANONIQUE if a in DEMANDES[cle]["obligatoires"]] if cle else ["comportement", "graphe"]
        steps = [{"step": i, "description": f"Interroger l'agent {a}", "agent": a,
                  "args": {"consigne": f"Donne ton avis sur la transaction avec ton outil ({a})."}}
                 for i, a in enumerate(agents, 1)]
        return {"role": "assistant", "content": json.dumps({"steps": steps})}

    @staticmethod
    def _agent(messages, tools):
        if tools:
            nom = tools[0]["function"]["name"]
            return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": nom, "arguments": {}}}]}
        fait = "aucun fait"
        for m in reversed(messages):
            if m.get("role") == "tool":
                try:
                    donnees = json.loads(m["content"])
                except ValueError:
                    donnees = {}
                for k, v in donnees.items():
                    if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v:
                        fait = f"{k} = {v}"
                        break
                break
        return {"role": "assistant", "content": json.dumps({"avis": "incertain",
                                                            "justification": f"[FAUX] fait de l'outil : {fait}"})}

    @staticmethod
    def _decision(messages):
        texte = messages[-1]["content"] if messages else ""
        for m in messages:
            if m.get("role") == "user":
                texte = m["content"]
        sugg = re.search(r"décision suggérée par les règles : «\s*(\w+)\s*»", texte)
        dec = sugg.group(1) if sugg and sugg.group(1) in ("autoriser", "verifier", "bloquer") else "verifier"
        return {"role": "assistant", "content": json.dumps({"decision": dec, "justification": "[FAUX] reprend les règles."})}