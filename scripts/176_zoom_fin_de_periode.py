"""Zoom sur l'îlot de fin de période de la zone claire (membre A, tâche 4, suite).

Constat du script 170 : dans la dernière tranche de steps du test, les 53 transactions de la zone
claire sont toutes des fraudes. Ce script regarde :
1. step par step : volume, fraudes, et transactions / fraudes de la zone claire (test) ;
2. la même fenêtre des 24 derniers steps dans chaque split, pour voir si le motif se répète ;
3. le profil de ces transactions (type, montant, risque calibré, heure).

Les labels ne servent qu'à l'évaluation. Aucune décision n'est prise ici : c'est un diagnostic.
Toute correction (nouvelle variable, seuil) doit être décidée sur la validation, jamais sur ce test.

Usage (racine du projet) : python scripts/176_zoom_fin_de_periode.py
Sortie : results/zoom_steps_zone_claire.csv
"""
import json
from pathlib import Path

import pandas as pd

pd.set_option("display.width", 220)
pd.set_option("display.max_rows", 200)
r = pd.read_parquet("data/risque_calibre.parquet")
s = json.load(open("data/seuils.json"))
ps = pd.read_parquet("data/paysim_split.parquet", columns=["transaction_id", "step", "type", "amount"])
d = r.merge(ps, on="transaction_id", validate="one_to_one")
d["claire"] = d["risque"] < s["seuil_bas"]
d["fraude_claire"] = d["claire"] & (d["isFraud"] == 1)

# 1. Table step par step (test) -------------------------------------------------------------
t = d[d["split"] == "test"]
par_step = t.groupby("step").agg(n_tx=("transaction_id", "size"), fraudes=("isFraud", "sum"),
                                 n_claire=("claire", "sum"), fraudes_claire=("fraude_claire", "sum")).reset_index()
par_step["taux_fraude_pour_mille"] = (1000 * par_step["fraudes"] / par_step["n_tx"]).round(1)
par_step["taux_claire_pour_mille"] = (1000 * par_step["fraudes_claire"] / par_step["n_claire"].where(par_step["n_claire"] > 0)).round(1)
print("== Test : 15 steps qui contiennent le plus de fraudes autorisées (zone claire) ==")
print(par_step.sort_values("fraudes_claire", ascending=False).head(15).to_string(index=False))
print("\n== Test : 15 derniers steps ==")
print(par_step.tail(15).to_string(index=False))

# 2. Même fenêtre (24 derniers steps) dans chaque split ---------------------------------------
lignes = []
for split, g in d.groupby("split"):
    fin = g[g["step"] > g["step"].max() - 24]
    lignes.append({"split": split, "step_min": int(g["step"].min()), "step_max": int(g["step"].max()),
                   "n_tx_24_derniers_steps": len(fin), "fraudes": int(fin["isFraud"].sum()),
                   "taux_fraude_pour_mille": round(1000 * fin["isFraud"].mean(), 1) if len(fin) else None,
                   "n_zone_claire": int(fin["claire"].sum()), "fraudes_zone_claire": int(fin["fraude_claire"].sum())})
print("\n== 24 derniers steps de chaque split ==")
print(pd.DataFrame(lignes).to_string(index=False))

# 3. Profil des fraudes de la zone claire dans les 24 derniers steps du test -------------------
fin_t = t[t["step"] > t["step"].max() - 24]
ilot = fin_t[fin_t["claire"]]
print(f"\n== Test, zone claire, 24 derniers steps : {len(ilot)} transactions, {int(ilot['isFraud'].sum())} fraudes ==")
if len(ilot):
    print("types :", ilot["type"].value_counts().to_dict())
    print("steps distincts :", ilot["step"].nunique(), "| heures du jour :", sorted(ilot["step"].mod(24).unique().tolist()))
    print("montant (quantiles 0, 25, 50, 75, 100 %) :", [round(x) for x in ilot["amount"].quantile([0, .25, .5, .75, 1])])
    print("risque calibré (min, médiane, max) : %.4f, %.4f, %.4f" % (ilot["risque"].min(), ilot["risque"].median(), ilot["risque"].max()))
    print("valeurs distinctes de risque :", ilot["risque"].round(4).nunique())

Path("results").mkdir(exist_ok=True)
par_step.to_csv("results/zoom_steps_zone_claire.csv", index=False)
print("\nécrit : results/zoom_steps_zone_claire.csv")
print("Lecture : si le motif (zone claire 100 % fraude) n'existe qu'en fin de test, c'est probablement un effet de "
      "bord de la simulation (peu de transactions légitimes en fin de période), pas un défaut du modèle à corriger "
      "sur ce test.")
