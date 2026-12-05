"""Arbitre v1 (règles + outils), sans LLM.

Principe
- Zone claire : risque < seuil_bas -> autoriser ; risque >= seuil_haut -> bloquer (seuils.json du membre A).
- Zone grise : l'arbitre consulte deux outils calculés sur le PASSÉ uniquement
  (historique de l'émetteur, voisinage du destinataire) et applique des règles apprises
  sur la zone grise de la VALIDATION. Le TEST n'est jamais utilisé pour choisir les règles.
- Décision de l'arbitre à partir de la probabilité estimée p : p < seuil_bas -> autoriser ;
  p >= seuil_haut -> bloquer ; sinon -> verifier (escalade humaine).
- L'arbitre ne lit JAMAIS isFraud pour décider : la colonne est mise de côté au chargement et
  n'est utilisée que (1) pour apprendre les règles sur la validation, (2) pour évaluer sur le test.

Sorties : data/decisions_arbitre.parquet (zone grise du test), results/arbitre_regles_metriques.csv
Usage : python scripts/80_arbitre_regles.py"""
import json
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import average_precision_score
from sklearn.tree import DecisionTreeClassifier

pd.set_option("display.width", 200)
C_REVUE = 0.5   # coût d'une revue humaine (hypothèse, cohérente avec seuil_haut = 0,5 : à confirmer avec le membre A)

# ---------------------------------------------------------------- chargement
r = pd.read_parquet("data/risque_calibre.parquet")
s = json.load(open("data/seuils.json"))
SEUIL_BAS, SEUIL_HAUT, C_FP, C_FN = s["seuil_bas"], s["seuil_haut"], s["c_FP"], s["c_FN"]
labels = r.set_index("transaction_id")["isFraud"]          # mis de côté : jamais lu pour décider
r = r.drop(columns=["isFraud"])

ps = pd.read_parquet("data/paysim_split.parquet",
                     columns=["transaction_id", "step", "type", "amount", "nameOrig"])
ps = ps.sort_values(["step", "transaction_id"], kind="stable").reset_index(drop=True)

# ---------------------------------------------------------------- outils (passé uniquement)
g = ps.groupby("nameOrig")
outil_emetteur = pd.DataFrame({
    "transaction_id": ps["transaction_id"],
    "orig_prev_tx": g.cumcount(),                                          # transactions déjà faites par l'émetteur
    "orig_hours_since_last": (ps["step"] - g["step"].shift(1)).fillna(-1),  # -1 = première transaction
})
outil_destinataire = pd.read_parquet("data/graph_features.parquet").drop(columns=["score_graphe"])
contexte = pd.DataFrame({
    "transaction_id": ps["transaction_id"],
    "is_transfer": (ps["type"] == "TRANSFER").astype(int),
    "log_amount": np.log1p(ps["amount"]),
    "hour": ps["step"] % 24,
})
d = (r.merge(contexte, on="transaction_id", validate="one_to_one")
      .merge(outil_emetteur, on="transaction_id", validate="one_to_one")
      .merge(outil_destinataire, on="transaction_id", validate="one_to_one"))
d["zone"] = pd.cut(d["risque"], [-1, SEUIL_BAS, SEUIL_HAUT, 2],
                   labels=["autoriser", "zone_grise", "bloquer"], right=False)

FEATURES = ["risque", "hour", "is_transfer", "log_amount", "orig_prev_tx", "orig_hours_since_last",
            "dest_in_count_past", "dest_in_distinct_senders_past", "dest_in_amount_past",
            "dest_in_count_24", "dest_age_steps", "dest_gap_last_in", "dest_out_count_past"]
LISIBLE = {"risque": "risque calibré", "hour": "heure du jour", "is_transfer": "type TRANSFER",
           "log_amount": "log du montant", "orig_prev_tx": "transactions passées de l'émetteur",
           "orig_hours_since_last": "heures depuis la dernière transaction de l'émetteur",
           "dest_in_count_past": "réceptions passées du destinataire",
           "dest_in_distinct_senders_past": "émetteurs distincts passés du destinataire",
           "dest_in_amount_past": "montant déjà reçu par le destinataire",
           "dest_in_count_24": "réceptions du destinataire sur 24 steps",
           "dest_age_steps": "ancienneté du destinataire (steps)",
           "dest_gap_last_in": "steps depuis la dernière réception du destinataire",
           "dest_out_count_past": "envois passés du destinataire"}

grise = d[d["zone"] == "zone_grise"]
val_g, test_g = grise[grise["split"] == "val"].copy(), grise[grise["split"] == "test"].copy()
y_val = labels.loc[val_g["transaction_id"]].to_numpy()
y_test = labels.loc[test_g["transaction_id"]].to_numpy()
print(f"zone grise : val {len(val_g)} lignes ({y_val.sum()} fraudes) | test {len(test_g)} lignes ({y_test.sum()} fraudes)")

