"""Vérifie data/risque_calibre.parquet (fourni par le membre A) et reproduit le découpage en zones.
Usage : python scripts/70_verifier_risque.py
Résultat attendu sur le test d'après le notebook du membre A : 39475 autoriser, 3561 zone_grise, 514 bloquer."""
import json
import sys
import pandas as pd

r = pd.read_parquet("data/risque_calibre.parquet")
s = json.load(open("data/seuils.json"))
erreurs = []

def check(ok, msg):
    print(("[OK]     " if ok else "[ECHEC]  ") + msg)
    if not ok:
        erreurs.append(msg)

attendu = {"transaction_id", "split", "isFraud", "risque", "raisons"}
check(attendu <= set(r.columns), f"colonnes : {list(r.columns)}")
check(r["transaction_id"].is_unique, "transaction_id unique")
check(set(r["split"].unique()) == {"val", "test"}, f"splits présents : {sorted(r['split'].unique())} (val et test attendus)")
check(r["risque"].notna().all() and r["risque"].between(0, 1).all(), "risque sans valeur manquante et entre 0 et 1")
print(f"lignes : {len(r)} | par split : {r['split'].value_counts().to_dict()}")
print(f"seuils : {s}")

for sp in ["val", "test"]:
    t = r[r["split"] == sp]
    zone = pd.cut(t["risque"], [-1, s["seuil_bas"], s["seuil_haut"], 2],
                  labels=["autoriser", "zone_grise", "bloquer"], right=False)
    print(f"\nzones sur {sp} :")
    print(zone.value_counts().reindex(["autoriser", "zone_grise", "bloquer"]).to_string())

t = r[r["split"] == "test"]
zone = pd.cut(t["risque"], [-1, s["seuil_bas"], s["seuil_haut"], 2],
              labels=["autoriser", "zone_grise", "bloquer"], right=False)
n_grise = int((zone == "zone_grise").sum())
print(f"\nzone grise du test : {n_grise} (3561 attendu d'après le notebook du membre A)")
sys.exit(1 if erreurs else 0)