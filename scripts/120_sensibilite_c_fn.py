"""Sensibilité du coût au coût d'une fraude non détectée.
Garde les décisions du scénario de référence (c_FN=20) fixes; seul le coût est varié.
"""
from pathlib import Path
import pandas as pd

root = Path(__file__).resolve().parents[1]
source = pd.read_csv(root / "results" / "cout_global.csv")
rows = []
for _, r in source.iterrows():
    row = {"politique": r["politique"]}
    for c_fn in (10, 20, 50):
        row[f"coût c_FN={c_fn}"] = round(
            c_fn * int(r["fraudes autorisées à tort"])
            + int(r["légitimes bloquées"])
            + 0.5 * int(r["vérifiées"]), 1
        )
    rows.append(row)

out = pd.DataFrame(rows)
dest = root / "results" / "sensibilite_c_FN.csv"
out.to_csv(dest, index=False)
print("Décisions et seuils de référence conservés; seul c_FN varie.")
print(out.to_string(index=False))
print(f"Écrit : {dest.relative_to(root)}")
