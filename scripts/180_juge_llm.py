"""Juge LLM à grille binaire 0/1 (membre A, tâche 8 ; chapitre 2, section 5).

Chaque justification est notée ISOLÉMENT (pas de comparaison par paires, donc pas de biais de position)
selon les quatre critères de la grille humaine (docs/grille_justifications.md) : ancrage, cohérence,
absence d'invention, lisibilité. Le LLM ne renvoie que des 0/1 ; le schéma pydantic `Literal[0, 1]`
valide la sortie, et c'est le code qui calcule les scores et l'accord avec la grille humaine.

Le juge reçoit les FAITS de la transaction (risque, raisons du modèle, p_arbitre, seuils, résultats des
outils), jamais le label de fraude.

Entrées : results/grille_justifications_outils_v2_note.csv (grille humaine, 60 lignes),
          results/traces_outils_v2.jsonl (p_arbitre, résultats des outils),
          data/risque_calibre.parquet (risque, raisons), data/seuils.json.
Sorties : results/juge_llm_notes.csv (une ligne par justification), results/juge_llm_accord.csv.
Avec --suffixe _v2 : contexte enrichi pour le juge (coûts c_FN / c_FP / c_rev, glose des contributions SHAP et du
sentinelle -1), sorties séparées (…_v2). ATTENTION : ce contexte a été corrigé APRÈS avoir lu les désaccords du premier
run ; le run v2 est donc optimiste (réglé sur les mêmes 60 lignes) et le run v1 reste le résultat de référence.
La progression est sauvegardée dans results/juge_llm_cache.jsonl : un run interrompu reprend où il s'est arrêté.

Usage (racine du projet ; Ollama doit tourner) :
    python scripts/180_juge_llm.py --modele qwen2.5:3b
    python scripts/180_juge_llm.py --faux          # test de plomberie, sans Ollama
Limite à écrire : avec qwen2.5:3b le juge est le même modèle que celui qui a écrit les justifications du LLM
(biais d'auto-préférence possible) ; un juge plus fort serait préférable mais ne tient pas sur ce matériel.
"""
import argparse
import json
import random
import time
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from pydantic import BaseModel, ValidationError
from typing import Literal

CRITERES = ["ancrage", "coherence", "sans_invention", "lisibilite"]
COLONNES_HUMAINES = {c: f"{c}_0_1" for c in CRITERES}


class Grille(BaseModel):
    ancrage: Literal[0, 1]
    coherence: Literal[0, 1]
    sans_invention: Literal[0, 1]
    lisibilite: Literal[0, 1]


SCHEMA = {"type": "object",
          "properties": {c: {"type": "integer", "enum": [0, 1]} for c in CRITERES},
          "required": CRITERES}

SYSTEME = """Tu es un relecteur strict. On te donne les FAITS d'une transaction et la JUSTIFICATION écrite pour \
une décision. Tu notes la justification seule, selon quatre critères binaires (1 = critère satisfait, 0 sinon) :
- ancrage : les raisons citées correspondent aux faits fournis (risque, raisons du modèle, résultats des outils).
- coherence : la décision et son explication sont compatibles avec p_arbitre et les seuils \
(p_arbitre < seuil_bas : autoriser ; entre les deux : vérifier ; p_arbitre >= seuil_haut : bloquer).
- sans_invention : aucun fait ou chiffre n'est ajouté s'il n'est pas dans les faits, ni contredit, ni présenté \
avec une signification erronée.
- lisibilite : l'explication est compréhensible et suffisamment claire.
Réponds uniquement par un JSON {"ancrage": 0 ou 1, "coherence": 0 ou 1, "sans_invention": 0 ou 1, "lisibilite": 0 ou 1}."""


