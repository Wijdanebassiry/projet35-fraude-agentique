"""Analyse des fraudes autorisées en zone claire (membre A, tâche 4).

Question : les ~289 fraudes du test qui passent sous seuil_bas (donc autorisées sans passer par
l'arbitre, coût 5 780 sur 7 535) sont-elles concentrées quelque part ? Et le score calibré
prévoyait-il autant de fraudes dans cette zone ?

Deux sorties :
1. Calibration en zone « autoriser », validation contre test : fraudes attendues (= somme des
   probabilités calibrées) contre fraudes observées. Un ratio observé/attendu très supérieur à 1 en
   test et proche de 1 en validation signale la dérive de calibration.
2. Concentration des fraudes manquées du test par type, tranche de montant, tranche de risque,
   période (blocs de steps) et heure du jour : taux de fraude dans le groupe et part des fraudes manquées.

Les labels ne servent qu'à l'évaluation. Mêmes entrées que 95_cout_global.py :
data/risque_calibre.parquet, data/seuils.json, data/paysim_split.parquet.

Usage (racine du projet) : python scripts/175_analyse_zone_claire.py
Sortie : results/analyse_zone_claire.csv, results/calibration_zone_claire.csv
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

pd.set_option("display.width", 220)
r = pd.read_parquet("data/risque_calibre.parquet")
s = json.load(open("data/seuils.json"))
ps = pd.read_parquet("data/paysim_split.parquet", columns=["transaction_id", "step", "type", "amount"])
d = r.merge(ps, on="transaction_id", validate="one_to_one")
d["claire"] = d["risque"] < s["seuil_bas"]

# 1. Calibration en zone « autoriser » : attendu contre observé -------------------------------
lignes = []
for split in ("train", "val", "test"):
    z = d[(d["split"] == split) & d["claire"]]
    if z.empty:
        continue
    att, obs = float(z["risque"].sum()), int(z["isFraud"].sum())
    lignes.append({"split": split, "transactions_zone_claire": len(z), "fraudes_attendues": round(att, 1),
                   "fraudes_observees": obs, "ratio_obs_sur_att": round(obs / att, 2) if att else np.nan,
                   "taux_observe_pour_mille": round(1000 * obs / len(z), 2),
                   "taux_attendu_pour_mille": round(1000 * att / len(z), 2)})
calib = pd.DataFrame(lignes)
print("== Calibration en zone « autoriser » (seuil_bas = %.3f) ==" % s["seuil_bas"])
print(calib.to_string(index=False))

# 2. Concentration des fraudes manquées du test ---------------------------------------------
z = d[(d["split"] == "test") & d["claire"]].copy()
fn_total = int(z["isFraud"].sum())
print(f"\n== Test, zone claire : {len(z)} transactions, {fn_total} fraudes autorisées à tort "
      f"(coût {s['c_FN'] * fn_total:.0f}) ==")

z["tranche_risque"] = pd.cut(z["risque"], [-1e-9, 0.002, 0.005, 0.01, 0.015, s["seuil_bas"]], right=False)
z["tranche_montant"] = pd.qcut(z["amount"], 5, duplicates="drop")
z["periode_steps"] = pd.cut(z["step"], 6)
z["heure"] = z["step"] % 24
z["plage_horaire"] = pd.cut(z["heure"], [-1, 5, 11, 17, 23], labels=["0-5 h", "6-11 h", "12-17 h", "18-23 h"])

morceaux = []
for dim, col in [("type", "type"), ("tranche_montant", "tranche_montant"), ("tranche_risque", "tranche_risque"),
                 ("periode_steps", "periode_steps"), ("plage_horaire", "plage_horaire")]:
    g = z.groupby(col, observed=True)["isFraud"].agg(n_zone_claire="size", fraudes="sum").reset_index()
    g.columns = ["modalite", "n_zone_claire", "fraudes"]
    g.insert(0, "dimension", dim)
    g["modalite"] = g["modalite"].astype(str)
    g["taux_pour_mille"] = (1000 * g["fraudes"] / g["n_zone_claire"]).round(2)
    g["part_des_fraudes_manquees"] = (g["fraudes"] / max(fn_total, 1)).round(3)
    morceaux.append(g)
res = pd.concat(morceaux, ignore_index=True)
for dim, sous in res.groupby("dimension", sort=False):
    print(f"\n-- {dim} --")
    print(sous.drop(columns="dimension").to_string(index=False))

Path("results").mkdir(exist_ok=True)
res.to_csv("results/analyse_zone_claire.csv", index=False)
calib.to_csv("results/calibration_zone_claire.csv", index=False)
print("\nécrit : results/analyse_zone_claire.csv, results/calibration_zone_claire.csv")
print("Lecture : un groupe dont le taux_pour_mille dépasse nettement le taux moyen de la zone claire concentre "
      "les fraudes manquées ; un ratio_obs_sur_att > 1 en test mais ~ 1 en validation indique une dérive de calibration.")
