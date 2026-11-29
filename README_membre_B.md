# Projet 35 : détection de fraude transactionnelle multi-signaux (membre B)

Partie « système » : features de graphe côté destinataire, `score_graphe`, puis workflow agentique (arbitre).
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
│   ├── risque_calibre.parquet             fourni par A (Git LFS)
│   ├── seuils.json                        fourni par A (coûts et seuils)
│   ├── graph_features_base.parquet        généré par le script 10 (non versionné)
│   └── graph_features.parquet             LIVRABLE B, généré par le script 20 (non versionné)
├── docs/
│   ├── contrat_interface.md
│   ├── journal_B.md
│   └── logs/                              sorties des scripts (UTF-8)
├── results/
│   ├── ablation.csv, derive.csv           fournis par A
│   └── ablation_meme_protocole.csv        généré par le script 60
├── exploration.ipynb                      notebook du membre A
└── scripts/
    ├── 10_features_destinataire.py
    ├── 20_score_graphe_oof.py
    ├── 30_diagnostic_signal.py
    ├── 40_verifier_livrable.py
    ├── 50_structure_graphe.py
    └── 60_ablation_meme_protocole.py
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
```

## Règles anti-fuite appliquées
- Ordre de référence : (`step`, `transaction_id`) ; pour une transaction t, seules les lignes strictement avant t sont utilisées.
- Les labels (`isFraud`) ne sont utilisés qu'avec 24 steps de retard.
- Sur le train, `score_graphe` est out-of-fold (5 blocs contigus de 100 steps).
- Le script 10 recalcule 150 lignes « à la main » et s'arrête si un écart apparaît.

## Résultats de `score_graphe` seul (exécutés le 22/11/2026, Python 3.14)

| Découpage | PR-AUC | Taux de fraude | Rappel à FPR 1 % |
|---|---|---|---|
| Train (out-of-fold) | 0,005 | 0,0021 | 0,009 |
| Val | 0,030 | 0,0130 | 0,005 |
| Test | 0,065 | 0,0367 | 0,007 |

Pris seul, le graphe est faible. Son apport en combinaison avec le comportement est mesuré à protocole identique dans `results/ablation_meme_protocole.csv` (script 60) : voir `docs/journal_B.md`, section 4.5.

## Limites connues
- Sur PaySim, le graphe est un ensemble d'étoiles (script 50) : PageRank et Louvain n'apportent rien de plus que le degré entrant.
- Les taux de fraude diffèrent fortement entre train, val et test (dérive) : comparer les métriques à la prévalence.
- Les labels « connus avec retard » de val et test proviennent d'autres lignes de val et test (cohérent avec le contrat, à mentionner dans le rapport).
- Variables propres à la simulation PaySim : l'heure du jour (le trafic légitime suit un cycle jour/nuit alors que la fraude non) et les soldes rendent la fraude plus facile à détecter ; elles doivent être traitées en ablation.

## À venir (S5 à S7)
Workflow LangGraph (agents en parallèle, évaluateur, arbitre avec outils et LLM en zone grise), tableau de bord Streamlit.
Neo4j reste optionnel : garder le fichier `docker-compose.yml` local s'il est récupéré, sans mot de passe en clair.