def faits(tid, source, risque, raisons, trace, seuils, args_ctx_v2=False):
    lignes = [f"transaction_id : {tid}",
              f"risque calibré : {risque:.4f}",
              f"raisons du modèle (plus fortes contributions) : {raisons}",
              f"p_arbitre : {trace.get('p_arbitre')}",
              f"seuil_bas = {seuils['seuil_bas']}, seuil_haut = {seuils['seuil_haut']}"]
    if args_ctx_v2:
        lignes.append(f"coûts de la politique : fraude autorisée à tort c_FN = {seuils['c_FN']}, transaction légitime "
                      f"bloquée c_FP = {seuils['c_FP']}, revue humaine c_rev = {seuils.get('c_rev', 0.5)}")
        lignes.append("p_arbitre est la probabilité de fraude estimée par l'arbitre à règles.")
        lignes.append("note : les nombres entre parenthèses dans « raisons du modèle » sont des contributions SHAP au "
                      "risque, pas des valeurs de la variable ; les valeurs réelles sont dans les résultats des outils. "
                      "log_amount est le logarithme du montant ; orig_hours_since_last = -1 signifie : aucune transaction "
                      "précédente de l'émetteur.")
    if source == "llm":
        lignes.append(f"résultats des outils appelés par le LLM : {trace.get('llm_outils_json') or 'aucun'}")
    else:
        lignes.append("(justification produite par les règles : aucun outil appelé)")
    return "\n".join(lignes)


