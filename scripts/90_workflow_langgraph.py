"""Workflow LangGraph de bout en bout (S5-S6).

  START -> [analyste_comportemental || detecteur_graphe] -> evaluateur_risque
        -> (zone claire) decision_claire ----------------------\
        -> (zone grise)  arbitre (règles + outils, LLM optionnel) -> journal -> END

- analyste_comportemental : outil « historique de l'émetteur » (passé uniquement).
- detecteur_graphe        : outil « voisinage du destinataire » (features du script 10, passé uniquement).
- evaluateur_risque       : lit le risque calibré du membre A (risque_calibre.parquet) et la zone (seuils.json).
- arbitre                 : règles apprises sur la validation ; si un client LLM est fourni, il est appelé
                            UNIQUEMENT en zone grise ; sa réponse JSON est validée, sinon repli sur les règles.
- Aucun nœud ne lit isFraud : les labels ne servent qu'à l'évaluation finale.

Usage (depuis la racine du projet) :
  python scripts/90_workflow_langgraph.py                    # règles seules, toute la zone grise du test
  python scripts/90_workflow_langgraph.py --toutes-zones --n 30   # démontre le routage zone claire / grise
  python scripts/90_workflow_langgraph.py --llm faux --n 200      # test de plomberie (FAUX LLM, aucun résultat à citer)
  python scripts/90_workflow_langgraph.py --llm ollama --n 300    # vrai LLM local (Ollama doit tourner)"""
import argparse
import json
import time
import urllib.request
from pathlib import Path
from typing import Optional, TypedDict

import numpy as np
import pandas as pd
from langgraph.graph import END, START, StateGraph

import arbitre_agentique as agent
import arbitre_lib as lib
from client_mcp import OutilsMCP
from llm_guardrails import controler_decision, verifier_coherence
from trace_jsonl import ecrire_trace

ap = argparse.ArgumentParser()
ap.add_argument("--llm", choices=["aucun", "faux", "faux_invalide", "ollama", "ollama_outils"], default="aucun")
ap.add_argument("--n", type=int, default=0, help="taille de l'échantillon (0 = tout)")
ap.add_argument("--toutes-zones", action="store_true", help="échantillon pris sur tout le test, pas seulement la zone grise")
ap.add_argument("--modele", default="qwen2.5:3b", help="modèle Ollama")
ap.add_argument("--sortie", default="data/decisions_workflow.parquet")
ap.add_argument("--trace-jsonl", default="results/traces_workflow.jsonl",
                help="trace auditable (une ligne JSON par transaction ; vide pour désactiver)")
ap.add_argument("--max-turns", type=int, default=4,
                help="plafond de tours LLM/outils (mode ollama_outils)")
ap.add_argument("--sans-suggestion", action="store_true", help="le prompt ne contient pas la décision suggérée par les règles")
args = ap.parse_args()

# ------------------------------------------------------------------ données et outils
d, LABELS, S = lib.charger()
ARBRE = lib.apprendre_arbre(d, LABELS)
IDX = d.set_index("transaction_id")
OUTILS_MCP = None       # session MCP du serveur de fraude (démarrée avant la boucle d'exécution)
SCHEMAS_OUTILS = []     # schémas MCP des outils, paramètres masqués pour le LLM


def _appel_mcp(nom, tid):
    """Appelle un outil du serveur MCP pour la transaction `tid` (identifiant imposé par l'hôte)."""
    r = dict(OUTILS_MCP.appeler(nom, tid))
    if "erreur" in r:
        raise RuntimeError(f"MCP {nom} : {r['erreur']}")
    r.pop("transaction_id", None)
    return r


# ------------------------------------------------------------------ clients LLM (interchangeables)
class FauxLLM:
    """TEST DE PLOMBERIE UNIQUEMENT : reprend la décision des règles. Ne jamais citer ses résultats."""
    nom = "faux"

    def decider(self, ctx, prompt):
        return json.dumps({"decision": ctx["decision_regles"],
                           "justification": "[FAUX LLM, test de plomberie] reprend la décision des règles."})


