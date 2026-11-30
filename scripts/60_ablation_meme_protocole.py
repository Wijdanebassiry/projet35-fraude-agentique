"""Ablation à PROTOCOLE IDENTIQUE : mêmes lignes d'entraînement, mêmes hyperparamètres,
même arrêt précoce pour tous les modèles, afin que les lignes du tableau soient comparables.
Les modèles « seuls » et la fusion ne diffèrent alors que par les variables utilisées.
Usage : python scripts/60_ablation_meme_protocole.py
Prérequis : data/paysim_split.parquet et data/graph_features.parquet (scripts 10 et 20)."""
from pathlib import Path
import numpy as np
import pandas as pd
import lightgbm as lgb
from sklearn.metrics import average_precision_score, roc_curve

pd.set_option("display.width", 200)
df = pd.read_parquet("data/paysim_split.parquet")
g = pd.read_parquet("data/graph_features.parquet")
df = df.merge(g, on="transaction_id", validate="one_to_one")

# variables de comportement (mêmes définitions que le notebook du membre A, sans les soldes)
df["is_transfer"] = (df["type"] == "TRANSFER").astype(int)
df["log_amount"] = np.log1p(df["amount"])
df["hour"] = df["step"] % 24
gb = df.groupby("nameOrig")
df["orig_prev_tx"] = gb.cumcount()
df["orig_new"] = (df["orig_prev_tx"] == 0).astype(int)
df["orig_hours_since_last"] = (df["step"] - gb["step"].shift(1)).fillna(-1)

BASE = ["is_transfer", "log_amount", "hour", "orig_prev_tx", "orig_new", "orig_hours_since_last"]
SANS_HEURE = [c for c in BASE if c != "hour"]
GRAPHE = [c for c in g.columns if c != "transaction_id"]
SANS_LABELS = [c for c in GRAPHE if "known_fraud" not in c]

tr = df[(df["split"] == "train") & (df["step"] > 100)]     # mêmes lignes pour tous
va, te = df[df["split"] == "val"], df[df["split"] == "test"]

def rappel(y, p, cible=0.01):
    fpr, tpr, _ = roc_curve(y, p)
    return float(tpr[fpr <= cible].max())

def run(features):
    m = lgb.LGBMClassifier(n_estimators=1000, learning_rate=0.05, num_leaves=15, min_child_samples=200,
                           reg_lambda=10, subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                           metric="average_precision", random_state=42, verbose=-1)
    m.fit(tr[features], tr["isFraud"], eval_set=[(va[features], va["isFraud"])],
          callbacks=[lgb.early_stopping(100, verbose=False)])
    pv, pt = m.predict_proba(va[features])[:, 1], m.predict_proba(te[features])[:, 1]
    return [average_precision_score(va["isFraud"], pv), average_precision_score(te["isFraud"], pt),
            rappel(te["isFraud"], pt), m.best_iteration_]

lignes = [
    ("comportement seul", BASE),
    ("comportement seul, sans l'heure", SANS_HEURE),
    ("graphe seul (11 colonnes)", GRAPHE),
    ("comportement + score_graphe", BASE + ["score_graphe"]),
    ("fusion : comportement + graphe", BASE + GRAPHE),
    ("fusion sans colonnes dest_known_fraud_*", BASE + SANS_LABELS),
    ("fusion sans l'heure", SANS_HEURE + GRAPHE),
]
res = pd.DataFrame([[nom] + run(f) for nom, f in lignes],
                   columns=["modèle", "val PR-AUC", "test PR-AUC", "test rappel@FPR1%", "arbres"]).round(3)
print(res.to_string(index=False))
print(f"\ntaux de fraude : val {va['isFraud'].mean():.4f} | test {te['isFraud'].mean():.4f}")
Path("results").mkdir(exist_ok=True)
res.to_csv("results/ablation_meme_protocole.csv", index=False)
print("écrit : results/ablation_meme_protocole.csv")