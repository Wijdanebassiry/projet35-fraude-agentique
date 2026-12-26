"""Le planificateur respecte-t-il la demande de l'analyste ? (chapitre 5 : « un plan différent pour chaque requête »)

Pour chacune des 10 demandes du catalogue (5 types x 2 formulations), le superviseur planifie K transactions de la
zone grise. Seul le PLAN est généré (pas d'exécution des agents) : environ 12 s par plan avec qwen2.5:3b.
Mesures : plans valides et conformes (Pydantic + contrôle métier), acceptés du 1er coup ou après relance
(la relance renvoie au LLM l'erreur déterministe : réflexion avec rétroaction externe), séquences d'agents par demande.

Usage : python scripts/191_eval_demandes.py --llm faux --k 3     (plomberie)
        python scripts/191_eval_demandes.py --k 3                 (Ollama : 30 plans, environ 6 min)
        python scripts/191_eval_demandes.py --k 3 --max-tentatives 1   (ablation : sans relance)
Sortie : results/eval_demandes.csv (une ligne par plan) et results/eval_demandes_resume.csv (une ligne par demande).
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

import arbitre_agentique as agent
import arbitre_lib as lib
import plan_agents as pa

ap = argparse.ArgumentParser()
ap.add_argument("--k", type=int, default=3, help="transactions par demande")
ap.add_argument("--llm", choices=["ollama", "faux"], default="ollama")
ap.add_argument("--modele", default="qwen2.5:3b")
ap.add_argument("--max-tentatives", type=int, default=2)
ap.add_argument("--catalogue", choices=["dev", "validation"], default="dev",
                help="dev = 10 phrases de la 1re mesure ; validation = 10 nouvelles formulations jamais vues")
ap.add_argument("--correction", choices=["simple", "explicite"], default="simple",
                help="simple = message d'erreur seul (version 1) ; explicite = consigne impérative (version 2)")
ap.add_argument("--sortie", default=None)
ap.add_argument("--resume", default=None)
args = ap.parse_args()
suffixe = "" if (args.catalogue, args.correction) == ("dev", "simple") else f"_{args.catalogue}_{args.correction}"
args.sortie = args.sortie or f"results/eval_demandes{suffixe}.csv"
args.resume = args.resume or f"results/eval_demandes_resume{suffixe}.csv"
CATALOGUE = pa.LISTE_DEMANDES if args.catalogue == "dev" else pa.LISTE_VALIDATION

d, LABELS, S = lib.charger()
IDX = d.set_index("transaction_id")
grise = d[(d["split"] == "test") & (d["zone"] == "zone_grise")]
ids = np.random.default_rng(1).choice(grise["transaction_id"].to_numpy(), size=args.k, replace=False)
client = pa.FauxClient() if args.llm == "faux" else agent.OllamaChat(args.modele)

lignes, debut = [], time.time()
for cle, phrase in CATALOGUE:
    for tid in ids:
        tid = int(tid)
        r = IDX.loc[tid]
        res = pa.generer_plan(client, cle, pa.prompt_plan(phrase, tid, float(r["risque"]), str(r["raisons"]), S),
                              max_tentatives=args.max_tentatives, correction=args.correction)
        lignes.append({"demande_cle": cle, "phrase": phrase, "transaction_id": tid, **{k: v for k, v in res.items() if k != "plan"},
                       "plan_json": json.dumps(res["plan"], ensure_ascii=False) if res["plan"] else ""})
        print(f"  [{cle:12s}] tx {tid} : {'OK ' if res['plan_valide'] else 'REFUSÉ'} ({res['plan_tentatives']} essai(s), "
              f"{res['plan_latence_s']:.0f} s) {res['plan_agents']}", flush=True)

df = pd.DataFrame(lignes)
Path(args.sortie).parent.mkdir(parents=True, exist_ok=True)
df.to_csv(args.sortie, index=False, encoding="utf-8-sig")
df["premier_essai"] = df["plan_valide"] & (df["plan_tentatives"] == 1)
resume = df.groupby("demande_cle").agg(plans=("plan_valide", "size"), valides_conformes=("plan_valide", "sum"),
                                       acceptes_1er_essai=("premier_essai", "sum"),
                                       sequences_distinctes=("plan_agents", "nunique"),
                                       latence_moyenne_s=("plan_latence_s", "mean")).reset_index()
resume["sequence_la_plus_frequente"] = [df[(df["demande_cle"] == c) & df["plan_valide"]]["plan_agents"].mode().iloc[0]
                                        if df[(df["demande_cle"] == c) & df["plan_valide"]].shape[0] else ""
                                        for c in resume["demande_cle"]]
resume.to_csv(args.resume, index=False, encoding="utf-8-sig")
pd.set_option("display.width", 200)
n = len(df)
print(f"\n{n} plans ({len(CATALOGUE)} demandes x {args.k} transactions) en {time.time() - debut:.0f} s ; "
      f"catalogue = {args.catalogue} ; correction = {args.correction} ; max tentatives = {args.max_tentatives}")
print(resume.round(1).to_string(index=False))
print(f"Valides ET conformes : {int(df['plan_valide'].sum())}/{n} ({100 * df['plan_valide'].mean():.0f} %) ; "
      f"acceptés du 1er coup : {int(df['premier_essai'].sum())}/{n} ({100 * df['premier_essai'].mean():.0f} %) ; "
      f"rattrapés par la relance : {int((df['plan_valide'] & (df['plan_tentatives'] > 1)).sum())} ; "
      f"refusés : {int((~df['plan_valide']).sum())}")
cumul = "  ".join(f"<= {k} essai(s) : {int((df['plan_valide'] & (df['plan_tentatives'] <= k)).sum())}/{n}"
                  for k in range(1, args.max_tentatives + 1))
print(f"Plans valides ET conformes selon le nombre d'essais (le LLM est déterministe, température 0) : {cumul}")
print(f"Séquences d'agents distinctes parmi les plans valides : {df.loc[df['plan_valide'], 'plan_agents'].nunique()}")
print("Premier essai non conforme — erreurs les plus fréquentes :")
erreurs = [e.split(" : ")[0] for ligne in df["plan_erreurs"] for e in json.loads(ligne)]
print(pd.Series(erreurs).value_counts().head(5).to_string() if erreurs else "  aucune")
print(f"écrit : {args.sortie} et {args.resume}")