# ---------------------------------------------------------------- apprentissage des règles (VALIDATION seulement)
def nouvel_arbre():
    return DecisionTreeClassifier(max_depth=3, min_samples_leaf=100, random_state=0)

cv_p = np.zeros(len(val_g))
for tr_i, te_i in StratifiedKFold(5, shuffle=True, random_state=0).split(val_g, y_val):
    cv_p[te_i] = nouvel_arbre().fit(val_g.iloc[tr_i][FEATURES], y_val[tr_i]).predict_proba(val_g.iloc[te_i][FEATURES])[:, 1]
arbre = nouvel_arbre().fit(val_g[FEATURES], y_val)
p_test = arbre.predict_proba(test_g[FEATURES])[:, 1]
print("\nL'arbitre apporte-t-il une information en plus du risque ? (PR-AUC dans la zone grise)")
print(f"  validation (validation croisée) : risque seul {average_precision_score(y_val, val_g['risque']):.3f} | arbitre {average_precision_score(y_val, cv_p):.3f}")
print(f"  test                            : risque seul {average_precision_score(y_test, test_g['risque']):.3f} | arbitre {average_precision_score(y_test, p_test):.3f}")

# ---------------------------------------------------------------- décisions et justifications
def decision(p):
    return np.where(p >= SEUIL_HAUT, "bloquer", np.where(p < SEUIL_BAS, "autoriser", "verifier"))

def justification(X, p, dec):
    chemin = arbre.decision_path(X[FEATURES]).toarray()
    tree = arbre.tree_
    textes = []
    for i in range(len(X)):
        conds = []
        for noeud in np.flatnonzero(chemin[i]):
            if tree.children_left[noeud] == tree.children_right[noeud]:
                continue                                                 # feuille
            f, seuil = FEATURES[tree.feature[noeud]], tree.threshold[noeud]
            val = X.iloc[i][f]
            op = "<=" if val <= seuil else ">"
            conds.append(f"{LISIBLE[f]} {op} {seuil:.2f} (valeur {val:.2f})")
        textes.append(f"Zone grise (risque {X.iloc[i]['risque']:.3f}). Règles : " + " ; ".join(conds)
                      + f". Probabilité estimée {p[i]:.2f} -> {dec[i]}.")
    return textes

dec_test = decision(p_test)
journal = pd.DataFrame({
    "transaction_id": test_g["transaction_id"].to_numpy(),
    "decision": dec_test,
    "justification": justification(test_g, p_test, dec_test),
    "outil_utilise": "historique_emetteur+voisinage_destinataire",
    "llm_appele": False,
    "p_arbitre": p_test.round(4),
})
Path("data").mkdir(exist_ok=True)
journal.to_parquet("data/decisions_arbitre.parquet", index=False)
assert "isFraud" not in journal.columns and journal["transaction_id"].is_unique and len(journal) == len(test_g)

# ---------------------------------------------------------------- évaluation sur le test (labels utilisés ici seulement)
ev = journal.assign(isFraud=y_test)
tab = pd.crosstab(ev["decision"], ev["isFraud"]).reindex(["autoriser", "verifier", "bloquer"]).fillna(0).astype(int)
tab.columns = ["légitimes", "fraudes"]
print("\nDécisions de l'arbitre sur la zone grise du test :")
print(tab.to_string())

def cout(dec, y, c_rev=C_REVUE):
    return (C_FN * ((dec == "autoriser") & (y == 1)).sum() + C_FP * ((dec == "bloquer") & (y == 0)).sum()
            + c_rev * (dec == "verifier").sum())

tout_verifier = np.array(["verifier"] * len(y_test))
tout_bloquer = np.array(["bloquer"] * len(y_test))
lignes = [
    ("grise -> tout vérifier (sans arbitre)", tout_verifier),
    ("grise -> tout bloquer", tout_bloquer),
    ("grise -> arbitre à règles", dec_test),
]
res = pd.DataFrame([{
    "politique zone grise": nom,
    "autorisées": int((dec == "autoriser").sum()), "vérifiées": int((dec == "verifier").sum()),
    "bloquées": int((dec == "bloquer").sum()),
    "fraudes autorisées à tort": int(((dec == "autoriser") & (y_test == 1)).sum()),
    "légitimes bloquées": int(((dec == "bloquer") & (y_test == 0)).sum()),
    f"coût zone grise (c_revue={C_REVUE})": round(float(cout(dec, y_test)), 1),
} for nom, dec in lignes])
print(f"\nComparaison sur la zone grise du test (coût = {C_FN}·fraudes autorisées + {C_FP}·légitimes bloquées + {C_REVUE}·revues) :")
print(res.to_string(index=False))
Path("results").mkdir(exist_ok=True)
res.to_csv("results/arbitre_regles_metriques.csv", index=False)

print("\nRègles apprises (arbre sur la validation) :")
from sklearn.tree import export_text
print(export_text(arbre, feature_names=FEATURES, max_depth=3))
print("écrit : data/decisions_arbitre.parquet et results/arbitre_regles_metriques.csv")