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

import arbitre_lib as lib

ap = argparse.ArgumentParser()
ap.add_argument("--llm", choices=["aucun", "faux", "faux_invalide", "ollama"], default="aucun")
ap.add_argument("--n", type=int, default=0, help="taille de l'échantillon (0 = tout)")
ap.add_argument("--toutes-zones", action="store_true", help="échantillon pris sur tout le test, pas seulement la zone grise")
ap.add_argument("--modele", default="qwen2.5:3b", help="modèle Ollama")
ap.add_argument("--sortie", default="data/decisions_workflow.parquet")
ap.add_argument("--sans-suggestion", action="store_true", help="le prompt ne contient pas la décision suggérée par les règles")
args = ap.parse_args()

# ------------------------------------------------------------------ données et outils
d, LABELS, S = lib.charger()
ARBRE = lib.apprendre_arbre(d, LABELS)
IDX = d.set_index("transaction_id")
DEST = ["dest_in_count_past", "dest_in_distinct_senders_past", "dest_in_amount_past",
        "dest_in_count_24", "dest_age_steps", "dest_gap_last_in", "dest_out_count_past"]


def outil_historique_emetteur(tid):
    r = IDX.loc[tid]
    return {"is_transfer": int(r["is_transfer"]), "log_amount": float(r["log_amount"]), "hour": int(r["hour"]),
            "orig_prev_tx": int(r["orig_prev_tx"]), "orig_hours_since_last": float(r["orig_hours_since_last"])}


def outil_voisinage_destinataire(tid):
    r = IDX.loc[tid]
    return {c: float(r[c]) for c in DEST}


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
          "ollama": OllamaLLM(args.modele)}[args.llm]
DECISIONS = {"autoriser", "verifier", "bloquer"}


def lire_reponse_llm(brut):
    """Valide la réponse du LLM : JSON avec une décision autorisée et une justification non vide."""
    try:
        obj = json.loads(brut)
        decision = str(obj["decision"]).strip().lower().replace("é", "e")
        justification = str(obj["justification"]).strip()
    except Exception:
        return None
    if decision not in DECISIONS or not justification:
        return None
    return decision, justification[:600]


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


JOURNAL = []


def analyste_comportemental(st):
    return {"comportement": outil_historique_emetteur(st["transaction_id"])}


def detecteur_graphe(st):
    return {"graphe": outil_voisinage_destinataire(st["transaction_id"])}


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
              "llm_appele": False, "llm_valide": None, "mode": "regles"}
    if CLIENT is not None:                                   # le LLM n'intervient qu'ici, en zone grise
        sortie["llm_appele"] = True
        try:
            lu = lire_reponse_llm(CLIENT.decider({"decision_regles": dec_r, "p": p}, construire_prompt(st, p, dec_r)))
        except Exception:
            lu = None
        if lu:
            sortie.update(decision=lu[0], justification=lu[1], llm_valide=True, mode=f"llm:{CLIENT.nom}")
        else:
            sortie.update(llm_valide=False, mode="regles(repli)")
    return sortie


def journal(st):
    JOURNAL.append({"transaction_id": st["transaction_id"], "zone": st["zone"], "decision": st["decision"],
                    "justification": st["justification"], "outil_utilise": st["outil_utilise"],
                    "llm_appele": st["llm_appele"], "llm_valide": st["llm_valide"],
                    "p_arbitre": st["p_arbitre"], "decision_regles": st["decision_regles"], "mode": st["mode"]})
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
debut = time.time()
for k, tid in enumerate(ids, 1):
    APP.invoke({"transaction_id": int(tid)})
    if k % 500 == 0:
        print(f"  {k}/{len(ids)} traitées ({time.time() - debut:.0f} s)")
res = pd.DataFrame(JOURNAL)
assert "isFraud" not in res.columns and res["transaction_id"].is_unique and len(res) == len(ids)
Path(args.sortie).parent.mkdir(parents=True, exist_ok=True)
res.to_parquet(args.sortie, index=False)
print(f"journal écrit : {args.sortie} ({time.time() - debut:.0f} s)")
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
    print(f"LLM : {int(res['llm_appele'].sum())} appels, {int((res['llm_valide'] == True).sum())} réponses valides, "
          f"{int((res['llm_valide'] == False).sum())} replis sur les règles")

# ------------------------------------------------------------------ cohérence avec le script 80
ref = Path("data/decisions_arbitre.parquet")
if args.llm == "aucun" and args.n == 0 and not args.toutes_zones and ref.exists():
    r80 = pd.read_parquet(ref).set_index("transaction_id")
    w = res.set_index("transaction_id").loc[r80.index]
    ok = (w["decision"] == r80["decision"]).all() and (w["justification"] == r80["justification"]).all() \
        and np.allclose(w["p_arbitre"].astype(float), r80["p_arbitre"].astype(float), atol=1e-4)
    print(f"\nCohérence avec le script 80 (décisions, justifications, probabilités identiques) : {bool(ok)}")