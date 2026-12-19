"""Essai du planificateur sur des transactions de la zone grise (tâche 6).

Un seul appel LLM par transaction produit le plan JSON (validé par Pydantic, une relance sur
ValidationError) ; l'hôte exécute ensuite le plan avec les outils MCP, sans appel LLM par étape.
Rapporte le nombre de plans valides et le nombre de plans distincts.

Usage : python scripts/150_essai_planificateur.py --n 20
Prérequis : Ollama doit tourner (qwen2.5:3b), données réelles et graph_features.parquet.
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

import arbitre_agentique as agent
import arbitre_lib as lib
import planificateur as plan
from client_mcp import OutilsMCP
from trace_jsonl import ecrire_trace

ap = argparse.ArgumentParser()
ap.add_argument("--n", type=int, default=20, help="taille de l'échantillon (20 à 30 conseillé)")
ap.add_argument("--modele", default="qwen2.5:3b")
ap.add_argument("--sortie", default="data/essai_planificateur.parquet")
ap.add_argument("--trace-jsonl", default="results/traces_planificateur.jsonl")
ap.add_argument("--sans-suggestion", action="store_true", help="le prompt ne contient pas la décision des règles")
ap.add_argument("--max-tentatives", type=int, default=2, help="1 appel + 1 relance sur ValidationError")
args = ap.parse_args()

d, LABELS, S = lib.charger()
ARBRE = lib.apprendre_arbre(d, LABELS)
IDX = d.set_index("transaction_id")
test = d[d["split"] == "test"]
grise = test[test["zone"] == "zone_grise"]
ids = grise["transaction_id"].to_numpy()
ids = np.random.default_rng(0).choice(ids, size=min(args.n, len(ids)), replace=False)

client = agent.OllamaChat(args.modele)
JOURNAL = []
debut = time.time()
with OutilsMCP() as mcp:
    print("outils MCP :", ", ".join(o["name"] for o in mcp.outils))
    for k, tid in enumerate(ids, 1):
        tid = int(tid)
        r = IDX.loc[tid]
        X = pd.DataFrame([{**r[lib.FEATURES]}])[lib.FEATURES]
        p = float(ARBRE.predict_proba(X)[0, 1])
        dec_r = lib.decision_depuis_p(p, S)
        prompt = plan.prompt_plan(tid, float(r["risque"]), str(r["raisons"]), p, dec_r, S, lib.C_REVUE,
                                  args.sans_suggestion)
        res = plan.generer_plan(client, tid, prompt, max_tentatives=args.max_tentatives)
        outils = {nom: (lambda n=nom: dict(mcp.appeler(n, tid))) for nom in plan.NOMS_OUTILS}
        execution = plan.executer_plan(res["plan"], tid, outils) if res["plan_valide"] else []
        sequence = [e["tool"] for e in res["plan"]["steps"]] if res["plan_valide"] else []
        ligne = {**res, "decision_regles": dec_r, "p_arbitre": round(p, 6),
                 "plan_outils": ",".join(sequence),
                 "plan_execute_json": json.dumps(execution, ensure_ascii=False)}
        JOURNAL.append(ligne)
        if args.trace_jsonl:
            ecrire_trace(args.trace_jsonl, ligne)
        print(f"  {k}/{len(ids)} transaction {tid} : "
              f"{'plan valide' if res['plan_valide'] else 'PLAN REFUSÉ'} "
              f"({res['plan_tentatives']} tentative(s), {res['plan_latence_s']:.0f} s) "
              f"{' -> '.join(sequence) if sequence else ''}", flush=True)

res_df = pd.DataFrame(JOURNAL)
Path(args.sortie).parent.mkdir(parents=True, exist_ok=True)
res_df.to_parquet(args.sortie, index=False)
valides = int(res_df["plan_valide"].sum())
distincts_seq = int(res_df.loc[res_df["plan_valide"], "plan_outils"].nunique())
distincts_json = int(res_df.loc[res_df["plan_valide"], "plan_json"].nunique())
print(f"\n{len(res_df)} transactions ; plans valides : {valides}/{len(res_df)} ; "
      f"relances : {int((res_df['plan_tentatives'] > 1).sum())}")
print(f"Plans distincts (séquence d'outils) : {distincts_seq} ; plans distincts (JSON complet) : {distincts_json}")
if valides:
    print("Séquences d'outils :\n" + res_df.loc[res_df["plan_valide"], "plan_outils"]
          .value_counts().rename_axis("outils").to_frame("transactions").to_string())
    print(f"Jetons moyens : {res_df['plan_tokens_prompt'].mean():.0f} entrée / "
          f"{res_df['plan_tokens_sortie'].mean():.0f} sortie ; "
          f"latence moyenne : {res_df['plan_latence_s'].mean():.1f} s/tx")
print(f"journal écrit : {args.sortie} ({time.time() - debut:.0f} s)")
if args.trace_jsonl:
    print(f"trace JSONL écrite : {args.trace_jsonl}")