class FauxLLMInvalide:
    """TEST DU REPLI : renvoie une réponse inexploitable."""
    nom = "faux_invalide"

    def decider(self, ctx, prompt):
        return "désolé, je ne sais pas répondre en JSON"


class OllamaLLM:
    """Appelle un modèle local via l'API d'Ollama (non testé ici : à valider chez toi)."""
    nom = "ollama"

    def __init__(self, modele):
        self.modele = modele

    def decider(self, ctx, prompt):
        requete = urllib.request.Request(
            "http://localhost:11434/api/generate",
            data=json.dumps({"model": self.modele, "prompt": prompt, "stream": False,
                             "format": "json", "options": {"temperature": 0}}).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(requete, timeout=180) as reponse:
            return json.loads(reponse.read().decode("utf-8"))["response"]


CLIENT = {"aucun": None, "faux": FauxLLM(), "faux_invalide": FauxLLMInvalide(),
          "ollama": OllamaLLM(args.modele), "ollama_outils": agent.OllamaChat(args.modele)}[args.llm]
DECISIONS = {"autoriser", "verifier", "bloquer"}


from pydantic import BaseModel, ValidationError, field_validator


class ReponseArbitre(BaseModel):
    """Contrat de la réponse finale du LLM : une décision autorisée et une justification non vide."""
    decision: str
    justification: str

    @field_validator("decision")
    @classmethod
    def _decision_autorisee(cls, v):
        v = v.strip().lower().replace("é", "e")
        if v not in DECISIONS:
            raise ValueError(f"décision inconnue : {v!r}")
        return v

    @field_validator("justification")
    @classmethod
    def _justification_non_vide(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("justification vide")
        return v[:600]


def lire_reponse_llm(brut):
    """Valide la réponse du LLM avec Pydantic : retourne (décision, justification) ou None si le contrat est violé."""
    try:
        r = ReponseArbitre.model_validate_json(brut)
    except (ValidationError, ValueError, TypeError):
        return None
    return r.decision, r.justification


def construire_prompt(st, p, dec_regles):
    c, g = st["comportement"], st["graphe"]
    return (
        "Tu es l'arbitre d'un système de détection de fraude bancaire. La transaction ci-dessous est en zone grise : "
        f"son risque calibré est {st['risque']:.3f} (zone grise entre {S['seuil_bas']:.3f} et {S['seuil_haut']:.2f}).\n"
        f"Coûts : fraude autorisée à tort = {S['c_FN']}, légitime bloquée = {S['c_FP']}, revue humaine = {lib.C_REVUE}.\n\n"
        "Informations (passé uniquement) :\n"
        f"- type TRANSFER : {'oui' if c['is_transfer'] else 'non (CASH_OUT)'} ; heure du jour : {c['hour']} ; log du montant : {c['log_amount']:.2f}\n"
        f"- émetteur : {c['orig_prev_tx']} transactions passées ; heures depuis sa dernière transaction : {c['orig_hours_since_last']:.0f} (-1 = première)\n"
        f"- destinataire : {g['dest_in_count_past']:.0f} réceptions passées, {g['dest_in_distinct_senders_past']:.0f} émetteurs distincts, "
        f"{g['dest_in_count_24']:.0f} réceptions sur 24 steps, ancienneté {g['dest_age_steps']:.0f} steps, "
        f"{g['dest_out_count_past']:.0f} envois passés\n"
        f"- principales raisons du modèle de risque : {st['raisons']}\n"
        f"- estimation des règles statistiques : probabilité de fraude {p:.2f}{'' if args.sans_suggestion else f', décision suggérée « {dec_regles} »'}\n\n"
        "Décide : autoriser, verifier (escalade humaine) ou bloquer. "
        'Réponds uniquement par un JSON : {"decision": "autoriser|verifier|bloquer", "justification": "une ou deux phrases"}.')


# ------------------------------------------------------------------ état et nœuds
class FraudState(TypedDict, total=False):
    transaction_id: int
    comportement: dict
    graphe: dict
    risque: float
    raisons: str
    zone: str
    p_arbitre: Optional[float]
    decision_regles: Optional[str]
    decision: str
    justification: str
    outil_utilise: str
    llm_appele: bool
    llm_valide: Optional[bool]
    mode: str
    # champs ajoutés : sans eux LangGraph ignore ces clés et le journal les perd (valeurs par défaut)
    llm_coherent: Optional[bool]
    llm_erreur: str
    llm_tours: int
    llm_latence_s: float
    outils_appeles: str
    llm_relance: bool
    llm_outils_json: str
    outils_refuses: int
    ecart_regles: float
    llm_absurde: bool
    llm_tokens_json: str
    llm_tokens_prompt: int
    llm_tokens_sortie: int


JOURNAL = []


def analyste_comportemental(st):
    return {"comportement": _appel_mcp("historique_emetteur", st["transaction_id"])}


def detecteur_graphe(st):
    return {"graphe": _appel_mcp("voisinage_destinataire", st["transaction_id"])}


def evaluateur_risque(st):
    r = IDX.loc[st["transaction_id"]]
    return {"risque": float(r["risque"]), "raisons": str(r["raisons"]), "zone": str(r["zone"])}


def router(st):
    return "grise" if st["zone"] == "zone_grise" else "claire"


def decision_claire(st):
    dec = "autoriser" if st["zone"] == "autoriser" else "bloquer"
    seuil = f"< {S['seuil_bas']:.4f}" if dec == "autoriser" else f">= {S['seuil_haut']:.2f}"
    return {"decision": dec, "decision_regles": dec, "p_arbitre": None, "llm_appele": False, "llm_valide": None,
            "outil_utilise": "aucun", "mode": "seuils",
            "justification": f"Zone claire : risque calibré {st['risque']:.3f} {seuil} -> {dec}."}


def arbitre(st):
    X = pd.DataFrame([{**st["comportement"], **st["graphe"], "risque": st["risque"]}])[lib.FEATURES]
    p = float(ARBRE.predict_proba(X)[0, 1])
    dec_r = lib.decision_depuis_p(p, S)
    sortie = {"p_arbitre": p, "decision_regles": dec_r, "decision": dec_r,
              "justification": lib.justification_regles(ARBRE, X, p, dec_r),
              "outil_utilise": "historique_emetteur+voisinage_destinataire",
              "llm_appele": False, "llm_valide": None, "llm_coherent": None,
              "llm_erreur": "", "llm_tours": 0, "llm_latence_s": 0.0, "mode": "regles",
              "outils_appeles": "", "outils_refuses": 0, "llm_relance": False, "llm_outils_json": "[]",
              "ecart_regles": 0.0, "llm_absurde": False, "llm_tokens_json": "[]",
              "llm_tokens_prompt": 0, "llm_tokens_sortie": 0}
    if args.llm == "ollama_outils":                          # mode agentique : le LLM choisit ses outils
        tid = st["transaction_id"]
        # outils et schémas viennent de `list_tools()` du serveur MCP ; chaque outil est lié à CETTE transaction
        outils = {o["name"]: (lambda n=o["name"]: _appel_mcp(n, tid)) for o in OUTILS_MCP.outils}
        prompt = agent.prompt_utilisateur(st["risque"], st["raisons"], p, dec_r, S, lib.C_REVUE, args.sans_suggestion)
        sortie.update(llm_appele=True,
                      **agent.arbitrer(CLIENT, tid, prompt, outils, p, dec_r, sortie["justification"],
                                       lire_reponse_llm, lambda dec, proba: controler_decision(dec, proba, S),
                                       SCHEMAS_OUTILS, max_turns=args.max_turns))
        return sortie
    if CLIENT is not None:                                   # le LLM n'intervient qu'ici, en zone grise
        sortie["llm_appele"] = True
        debut_llm = time.time()
        try:
            lu = lire_reponse_llm(CLIENT.decider({"decision_regles": dec_r, "p": p}, construire_prompt(st, p, dec_r)))
        except Exception:
            lu = None
        sortie["llm_tours"] = 1
        sortie["llm_latence_s"] = round(time.time() - debut_llm, 3)
        if lu:
            erreur, ecart, absurde = controler_decision(lu[0], p, S)
            sortie["llm_valide"] = True
            sortie["llm_absurde"] = absurde
            if erreur is None:
                sortie.update(decision=lu[0], justification=lu[1], llm_coherent=True,
                              ecart_regles=round(ecart, 6), mode=f"llm:{CLIENT.nom}")
            else:
                sortie.update(llm_coherent=False, llm_erreur=erreur, mode="regles(repli_incoherent)")
        else:
            sortie.update(llm_valide=False, llm_coherent=False,
                          llm_erreur="Réponse LLM absente ou invalide (JSON/champs/décision/justification).",
                          mode="regles(repli_invalide)")
    return sortie


def journal(st):
    evenement = {"transaction_id": st["transaction_id"], "zone": st["zone"], "decision": st["decision"],
                    "justification": st["justification"], "outil_utilise": st["outil_utilise"],
                    "llm_appele": st["llm_appele"], "llm_valide": st["llm_valide"],
                    "llm_coherent": st.get("llm_coherent"), "llm_erreur": st.get("llm_erreur", ""),
                    "llm_tours": st.get("llm_tours", 0), "llm_latence_s": st.get("llm_latence_s", 0.0),
                    "outils_appeles": st.get("outils_appeles", ""), "outils_refuses": st.get("outils_refuses", 0),
                    "llm_relance": st.get("llm_relance", False),
                    "llm_outils_json": st.get("llm_outils_json", "[]"),
                    "ecart_regles": st.get("ecart_regles", 0.0), "llm_absurde": st.get("llm_absurde", False),
                    "llm_tokens_json": st.get("llm_tokens_json", "[]"),
                    "llm_tokens_prompt": st.get("llm_tokens_prompt", 0),
                    "llm_tokens_sortie": st.get("llm_tokens_sortie", 0),
                    "p_arbitre": st["p_arbitre"], "decision_regles": st["decision_regles"], "mode": st["mode"]}
    JOURNAL.append(evenement)
    if args.trace_jsonl:
        ecrire_trace(args.trace_jsonl, evenement)
    return {}


builder = StateGraph(FraudState)
for nom, fonction in [("analyste_comportemental", analyste_comportemental), ("detecteur_graphe", detecteur_graphe),
                      ("evaluateur_risque", evaluateur_risque), ("decision_claire", decision_claire),
                      ("arbitre", arbitre), ("journal", journal)]:
    builder.add_node(nom, fonction)
builder.add_edge(START, "analyste_comportemental")
builder.add_edge(START, "detecteur_graphe")                                        # exécutés en parallèle
builder.add_edge(["analyste_comportemental", "detecteur_graphe"], "evaluateur_risque")   # attend les deux
builder.add_conditional_edges("evaluateur_risque", router, {"claire": "decision_claire", "grise": "arbitre"})
builder.add_edge("decision_claire", "journal")
builder.add_edge("arbitre", "journal")
builder.add_edge("journal", END)
APP = builder.compile()

Path("docs").mkdir(exist_ok=True)
Path("docs/workflow_langgraph.mmd").write_text(APP.get_graph().draw_mermaid(), encoding="utf-8")

# ------------------------------------------------------------------ exécution
test = d[d["split"] == "test"]
base = test if args.toutes_zones else test[test["zone"] == "zone_grise"]
ids = base["transaction_id"].to_numpy()
if args.n > 0:                                                # tirage au hasard, sans regarder les labels
    ids = np.random.default_rng(0).choice(ids, size=min(args.n, len(ids)), replace=False)
print(f"{len(ids)} transactions ; LLM : {args.llm}" + (" (sans décision suggérée)" if args.sans_suggestion else ""))
OUTILS_MCP = OutilsMCP().__enter__()                     # lance le serveur MCP (stdio)
SCHEMAS_OUTILS = agent.schemas_outils_llm(OUTILS_MCP.outils)
print("outils MCP :", ", ".join(o["name"] for o in OUTILS_MCP.outils))
debut = time.time()
try:
    for k, tid in enumerate(ids, 1):
        APP.invoke({"transaction_id": int(tid)})
        if k % 500 == 0:
            print(f"  {k}/{len(ids)} traitées ({time.time() - debut:.0f} s)")
finally:
    OUTILS_MCP.fermer()
res = pd.DataFrame(JOURNAL)
assert "isFraud" not in res.columns and res["transaction_id"].is_unique and len(res) == len(ids)
Path(args.sortie).parent.mkdir(parents=True, exist_ok=True)
res.to_parquet(args.sortie, index=False)
print(f"journal écrit : {args.sortie} ({time.time() - debut:.0f} s)")
if args.trace_jsonl:
    print(f"trace JSONL écrite : {args.trace_jsonl}")
print("zones :", res["zone"].value_counts().to_dict(), "| modes :", res["mode"].value_counts().to_dict())

# ------------------------------------------------------------------ évaluation (labels utilisés ici seulement)
y = LABELS.loc[res["transaction_id"]].to_numpy()


def cout(dec):
    dec = np.asarray(dec)
    return round(float(lib.C_REVUE * (dec == "verifier").sum() + S["c_FN"] * ((dec == "autoriser") & (y == 1)).sum()
                       + S["c_FP"] * ((dec == "bloquer") & (y == 0)).sum()), 1)


tab = pd.crosstab(res["decision"], y).reindex(["autoriser", "verifier", "bloquer"]).fillna(0).astype(int)
tab.columns = ["légitimes", "fraudes"][:tab.shape[1]]
print("\nDécisions du workflow :\n" + tab.to_string())
print(f"coût (c_revue={lib.C_REVUE}) : workflow {cout(res['decision'])} | règles seules {cout(res['decision_regles'])}")
if CLIENT is not None:
    replis = int(res["mode"].str.startswith("regles(repli").sum())
    valides = int((res["llm_valide"] == True).sum())
    incoherentes = int(((res["llm_valide"] == True) & (res["llm_coherent"] == False)).sum())
    print(f"LLM : {int(res['llm_appele'].sum())} appels, {valides} réponses valides dont {incoherentes} incohérentes, "
          f"{replis} replis sur les règles")
    if "ecart_regles" in res.columns:
        divergentes = int(((res["decision"] != res["decision_regles"]) & res["llm_coherent"].eq(True)).sum())
        print(f"Écarts acceptés : {divergentes} décisions divergentes | absurdes : "
              f"{int(res['llm_absurde'].astype(bool).sum())} | écart moyen : {res['ecart_regles'].mean():.3f} | "
              f"jetons moyens : {res['llm_tokens_prompt'].mean():.0f} entrée / {res['llm_tokens_sortie'].mean():.0f} sortie")
if args.llm == "ollama_outils":
    appelant = int((res["outils_appeles"] != "").sum())
    print(f"Outils : {appelant}/{len(res)} transactions avec au moins un appel d'outil | relances : "
          f"{int(res['llm_relance'].sum())} | tours moyens : {res['llm_tours'].mean():.2f} | "
          f"replis : {res['mode'].str.startswith('regles(repli').sum()}")

# ------------------------------------------------------------------ cohérence avec le script 80
ref = Path("data/decisions_arbitre.parquet")
if args.llm == "aucun" and args.n == 0 and not args.toutes_zones and ref.exists():
    r80 = pd.read_parquet(ref).set_index("transaction_id")
    w = res.set_index("transaction_id").loc[r80.index]
    ok = (w["decision"] == r80["decision"]).all() and (w["justification"] == r80["justification"]).all() \
        and np.allclose(w["p_arbitre"].astype(float), r80["p_arbitre"].astype(float), atol=1e-4)
    print(f"\nCohérence avec le script 80 (décisions, justifications, probabilités identiques) : {bool(ok)}")