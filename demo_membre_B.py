# Démonstration en console (même contenu que demo_membre_B.ipynb). Lancer : python demo_membre_B.py
import matplotlib
matplotlib.use('Agg')

def display(x):
    print(x.to_string() if hasattr(x, 'to_string') else x)

print("\n# Démonstration : workflow à faible autonomie de détection de fraude (membre B)\n\nProjet 35, PaySim. Ce notebook **ne recalcule rien de lourd** : il lit les résultats déjà produits par les scripts (`data/`, `results/`) et montre le système tel qu'il fonctionne :\n\n1. le workflow et les zones de décision ;\n2. les alertes et le détail d'une décision (risque, raisons, arbitre, justification) ;\n3. les coûts de chaque politique ;\n4. l'essai du vrai LLM et ses limites.\n\nLes labels (`isFraud`) ne sont affichés qu'à titre d'évaluation : le système ne les lit jamais pour décider.\n")

print('\n## 0. Chargement\n')

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path.cwd()
if not (ROOT / "data").exists() and (ROOT.parent / "data").exists():
    ROOT = ROOT.parent
D, R = ROOT / "data", ROOT / "results"
pd.set_option("display.width", 200)
pd.set_option("display.max_colwidth", 220)

S = json.load(open(D / "seuils.json"))
C_REV, C_FN, C_FP = S.get("c_rev", 0.5), S["c_FN"], S["c_FP"]

risque = pd.read_parquet(D / "risque_calibre.parquet")
test = risque[risque["split"] == "test"].set_index("transaction_id")
regles = pd.read_parquet(D / "decisions_arbitre.parquet").set_index("transaction_id")
llm = pd.read_parquet(D / "decisions_llm.parquet").set_index("transaction_id")
zones = pd.read_csv(R / "zones.csv")

print(f"Seuils : autoriser si risque < {S['seuil_bas']}, bloquer si risque >= {S['seuil_haut']}, zone grise entre les deux")
print(f"Coûts : fraude autorisée à tort = {C_FN}, légitime bloquée = {C_FP}, revue humaine = {C_REV}")
print(f"Test : {len(test)} transactions ; zone grise : {len(regles)} ; échantillon du vrai LLM : {len(llm)}")

print("\n## 1. Le système\n\n```\n        transaction\n        /          \\\n analyste_comportemental   detecteur_graphe      (en parallèle)\n        \\          /\n        evaluateur_risque   -> risque calibré (membre A) et zone\n        /                \\\n zone claire            zone grise\n (seuils)               arbitre : règles + outils (historique de l'émetteur,\n        \\                voisinage du destinataire), LLM optionnel,\n         \\               repli sur les règles si la réponse est invalide\n          \\             /\n            journal des décisions\n```\n\nDécisions possibles : **autoriser**, **vérifier** (revue humaine, coût 0,5) ou **bloquer**. Le schéma exact généré par LangGraph est dans `docs/workflow_langgraph.mmd`.\n")

print("\n## 2. Zones de décision sur le test\n\nLa zone grise est celle où l'arbitre travaille. Remarque importante : le taux de fraude de chaque zone **n'est pas stable** entre validation et test (dérive).\n")

z = zones.copy()
z["taux de fraude (%)"] = (100 * z["fraudes"] / z["n"]).round(2)
print("Zones du test :")
display(z[z["split"] == "test"].reset_index(drop=True))
print("Taux de fraude (%) par zone, validation contre test :")
display(z.pivot(index="zone", columns="split", values="taux de fraude (%)"))

print("\n## 3. Les alertes\n\nVue d'un analyste : les transactions de la zone grise que l'arbitre bloque, puis celles qu'il envoie en revue humaine (les plus risquées d'abord).\n")

def infos(ids):
    ids = [int(i) for i in ids]
    try:
        x = pd.read_parquet(D / "paysim_split.parquet", columns=["transaction_id", "step", "type", "amount"],
                            filters=[("transaction_id", "in", ids)])
        return x.set_index("transaction_id")
    except Exception as e:
        print("Détails de transaction indisponibles :", e)
        return pd.DataFrame(index=pd.Index(ids, name="transaction_id"), columns=["step", "type", "amount"])


