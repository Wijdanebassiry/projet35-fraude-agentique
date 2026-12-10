"""Analyse d'un run du workflow avec LLM en zone grise.
Compare, sur les MÊMES transactions : le LLM, les règles seules, « tout vérifier » et « tout bloquer ».
Les labels (isFraud) ne servent qu'à l'évaluation, jamais à la décision.

Usage (depuis la racine du projet) :
  python scripts/100_analyse_llm.py data/decisions_llm.parquet --nom llm_avec_suggestion
  python scripts/100_analyse_llm.py data/decisions_llm_sans_sugg.parquet --nom llm_sans_suggestion
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

DECISIONS = ["autoriser", "verifier", "bloquer"]


def cout(dec, y, c_rev, c_fn, c_fp):
    dec, y = np.asarray(dec), np.asarray(y)
    return round(float(c_rev * (dec == "verifier").sum()
                       + c_fn * ((dec == "autoriser") & (y == 1)).sum()
                       + c_fp * ((dec == "bloquer") & (y == 0)).sum()), 1)


def tableau(dec, y):
    t = pd.crosstab(pd.Series(np.asarray(dec), name="decision"), pd.Series(np.asarray(y), name="y"))
    t = t.reindex(DECISIONS).fillna(0).astype(int)
    for col in (0, 1):
        if col not in t.columns:
            t[col] = 0
    t = t[[0, 1]]
    t.columns = ["légitimes", "fraudes"]
    return t


def analyser(j, y, nom, c_rev, c_fn, c_fp):
    n = len(j)
    out = {"nom": nom, "n": n, "fraudes": int(np.sum(y))}
    out["appels_llm"] = int(j["llm_appele"].sum())
    out["reponses_valides"] = int((j["llm_valide"] == True).sum())
    out["replis"] = int((j["llm_valide"] == False).sum())
    print(f"=== {nom} : {n} transactions de la zone grise, {out['fraudes']} fraudes")
    print(f"LLM : {out['appels_llm']} appels, {out['reponses_valides']} réponses valides, {out['replis']} replis sur les règles")
    print("\nDécisions du workflow (LLM) :\n" + tableau(j["decision"], y).to_string())
    print("\nDécisions des règles seules, mêmes transactions :\n" + tableau(j["decision_regles"], y).to_string())
    accord = float((j["decision"] == j["decision_regles"]).mean())
    out["accord_avec_regles"] = round(accord, 3)
    print(f"\nAccord LLM / règles : {accord:.1%}")
    print(pd.crosstab(j["decision_regles"].rename("règles"), j["decision"].rename("LLM")).to_string())
    politiques = {"workflow (LLM)": j["decision"], "règles seules": j["decision_regles"],
                  "tout vérifier": pd.Series(["verifier"] * n), "tout bloquer": pd.Series(["bloquer"] * n)}
    print(f"\nCoût sur ces {n} transactions (c_rev = {c_rev}) :")
    for k, dec in politiques.items():
        c = cout(dec, y, c_rev, c_fn, c_fp)
        out["cout_" + k.replace(" ", "_").replace("(", "").replace(")", "")] = c
        print(f"  {k:<16} {c}")
    diff = j[j["decision"] != j["decision_regles"]]
    print(f"\nDécisions différentes des règles : {len(diff)}")
    for _, r in diff.head(5).iterrows():
        print(f"  - tx {r['transaction_id']} : règles {r['decision_regles']} -> LLM {r['decision']} | {str(r['justification'])[:300]}")
    if len(diff) == 0:
        print("  (aucune : le LLM reproduit les règles) exemples de justifications :")
        for _, r in j.head(3).iterrows():
            print(f"  - tx {r['transaction_id']} : {r['decision']} | {str(r['justification'])[:300]}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("journal")
    ap.add_argument("--nom", default="llm")
    args = ap.parse_args()
    s = json.load(open("data/seuils.json"))
    c_rev, c_fn, c_fp = s.get("c_rev", 0.5), s["c_FN"], s["c_FP"]
    j = pd.read_parquet(args.journal)
    assert "isFraud" not in j.columns
    lab = pd.read_parquet("data/risque_calibre.parquet", columns=["transaction_id", "isFraud"]).set_index("transaction_id")["isFraud"]
    y = lab.loc[j["transaction_id"]].to_numpy()
    out = analyser(j, y, args.nom, c_rev, c_fn, c_fp)
    dest = Path("results/llm_analyse.csv")
    ligne = pd.DataFrame([out])
    if dest.exists():
        ancien = pd.read_csv(dest)
        ligne = pd.concat([ancien[ancien["nom"] != args.nom], ligne], ignore_index=True)
    ligne.to_csv(dest, index=False)
    print(f"\nécrit : {dest}")


if __name__ == "__main__":
    main()
