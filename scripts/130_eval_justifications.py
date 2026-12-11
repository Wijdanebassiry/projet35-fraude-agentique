"""Prépare une grille humaine 0/1 pour les justifications règles et LLM.

Usage : python scripts/130_eval_justifications.py data/decisions_arbitre.parquet data/decisions_llm.parquet
Le CSV est un gabarit : les scores doivent être attribués par un évaluateur.
"""
import argparse
from pathlib import Path

import pandas as pd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("regles", help="Parquet de référence de l'arbitre à règles, sans labels")
    ap.add_argument("llm", help="Parquet de décisions LLM sur les mêmes transactions, sans labels")
    ap.add_argument("--sortie", default="results/grille_justifications.csv")
    args = ap.parse_args()
    regles, llm = pd.read_parquet(args.regles), pd.read_parquet(args.llm)
    for nom, j in [("règles", regles), ("LLM", llm)]:
        manque = {"transaction_id", "decision", "justification"} - set(j.columns)
        if manque:
            raise ValueError(f"Colonnes manquantes dans le journal {nom} : {sorted(manque)}")
    communs = set(regles.transaction_id) & set(llm.transaction_id)
    if not communs:
        raise ValueError("Les deux journaux n'ont aucune transaction en commun.")
    lignes = []
    for source, journal in [("regles", regles), ("llm", llm)]:
        for _, r in journal[journal.transaction_id.isin(communs)].iterrows():
            lignes.append({"transaction_id": r["transaction_id"], "source": source,
                           "decision": r["decision"], "justification": r["justification"],
                           "ancrage_0_1": "", "coherence_0_1": "",
                           "sans_invention_0_1": "", "lisibilite_0_1": ""})
    dest = Path(args.sortie)
    dest.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(lignes).to_csv(dest, index=False, encoding="utf-8-sig")
    print(f"Gabarit à noter manuellement : {dest} ({len(lignes)} justifications)")


if __name__ == "__main__":
    main()