al = regles.drop(columns=["risque"], errors="ignore").join(test[["risque"]])
bloquees = al[al["decision"] == "bloquer"].sort_values("p_arbitre", ascending=False).head(8)
revue = al[al["decision"] == "verifier"].sort_values("risque", ascending=False).head(8)
inf = infos(list(bloquees.index) + list(revue.index))
cols = ["step", "type", "amount", "risque", "p_arbitre", "decision"]
print("Bloquées par l'arbitre :")
display(bloquees.join(inf)[cols].round(3))
print("Envoyées en revue humaine :")
display(revue.join(inf)[cols].round(3))
print("Au total sur la zone grise du test :", {k: int(v) for k, v in regles["decision"].value_counts().items()})

print("\nRemarque : plusieurs transactions ont exactement le même risque calibré (par exemple 0,46) et la même probabilité d'arbitre. Le risque calibré prend des valeurs par paliers, et l'arbre de l'arbitre n'a que 8 feuilles, donc seulement quelques probabilités distinctes (0,72 pour les transactions bloquées).\n")

print("\n## 4. Le détail d'une décision\n\nPour quatre cas types : le risque calibré et ses raisons (membre A), la probabilité et la justification de l'arbitre, et, seulement à la fin, la vérité terrain.\n")

def detail(tid, inf):
    t, r = test.loc[tid], regles.loc[tid]
    print(f"Transaction {tid}")
    if tid in inf.index and pd.notna(inf.loc[tid, "amount"]):
        print(f"  step {inf.loc[tid, 'step']}, type {inf.loc[tid, 'type']}, montant {float(inf.loc[tid, 'amount']):,.0f}")
    print(f"  Risque calibré (membre A) : {t['risque']:.3f}")
    print(f"  Raisons principales : {t['raisons']}")
    print(f"  Arbitre à règles : probabilité {r['p_arbitre']:.2f} -> {r['decision']}")
    print(f"  Justification : {r['justification']}")
    if tid in llm.index:
        l = llm.loc[tid]
        print(f"  LLM (qwen2.5:3b) : {l['decision']} | {l['justification']}")
    print(f"  Vérité terrain (jamais utilisée pour décider) : {'FRAUDE' if t['isFraud'] == 1 else 'légitime'}")
    print()


ev = regles.drop(columns=["isFraud"], errors="ignore").join(test[["isFraud"]])
cas = [
    ("Fraude bloquée (bonne décision)", (ev["decision"] == "bloquer") & (ev["isFraud"] == 1)),
    ("Légitime bloquée à tort (coût 1)", (ev["decision"] == "bloquer") & (ev["isFraud"] == 0)),
    ("Fraude envoyée en revue (coût 0,5)", (ev["decision"] == "verifier") & (ev["isFraud"] == 1)),
    ("Légitime envoyée en revue (coût 0,5)", (ev["decision"] == "verifier") & (ev["isFraud"] == 0)),
]
choisis = {}
for titre, masque in cas:
    sel = ev[masque].sort_values("p_arbitre", ascending=False)
    if len(sel):
        choisis[titre] = sel.index[0]
inf2 = infos(list(choisis.values()))
for titre, tid in choisis.items():
    print("##", titre)
    detail(tid, inf2)

print('\n## 5. Les coûts\n\nCoût = 20 × fraudes autorisées à tort + 1 × légitimes bloquées + 0,5 × revues. « Tout vérifier » est la référence à battre. Les zones claires sont décidées par les seuils dans toutes les lignes.\n')

cg = pd.read_csv(R / "cout_global.csv")
print("Coût global sur tout le test (script 95) :")
display(cg)

y = test.loc[regles.index, "isFraud"].to_numpy()
def cout(dec, y):
    dec = np.asarray(dec)
    return round(float(C_REV * (dec == "verifier").sum()
                       + C_FN * ((dec == "autoriser") & (y == 1)).sum()
                       + C_FP * ((dec == "bloquer") & (y == 0)).sum()), 1)

n = len(regles)
zone_grise = pd.Series({"tout vérifier": cout(["verifier"] * n, y),
                        "tout bloquer": cout(["bloquer"] * n, y),
                        "arbitre à règles": cout(regles["decision"], y)}, name="coût zone grise")
print("Coût sur la zone grise seule, recalculé depuis le journal :")
display(zone_grise)

