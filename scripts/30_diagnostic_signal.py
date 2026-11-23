"""Diagnostic du signal : que contiennent réellement les features de graphe ?
Tous les chiffres cités dans le rapport sont reproductibles avec ce script.
Usage : python scripts/30_diagnostic_signal.py [--ablation]
Prérequis : avoir lancé scripts/10_features_destinataire.py."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

pd.set_option("display.width", 200)
SPLIT = Path("data/paysim_split.parquet")
BASE = Path("data/graph_features_base.parquet")
TRAIN_MAX, VAL_MAX = 500, 600          # split figé avec la collègue

lab = pd.read_parquet(SPLIT)
feats = pd.read_parquet(BASE)
d = lab.merge(feats, on="transaction_id", validate="one_to_one")
d["periode"] = np.where(d["step"] <= TRAIN_MAX, "train", np.where(d["step"] <= VAL_MAX, "val", "test"))
X_COLS = [c for c in feats.columns if c != "transaction_id"]
fr, ok = d[d["isFraud"] == 1], d[d["isFraud"] == 0]

print("== 1. Fraudes par type ==")
print(f"{len(fr)} fraudes ; par type : {fr['type'].value_counts().to_dict()}")
print("taux de fraude par type :", d.groupby("type")["isFraud"].mean().round(4).to_dict())

print("\n== 2. Les fraudes visent-elles des comptes neufs ? ==")
print(f"destinataire jamais vu avant : fraude {(fr['dest_in_count_past'] == 0).mean():.3f}"
      f" | légitime {(ok['dest_in_count_past'] == 0).mean():.3f}")

print("\n== 3. Existe-t-il un réseau (destinataires réutilisés) ? ==")
print(f"{fr['nameDest'].nunique()} destinataires distincts pour {len(fr)} fraudes")
print(f"fraudes dont le destinataire avait déjà envoyé de l'argent : {(fr['dest_out_count_past'] > 0).mean():.4f}")

print("\n== 4. AUC univariée sur val+test (0,5 = hasard ; < 0,5 = relation inverse) ==")
vt = d[d["periode"] != "train"]
for c in X_COLS:
    print(f"  {c:32s} {roc_auc_score(vt['isFraud'], vt[c].fillna(-1)):.3f}")

print("\n== 5. Dérive : volume et fraudes par période de steps ==")
bins = pd.cut(d["step"], [0, 200, 400, 500, 600, 743])
print(d.groupby(bins, observed=True).agg(transactions=("step", "size"), fraudes=("isFraud", "sum")))

if "--ablation" in sys.argv:
    import lightgbm as lgb
    from sklearn.metrics import average_precision_score
    print("\n== 6. Ablation EXPLORATOIRE : ajout des soldes du destinataire ==")
    print("(un seul essai, sans réglage : ordres de grandeur, pas un résultat final)")
    d["dest_delta"] = d["newbalanceDest"] - d["oldbalanceDest"] - d["amount"]
    d["dest_old0"] = (d["oldbalanceDest"] == 0).astype(int)
    d["dest_new0"] = (d["newbalanceDest"] == 0).astype(int)
    soldes = ["oldbalanceDest", "newbalanceDest", "dest_delta", "dest_old0", "dest_new0"]
    tr = d[d["periode"] == "train"]
    for nom, cols in [("comptage seul", X_COLS), ("comptage + soldes destinataire", X_COLS + soldes)]:
        m = lgb.LGBMClassifier(n_estimators=200, learning_rate=0.05, num_leaves=31,
                               min_child_samples=100, n_jobs=-1, verbose=-1).fit(tr[cols], tr["isFraud"])
        for p in ["val", "test"]:
            s = d[d["periode"] == p]
            ap = average_precision_score(s["isFraud"], m.predict_proba(s[cols])[:, 1])
            print(f"  {nom:32s} {p:4s} PR-AUC={ap:.3f} (taux de fraude {s['isFraud'].mean():.3f})")