def appeler_ollama(url, modele, messages, timeout):
    corps = json.dumps({"model": modele, "messages": messages, "stream": False, "format": SCHEMA,
                        "keep_alive": "30m", "options": {"temperature": 0, "num_predict": 80}}).encode()
    req = urllib.request.Request(url.rstrip("/") + "/api/chat", data=corps, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as rep:
        return json.loads(rep.read())["message"]["content"]


def noter(args, rng, contexte, justification, decision):
    if args.faux:
        return Grille(**{c: int(rng.random() < 0.9) for c in CRITERES}), 0
    messages = [{"role": "system", "content": SYSTEME},
                {"role": "user", "content": f"FAITS :\n{contexte}\n\nDÉCISION : {decision}\nJUSTIFICATION : {justification}"}]
    essais = 0
    while essais < 2:                                  # une seule relance, comme pour le plan du planificateur
        essais += 1
        brut = appeler_ollama(args.url, args.modele, messages, args.delai)
        try:
            return Grille.model_validate_json(brut), essais - 1
        except ValidationError as e:
            messages += [{"role": "assistant", "content": brut},
                         {"role": "user", "content": f"Sortie invalide ({e.errors()[0]['msg']}). Renvoie le JSON demandé."}]
    return None, 1


def kappa(a, b):
    a, b = np.asarray(a), np.asarray(b)
    po = float((a == b).mean())
    pe = float(sum((a == v).mean() * (b == v).mean() for v in (0, 1)))
    return np.nan if pe == 1 else (po - pe) / (1 - pe)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modele", default="qwen2.5:3b")
    ap.add_argument("--url", default="http://localhost:11434")
    ap.add_argument("--delai", type=int, default=600, help="délai par appel (s)")
    ap.add_argument("--n", type=int, default=0, help="limiter à n lignes (0 = toutes)")
    ap.add_argument("--faux", action="store_true", help="juge simulé, pour tester la plomberie")
    ap.add_argument("--suffixe", default="", help="ex. _v2 : contexte enrichi (coûts, glose SHAP) et fichiers de sortie séparés")
    ap.add_argument("--grille", default="results/grille_justifications_outils_v2_note.csv")
    ap.add_argument("--traces", default="results/traces_outils_v2.jsonl")
    args = ap.parse_args()
    rng = random.Random(0)

    humain = pd.read_csv(args.grille, encoding="utf-8-sig")
    if args.n:                                         # n/2 lignes de chaque source : le test couvre règles ET llm
        humain = pd.concat([humain[humain["source"] == src].head(max(1, args.n // 2)) for src in ("regles", "llm")])
    traces = {}
    for ligne in open(args.traces, encoding="utf-8"):
        t = json.loads(ligne)
        traces[int(t["transaction_id"])] = t
    rc = pd.read_parquet("data/risque_calibre.parquet", columns=["transaction_id", "risque", "raisons"]).set_index("transaction_id")
    seuils = json.load(open("data/seuils.json"))

    cache_path = Path(f"results/juge_llm_cache{args.suffixe}.jsonl" if not args.faux else "results/juge_llm_cache_faux.jsonl")
    cache_path.parent.mkdir(exist_ok=True)
    deja = {}
    if cache_path.exists():
        for ligne in open(cache_path, encoding="utf-8"):
            c = json.loads(ligne)
            deja[(c["transaction_id"], c["source"])] = c
    t0 = time.time()
    with open(cache_path, "a", encoding="utf-8") as f:
        for i, r in humain.iterrows():
            cle = (int(r["transaction_id"]), r["source"])
            if cle in deja:
                continue
            tid = cle[0]
            ctx = faits(tid, r["source"], float(rc.loc[tid, "risque"]), rc.loc[tid, "raisons"], traces.get(tid, {}), seuils,
                        args_ctx_v2=bool(args.suffixe))
            note, relances = noter(args, rng, ctx, r["justification"], r["decision"])
            c = {"transaction_id": tid, "source": r["source"], "valide": note is not None, "relances": relances,
                 **({c_: getattr(note, c_) for c_ in CRITERES} if note else {})}
            f.write(json.dumps(c) + "\n"); f.flush()
            deja[cle] = c
            print(f"[{len(deja)}/{len(humain)}] {r['source']:6s} {tid} -> {c if note else 'invalide'}  ({time.time() - t0:.0f} s)")

    juge = pd.DataFrame(deja.values())
    m = humain.merge(juge, on=["transaction_id", "source"], how="inner")
    m = m[m["valide"] == True]
    notes = m[["transaction_id", "source", "decision", "justification"]].copy()
    for c in CRITERES:
        notes[f"{c}_humain"], notes[f"{c}_juge"] = m[COLONNES_HUMAINES[c]].astype(int), m[c].astype(int)
    notes.to_csv(f"results/juge_llm_notes{args.suffixe}.csv", index=False, encoding="utf-8-sig")

    lignes = []
    for source in ("toutes", "regles", "llm"):
        sous = notes if source == "toutes" else notes[notes["source"] == source]
        if len(sous) == 0:
            continue
        for c in CRITERES:
            h, j = sous[f"{c}_humain"].to_numpy(), sous[f"{c}_juge"].to_numpy()
            lignes.append({"source": source, "critere": c, "n": len(sous),
                           "humain_moyenne": round(float(h.mean()), 3), "juge_moyenne": round(float(j.mean()), 3),
                           "accord_brut": round(float((h == j).mean()), 3),
                           "kappa_cohen": None if np.isnan(kappa(h, j)) else round(float(kappa(h, j)), 3),
                           "humain0_juge1": int(((h == 0) & (j == 1)).sum()), "humain1_juge0": int(((h == 1) & (j == 0)).sum()),
                           "humain0": int((h == 0).sum())})
    acc = pd.DataFrame(lignes)
    acc.to_csv(f"results/juge_llm_accord{args.suffixe}.csv", index=False)
    pd.set_option("display.width", 220)
    print(f"\n{len(notes)} justifications notées sur {len(humain)} (réponses invalides : {len(humain) - len(notes)})")
    print(acc.to_string(index=False))
    for source in ("regles", "llm"):
        sous = notes[notes["source"] == source]
        if len(sous):
            print(f"score moyen /4 ({source}) : humain {sum(sous[f'{c}_humain'] for c in CRITERES).mean():.2f}"
                  f" | juge {sum(sous[f'{c}_juge'] for c in CRITERES).mean():.2f}")
    print("\nLecture : l'accord brut est trompeur quand presque tout est à 1 (les justifications des règles valent "
          "4/4) ; regarder le kappa, et surtout les colonnes humain0_juge1 (le juge laisse passer un défaut vu par "
          "l'humain) et humain0 (nombre de défauts humains). La grille humaine a été pré-remplie avec l'aide d'une IA "
          "puis relue : elle n'est pas totalement indépendante.")
    if args.faux:
        print("\n[mode --faux : notes simulées, résultats sans valeur]")


if __name__ == "__main__":
    main()