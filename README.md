# Projet 35 : détection de fraude transactionnelle multi-signaux (workflow agentique à faible autonomie)

Master 2 AI Systems Engineering. Un workflow où deux composants d'analyse Python (comportement du client et structure du réseau de transactions) examinent la même transaction en parallèle, un évaluateur fusionne et calibre leurs signaux, puis un arbitre choisit l'action : **autoriser**, **vérifier** (revue / OTP) ou **bloquer**. Les cas clairs sont décidés par des seuils de coût ; seule la « zone grise » passe par l'arbitre (règles, éventuellement LLM).

Tout fonctionne **en local et gratuitement** : aucune clé d'API n'est nécessaire (le LLM testé est `qwen2.5:3b` via Ollama, optionnel).

## Question de recherche

Sur PaySim, dans quelle mesure l'ajout d'un signal de graphe au signal comportemental améliore-t-il la détection de fraude ? L'arbitrage des cas incertains réduit-il le coût par rapport aux politiques « tout vérifier » et « tout bloquer », malgré la dérive temporelle ? Le LLM fait-il mieux que les règles sur l'échantillon testé ?
Détail des hypothèses et réponses : [`docs/question_de_recherche.md`](docs/question_de_recherche.md).

## Résultats principaux (test, steps > 600)

| Modèle / politique | PR-AUC | Rappel à FPR 1 % | Coût global |
|---|---:|---:|---:|
| Comportement seul (ablation à protocole identique) | 0,469 | 0,374 | n.a. |
| Graphe seul | 0,090 | 0,007 | n.a. |
| Fusion comportement + graphe (ablation) | 0,610 | 0,482 | n.a. |
| Fusion finale A + arbitre à règles (c_revue = 0,5) | 0,626* | 0,501* | **7 535** |
| Fusion A + LLM (100 transactions, sans outils) | 0,626* | 0,501* | n.a. (50 sur l'échantillon) |
| Fusion A + LLM avec outils MCP — protocole H3 (100 transactions) | 0,626* | 0,501* | n.a. (50,0 contre 49,0 pour les règles ; écart +1,0, IC 95 % [0,0 ; 2,0]) |
| « Tout vérifier » / « tout bloquer » | | | 7 585 / 8 563 |

*Métriques du score de fusion, qui ne change pas avec la décision de l'arbitre.

- La fusion améliore nettement la détection ; le graphe seul est faible (PaySim a un graphe en étoiles, sans réseau de collecteurs).
- Le gain de l'arbitre est faible face à « tout vérifier » (−0,7 %, de 0,1 % à 1,5 % selon le coût de revue) et d'environ 12 % face à « tout bloquer ». L'essentiel du coût (289 fraudes autorisées en zone claire, 5 780) échappe à l'arbitre.
- Le LLM (un modèle de 3 milliards de paramètres, 100 transactions) répond « vérifier » dans 100 % des cas : résultat exploratoire, pas meilleur que les règles. Avec une boucle d'outils MCP et le contrôle assoupli (protocole H3, 100 transactions), il diverge 2 fois (bloquer → vérifier) et coûte +1,0 : H3 n'est pas soutenue.
- Le planificateur (un appel LLM par transaction, plan JSON validé par Pydantic, exécution par l'hôte via MCP) produit 20/20 plans valides sur 20 transactions ; il planifie des outils, pas des décisions.
- Le seuil bas 0,025 (c_revue / c_FN) a été adopté après observation de la fragilité de l'ancien seuil sous dérive ; voir le rapport.

Tableau complet : [`docs/tableau_final.md`](docs/tableau_final.md) · sensibilité à c_FN : [`docs/sensibilite_c_FN.md`](docs/sensibilite_c_FN.md).

## Composants agentiques (état réel)

| Composant | Fichier | Ce qu'il fait | Mesure disponible |
|---|---|---|---|
| Serveur MCP | `scripts/serveur_fraude.py` | 4 Tools en lecture seule (`historique_emetteur`, `voisinage_destinataire`, `fraudes_connues_destinataire`, `risque_calibre`), 2 Resources (`fraude://seuils.json`, `fraude://transaction/{transaction_id}/risque`), 1 Prompt (`expliquer`) ; transport stdio | `scripts/test_serveur_mcp.py` |
| Client MCP | `scripts/client_mcp.py` | Découverte des outils (`tools/list`) et appels (`tools/call`) pour l'orchestrateur | `results/traces_mcp.jsonl` |
| Boucle d'outils du LLM | `scripts/arbitre_agentique.py` | Le LLM choisit d'appeler les outils ; `max_turns = 4`, une relance, repli sur les règles | 18 tests (`test_arbitre_agentique.py`) ; journal 4.12 |
| Garde-fou assoupli | `scripts/llm_guardrails.py` (`controler_decision`) | Accepte une décision du LLM si l'écart de coût espéré avec les règles est ≤ 0,5 et si le sens des seuils est respecté ; champ `ecart_regles` | journal 4.13 |
| Planificateur | `scripts/planificateur.py` | Un appel LLM produit un plan JSON `{step, description, tool, args}`, validé par Pydantic ; une relance ; exécution par l'hôte via MCP | 20/20 plans valides, 6 séquences d'outils distinctes (journal 4.14) ; non branché dans le workflow |
| Topologie superviseur | `scripts/superviseur.py` | Deux agents LLM spécialisés (prompt, outil et contexte propres) ; l'arbitre joue le superviseur et reçoit les deux avis | 13 tests (`test_superviseur.py`) ; 30/30 réponses valides, 0 repli (journal 4.15) |

## Résultats des essais agentiques (qwen2.5:3b, CPU, un run par essai)

| Essai | Transactions | Réponses valides | Replis | Coût LLM / règles | Latence moyenne |
|---|---:|---:|---:|---:|---:|
| LLM sans outils (journal 4.10) | 100 | 100 | 0 | 50,0 / 49,0 | 21 s |
| LLM avec outils, contrôle strict (4.12, essai C) | 30 | 30 | 0 | 14,5 / 14,5 | 53 s |
| Protocole H3 : LLM + outils MCP, contrôle assoupli (4.13) | 100 | 97 | 3 | 50,0 / 49,0 (écart +1,0, IC 95 % [0,0 ; 2,0]) | 61,8 s |
| Planificateur (4.14) | 20 | 20 plans valides | 0 relance | pas de décision, plan seul | 22,7 s |
| Topologie superviseur (4.15) | 30 | 30 (agents et superviseur) | 0 | 15,0 / 14,5 (écart +0,5) | 65,0 s |

Lecture : dans les 100 transactions de la zone grise, les règles n'autorisent aucune transaction (98 vérifiées, 2 bloquées). Le coût de l'échantillon est donc presque uniquement du coût de revue : le LLM ne peut pas gagner, seulement égaler (« tout vérifier ») ou perdre. H3 n'est pas soutenue.

## Documents à lire

| Document | Contenu |
|---|---|
| [`docs/rapport_A.md`](docs/rapport_A.md) | Partie A : méthode ML, calibration, SHAP, dérive |
| [`docs/rapport_B.md`](docs/rapport_B.md) | Partie B : architecture, graphe, LangGraph, arbitre, LLM, limites |
| [`docs/journal_A.md`](docs/journal_A.md), [`docs/journal_B.md`](docs/journal_B.md) | Journaux de bord détaillés (chiffres, décisions, vérifications) |
| [`docs/contrat_interface.md`](docs/contrat_interface.md) | Contrat de données entre les deux parties |
| [`docs/workflow_langgraph.mmd`](docs/workflow_langgraph.mmd) | Schéma du workflow (Mermaid) |
| [`docs/protocole_H3.md`](docs/protocole_H3.md) | Protocole fixé avant les runs pour tester H3 (LLM + outils MCP) |
| [`docs/question_de_recherche.md`](docs/question_de_recherche.md) | Hypothèses H1 à H3 et réponses |
| [`docs/tableau_final.md`](docs/tableau_final.md), [`docs/sensibilite_c_FN.md`](docs/sensibilite_c_FN.md) | Tableau final et sensibilité au coût d'une fraude manquée |
| [`docs/grille_justifications.md`](docs/grille_justifications.md) | Grille humaine pour noter les justifications du LLM |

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

## Données

Les fichiers `.parquet` du dépôt sont des pointeurs Git LFS de quelques octets. Après un clone, `git lfs pull` les récupère ; si ce n'est pas possible (LFS indisponible, quota dépassé), le dossier `data.zip` est disponible sur Google Drive :

**https://drive.google.com/drive/folders/19sp0_wcm8fQNg01Q44gW4xSQbFrmh6QV?usp=sharing**

Télécharger `data.zip`, le décompresser, puis copier les fichiers `.parquet`, `seuils.json` et `risque_calibre.parquet` dans `data/` à la racine du projet. Les scripts se lancent ensuite normalement. `data.zip` ne doit pas être commité (il n'est pas suivi par Git).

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

Contrôles et essais agentiques (sans Ollama pour les tests) :

```powershell
python scripts/test_serveur_mcp.py           # serveur MCP : outils, ressources, prompt
python scripts/test_planificateur.py         # 17 tests du planificateur
python -m pytest scripts/test_arbitre_agentique.py   # 18 tests de la boucle d'outils
python scripts/90_workflow_langgraph.py --llm ollama_outils --n 30 --sans-suggestion --trace-jsonl results/traces_outils_v2.jsonl --sortie data/decisions_outils_v2.parquet
python scripts/150_essai_planificateur.py --n 20 --sans-suggestion   # environ 8 min (Ollama doit tourner)
python scripts/test_superviseur.py           # 13 tests de la topologie superviseur
python scripts/170_topologie_superviseur.py --n 30 --sans-suggestion   # topologie superviseur, environ 33 min (Ollama doit tourner)
python scripts/165_courbe_tokens.py results/traces_protocole_H3_llm.jsonl   # courbe des jetons par tour
python scripts/90_workflow_langgraph.py --llm ollama_outils --n 100 --sans-suggestion --sortie data/decisions_protocole_H3_llm.parquet --trace-jsonl results/traces_protocole_H3_llm.jsonl   # protocole H3, environ 1 h 45
python scripts/140_analyse_protocole_h3.py   # comparaison LLM / règles, bootstrap par blocs
python scripts/test_plan_agents.py           # 19 tests du superviseur planificateur, sans Ollama
python scripts/190_workflow_planifie.py --llm faux --n 20   # plomberie, sans Ollama
python scripts/190_workflow_planifie.py --n 30              # Ollama, environ 67 min
```

Scripts facultatifs : `30_diagnostic_signal.py --ablation` (diagnostic du signal), `50_structure_graphe.py` (structure du graphe, demande `pip install igraph`).

**LLM (facultatif).** Pour relancer l'essai avec un vrai LLM : installer [Ollama](https://ollama.com), puis `ollama pull qwen2.5:3b` et `python scripts/90_workflow_langgraph.py --llm ollama` (environ 21 s par transaction sur CPU). Le client LLM est interchangeable (`--llm aucun | faux | faux_invalide | ollama | ollama_outils`). Mode agentique (le LLM choisit d'appeler les quatre outils du serveur MCP, boucle bornée, une relance, repli sur les règles) : `python scripts/90_workflow_langgraph.py --llm ollama_outils --n 30 --sans-suggestion` (environ 53 s par transaction sur CPU).

**Régénérer le split et les scores de A (très facultatif).** Le notebook `exploration.ipynb` part du fichier PaySim d'origine (`PS_20174392719_1491204439457_log.csv`, à télécharger sur Kaggle et à placer dans `data/` ; ignoré par Git). Il a besoin de `data/graph_features.parquet` (étape ci-dessus). Les scripts de B n'en ont pas besoin : ils partent des fichiers fournis.

## Arborescence

```
├── README.md
├── requirements.txt, .gitattributes, .gitignore, .env.example
├── app_streamlit.py                 tableau de bord Streamlit
├── demo_membre_B.py / .ipynb        démonstration (console / notebook)
├── exploration.ipynb                notebook du membre A (EDA, modèles, calibration, SHAP, dérive)
├── data/                            parquet (Git LFS), seuils.json
├── docs/                            rapports, journaux, contrat, question de recherche, protocole_H3.md, logs/
├── results/                         tableaux CSV, traces JSONL, graphiques, dashboard_fraude.html
└── scripts/                         scripts 10 à 170 du membre B (+ 160 : bootstrap des coûts du membre A) (dont superviseur, serveur MCP, planificateur, courbe des jetons, tests)
```

## Limites principales

- PaySim est un jeu simulé : l'heure du jour et les soldes rendent la fraude plus facile à détecter ; les soldes sont exclus du modèle principal.
- Le graphe de PaySim est un ensemble d'étoiles indépendantes : PageRank et Louvain n'apportent rien par rapport au degré entrant.
- Neo4j / GDS n'ont pas été utilisés (plan B prévu : pandas, numpy, igraph) ; l'arbitre n'a donc pas de requêtes Cypher.
- Le taux de fraude évolue fortement entre train, validation et test (dérive) ; la calibration en zone « autoriser » n'y résiste pas complètement.
- L'évaluation du LLM est exploratoire (un modèle, un run par essai : 100 transactions sans outils, 30 avec outils, puis protocole H3 sur 100 transactions avec outils MCP et contrôle assoupli ; le planificateur sur 20 transactions ; la topologie superviseur sur 30 transactions).
- Le tableau de bord et la démonstration affichent des résultats déjà calculés ; ils ne traitent pas de transactions en direct.

Détail complet dans `docs/rapport_B.md`, section 9.

# Audit des justifications et traces

Le workflow écrit aussi une trace JSONL (une ligne par transaction) dans
`results/traces_workflow.jsonl`. Pour choisir un autre chemin :

```bash
python scripts/90_workflow_langgraph.py --llm faux --n 10 --sortie results/plomberie.parquet --trace-jsonl results/plomberie.jsonl
```

En mode `ollama_outils`, la trace contient aussi les outils appelés par le LLM (`outils_appeles`, `llm_outils_json`), le nombre de tours et la relance.

Le contrôle de cohérence (`controler_decision`) rejette une décision LLM absurde :
il accepte une décision dont l'écart de coût espéré avec les règles ne dépasse pas 0,5
et qui respecte le sens des seuils ; le comportement de repli reste déterministe.
Le champ `ecart_regles` est ajouté au journal et à la trace JSONL.
La grille humaine des justifications et son mode d'emploi se trouvent dans
`docs/grille_justifications.md`. Pour préparer le CSV à noter, fournir deux
journaux sans labels contenant les mêmes transactions :

```bash
python scripts/130_eval_justifications.py data/decisions_arbitre.parquet data/decisions_llm.parquet
```

La grille évalue les explications, pas la performance de détection.