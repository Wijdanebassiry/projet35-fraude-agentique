"""score_graphe : modèle LightGBM sur les features de graphe.
Train = out-of-fold (blocs contigus de steps), val/test = modèle entraîné sur tout le train."""
from pathlib import Path
import numpy as np
import pandas as pd
import lightgbm as lgb
from sklearn.metrics import average_precision_score, roc_curve

pd.set_option("display.width", 200)
BASE = Path("data/graph_features_base.parquet")
SPLIT = Path("data/paysim_split.parquet")
OUT = Path("data/graph_features.parquet")
TRAIN_MAX, VAL_MAX = 500, 600          # split figé avec la collègue
BLOCK = 100                            # un bloc de 100 steps = un « fold »

feats = pd.read_parquet(BASE)
lab = pd.read_parquet(SPLIT, columns=["transaction_id", "step", "isFraud"])
df = feats.merge(lab, on="transaction_id", how="inner", validate="one_to_one")
assert len(df) == len(feats) == len(lab)

df["split"] = np.where(df["step"] <= TRAIN_MAX, "train", np.where(df["step"] <= VAL_MAX, "val", "test"))
X_COLS = [c for c in feats.columns if c != "transaction_id"]
y = df["isFraud"].to_numpy()

params = dict(n_estimators=250, learning_rate=0.05, num_leaves=31, min_child_samples=100,
              subsample=0.8, subsample_freq=1, colsample_bytree=0.8, max_bin=63,
              n_jobs=-1, verbose=-1, random_state=42)

train_idx = np.flatnonzero(df["split"].to_numpy() == "train")
block = ((df["step"].to_numpy() - 1) // BLOCK).clip(max=(TRAIN_MAX - 1) // BLOCK)
score = np.full(len(df), np.nan)

for b in np.unique(block[train_idx]):                 # out-of-fold sur le train
    te = train_idx[block[train_idx] == b]
    tr = train_idx[block[train_idx] != b]
    m = lgb.LGBMClassifier(**params).fit(df.iloc[tr][X_COLS], y[tr])
    score[te] = m.predict_proba(df.iloc[te][X_COLS])[:, 1]
    print(f"fold bloc {b}: {len(te)} lignes prédites sans les avoir vues")

final = lgb.LGBMClassifier(**params).fit(df.iloc[train_idx][X_COLS], y[train_idx])
other = np.flatnonzero(df["split"].to_numpy() != "train")
score[other] = final.predict_proba(df.iloc[other][X_COLS])[:, 1]
df["score_graphe"] = score
assert df["score_graphe"].notna().all()

def recall_at_fpr(y_true, s, fpr_max=0.01):
    fpr, tpr, _ = roc_curve(y_true, s)
    return float(tpr[fpr <= fpr_max].max())

print("\nscore_graphe seul (à comparer au comportement de A : PR-AUC test 0,11, rappel 0)")
for sp in ["train", "val", "test"]:
    d = df[df["split"] == sp]
    if d["isFraud"].nunique() < 2:
        continue
    note = " (out-of-fold)" if sp == "train" else ""
    print(f"{sp:5s}{note:14s} PR-AUC={average_precision_score(d['isFraud'], d['score_graphe']):.3f}"
          f"  rappel@FPR1%={recall_at_fpr(d['isFraud'], d['score_graphe']):.3f}"
          f"  taux de fraude={d['isFraud'].mean():.4f}")

imp = pd.Series(final.feature_importances_, index=X_COLS).sort_values(ascending=False)
print("\nImportance des features :\n", imp)

out = df[["transaction_id", "score_graphe"] + X_COLS].sort_values("transaction_id")
assert out["transaction_id"].is_unique
out.to_parquet(OUT, index=False)
print(f"\n{len(out)} lignes écrites dans {OUT}")
