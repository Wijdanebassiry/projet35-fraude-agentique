# Projet 35 : détection de fraude transactionnelle multi-signaux (IA agentique)

Master 2 AI Systems Engineering. Un système où deux agents d'analyse (comportement du client et structure du réseau de transactions) examinent la même transaction, un évaluateur fusionne et calibre leurs signaux, puis un arbitre choisit l'action : **autoriser**, **vérifier** (revue / OTP) ou **bloquer**. Les cas clairs sont décidés par des seuils de coût ; seule la « zone grise » passe par l'arbitre (règles, éventuellement LLM).

Tout fonctionne **en local et gratuitement** : aucune clé d'API n'est nécessaire (le LLM testé est `qwen2.5:3b` via Ollama, optionnel).

## Question de recherche

Sur PaySim, dans quelle mesure l'ajout d'un signal de graphe au signal comportemental améliore-t-il la détection de fraude ? L'arbitrage des cas incertains réduit-il le coût par rapport aux politiques « tout vérifier » et « tout bloquer », malgré la dérive temporelle ? Le LLM fait-il mieux que les règles sur l'échantillon testé ?
Détail des hypothèses et réponses : [`docs/question_de_recherche.md`](docs/question_de_recherche.md).

## Résultats principaux (test, steps > 600)

| Modèle / politique | PR-AUC | Rappel à FPR 1 % | Coût global |
|---|---:|---:|---:|
| Comportement seul (ablation à protocole identique) | 0,469 | 0,374 | n.a. |
| Graphe seul | 0,090 | 0,007 | n.a. |
| Fusion comportement + graphe | 0,610 | 0,482 | n.a. |
| Arbitre à règles (c_revue = 0,5) | | | **7 535** |
| « Tout vérifier » / « tout bloquer » | | | 7 585 / 8 563 |

- La fusion améliore nettement la détection ; le graphe seul est faible (PaySim a un graphe en étoiles, sans réseau de collecteurs).
- Le gain de l'arbitre est faible face à « tout vérifier » (−0,7 %, de 0,1 % à 1,5 % selon le coût de revue) et d'environ 12 % face à « tout bloquer ». L'essentiel du coût (289 fraudes autorisées en zone claire, 5 780) échappe à l'arbitre.
- Le LLM (un modèle de 3 milliards de paramètres, un prompt, 100 transactions) répond « vérifier » dans 100 % des cas : résultat exploratoire, pas meilleur que les règles.
- Le seuil bas 0,025 (c_revue / c_FN) a été adopté après observation de la fragilité de l'ancien seuil sous dérive ; voir le rapport.

Tableau complet : [`docs/tableau_final.md`](docs/tableau_final.md) · sensibilité à c_FN : [`docs/sensibilite_c_FN.md`](docs/sensibilite_c_FN.md).

## Documents à lire

| Document | Contenu |
|---|---|
| [`docs/rapport_A.md`](docs/rapport_A.md) | Partie A : méthode ML, calibration, SHAP, dérive |
| [`docs/rapport_B.md`](docs/rapport_B.md) | Partie B : architecture, graphe, LangGraph, arbitre, LLM, limites |
| [`docs/journal_A.md`](docs/journal_A.md), [`docs/journal_B.md`](docs/journal_B.md) | Journaux de bord détaillés (chiffres, décisions, vérifications) |
| [`docs/contrat_interface.md`](docs/contrat_interface.md) | Contrat de données entre les deux parties |
| [`docs/workflow_langgraph.mmd`](docs/workflow_langgraph.mmd) | Schéma du workflow (Mermaid) |

## Répartition

- **Membre A (modèle)** : agent comportemental, évaluateur de risque (fusion, calibration isotonique, SHAP), seuils de coût, ablation, dérive. Notebook : `exploration.ipynb`.
- **Membre B (système)** : features et score de graphe, arbitre, workflow LangGraph, appel du LLM, journal des décisions, tableaux de bord. Scripts : `scripts/`.

## Installation

Prérequis : Python 3 (scripts testés avec Python 3.14 sous Windows), Git et **Git LFS**.

```powershell
git clone https://github.com/Wijdanebassiry/projet35-fraude-agentique
cd projet35-fraude-agentique
git lfs install
git lfs pull
pip install -r requirements.txt
```

