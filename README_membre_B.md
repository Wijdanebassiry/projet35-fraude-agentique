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
│   │   seuil_bas.csv, zones.csv           fournis par A
│   ├── ablation_meme_protocole.csv        généré par le script 60
│   ├── arbitre_regles_metriques.csv       généré par le script 80
│   ├── cout_global.csv                    généré par le script 95
│   ├── llm_analyse.csv                    généré par le script 100
│   ├── dashboard_fraude.html              tableau de bord autonome, généré par le script 110
│   └── demo_couts.png                     graphique de la démonstration
├── demo_membre_B.py                       démonstration en console (lit les résultats)
├── demo_membre_B.ipynb                    même démonstration en notebook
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
    ├── 95_cout_global.py
    ├── 100_analyse_llm.py                 compare LLM, règles, « tout vérifier »
    └── 110_dashboard_html.py              tableau de bord HTML autonome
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
python scripts/90_workflow_langgraph.py --llm ollama --n 100 --sortie data/decisions_llm.parquet   # demande Ollama et qwen2.5:3b
python scripts/100_analyse_llm.py data/decisions_llm.parquet --nom llm_avec_suggestion
python scripts/110_dashboard_html.py                # tableau de bord : ouvrir ensuite results/dashboard_fraude.html
python demo_membre_B.py                             # démonstration en console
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

## Arbitre et coût global (seuils dérivés des coûts)

Seuils de `data/seuils.json` : seuil_bas = c_rev / c_FN = 0,025, seuil_haut = 0,5 (c_FP = 1, c_FN = 20, c_rev = 0,5, hypothèse confirmée). Zones du test : autoriser 39 456 (289 fraudes), zone grise 3 580 (812 fraudes), bloquer 514 (499 fraudes). Coût = 20 × fraudes autorisées à tort + 1 × légitimes bloquées + 0,5 × revues.

| Politique sur la zone grise | Coût en zone grise | Coût global sur le test |
|---|---|---|
| Tout vérifier | 1 790,0 | 7 585,0 |
| Tout bloquer | 2 768,0 | 8 563,0 |
| Arbitre à règles | 1 740,0 | 7 535,0 |

L'arbitre à règles classe mieux la zone grise (PR-AUC 0,363 → 0,420) mais n'autorise rien : il se contente de bloquer directement 172 transactions (79 % de fraudes), pour un gain de 0,7 % du coût global. Les 289 fraudes autorisées en zone claire (coût 5 780) dominent le coût et ne dépendent pas de l'arbitre. Avec le seuil précédent (0,0476) l'arbitre perdait de l'argent : sensibilité à la dérive et à la version du risque calibré, voir `docs/journal_B.md`, sections 4.6 à 4.9.

## Limites connues
- Sur PaySim, le graphe est un ensemble d'étoiles (script 50) : PageRank et Louvain n'apportent rien de plus que le degré entrant.
- Les taux de fraude diffèrent fortement entre train, val et test (dérive) : comparer les métriques à la prévalence.
- Les labels « connus avec retard » de val et test proviennent d'autres lignes de val et test (cohérent avec le contrat, à mentionner dans le rapport).
- Variables propres à la simulation PaySim : l'heure du jour (le trafic légitime suit un cycle jour/nuit alors que la fraude non) et les soldes rendent la fraude plus facile à détecter ; elles doivent être traitées en ablation.
- L'arbitre à règles est sensible à la dérive, à la version du risque calibré et au seuil : son résultat a changé avec chaque version (journal, section 4.9). Avec les seuils dérivés des coûts, son gain est très faible.

## Workflow agentique (script 90)
Analyses comportementale et graphe en parallèle, évaluateur de risque (risque calibré du membre A), routage zone claire / zone grise, arbitre (règles + outils, LLM optionnel, repli sur les règles si la réponse est invalide), journal. Les outils sont des tables calculées sur le passé dont les résultats sont injectés dans le contexte. Le vrai LLM (Ollama, qwen2.5:3b) a été évalué sur 100 transactions de la zone grise, avec et sans la décision suggérée par les règles : il répond « vérifier » 100 fois sur 100 (coût 50,0, comme « tout vérifier », contre 49,0 pour les règles), à environ 21 s par transaction sur CPU. Résultat exploratoire négatif, détaillé dans `docs/journal_B.md`, section 4.10. Le faux LLM sert à tester la plomberie, et le repli sur les règles est validé.

## Démonstration
- **Tableau de bord visuel** : `python scripts/110_dashboard_html.py`, puis ouvrir `results/dashboard_fraude.html` dans un navigateur (fichier autonome, sans installation, fonctionne hors connexion). Onglets : vue d'ensemble, alertes et décisions (détail d'une décision), coûts, essai du LLM, apport du graphe.
- **Démonstration en console ou notebook** : `python demo_membre_B.py` ou `demo_membre_B.ipynb`.
Ces outils affichent des résultats déjà calculés ; les labels n'apparaissent qu'en « mode évaluation ».

## À venir
Tableau final de résultats avec le membre A, rapport, relecture croisée.
Neo4j reste optionnel : garder le fichier `docker-compose.yml` local s'il est récupéré, sans mot de passe en clair.
