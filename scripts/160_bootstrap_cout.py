"""Bootstrap du coût global (membre A, tâche 3).

Question : le gain de l'arbitre à règles sur « tout vérifier » (7 535 contre 7 585 à c_revue = 0,5)
est-il distinguable du bruit d'échantillonnage ?

Méthode : on calcule le coût de CHAQUE transaction du test sous chaque politique, puis on rééchantillonne
les transactions avec remise (B tirages). Pour chaque tirage on somme les coûts et on garde l'écart
« politique de référence - arbitre ». L'intervalle à 95 % = percentiles 2,5 et 97,5 de ces écarts.

Mêmes entrées que 95_cout_global.py : data/risque_calibre.parquet, data/seuils.json,
data/decisions_arbitre.parquet (produit par le script 80). Aucun label n'est utilisé pour décider :
isFraud ne sert qu'à évaluer.

Usage (racine du projet) : python scripts/160_bootstrap_cout.py [--B 2000] [--seed 0] [--dossier data]
Sortie : results/bootstrap_cout.csv
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--B", type=int, default=2000, help="nombre de tirages bootstrap")
ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--dossier", default="data")
args = ap.parse_args()

r = pd.read_parquet(f"{args.dossier}/risque_calibre.parquet")
s = json.load(open(f"{args.dossier}/seuils.json"))
j = pd.read_parquet(f"{args.dossier}/decisions_arbitre.parquet").set_index("transaction_id")
t = r[r["split"] == "test"].copy().set_index("transaction_id")
t["zone"] = pd.cut(t["risque"], [-1, s["seuil_bas"], s["seuil_haut"], 2],
                   labels=["autoriser", "zone_grise", "bloquer"], right=False).astype(str)
grise = (t["zone"] == "zone_grise").to_numpy()
assert set(j.index) == set(t.index[grise]), "le journal ne correspond pas à la zone grise du test"
y = t["isFraud"].to_numpy().astype(int)
n = len(t)


def decisions(dec_grise):
    dec = t["zone"].replace({"zone_grise": "?"}).to_numpy().astype(object)
    dec[grise] = dec_grise
    return dec


POLITIQUES = {
    "tout vérifier": decisions("verifier"),
    "tout bloquer": decisions("bloquer"),
    "arbitre à règles": decisions(j.loc[t.index[grise], "decision"].to_numpy()),
}


def cout_par_transaction(dec, c_rev):
    """Vecteur de longueur n : coût de chaque transaction (même formule que le script 95)."""
    return (s["c_FN"] * ((dec == "autoriser") & (y == 1))
            + s["c_FP"] * ((dec == "bloquer") & (y == 0))
            + c_rev * (dec == "verifier")).astype(float)


rng = np.random.default_rng(args.seed)
lignes = []
for c_rev in (0.25, 0.5, 1.0):
    couts = {nom: cout_par_transaction(d, c_rev) for nom, d in POLITIQUES.items()}
    for ref in ("tout vérifier", "tout bloquer"):
        delta = couts[ref] - couts["arbitre à règles"]      # > 0 : l'arbitre est moins cher
        obs = delta.sum()
        tirages = np.empty(args.B)
        for k in range(0, args.B, 100):                     # par paquets : évite une matrice B x n en mémoire
            m = min(100, args.B - k)
            idx = rng.integers(0, n, size=(m, n))
            tirages[k:k + m] = delta[idx].sum(axis=1)
        lo, hi = np.percentile(tirages, [2.5, 97.5])
        lignes.append({"c_revue": c_rev, "référence": ref, "coût_référence": couts[ref].sum(),
                       "coût_arbitre": couts["arbitre à règles"].sum(), "gain_observé": obs,
                       "IC95_bas": round(lo, 1), "IC95_haut": round(hi, 1),
                       "intervalle_exclut_0": bool(lo > 0 or hi < 0),
                       "part_tirages_gain_positif": round(float((tirages > 0).mean()), 3)})

res = pd.DataFrame(lignes)
pd.set_option("display.width", 220)
print(f"test : {n} transactions, {int(y.sum())} fraudes, B = {args.B}, seed = {args.seed}")
print(res.to_string(index=False))
Path("results").mkdir(exist_ok=True)
res.to_csv("results/bootstrap_cout.csv", index=False)
print("écrit : results/bootstrap_cout.csv")
print("\nLimite à écrire dans le rapport : rééchantillonnage i.i.d. des transactions ; il ignore la dépendance "
      "temporelle (dérive) et les clients qui reviennent. L'intervalle mesure le bruit d'échantillonnage, "
      "pas l'incertitude sur c_FN / c_FP / c_revue (voir la sensibilité à c_FN).")
