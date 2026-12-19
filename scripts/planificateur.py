"""Planificateur (chapitre 5) : UN appel LLM produit un plan JSON d'outils, validé par Pydantic.

Le plan est une liste d'étapes {step, description, tool, args}. L'hôte vérifie que chaque étape
vise la transaction courante (`args.transaction_id == tid`), puis exécute le plan avec les outils
MCP sans aucun appel LLM par étape. En cas de ValidationError, le message d'erreur est renvoyé au
LLM pour UNE seule relance ; au-delà, le plan est refusé (repli sur les règles par l'appelant).
"""
import json
import time
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field, ValidationError, ValidationInfo, field_validator, model_validator

OUTILS = {
    "historique_emetteur": "Historique passé de l'émetteur : type TRANSFER/CASH_OUT, log du montant, "
                           "heure, nombre de transactions passées, heures depuis la dernière.",
    "voisinage_destinataire": "Activité passée du destinataire : réceptions, émetteurs distincts, "
                              "montant reçu, réceptions sur 24 steps, ancienneté, délai, envois passés.",
    "fraudes_connues_destinataire": "Nombre et part de fraudes déjà connues du destinataire "
                                    "(labels avec retard de 24 steps).",
    "risque_calibre": "Risque calibré et zone de décision de la transaction.",
}
NOMS_OUTILS = tuple(OUTILS)

SYSTEME = ("Tu es le planificateur d'un système de détection de fraude. Pour la transaction en zone grise, "
           "tu choisis les outils utiles et tu produis un plan JSON. Tu ne décides pas maintenant : l'hôte "
           "exécutera ton plan. Outils disponibles :\n"
           + "\n".join(f"- {nom} : {desc}" for nom, desc in OUTILS.items()) + "\n"
           "Réponds uniquement par un JSON {\"steps\": [{\"step\": 1, \"description\": \"...\", "
           "\"tool\": \"<un outil>\", \"args\": {\"transaction_id\": <identifiant de la transaction>}}]}. "
           "Entre 1 et 4 étapes, numérotées 1, 2, 3... dans l'ordre d'exécution. N'invente aucun autre outil "
           "ni aucun autre argument.")

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "steps": {
            "type": "array", "minItems": 1, "maxItems": 4,
            "items": {
                "type": "object",
                "properties": {
                    "step": {"type": "integer"},
                    "description": {"type": "string"},
                    "tool": {"type": "string", "enum": list(NOMS_OUTILS)},
                    "args": {"type": "object",
                             "properties": {"transaction_id": {"type": "integer"}},
                             "required": ["transaction_id"],
                             "additionalProperties": False},
                },
                "required": ["step", "description", "tool", "args"],
            },
        }
    },
    "required": ["steps"],
}


class EtapePlan(BaseModel):
    step: int = Field(ge=1, le=4)
    description: str
    tool: Literal["historique_emetteur", "voisinage_destinataire",
                  "fraudes_connues_destinataire", "risque_calibre"]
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
    def _args_transaction_courante(cls, v, info: ValidationInfo):
        tid = (info.context or {}).get("transaction_id")
        if not isinstance(v, dict):
            raise ValueError("args doit être un objet")
        extras = set(v) - {"transaction_id"}
        if extras:
            raise ValueError(f"argument(s) non autorisé(s) : {sorted(extras)}")
        if "transaction_id" not in v:
            raise ValueError("args doit contenir transaction_id")
        valeur = v["transaction_id"]
        if type(valeur) is not int:
            raise ValueError("transaction_id doit être un entier")
        if tid is not None and valeur != int(tid):
            raise ValueError(f"transaction_id {valeur} différent de la transaction courante {tid}")
        return v


class Plan(BaseModel):
    steps: list[EtapePlan] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def _etapes_sequentielle(self):
        attendus = list(range(1, len(self.steps) + 1))
        recus = [e.step for e in self.steps]
        if recus != attendus:
            raise ValueError(f"étapes attendues {attendus}, reçues {recus}")
        return self


def prompt_plan(tid, risque, raisons, p, dec_regles, seuils, c_rev, sans_suggestion=False):
    """Contexte de la transaction pour le planificateur (sans les données des outils)."""
    sugg = "" if sans_suggestion else f", décision suggérée par les règles : « {dec_regles} »"
    return (f"Transaction courante : identifiant {int(tid)} (utilise EXACTEMENT cet identifiant dans "
            f"args.transaction_id).\n"
            f"Risque calibré : {risque:.3f} (zone grise entre {seuils['seuil_bas']:.3f} et "
            f"{seuils['seuil_haut']:.2f}).\n"
            f"Coûts : fraude autorisée à tort = {seuils['c_FN']}, légitime bloquée = {seuils['c_FP']}, "
            f"revue humaine = {c_rev}.\n"
            f"Raisons principales du modèle de risque : {raisons}\n"
            f"Probabilité des règles : {p:.2f}{sugg}.\n"
            "Produis le plan JSON des outils à consulter pour cette transaction.")


