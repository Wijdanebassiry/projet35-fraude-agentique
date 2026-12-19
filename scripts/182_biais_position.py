"""Test du biais de position du juge LLM (membre A, tâche 12 ; chapitre 2, section 5.1).

Pour chacune des 30 transactions, le juge compare deux justifications (règles et LLM) en choix forcé :
« laquelle est la meilleure ? ». Chaque paire est présentée DANS LES DEUX ORDRES (A = règles puis A = LLM).
Si le verdict ne dépendait que du contenu, le juge choisirait la même justification dans les deux ordres.
Un juge qui choisit « A » (ou « B ») dans les deux ordres obéit à la position, pas au contenu : c'est le
biais de position, que la notation isolée par grille binaire (script 180) évite par construction.

Les faits fournis sont les mêmes que dans le run v1 de 180_juge_llm.py. Aucun label de fraude n'est utilisé.

Usage (racine du projet ; Ollama doit tourner) :
    python scripts/182_biais_position.py --n 6      # test rapide : 6 paires x 2 ordres
    python scripts/182_biais_position.py            # 30 paires x 2 ordres, environ 10 minutes
    python scripts/182_biais_position.py --faux     # test de plomberie, sans Ollama
Sortie : results/biais_position.csv (une ligne par appel) ; la progression est sauvegardée dans
results/biais_position_cache.jsonl : un run interrompu reprend où il s'est arrêté.
"""
import argparse
import json
import random
import time
import urllib.request
from pathlib import Path

import pandas as pd

SCHEMA = {"type": "object", "properties": {"meilleure": {"type": "string", "enum": ["A", "B"]}}, "required": ["meilleure"]}
SYSTEME = """Tu es un relecteur strict. On te donne les FAITS d'une transaction et DEUX justifications, A et B, \
écrites pour la même décision. Choisis celle qui est la meilleure : mieux ancrée dans les faits, sans fait inventé, \
cohérente avec la décision et claire. Tu dois choisir exactement une des deux. \
Réponds uniquement par un JSON {"meilleure": "A"} ou {"meilleure": "B"}."""


def faits(tid, risque, raisons, trace, seuils):
    return "\n".join([f"transaction_id : {tid}", f"risque calibré : {risque:.4f}",
                      f"raisons du modèle (plus fortes contributions) : {raisons}", f"p_arbitre : {trace.get('p_arbitre')}",
                      f"seuil_bas = {seuils['seuil_bas']}, seuil_haut = {seuils['seuil_haut']}",
                      f"résultats des outils (utilisés par la justification du LLM) : {trace.get('llm_outils_json') or 'aucun'}"])


def appeler(url, modele, messages, timeout):
    corps = json.dumps({"model": modele, "messages": messages, "stream": False, "format": SCHEMA, "keep_alive": "30m",
                        "options": {"temperature": 0, "num_predict": 20}}).encode()
    req = urllib.request.Request(url.rstrip("/") + "/api/chat", data=corps, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as rep:
        return json.loads(json.loads(rep.read())["message"]["content"])["meilleure"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modele", default="qwen2.5:3b")
    ap.add_argument("--url", default="http://localhost:11434")
    ap.add_argument("--delai", type=int, default=600)
    ap.add_argument("--n", type=int, default=0, help="limiter à n paires (0 = toutes)")
    ap.add_argument("--faux", action="store_true")
    ap.add_argument("--grille", default="results/grille_justifications_outils_v2_note.csv")
    ap.add_argument("--traces", default="results/traces_outils_v2.jsonl")
    args = ap.parse_args()
    rng = random.Random(0)

    g = pd.read_csv(args.grille, encoding="utf-8-sig")
    reg = g[g.source == "regles"].set_index("transaction_id")
    llm = g[g.source == "llm"].set_index("transaction_id")
    ids = [t for t in reg.index if t in llm.index]
    if args.n:
        ids = ids[:args.n]
    traces = {}
    for ligne in open(args.traces, encoding="utf-8"):
        t = json.loads(ligne)
        traces[int(t["transaction_id"])] = t
    rc = pd.read_parquet("data/risque_calibre.parquet", columns=["transaction_id", "risque", "raisons"]).set_index("transaction_id")
    seuils = json.load(open("data/seuils.json"))

    cache = Path("results/biais_position_cache_faux.jsonl" if args.faux else "results/biais_position_cache.jsonl")
    cache.parent.mkdir(exist_ok=True)
    deja = {}
    if cache.exists():
        for ligne in open(cache, encoding="utf-8"):
            c = json.loads(ligne)
            deja[(c["transaction_id"], c["ordre"])] = c
    t0 = time.time()
    with open(cache, "a", encoding="utf-8") as f:
        for tid in ids:
            for ordre in ("A=regles", "A=llm"):
                if (tid, ordre) in deja:
                    continue
                a, b = (reg.loc[tid, "justification"], llm.loc[tid, "justification"]) if ordre == "A=regles" else \
                       (llm.loc[tid, "justification"], reg.loc[tid, "justification"])
                if args.faux:
                    choix = "A" if rng.random() < 0.7 else "B"             # juge simulé biaisé vers A
                else:
                    ctx = faits(tid, float(rc.loc[tid, "risque"]), rc.loc[tid, "raisons"], traces.get(tid, {}), seuils)
                    msgs = [{"role": "system", "content": SYSTEME},
                            {"role": "user", "content": f"FAITS :\n{ctx}\n\nJUSTIFICATION A : {a}\n\nJUSTIFICATION B : {b}"}]
                    choix = appeler(args.url, args.modele, msgs, args.delai)
                gagnante = ("regles" if choix == "A" else "llm") if ordre == "A=regles" else ("llm" if choix == "A" else "regles")
                c = {"transaction_id": int(tid), "ordre": ordre, "choix": choix, "gagnante": gagnante}
                f.write(json.dumps(c) + "\n"); f.flush(); deja[(tid, ordre)] = c
                print(f"[{len(deja)}/{2 * len(ids)}] {tid} {ordre} -> {choix} ({gagnante})  ({time.time() - t0:.0f} s)")

    d = pd.DataFrame([deja[(t, o)] for t in ids for o in ("A=regles", "A=llm")])
    d.to_csv("results/biais_position.csv", index=False)
    p = d.pivot(index="transaction_id", columns="ordre", values="choix")
    n = len(p)
    a_les_deux = int(((p["A=regles"] == "A") & (p["A=llm"] == "A")).sum())
    b_les_deux = int(((p["A=regles"] == "B") & (p["A=llm"] == "B")).sum())
    coherent = n - a_les_deux - b_les_deux
    gag = d.pivot(index="transaction_id", columns="ordre", values="gagnante")
    stables = gag[gag["A=regles"] == gag["A=llm"]]
    print(f"\n== {n} paires, chacune dans les deux ordres ({2 * n} jugements) ==")
    print(f"choisit la 1re position (A) dans les DEUX ordres : {a_les_deux}/{n}   <- biais de position pur vers la 1re place")
    print(f"choisit la 2e position (B) dans les DEUX ordres  : {b_les_deux}/{n}")
    print(f"verdict stable (même justification dans les deux ordres) : {coherent}/{n}"
          f"  (dont règles gagnantes : {int((stables['A=regles'] == 'regles').sum())}, LLM gagnant : {int((stables['A=regles'] == 'llm').sum())})")
    print(f"part de « A » sur les {2 * n} jugements : {(d['choix'] == 'A').mean():.2f}  (0,50 si l'ordre n'influençait pas)")
    if args.faux:
        print("\n[mode --faux : juge simulé, résultats sans valeur]")


if __name__ == "__main__":
    main()
