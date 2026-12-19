"""Fraudes et volume de transactions par step (membre A, tâche 4, fin).

Constat des scripts 175 et 176 : dans le test, les steps qui contiennent très peu de transactions
(par exemple 4 à 30) ne contiennent que des fraudes, et les fraudes manquées de la zone claire y sont
nombreuses. Ce script quantifie cela, dans la validation ET dans le test :
- taux de fraude et fraudes manquées par classe de volume du step ;
- version « causale » : classe du volume du step PRÉCÉDENT (connu au moment de décider), pour savoir
  si l'information serait disponible en temps réel.

Diagnostic uniquement : aucune variable n'est ajoutée au modèle. Les labels ne servent qu'à l'évaluation.

Usage (racine du projet) : python scripts/177_volume_par_step.py
Sortie : results/volume_par_step.csv
"""
import json
from pathlib import Path

import pandas as pd

pd.set_option("display.width", 220)
r = pd.read_parquet("data/risque_calibre.parquet")
s = json.load(open("data/seuils.json"))
ps = pd.read_parquet("data/paysim_split.parquet", columns=["transaction_id", "step"])
d = r.merge(ps, on="transaction_id", validate="one_to_one")
d["claire"] = d["risque"] < s["seuil_bas"]
d["fraude_claire"] = d["claire"] & (d["isFraud"] == 1)

BORNES = [0, 30, 100, 500, 10**9]
ETIQ = ["<= 30", "31-100", "101-500", "> 500"]

sorties = []
for split, g in d.groupby("split"):
    st = g.groupby("step").size().rename("volume_step").reset_index().sort_values("step")
    st["volume_step_precedent"] = st["volume_step"].shift(1).where(st["step"].diff() == 1)
    g = g.merge(st, on="step", validate="many_to_one")
    for nom, col in [("volume du step (non causal)", "volume_step"), ("volume du step précédent (causal)", "volume_step_precedent")]:
        g["classe"] = pd.cut(g[col], BORNES, labels=ETIQ, right=True)
        t = g.groupby("classe", observed=True).agg(n_tx=("transaction_id", "size"), fraudes=("isFraud", "sum"),
                                                    n_zone_claire=("claire", "sum"),
                                                    fraudes_zone_claire=("fraude_claire", "sum")).reset_index()
        t["taux_fraude_pour_mille"] = (1000 * t["fraudes"] / t["n_tx"]).round(1)
        t["part_des_fraudes_zone_claire"] = (t["fraudes_zone_claire"] / max(int(g["fraude_claire"].sum()), 1)).round(3)
        t.insert(0, "definition", nom)
        t.insert(0, "split", split)
        sorties.append(t)
        print(f"\n== {split} : classes de {nom} ==")
        print(t.drop(columns=["split", "definition"]).to_string(index=False))

Path("results").mkdir(exist_ok=True)
pd.concat(sorties, ignore_index=True).to_csv("results/volume_par_step.csv", index=False)
print("\nécrit : results/volume_par_step.csv")
print("Lecture : si les steps à faible volume sont presque purement frauduleux dans le test mais pas dans la "
      "validation, le modèle ne pouvait pas apprendre ce régime ; c'est un artefact du simulateur PaySim, pas "
      "un signal transférable à des données réelles.")
