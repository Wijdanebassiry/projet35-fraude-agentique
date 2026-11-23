# Projet 35 : détection de fraude transactionnelle multi-signaux (membre B)

Partie « système » : features de graphe côté destinataire et `score_graphe`.
Le contrat avec le membre A est dans `docs/contrat_interface.md`.

## Arborescence

```
projet35-fraude-agentique/
├── README_membre_B.md
├── requirements.txt
├── .gitignore
├── .env.example
├── data/                                  (non versionné)
│   ├── paysim_split.parquet               fourni par A
│   ├── behavior_scores.parquet            fourni par A
│   ├── graph_features_base.parquet        généré par le script 10
│   └── graph_features.parquet             LIVRABLE B (généré par le script 20)
├── docs/
│   ├── contrat_interface.md
│   └── journal_B.md
└── scripts/
    ├── 10_features_destinataire.py
    ├── 20_score_graphe_oof.py
    └── 30_diagnostic_signal.py
```

## Exécution (depuis la racine du projet, environnement virtuel activé)

```powershell
pip install -r requirements.txt
python scripts/10_features_destinataire.py      # features sans fuite + contrôle anti-fuite
python scripts/20_score_graphe_oof.py           # score_graphe out-of-fold + métriques
python scripts/30_diagnostic_signal.py --ablation   # diagnostic reproductible pour le rapport
```

## Règles anti-fuite appliquées
- Ordre de référence : (`step`, `transaction_id`) ; pour une transaction t, seules les lignes strictement avant t sont utilisées.
- Les labels (`isFraud`) ne sont utilisés qu'avec 24 steps de retard.
- Sur le train, `score_graphe` est out-of-fold (5 blocs contigus de 100 steps).
- Le script 10 recalcule 150 lignes « à la main » et s'arrête si un écart apparaît.

## Résultats
À compléter après exécution (voir `docs/journal_B.md`). Ne rien citer sans l'avoir reproduit.

## Limites connues
- Sur PaySim, la quasi-totalité des émetteurs n'ont qu'une transaction : le graphe est très peu structuré.
- Les taux de fraude diffèrent fortement entre train, val et test (dérive) : comparer les métriques à la prévalence.
- Les labels « connus avec retard » de val et test proviennent d'autres lignes de val et test (cohérent avec le contrat, à mentionner dans le rapport).

## À venir (S5 à S7)
Workflow LangGraph (agents en parallèle, évaluateur, arbitre avec LLM en zone grise), tableau de bord Streamlit.
Neo4j reste optionnel : garder le fichier `docker-compose.yml` local s'il est récupéré, sans mot de passe en clair.
