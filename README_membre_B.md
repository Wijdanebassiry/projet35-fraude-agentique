# Projet 35 : détection de fraude transactionnelle multi-signaux (membre B)

Partie « système » : features de graphe côté destinataire, `score_graphe`, arbitre à règles et workflow LangGraph.
Le contrat avec le membre A est dans `docs/contrat_interface.md`. Le journal de bord est `docs/journal_B.md`.

## Arborescence

```
projet35-fraude-agentique/
├── README_membre_B.md
├── requirements.txt
├── .gitignore
├── .gitattributes                         (fichiers .parquet gérés par Git LFS)
├── .env.example
├── data/
│   ├── paysim_split.parquet               fourni par A (Git LFS)
│   ├── behavior_scores.parquet            fourni par A (Git LFS)
│   ├── risque_calibre.parquet             fourni par A, version 2 (Git LFS)
│   ├── decisions_arbitre.parquet          journal de l'arbitre (script 80, non versionné)
│   ├── seuils.json                        fourni par A (coûts et seuils)
│   ├── graph_features_base.parquet        généré par le script 10 (non versionné)
│   └── graph_features.parquet             LIVRABLE B, généré par le script 20 (non versionné)
├── docs/
│   ├── contrat_interface.md
│   ├── journal_B.md
│   ├── workflow_langgraph.mmd             schéma du workflow (Mermaid)
│   └── logs/                              sorties des scripts (UTF-8)
├── results/
│   ├── ablation.csv, baseline.csv,
│   │   derive.csv, selection_modele.csv,
│   │   zones.csv                          fournis par A
│   ├── ablation_meme_protocole.csv        généré par le script 60
│   ├── arbitre_regles_metriques.csv       généré par le script 80
│   └── cout_global.csv                    généré par le script 95
├── exploration.ipynb                      notebook du membre A
└── scripts/
    ├── 10_features_destinataire.py
    ├── 20_score_graphe_oof.py
    ├── 30_diagnostic_signal.py
    ├── 40_verifier_livrable.py
    ├── 50_structure_graphe.py
    ├── 60_ablation_meme_protocole.py
    ├── 70_verifier_risque.py
    ├── 80_arbitre_regles.py
    ├── arbitre_lib.py                     brique commune de l'arbitre
    ├── 90_workflow_langgraph.py
    └── 95_cout_global.py
```

## Récupérer les données (Git LFS)

Les fichiers `.parquet` du dépôt sont stockés avec Git LFS : un clone sans LFS ne contient que de petits fichiers « pointeurs » de quelques centaines d'octets.

```powershell
git lfs install
git pull
git lfs pull
```

## Exécution (depuis la racine du projet)

```powershell
pip install -r requirements.txt
python scripts/10_features_destinataire.py          # features sans fuite + contrôle anti-fuite
python scripts/20_score_graphe_oof.py               # score_graphe out-of-fold + métriques
python scripts/30_diagnostic_signal.py --ablation   # diagnostic du signal
python scripts/40_verifier_livrable.py              # conformité du livrable avec le contrat
python scripts/50_structure_graphe.py               # structure du graphe (composantes, PageRank, Louvain)
python scripts/60_ablation_meme_protocole.py        # ablation à protocole identique
python scripts/70_verifier_risque.py                # conformité de risque_calibre.parquet
python scripts/80_arbitre_regles.py                 # arbitre à règles + journal de la zone grise
python scripts/90_workflow_langgraph.py             # workflow LangGraph (--llm faux : test de plomberie uniquement)
python scripts/95_cout_global.py                    # coût global sur tout le test
```

## Règles anti-fuite appliquées
- Ordre de référence : (`step`, `transaction_id`) ; pour une transaction t, seules les lignes strictement avant t sont utilisées.
- Les labels (`isFraud`) ne sont utilisés qu'avec 24 steps de retard.
- Sur le train, `score_graphe` est out-of-fold (5 blocs contigus de 100 steps).
- Le script 10 recalcule 150 lignes « à la main » et s'arrête si un écart apparaît.
- L'arbitre et le workflow ne lisent jamais `isFraud` : les labels ne servent qu'à l'évaluation.

## Résultats de `score_graphe` seul (exécutés le 22/11/2026, Python 3.14)

| Découpage | PR-AUC | Taux de fraude | Rappel à FPR 1 % |
|---|---|---|---|
| Train (out-of-fold) | 0,005 | 0,0021 | 0,009 |
| Val | 0,030 | 0,0130 | 0,005 |
| Test | 0,065 | 0,0367 | 0,007 |

Pris seul, le graphe est faible. Son apport en combinaison avec le comportement est mesuré à protocole identique dans `results/ablation_meme_protocole.csv` (script 60) : comportement seul 0,469 de PR-AUC en test, fusion 0,610 ; voir `docs/journal_B.md`, section 4.5.

## Arbitre et coût global (version 2 de `risque_calibre.parquet`)

Zones du test (seuils de `data/seuils.json`) : autoriser 39 475 (291 fraudes), zone grise 3 561 (810 fraudes), bloquer 514 (499 fraudes). Coût = 20 × fraudes autorisées à tort + 1 × légitimes bloquées + 0,5 × revues (0,5 est une hypothèse à confirmer).

| Politique sur la zone grise | Coût en zone grise | Coût global sur le test |
|---|---|---|
| Tout vérifier | 1 780,5 | 7 615,5 |
| Tout bloquer | 2 751,0 | 8 586,0 |
| Arbitre à règles | 3 728,0 | 9 563,0 |

L'arbitre à règles améliore la PR-AUC en zone grise (0,363 → 0,420) mais n'est pas rentable : il autorise 965 transactions dont 124 fraudes, car l'arbre est appris sur la validation et se dégrade sous dérive. Les 291 fraudes autorisées en zone claire (coût 5 820) dominent le coût global et ne dépendent pas de l'arbitre. Détails : `docs/journal_B.md`, sections 4.6 à 4.9.

## Limites connues
- Sur PaySim, le graphe est un ensemble d'étoiles (script 50) : PageRank et Louvain n'apportent rien de plus que le degré entrant.
- Les taux de fraude diffèrent fortement entre train, val et test (dérive) : comparer les métriques à la prévalence.
- Les labels « connus avec retard » de val et test proviennent d'autres lignes de val et test (cohérent avec le contrat, à mentionner dans le rapport).
- Variables propres à la simulation PaySim : l'heure du jour (le trafic légitime suit un cycle jour/nuit alors que la fraude non) et les soldes rendent la fraude plus facile à détecter ; elles doivent être traitées en ablation.
- L'arbitre à règles est sensible à la dérive et à la version du risque calibré : avec la version 1 il battait « tout vérifier », avec la version 2 il perd (journal, section 4.9).

## Workflow agentique (script 90)
Agents comportemental et graphe en parallèle, évaluateur de risque (risque calibré du membre A), routage zone claire / zone grise, arbitre (règles + outils, LLM optionnel, repli sur les règles si la réponse est invalide), journal. Les outils sont des tables calculées sur le passé dont les résultats sont injectés dans le contexte. Le vrai LLM (Ollama) n'est pas encore évalué ; le faux LLM ne sert qu'à tester la plomberie.

## À venir
Vrai LLM sur un échantillon de la zone grise (comparé aux règles et à « tout vérifier » sur les mêmes transactions), variante de l'arbitre avec seuil d'autorisation dérivé des coûts, tableau de bord Streamlit ou notebook de démonstration.
Neo4j reste optionnel : garder le fichier `docker-compose.yml` local s'il est récupéré, sans mot de passe en clair.