try:
    import matplotlib.pyplot as plt
    col = [c for c in cg.columns if "0.5" in c][0]
    ordre = {"tout vérifier": "grise -> tout vérifier", "tout bloquer": "grise -> tout bloquer",
             "arbitre à règles": "grise -> arbitre à règles"}
    tot = np.array([cg.set_index("politique").loc[ordre[k], col] for k in zone_grise.index], dtype=float)
    comp = pd.DataFrame({"zone claire (seuils)": tot - zone_grise.to_numpy(),
                         "zone grise (arbitre)": zone_grise.to_numpy()}, index=zone_grise.index)
    ax = comp.plot.barh(stacked=True, figsize=(8, 3), title="Coût global sur le test (c_revue = 0,5), par zone")
    for i, v in enumerate(tot):
        ax.text(v + 80, i, f"{v:,.0f}".replace(",", " "), va="center")
    ax.set_xlim(0, tot.max() * 1.12)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=2, frameon=False)
    plt.tight_layout()
    plt.savefig(ROOT / 'results' / 'demo_couts.png', dpi=120)
    print('Graphique enregistré :', ROOT / 'results' / 'demo_couts.png')
except Exception as e:
    print("Graphique indisponible :", e)

print("\n**À retenir.** L'arbitre à règles gagne très peu sur « tout vérifier » (environ 0,7 %), car il n'autorise rien en zone grise et se contente de bloquer directement quelques transactions très risquées. L'essentiel du coût vient des **fraudes autorisées en zone claire** (289 fraudes, coût 5 780), qu'aucun arbitre ne peut rattraper : le seuil bas, calé sur la validation, ne tient pas sous dérive.\n")

print('\n## 6. Le vrai LLM (qwen2.5:3b via Ollama), essai exploratoire\n\n100 transactions de la zone grise, avec puis sans la décision suggérée par les règles, un seul run par condition, CPU seul.\n')

la = pd.read_csv(R / "llm_analyse.csv")
display(la)
print("Décisions des règles (lignes) contre LLM (colonnes), mêmes transactions :")
display(pd.crosstab(llm["decision_regles"], llm["decision"]))
diff = llm[llm["decision"] != llm["decision_regles"]]
print(f"Décisions où le LLM diffère des règles : {len(diff)}")
if len(diff):
    inf3 = infos([diff.index[0]])
    detail(diff.index[0], inf3)

print("\n**Résultat.** Le LLM répond « vérifier » pour 100 % des transactions, avec ou sans la décision suggérée : il égale « tout vérifier » et ne bat pas les règles. Latence d'environ 21 s par transaction sur CPU (2 194 s et 2 052 s pour 100 appels), soit environ 21 h pour toute la zone grise du test. Ses justifications ne s'appuient pas sur les coûts. Un seul modèle de 3 milliards de paramètres, un seul prompt, 21 fraudes : résultat exploratoire, à ne pas généraliser. Son intérêt possible est l'**explication** en langage naturel, pas la décision.\n")

print('\n## 7. Ce que le graphe apporte (ablation à protocole identique)\n')

display(pd.read_csv(R / "ablation_meme_protocole.csv"))

print("\nPris seul, le graphe est faible (PR-AUC 0,090) ; combiné au comportement, la fusion passe de 0,469 à 0,610 en PR-AUC sur le test. Ce gain vient de comptages liés à l'ancienneté des comptes (donc possiblement de la dérive), pas d'un effet de réseau : le graphe de PaySim est un ensemble d'étoiles (PageRank équivaut au degré entrant, Louvain redonne les composantes connexes).\n")

print("\n## 8. Limites\n\n- PaySim est un jeu simulé : l'heure du jour et les soldes rendent la fraude plus facile à détecter.\n- Dérive : le taux de fraude passe de 0,21 % (train) à 3,67 % (test) ; les seuils et l'arbre de l'arbitre, appris sur la validation, s'y adaptent mal.\n- Le coût d'une revue humaine (0,5) est une hypothèse du projet, et la revue est supposée correcte.\n- Les « outils » de l'arbitre sont des tables précalculées sur le passé, injectées dans le contexte : le LLM ne choisit pas l'outil à appeler.\n- Évaluation du LLM exploratoire (un modèle, un prompt, 100 transactions, un run).\n")