def _resume(tid, valide, plan, tentatives, erreurs, tokens, latence, erreur=""):
    tp = sum(int(t.get("prompt") or 0) for t in tokens)
    ts = sum(int(t.get("sortie") or 0) for t in tokens)
    return {"transaction_id": int(tid), "plan_valide": bool(valide),
            "plan": plan.model_dump() if plan is not None else None,
            "plan_json": plan.model_dump_json() if plan is not None else "",
            "plan_tentatives": tentatives, "plan_erreurs": json.dumps(erreurs, ensure_ascii=False),
            "plan_erreur": erreur, "plan_tokens_json": json.dumps(tokens),
            "plan_tokens_prompt": tp, "plan_tokens_sortie": ts,
            "plan_latence_s": round(latence, 3)}


def generer_plan(client, tid, prompt, max_tentatives=2):
    """Un appel LLM (puis UNE relance si ValidationError). Ne lève jamais d'exception.

    Retourne un dict : plan_valide, plan (dict ou None), plan_json, plan_tentatives,
    plan_erreurs, plan_erreur, tokens et latence.
    """
    messages = [{"role": "system", "content": SYSTEME}, {"role": "user", "content": prompt}]
    tentatives, erreurs, tokens, latence = 0, [], [], 0.0
    for _ in range(max(1, int(max_tentatives))):
        tentatives += 1
        t0 = time.time()
        try:
            msg, meta = client.chat(messages, tools=None, format=PLAN_SCHEMA)
        except Exception as e:
            latence += time.time() - t0
            return _resume(tid, False, None, tentatives, erreurs, tokens, latence,
                           f"Appel LLM impossible : {str(e)[:150]}")
        latence += time.time() - t0
        if isinstance(meta, dict):
            tokens.append({"tour": tentatives, "prompt": int(meta.get("prompt") or 0),
                           "sortie": int(meta.get("sortie") or 0)})
        contenu = msg.get("content", "") if isinstance(msg, dict) else ""
        try:
            plan = Plan.model_validate_json(contenu, context={"transaction_id": int(tid)})
        except (ValidationError, ValueError, TypeError) as e:
            erreurs.append(str(e)[:800])
            messages.append({"role": "assistant", "content": contenu})
            messages.append({"role": "user", "content": "Plan invalide. Corrige-le et renvoie uniquement le "
                                                         f"JSON demandé.\nErreur : {str(e)[:500]}"})
            continue
        return _resume(tid, True, plan, tentatives, erreurs, tokens, latence)
    return _resume(tid, False, None, tentatives, erreurs, tokens, latence,
                   "Plan invalide après relance.")


def executer_plan(plan, tid, outils: dict[str, Callable[[], dict]]):
    """Exécute le plan avec les outils MCP (liés par l'hôte à `tid`), sans aucun appel LLM.

    plan : Plan ou dict. outils : {nom: fonction sans argument déjà liée à la transaction courante}.
    Retourne une liste d'entrées {step, tool, description, args, resultat}.
    Le plan s'arrête à la première étape en échec : les étapes suivantes ne sont pas exécutées.
    (Pas de chaînage de données entre étapes : les 4 outils ne prennent que transaction_id.)
    """
    if isinstance(plan, dict):
        try:
            plan = Plan.model_validate(plan, context={"transaction_id": int(tid)})
        except ValidationError as e:
            return [{"step": 0, "tool": "", "description": "", "args": {},
                     "resultat": {"erreur": f"plan invalide : {str(e)[:300]}"}}]
    resultats = []
    for etape in plan.steps:
        entree = {"step": etape.step, "tool": etape.tool, "description": etape.description,
                  "args": etape.args}
        if etape.args.get("transaction_id") != int(tid):
            entree["resultat"] = {"erreur": "transaction_id différent de la transaction courante"}
        elif etape.tool not in outils:
            entree["resultat"] = {"erreur": f"outil inconnu : {etape.tool}"}
        else:
            try:
                entree["resultat"] = outils[etape.tool]()
            except Exception as e:
                entree["resultat"] = {"erreur": f"outil en échec : {str(e)[:150]}"}
        resultats.append(entree)
        if isinstance(entree["resultat"], dict) and "erreur" in entree["resultat"]:
            break
    return resultats
