"""Features côté destinataire, sans fuite : pour la transaction t, on n'utilise que les
transactions strictement avant t dans l'ordre (step, transaction_id)."""
from pathlib import Path
import numpy as np
import pandas as pd

pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 20)

SRC = Path("data/paysim_split.parquet")
OUT = Path("data/graph_features_base.parquet")
FENETRE = 24      # fenêtre « récente », en steps
DELAI = 24        # un label n'est connu que DELAI steps après la transaction
BIG = 1 << 20     # > step maximum + FENETRE, sert à fabriquer des clés triées (compte, step)

df = pd.read_parquet(SRC, columns=["transaction_id", "step", "amount", "nameOrig", "nameDest", "isFraud"])
df = df.sort_values(["step", "transaction_id"], kind="stable").reset_index(drop=True)
n = len(df)
pos = np.arange(n, dtype=np.int64)                    # rang dans l'ordre (step, transaction_id)
step = df["step"].to_numpy(np.int64)
amount = df["amount"].to_numpy(np.float64)
fraud = df["isFraud"].to_numpy(np.int64)

codes, _ = pd.factorize(pd.concat([df["nameOrig"], df["nameDest"]], ignore_index=True))
orig = codes[:n].astype(np.int64)
dest = codes[n:].astype(np.int64)
K = int(codes.max()) + 1

# ---- tri par destinataire (stable : on garde l'ordre temporel dans chaque groupe) ----
o = np.argsort(dest, kind="stable")
d_s, step_s, amt_s, fr_s = dest[o], step[o], amount[o], fraud[o]
j = np.arange(n, dtype=np.int64)
g0 = np.searchsorted(d_s, d_s, side="left")           # indice du début du groupe de chaque ligne
key_s = d_s * BIG + step_s                            # non décroissant grâce au tri

# 1) transactions déjà reçues par ce destinataire
in_count = j - g0
# 2) montant déjà reçu
cum_amt = np.concatenate([[0.0], np.cumsum(amt_s)])
in_amount = cum_amt[j] - cum_amt[g0]
# 3) émetteurs distincts déjà vus
pair = dest * K + orig
is_new = (~pd.Series(pair).duplicated().to_numpy())[o].astype(np.int64)
cum_new = np.concatenate([[0], np.cumsum(is_new)])
in_distinct = cum_new[j] - cum_new[g0]
# 4) fan-in récent (les FENETRE derniers steps, step courant inclus)
w0 = np.searchsorted(key_s, d_s * BIG + (step_s - FENETRE + 1), side="left")
in_count_win = j - w0
in_amount_win = cum_amt[j] - cum_amt[w0]
# 5) ancienneté comme destinataire et écart depuis la dernière réception
age = step_s - step_s[g0]
prev_step = np.concatenate([[-1], step_s[:-1]])
gap_last = np.where(in_count > 0, step_s - prev_step, np.nan)
# 6) labels connus avec retard : fraudes passées dont step <= step_t - DELAI
e0 = np.searchsorted(key_s, d_s * BIG + (step_s - DELAI), side="right")
cum_fr = np.concatenate([[0], np.cumsum(fr_s)])
known_fraud = cum_fr[e0] - cum_fr[g0]
known_total = e0 - g0
known_share = np.where(known_total > 0, known_fraud / np.maximum(known_total, 1), 0.0)

# 7) fois où ce compte a déjà agi comme émetteur
oo = np.argsort(orig, kind="stable")
keys_o = orig[oo] * n + pos[oo]
out_count = (np.searchsorted(keys_o, dest * n + pos, side="left")
             - np.searchsorted(keys_o, dest * n, side="left"))

def back(v):                                          # remet en ordre d'origine
    r = np.empty(n, dtype=np.asarray(v).dtype)
    r[o] = v
    return r

res = pd.DataFrame({
    "transaction_id": df["transaction_id"].to_numpy(),
    "dest_in_count_past": back(in_count),
    "dest_in_distinct_senders_past": back(in_distinct),
    "dest_in_amount_past": back(in_amount),
    "dest_in_count_24": back(in_count_win),
    "dest_in_amount_24": back(in_amount_win),
    "dest_age_steps": back(age),
    "dest_gap_last_in": back(gap_last),
    "dest_out_count_past": out_count,
    "dest_known_fraud_count": back(known_fraud),
    "dest_known_fraud_share": back(known_share),
})

# ---- contrôle anti-fuite : recalcul brut sur un échantillon ----
rng = np.random.default_rng(0)
for i in rng.choice(n, size=min(150, n), replace=False):
    s = step[i]
    before = (dest == dest[i]) & (pos < i)
    r = res.iloc[i]
    assert r.dest_in_count_past == before.sum()
    assert r.dest_in_distinct_senders_past == np.unique(orig[before]).size
    assert np.isclose(r.dest_in_amount_past, amount[before].sum())
    assert r.dest_in_count_24 == (before & (step >= s - FENETRE + 1)).sum()
    assert r.dest_known_fraud_count == fraud[before & (step <= s - DELAI)].sum()
    assert r.dest_out_count_past == ((orig == dest[i]) & (pos < i)).sum()
print("Contrôle anti-fuite : OK")

assert res["transaction_id"].is_unique and len(res) == n
OUT.parent.mkdir(parents=True, exist_ok=True)
res.to_parquet(OUT, index=False)
print(f"{n} lignes écrites dans {OUT}")
print(res.merge(df[["transaction_id", "isFraud"]], on="transaction_id")
        .groupby("isFraud")[["dest_in_count_past", "dest_in_distinct_senders_past",
                              "dest_in_count_24", "dest_known_fraud_count"]].mean().round(3))
