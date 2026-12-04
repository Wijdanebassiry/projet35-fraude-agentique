"""Coût GLOBAL sur tout le test : zones claires (seuils) + zone grise (décisions de l'arbitre).
Les labels ne servent qu'à l'évaluation. Prérequis : data/decisions_arbitre.parquet (script 80).
Usage : python scripts/95_cout_global.py"""
import json
from pathlib import Path
import numpy as np
import pandas as pd

pd.set_option("display.width", 220)
r = pd.read_parquet("data/risque_calibre.parquet")
s = json.load(open("data/seuils.json"))
j = pd.read_parquet("data/decisions_arbitre.parquet").set_index("transaction_id")
t = r[r["split"] == "test"].copy().set_index("transaction_id")
t["zone"] = pd.cut(t["risque"], [-1, s["seuil_bas"], s["seuil_haut"], 2],
                   labels=["autoriser", "zone_grise", "bloquer"], right=False).astype(str)
grise = t["zone"] == "zone_grise"
assert set(j.index) == set(t.index[grise]), "le journal ne correspond pas à la zone grise du test"
y = t["isFraud"].to_numpy()

def politique(dec_grise):
    dec = t["zone"].replace({"zone_grise": "?"}).copy()
    dec[grise] = dec_grise
    return dec.to_numpy()

politiques = {
    "grise -> tout vérifier": politique("verifier"),
    "grise -> tout bloquer": politique("bloquer"),
    "grise -> arbitre à règles": politique(j.loc[t.index[grise], "decision"].to_numpy()),
}

def ligne(nom, dec):
    aut, ver, blo = (dec == "autoriser"), (dec == "verifier"), (dec == "bloquer")
    fn, fp = int((aut & (y == 1)).sum()), int((blo & (y == 0)).sum())
    out = {"politique": nom, "autorisées": int(aut.sum()), "vérifiées": int(ver.sum()), "bloquées": int(blo.sum()),
           "fraudes autorisées à tort": fn, "légitimes bloquées": fp,
           "part des fraudes bloquées ou vérifiées": round(float(((ver | blo) & (y == 1)).sum() / y.sum()), 3)}
    for c_rev in (0.25, 0.5, 1.0):
        out[f"coût (c_revue={c_rev})"] = round(s["c_FN"] * fn + s["c_FP"] * fp + c_rev * int(ver.sum()), 1)
    return out

res = pd.DataFrame([ligne(n, d) for n, d in politiques.items()])
print(f"test : {len(t)} transactions, {int(y.sum())} fraudes ; zone grise : {int(grise.sum())}")
print(res.to_string(index=False))
ref, arb = res.iloc[0], res.iloc[2]
for c in ("coût (c_revue=0.25)", "coût (c_revue=0.5)", "coût (c_revue=1.0)"):
    print(f"gain de l'arbitre vs « tout vérifier » ({c}) : {ref[c] - arb[c]:.1f} sur {ref[c]:.1f} ({100 * (ref[c] - arb[c]) / ref[c]:.1f} %)")
print(f"\nfraudes autorisées en zone claire : {int(((t['zone'] == 'autoriser') & (y == 1)).sum())} "
      f"(coût {s['c_FN'] * int(((t['zone'] == 'autoriser') & (y == 1)).sum())}) : indépendant de l'arbitre")
Path("results").mkdir(exist_ok=True)
res.to_csv("results/cout_global.csv", index=False)
print("écrit : results/cout_global.csv")