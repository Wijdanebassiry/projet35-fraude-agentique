"""Courbe des tokens par tour (tâche 11).

Lit une ou plusieurs traces JSONL du workflow (champ `llm_tokens_json`) ou du
planificateur (champ `plan_tokens_json`), calcule les tokens moyens par tour
(entrée, sortie, total) et écrit :
- un CSV `results/tokens_par_tour.csv` ;
- une figure `results/tokens_par_tour.png` (si matplotlib est installé).

Usage :
  python scripts/165_courbe_tokens.py results/traces_protocole_H3_llm.jsonl
  python scripts/165_courbe_tokens.py results/traces_protocole_H3_llm.jsonl --sortie-csv results/tokens_H3.csv
"""
import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

ap = argparse.ArgumentParser()
ap.add_argument("traces", nargs="+", help="fichier(s) trace JSONL")
ap.add_argument("--sortie-csv", default="results/tokens_par_tour.csv")
ap.add_argument("--sortie-png", default="results/tokens_par_tour.png")
args = ap.parse_args()

par_tour = defaultdict(list)       # tour -> [(entree, sortie)]
transactions = 0
for chemin in args.traces:
    for ligne in Path(chemin).read_text(encoding="utf-8").splitlines():
        if not ligne.strip():
            continue
        e = json.loads(ligne)
        brut = e.get("llm_tokens_json") or e.get("plan_tokens_json") or "[]"
        try:
            tours = json.loads(brut)
        except ValueError:
            tours = []
        if not tours:
            continue
        transactions += 1
        for t in tours:
            par_tour[int(t.get("tour", 0))].append((int(t.get("prompt") or 0), int(t.get("sortie") or 0)))

if not par_tour:
    raise SystemExit("Aucun token trouvé dans les traces (champ llm_tokens_json / plan_tokens_json).")

lignes = []
for tour in sorted(par_tour):
    v = par_tour[tour]
    entree = mean(a for a, _ in v)
    sortie = mean(b for _, b in v)
    lignes.append({"tour": tour, "transactions": len(v), "tokens_entree_moyens": round(entree, 1),
                   "tokens_sortie_moyens": round(sortie, 1), "tokens_total_moyens": round(entree + sortie, 1)})

Path(args.sortie_csv).parent.mkdir(parents=True, exist_ok=True)
with open(args.sortie_csv, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(lignes[0]))
    w.writeheader()
    w.writerows(lignes)

print(f"{transactions} transactions avec tokens | {args.sortie_csv}")
for l in lignes:
    print(f"  tour {l['tour']} : {l['transactions']} appels | entrée {l['tokens_entree_moyens']:.0f} | "
          f"sortie {l['tokens_sortie_moyens']:.0f} | total {l['tokens_total_moyens']:.0f}")

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
except Exception as e:                                  # matplotlib absent : le CSV reste écrit
    print(f"Figure non tracée (matplotlib indisponible : {e}).")
else:
    x = [l["tour"] for l in lignes]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(x, [l["tokens_entree_moyens"] for l in lignes], marker="o", label="entrée (prompt)")
    ax.plot(x, [l["tokens_sortie_moyens"] for l in lignes], marker="s", label="sortie (génération)")
    ax.plot(x, [l["tokens_total_moyens"] for l in lignes], marker="^", linestyle="--", label="total")
    ax.set_xlabel("tour de la boucle LLM")
    ax.set_ylabel("tokens moyens par appel")
    ax.set_xticks(x)
    ax.set_title("Tokens par tour (tâche 11)")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(args.sortie_png, dpi=140)
    print(f"Figure : {args.sortie_png}")
