"""Désaccords juge LLM / grille humaine, avec les faits sous les yeux (membre A, tâche 8, analyse d'erreurs).

Pour chaque ligne où le juge et la grille humaine ne sont pas d'accord sur un critère, affiche la
justification, la décision et les FAITS (risque, raisons du modèle, p_arbitre, résultats des outils), pour
trancher à la main : qui a raison, la grille humaine ou le juge ?

Usage (racine du projet), après 180_juge_llm.py :
    python scripts/181_desaccords_juge.py                       # ancrage : humain 1, juge 0 (fausses alertes ?)
    python scripts/181_desaccords_juge.py --critere sans_invention   # défauts humains que le juge a ratés
Sortie : écran + results/desaccords_juge_<critere>.txt (à relire et à annoter vous-mêmes).
Ne mets pas ici de verdict automatique : la décision finale est humaine.
"""
import argparse
import json

import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--critere", default="ancrage", choices=["ancrage", "coherence", "sans_invention", "lisibilite"])
ap.add_argument("--max", type=int, default=0, help="limiter le nombre de lignes affichées (0 = toutes)")
ap.add_argument("--suffixe", default="", help="ex. _v2 pour lire results/juge_llm_notes_v2.csv")
args = ap.parse_args()

notes = pd.read_csv(f"results/juge_llm_notes{args.suffixe}.csv", encoding="utf-8-sig")
c = args.critere
des = notes[notes[f"{c}_humain"] != notes[f"{c}_juge"]].copy()
if args.max:
    des = des.head(args.max)

traces = {}
for ligne in open("results/traces_outils_v2.jsonl", encoding="utf-8"):
    t = json.loads(ligne)
    traces[int(t["transaction_id"])] = t
rc = pd.read_parquet("data/risque_calibre.parquet", columns=["transaction_id", "risque", "raisons"]).set_index("transaction_id")

blocs = [f"Critère : {c} | {len(des)} désaccords sur {len(notes)} lignes\n"
         f"(humain 1 / juge 0 = le juge a peut-être trouvé un vrai défaut ; humain 0 / juge 1 = le juge a raté un défaut)\n"]
for _, r in des.iterrows():
    tid = int(r["transaction_id"])
    t = traces.get(tid, {})
    outils = str(t.get("llm_outils_json", "")) if r["source"] == "llm" else "(règles : aucun outil)"
    blocs.append(
        f"{'=' * 78}\ntransaction {tid} | source {r['source']} | décision {r['decision']} | "
        f"humain = {r[f'{c}_humain']} | juge = {r[f'{c}_juge']}\n"
        f"JUSTIFICATION : {r['justification']}\n"
        f"FAITS : risque calibré {rc.loc[tid, 'risque']:.4f} | p_arbitre {t.get('p_arbitre')} | raisons du modèle : {rc.loc[tid, 'raisons']}\n"
        f"OUTILS : {outils[:700]}\n"
        f"VERDICT À REMPLIR (grille humaine juste / juge juste / ambigu) : ")
texte = "\n".join(blocs)
sortie = f"results/desaccords_juge_{c}{args.suffixe}.txt"
open(sortie, "w", encoding="utf-8").write(texte)
print(texte)
print(f"\nécrit : {sortie}")