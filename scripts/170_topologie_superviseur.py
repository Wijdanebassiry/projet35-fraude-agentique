"""Essai de la topologie superviseur sur des transactions de la zone grise (tâche 10).

Topologie (chapitre 5 §4-5) :
- deux agents LLM spécialisés, chacun avec son propre prompt, son propre outil et un contexte étanche :
  * agent comportemental : outil `historique_emetteur` uniquement ;
  * agent graphe : outil `voisinage_destinataire` uniquement ;
- l'arbitre joue le superviseur : il reçoit les deux avis (avis + justification), le risque calibré,
  les raisons du modèle et l'estimation des règles, puis décide (garde-fou assoupli `controler_decision`,
  une relance, repli sur les règles).

Écrit un journal Parquet et une trace JSONL (préfixes `comportement_*`, `graphe_*`, puis les champs
du superviseur : decision, justification, llm_*, ecart_regles...).
Usage : python scripts/170_topologie_superviseur.py --n 30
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
import superviseur as sup
from client_mcp import OutilsMCP
from trace_jsonl import ecrire_trace

ap = argparse.ArgumentParser()
ap.add_argument("--n", type=int, default=30, help="taille de l'échantillon (30 à 50 conseillé)")
ap.add_argument("--modele", default="qwen2.5:3b")
ap.add_argument("--sortie", default="data/decisions_topologie_superviseur.parquet")
ap.add_argument("--trace-jsonl", default="results/traces_topologie_superviseur.jsonl")
ap.add_argument("--max-turns-agent", type=int, default=3, help="plafond de tours d'un agent spécialisé")
ap.add_argument("--max-turns-superviseur", type=int, default=3, help="plafond de tours du superviseur")
ap.add_argument("--sans-suggestion", action="store_true", help="le superviseur ne voit pas la décision des règles")
args = ap.parse_args()

d, LABELS, S = lib.charger()
ARBRE = lib.apprendre_arbre(d, LABELS)
IDX = d.set_index("transaction_id")
test = d[d["split"] == "test"]
grise = test[test["zone"] == "zone_grise"]
ids = grise["transaction_id"].to_numpy()
ids = np.random.default_rng(0).choice(ids, size=min(args.n, len(ids)), replace=False)

client = agent.OllamaChat(args.modele)
DECISIONS = ("autoriser", "verifier", "bloquer")


def lire_superviseur(brut):
    """Même contrat que lire_reponse_llm du script 90 : (decision, justification) ou None."""
    try:
        o = json.loads(brut)
        d_, j = str(o["decision"]).strip().lower().replace("é", "e"), str(o["justification"]).strip()
    except Exception:
        return None
    return (d_, j) if d_ in DECISIONS and j else None


JOURNAL = []
debut = time.time()
with OutilsMCP() as mcp:
    print("outils MCP :", ", ".join(o["name"] for o in mcp.outils))
    schemas = agent.schemas_outils_llm(mcp.outils)          # schémas masqués (sans transaction_id)
    for k, tid in enumerate(ids, 1):
        tid = int(tid)
        r = IDX.loc[tid]
        X = pd.DataFrame([{**r[lib.FEATURES]}])[lib.FEATURES]
        p = float(ARBRE.predict_proba(X)[0, 1])
        dec_r = lib.decision_depuis_p(p, S)
        justif_r = lib.justification_regles(ARBRE, X, p, dec_r)
        ctx = {"comportement": {"orig_prev_tx": float(r["orig_prev_tx"])},
               "graphe": {"dest_age_steps": float(r["dest_age_steps"])},
               "risque": float(r["risque"]), "raisons": str(r["raisons"])}
        outils = {nom: (lambda n=nom: dict(mcp.appeler(n, tid)))
                  for nom in ("historique_emetteur", "voisinage_destinataire")}
        res = sup.arbitrer_topologie(client, tid, ctx, outils, schemas, p, dec_r, justif_r, S, lib.C_REVUE,
                                     lire_superviseur, max_turns_agent=args.max_turns_agent,
                                     max_turns_superviseur=args.max_turns_superviseur,
                                     sans_suggestion=args.sans_suggestion)
        ligne = {"transaction_id": tid, "p_arbitre": round(p, 6), "decision_regles": dec_r,
                 "justification_regles": justif_r, "risque": float(r["risque"]), **res}
        JOURNAL.append(ligne)
        if args.trace_jsonl:
            ecrire_trace(args.trace_jsonl, ligne)
        print(f"  {k}/{len(ids)} transaction {tid} : comportement={res['comportement_avis']} "
              f"graphe={res['graphe_avis']} -> {res['decision']} ({res['mode']}, "
              f"{res['comportement_latence_s'] + res['graphe_latence_s'] + res['llm_latence_s']:.0f} s)",
              flush=True)

res_df = pd.DataFrame(JOURNAL)
Path(args.sortie).parent.mkdir(parents=True, exist_ok=True)
res_df.to_parquet(args.sortie, index=False)
n = len(res_df)
print(f"\n{n} transactions ; durée totale {time.time() - debut:.0f} s")
for prefixe in ("comportement", "graphe"):
    print(f"Agent {prefixe} : avis valides {int(res_df[prefixe + '_valide'].sum())}/{n} ; "
          f"avis : {res_df[prefixe + '_avis'].value_counts(dropna=False).to_dict()} ; "
          f"outil appelé {int((res_df[prefixe + '_outils'] != '').sum())}/{n} ; "
          f"latence moyenne {(res_df[prefixe + '_latence_s']).mean():.1f} s ; "
          f"jetons moyens {res_df[prefixe + '_tokens_prompt'].mean():.0f} entrée / "
          f"{res_df[prefixe + '_tokens_sortie'].mean():.0f} sortie")
accord = int(((res_df["comportement_avis"] == res_df["graphe_avis"]) & res_df["comportement_valide"]
              & res_df["graphe_valide"]).sum())
print(f"Accord comportement/graphe : {accord}/{n} ; "
      f"désaccords : {int((res_df['comportement_avis'].notna() & res_df['graphe_avis'].notna() & (res_df['comportement_avis'] != res_df['graphe_avis'])).sum())}")
print(f"Superviseur : décisions {res_df['decision'].value_counts().to_dict()} ; modes "
      f"{res_df['mode'].value_counts().to_dict()} ; latence moyenne {res_df['llm_latence_s'].mean():.1f} s ; "
      f"jetons moyens {res_df['llm_tokens_prompt'].mean():.0f} entrée / {res_df['llm_tokens_sortie'].mean():.0f} sortie")
print(f"Écart moyen au règles : {res_df['ecart_regles'].mean():.3f} ; divergences acceptées : "
      f"{int(((res_df['decision'] != res_df['decision_regles']) & res_df['llm_coherent'].eq(True)).sum())} ; "
      f"absurdes : {int(res_df['llm_absurde'].astype(bool).sum())}")
lat_tot = (res_df["comportement_latence_s"] + res_df["graphe_latence_s"] + res_df["llm_latence_s"])
print(f"Latence moyenne par transaction (agents + superviseur) : {lat_tot.mean():.1f} s")
print(f"journal écrit : {args.sortie}")
if args.trace_jsonl:
    print(f"trace JSONL écrite : {args.trace_jsonl}")

# Évaluation (labels utilisés ici seulement)
y = LABELS.loc[res_df["transaction_id"]].to_numpy()


def cout(dec):
    dec = np.asarray(dec)
    return round(float(lib.C_REVUE * (dec == "verifier").sum() + S["c_FN"] * ((dec == "autoriser") & (y == 1)).sum()
                       + S["c_FP"] * ((dec == "bloquer") & (y == 0)).sum()), 1)


print(f"Coût sur l'échantillon (c_revue={lib.C_REVUE}) : superviseur {cout(res_df['decision'])} | "
      f"règles seules {cout(res_df['decision_regles'])}")
