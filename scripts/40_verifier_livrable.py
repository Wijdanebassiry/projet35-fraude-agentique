"""Vérifie que data/graph_features.parquet respecte le contrat avec le membre A.
Usage : python scripts/40_verifier_livrable.py"""
import sys
from pathlib import Path
import pandas as pd

OUT = Path("data/graph_features.parquet")
SPLIT = Path("data/paysim_split.parquet")

g = pd.read_parquet(OUT)
s = pd.read_parquet(SPLIT, columns=["transaction_id"])
erreurs = []

def check(ok, msg):
    print(("[OK]     " if ok else "[ECHEC]  ") + msg)
    if not ok:
        erreurs.append(msg)

check(len(g) == len(s), f"nombre de lignes : {len(g)} (attendu {len(s)})")
check(g["transaction_id"].is_unique, "transaction_id unique")
check(set(g["transaction_id"]) == set(s["transaction_id"]), "mêmes transaction_id que paysim_split.parquet")
check({"transaction_id", "score_graphe"} <= set(g.columns), "colonnes transaction_id et score_graphe présentes")
check(g["score_graphe"].notna().all(), "score_graphe sans valeur manquante")
check(g["score_graphe"].between(0, 1).all(), "score_graphe entre 0 et 1")
check(not any("isFraud" in c for c in g.columns), "aucune colonne isFraud dans le livrable")
print("\nColonnes livrées :", list(g.columns))
print("RÉSULTAT :", "livrable conforme" if not erreurs else f"{len(erreurs)} problème(s) à corriger")
sys.exit(1 if erreurs else 0)