Vérification : un fichier `.parquet` récupéré correctement pèse plusieurs Mo (`data/paysim_split.parquet` : environ 126 Mo). S'il ne fait que quelques centaines d'octets, c'est un simple pointeur : relancer `git lfs pull`.

## Voir les résultats sans rien recalculer

Les résultats déjà calculés sont dans `results/` et `data/`.

```powershell
python demo_membre_B.py                      # démonstration en console
python -m streamlit run app_streamlit.py     # tableau de bord Streamlit (5 onglets)
# ou, sans installation : ouvrir results/dashboard_fraude.html dans un navigateur
```

## Reproduire les résultats

Point de départ : `data/paysim_split.parquet`, `data/behavior_scores.parquet`, `data/risque_calibre.parquet` et `data/seuils.json` sont fournis par A dans le dépôt (Git LFS). Les features de graphe ne sont **pas** versionnées : il faut les régénérer (scripts 10 puis 20), puis lancer le reste dans l'ordre. Depuis la racine du projet :

```powershell
python scripts/10_features_destinataire.py    # features de graphe sans fuite temporelle
python scripts/20_score_graphe_oof.py         # score_graphe -> data/graph_features.parquet
python scripts/40_verifier_livrable.py        # vérifie le contrat avec A
python scripts/60_ablation_meme_protocole.py  # ablation à protocole identique
python scripts/70_verifier_risque.py          # vérifie risque_calibre.parquet
python scripts/80_arbitre_regles.py           # arbitre à règles
python scripts/90_workflow_langgraph.py       # workflow LangGraph (règles seules)
python scripts/95_cout_global.py              # coût global sur tout le test
python scripts/100_analyse_llm.py data/decisions_llm.parquet --nom llm_avec_suggestion
python scripts/110_dashboard_html.py          # tableau de bord HTML autonome
```

Scripts facultatifs : `30_diagnostic_signal.py --ablation` (diagnostic du signal), `50_structure_graphe.py` (structure du graphe, demande `pip install igraph`).

**LLM (facultatif).** Pour relancer l'essai avec un vrai LLM : installer [Ollama](https://ollama.com), puis `ollama pull qwen2.5:3b` et `python scripts/90_workflow_langgraph.py --llm ollama` (environ 21 s par transaction sur CPU). Le client LLM est interchangeable (`--llm aucun | faux | faux_invalide | ollama`).

**Régénérer le split et les scores de A (très facultatif).** Le notebook `exploration.ipynb` part du fichier PaySim d'origine (`PS_20174392719_1491204439457_log.csv`, à télécharger sur Kaggle et à placer dans `data/` ; ignoré par Git). Il a besoin de `data/graph_features.parquet` (étape ci-dessus). Les scripts de B n'en ont pas besoin : ils partent des fichiers fournis.

## Arborescence

```
├── README.md
├── requirements.txt, .gitattributes, .gitignore, .env.example
├── app_streamlit.py                 tableau de bord Streamlit
├── demo_membre_B.py / .ipynb        démonstration (console / notebook)
├── exploration.ipynb                notebook du membre A (EDA, modèles, calibration, SHAP, dérive)
├── data/                            parquet (Git LFS), seuils.json
├── docs/                            rapports, journaux, contrat, question de recherche, logs/
├── results/                         tableaux CSV, graphiques, dashboard_fraude.html
└── scripts/                         scripts 10 à 120 du membre B
```

## Limites principales

- PaySim est un jeu simulé : l'heure du jour et les soldes rendent la fraude plus facile à détecter ; les soldes sont exclus du modèle principal.
- Le graphe de PaySim est un ensemble d'étoiles indépendantes : PageRank et Louvain n'apportent rien par rapport au degré entrant.
- Neo4j / GDS n'ont pas été utilisés (plan B prévu : pandas, numpy, igraph) ; l'arbitre n'a donc pas de requêtes Cypher.
- Le taux de fraude évolue fortement entre train, validation et test (dérive) ; la calibration en zone « autoriser » n'y résiste pas complètement.
- L'évaluation du LLM est exploratoire (un modèle, un prompt, 100 transactions, un run).
- Le tableau de bord et la démonstration affichent des résultats déjà calculés ; ils ne traitent pas de transactions en direct.

Détail complet dans `docs/rapport_B.md`, section 9.