# Journal de bord, membre B (système : graphe, score_graphe, partie agentique)

Projet 35 : détection de fraude transactionnelle multi-signaux.
Dernière mise à jour : 26/12/2026. Scripts 10 à 50 exécutés les 22 et 23/11/2026 ; script 60 inchangé (il entraîne ses propres modèles) ; scripts 70 à 95 relancés avec les seuils dérivés des coûts (`seuil_bas` = c_rev / c_FN = 0,025, `seuil_haut` = 0,5, clé `c_rev` ajoutée à `seuils.json` par le membre A). `risque_calibre.parquet` (version 2, agent comportemental corrigé par le membre A) n'a pas changé. Le vrai LLM (qwen2.5:3b via Ollama) a été évalué le 07/12/2026 sur 100 transactions de la zone grise (section 4.10). Les sections 4.6 à 4.8 et 4.10 contiennent les chiffres actuels ; les versions précédentes ne figurent qu'en 4.9, pour mémoire. La boucle d'outils du LLM (mode agentique `--llm ollama_outils`) et ses essais figurent en section 4.12. Le serveur MCP, le contrôle de cohérence assoupli et le protocole H3 (run sur 100 transactions, analyse par bootstrap par blocs) figurent en section 4.13. La topologie superviseur (tâche 10) et son essai sur 30 transactions figurent en section 4.15. Le superviseur planificateur (chapitre 5) et son run de 30 transactions figurent en section 4.17.
Ce journal sert de base à la section « architecture, graphe, partie agentique, limites » du rapport.

## 1. Environnement utilisé

| Élément | Valeur |
|---|---|
| Système | Windows (PowerShell et cmd) |
| Python utilisé pour les scripts | 3.14.0 (installation globale, paquets en mode utilisateur) |
| Bibliothèques | pandas 3.0.0, numpy 2.4.0, scipy 1.17.0, scikit-learn 1.8.0, pyarrow 26.0.1, lightgbm 4.7.0, langgraph, igraph (script 50 uniquement) |
| Environnement virtuel `.venv-b` | Python 3.12.7, non utilisé pour ces exécutions |
| Données | `data/paysim_split.parquet` (2 770 409 lignes, 126 171 146 octets), `data/behavior_scores.parquet` et `data/risque_calibre.parquet` (version 2, 124 630 lignes : 81 080 en validation, 43 550 en test), fournis par le membre A |

## 2. Décisions prises

- **Neo4j et Docker mis en pause.** Le téléchargement de l'image (~313 Mo) n'a pas pu aboutir : la connexion plafonnait à environ 17 Ko/s et coupait régulièrement. Les features sont donc calculées en pandas/numpy. Neo4j reste un objectif si l'image peut être récupérée (par exemple via une archive `docker save` du membre A).
- **Décision finale sur Neo4j (10/12/2026) : plan B conservé.** Neo4j, GDS et les requêtes Cypher n'ont pas été utilisés ; le plan de travail prévoyait ce repli (pandas, numpy, igraph) si GDS posait problème. Conséquences : l'arbitre n'a pas de requêtes Cypher, ses outils sont des consultations de tables calculées sur le passé ; PageRank, Louvain et composantes connexes ont été mesurés avec igraph (script 50). À écrire comme limite dans le rapport.
- **Arbitre agentique (11/12/2026).** Le LLM peut choisir d'appeler deux outils (`historique_emetteur`, `voisinage_destinataire`) via l'API `/api/chat` d'Ollama (mode `--llm ollama_outils`). Choix de conception : (1) outils sans paramètre, liés par le code à la transaction en cours (le LLM ne peut lire ni une autre transaction ni le futur) ; (2) outils consultables une seule fois, puis réponse finale imposée au format JSON par un schéma ; (3) plafond de 4 tours (`--max-turns`) ; (4) contrôle de cohérence du membre A (`verifier_coherence`) et une seule relance avec son message d'erreur, puis repli sur les règles. Aucune règle de cohérence ni validation n'est dupliquée dans mon module : elles sont injectées depuis les fichiers du membre A.
- **Serveur MCP (18/12/2026).** Les outils de l'arbitre et les seuils sont exposés par un serveur FastMCP en stdio (`scripts/serveur_fraude.py`, paquet `mcp>=1.30,<2`) : outils `historique_emetteur`, `voisinage_destinataire`, `fraudes_connues_destinataire` et `risque_calibre` (les deux derniers ajoutés le 18/12/2026 pour le planificateur), ressources `fraude://seuils.json` et `fraude://transaction/{id}/risque`, prompt `expliquer`.  Le client (`scripts/client_mcp.py`) lit les schémas depuis `list_tools()` ; `transaction_id` est masqué au LLM et injecté par l'hôte, les arguments fournis par le LLM sont refusés et journalisés. Version du SDK : `mcp>=1.30,<2` (le cours, chap. 4, cite le SDK 2.x ; le code utilise l'API FastMCP 1.x, testée sur Python 3.14, et 2.x n'a pas été validé ici). `pyarrow` est importé en tête pour éviter un blocage sous Windows.
- **Contrôle de cohérence assoupli (18/12/2026).** Nouvelle fonction `controler_decision` dans `scripts/llm_guardrails.py` (l'ancienne `verifier_coherence` reste stricte) : une décision du LLM est acceptée si son coût espéré dépasse `C_regles + c_rev` d'au plus 0,5 (marge d'une revue) et si elle respecte le sens des seuils ; sinon elle est « absurde » et refusée (relance, puis repli). Nouveaux champs au journal : `ecart_regles`, `llm_absurde`, `llm_tokens_json`, `llm_tokens_prompt`, `llm_tokens_sortie`.
- **Protocole H3 (18/12/2026).** Protocole fixé avant le run (`docs/protocole_H3.md`) : 100 transactions de la zone grise du test (`default_rng(0)`), règles seules puis LLM + outils MCP (`qwen2.5:3b`, température 0, `--sans-suggestion`), un seul run ; critère : borne basse de l'IC 95 % de `coût(LLM) − coût(règles)` strictement négative ; bootstrap par blocs de 24 steps (une journée PaySim), 2 000 tirages.
- **Topologie superviseur (tâche 10, 19/12/2026).** `scripts/superviseur.py` : deux agents LLM spécialisés (comportement et graphe), chacun avec son prompt, son outil MCP et un contexte étanche ; l'arbitre joue le superviseur et reçoit les deux avis, le risque calibré, les raisons et la décision des règles (contrôle assoupli, une relance, repli sur les règles). Script d'essai `scripts/170_topologie_superviseur.py`, 13 tests (`scripts/test_superviseur.py`).
- **Calcul vectorisé** (tri par destinataire, sommes cumulées, recherche dans des tableaux triés) plutôt que des boucles : le script 10 s'exécute en quelques secondes sur 2,77 millions de lignes.
- **Ordre de référence** (`step`, `transaction_id`) : pour une transaction t, seules les lignes strictement avant t sont utilisées, y compris à l'intérieur d'un même step.
- **Labels avec retard de 24 steps** pour les features `dest_known_fraud_*`.
- **score_graphe** : LightGBM sur les features de graphe ; sur le train, out-of-fold par 5 blocs contigus de 100 steps (une même rafale de fraude ne se retrouve pas à la fois dans l'entraînement et dans la partie prédite) ; sur val et test, modèle entraîné sur tout le train.
- **PageRank et communautés (Louvain) non ajoutés aux features** : redondants avec le degré entrant, voir section 6 (mesuré).

## 3. Vérifications effectuées

| Vérification | Résultat |
|---|---|
| Contrôle anti-fuite intégré au script 10 (recalcul brut de 150 lignes tirées au hasard) | OK |
| Script 40 : nombre de lignes, `transaction_id` unique, mêmes identifiants que `paysim_split.parquet`, `score_graphe` sans valeur manquante et entre 0 et 1, aucune colonne `isFraud` | Livrable conforme |
| Total des tranches de steps = 2 770 409 transactions et 8 213 fraudes | OK |
| Script 50 : structure du graphe complet (composantes, PageRank, Louvain) | Voir section 6 |
| Script 60 : ablation à protocole identique (comportement, graphe, fusion) | Exécuté, résultats en section 4.5 ; non concerné par la version 2 (aucune lecture de `behavior_scores` ni de `risque_calibre`) |
| Script 70 : conformité de `risque_calibre.parquet` v2 (colonnes, `transaction_id` unique, splits val et test, risque entre 0 et 1, zones) | Conforme ; zones du test 39 456 / 3 580 / 514 et de la validation 76 611 / 4 075 / 394, identiques à `results/zones.csv` du membre A (seuils 0,025 et 0,5) |
| Script 80 : arbitre à règles, journal des décisions de la zone grise du test (3 580 lignes, aucune colonne `isFraud`) | Exécuté, résultats en section 4.6 |
| Script 90 : workflow LangGraph ; zone grise complète en règles seules : décisions, justifications et probabilités identiques au script 80 | Cohérent (vrai), résultats en section 4.7 |
| Script 90 : routage sur 400 transactions du test (372 zone « autoriser », 5 « bloquer », 23 grise) ; faux LLM valide (200 réponses valides sur 200) ; faux LLM invalide (100 replis sur 100, coût identique aux règles) | Fonctionne, voir `docs/logs/sortie_90.txt` |
| Script 95 : coût global sur tout le test (zones claires + zone grise) | Résultats en section 4.8 |
| Script 90 avec le vrai LLM (`--llm ollama`, qwen2.5:3b) sur 100 transactions de la zone grise, avec puis sans la décision suggérée par les règles | 100 appels, 100 réponses valides, 0 repli dans les deux conditions ; voir section 4.10 |
| Script 100 : comparaison du LLM, des règles, de « tout vérifier » et de « tout bloquer » sur les mêmes transactions | Exécuté pour les deux conditions, voir section 4.10 |
| Démonstration `demo_membre_B.py` / `demo_membre_B.ipynb` (lit les résultats déjà calculés, aucun recalcul lourd) | Exécutée, chiffres identiques à ceux du journal ; sortie dans `docs/logs/sortie_demo.txt` |
| Script 110 : tableau de bord HTML autonome `results/dashboard_fraude.html` | Généré et ouvert dans un navigateur : indicateurs, workflow, alertes avec détail, coûts, essai du LLM, apport du graphe |
| `test_outils.py` : le modèle renvoie-t-il un appel d'outil ? | `qwen2.5:3b` renvoie `tool_calls` (`voisinage_destinataire`), 32 s |
| `scripts/test_arbitre_agentique.py` : tests unitaires avec faux LLM (outil puis réponse, relance puis correction, repli après deux incohérences, plafond de tours, réponse invalide, outil inconnu, erreur réseau, outils fermés après consultation, schéma de réponse imposé) | 10 tests dans la première version (18 aujourd'hui, voir ci-dessous), exécutés avec le contrôle de cohérence du membre A |
| Script 90 `--llm ollama_outils --n 3` (avec décision suggérée) | 3 réponses valides, 3 transactions avec appel d'outil, 2,0 tours, 0 relance, 0 repli ; 341 s |
| Script 90 `--llm ollama_outils --n 30 --sans-suggestion` (version 1 de la boucle) | 9 réponses valides, 21 replis ; voir section 4.12 |
| Script 90 `--llm ollama_outils --n 5 --sans-suggestion` (après corrections) | 5 réponses valides, 5 transactions avec appel d'outil, 0 repli ; 382 s |
| Script 90 `--llm ollama_outils --n 30 --sans-suggestion` (version 2 de la boucle) | 30 réponses valides, 0 repli, 1 relance ; voir section 4.12 |
| Script 100 sur l'essai de la version 2 (`--nom llm_outils_v2`) | Exécuté : accord avec les règles 100 %, coût 14,5 contre 14,5 |
| Script 130 : gabarit de grille 0/1 des justifications (règles et LLM, mêmes 30 transactions) | Gabarit généré (60 justifications), puis noté (`results/grille_justifications_outils_v2_note.csv`) ; moyennes en section 6.6 du rapport |
| `scripts/test_serveur_mcp.py` : serveur MCP stdio (outils, ressources, prompt) sur données synthétiques, puis sur données réelles chez l'utilisateur (4 outils ; id lu dans `risque_calibre.parquet`, corrigé le 19/12/2026) | OK (`OK : serveur MCP (tools/list, resources, prompt), outils sur données réelles`) |
| `scripts/test_planificateur.py` : 17 tests à faux LLM (plan valide, relance après erreur de validation, plan refusé, outil inconnu, argument interdit, numérotation, exécution par l'hôte, arrêt après échec) | OK, 17 tests (poste de l'utilisateur et environnement de l'agent) |
| Script 150 : essai réel du planificateur, 20 transactions de la zone grise (`qwen2.5:3b`, `--sans-suggestion`) | 20/20 plans valides, 0 relance, 6 séquences d'outils distinctes, 468 jetons entrée / 98 sortie, 22,7 s par transaction (471 s) ; voir section 4.14 |
| `scripts/test_superviseur.py` : 13 tests à faux LLM de la topologie superviseur (agents, superviseur, relance, repli) | OK : `13 tests topologie superviseur` (poste de l'utilisateur, 19/12/2026) |
| Script 170 : topologie superviseur sur 30 transactions de la zone grise (`qwen2.5:3b`, `--sans-suggestion`) | 30/30 réponses valides pour chaque agent et pour le superviseur, 0 repli ; voir section 4.15 |
| `scripts/test_plan_agents.py` | 19 tests OK |
| `scripts/test_arbitre_agentique.py` : 18 tests avec faux LLM (10 de la première version + 4 anciens + écart acceptable, décision absurde, seuils, jetons par tour) | 18 tests passent (poste de l'utilisateur et environnement de l'agent) |
| Script 90 `--llm faux --n 5` après ajout des champs | 5 réponses valides, 0 divergence, 0 absurde, coût 2,5 / 2,5 ; ligne « Écarts acceptés » affichée |
| Script 90 `--llm ollama_outils --n 3 --sans-suggestion` (nouveaux champs) | 3 réponses valides, 3 avec outil, 2,00 tours, 0 repli, 0 absurde, 1 111 jetons entrée / 332 sortie ; 218 s |
| Script 90 `--llm ollama_outils --n 5 --sans-suggestion` (nouveaux champs, poste de l'utilisateur, 19/12/2026) | 5 réponses valides, 5/5 avec outil, 2,00 tours, 0 relance, 0 repli, 0 divergence, 0 absurde, écart moyen 0,000 ; coût 2,5 / 2,5 ; 416 s ; trace `results/test_tache7.jsonl` (5 lignes, `ecart_regles` = 0,0 partout) |
| Script 90 `--llm aucun --n 100` (protocole H3) | 100 transactions, décisions identiques à `decision_regles` du run LLM (100/100) |
| Script 90 `--llm ollama_outils --n 100 --sans-suggestion` (protocole H3) | 97 réponses valides, 3 replis, 0 absurde, 2 divergences acceptées ; 6 220 s ; voir section 4.13 |
| Script 140 : analyse H3, bootstrap par blocs de 24 steps (2 000 tirages) | Exécuté : écart +1,0, IC 95 % [+0,0 ; +2,0], H3 non soutenue ; voir section 4.13 |

Fichiers de preuve : `docs/logs/sortie_10.txt`, `sortie_20.txt`, `sortie_30.txt`, `sortie_40.txt`, `sortie_50.txt`, `sortie_60.txt`, `sortie_70.txt`, `sortie_80.txt`, `sortie_90.txt`, `sortie_95.txt`, `sortie_100_llm.txt`, `sortie_100_llm_sans_sugg.txt`, `sortie_100_analyse_A.txt`, `sortie_100_analyse_B.txt`, `sortie_demo.txt`.

## 4. Résultats

### 4.1 score_graphe seul (script 20)

| Découpage | PR-AUC | Taux de fraude | PR-AUC / taux de fraude | Rappel à FPR 1 % |
|---|---|---|---|---|
| Train (out-of-fold) | 0,005 | 0,0021 | ≈ 2,4 | 0,009 |
| Val (steps 501 à 600) | 0,030 | 0,0130 | ≈ 2,3 | 0,005 |
| Test (steps > 600) | 0,065 | 0,0367 | ≈ 1,8 | 0,007 |

Repère fourni par le membre A pour le comportement seul (ancienne version) : PR-AUC test 0,11 et rappel à FPR 1 % de 0.
À lire : la PR-AUC dépend du taux de fraude, qui passe de 0,21 % (train) à 3,7 % (test). Il faut la comparer au taux de fraude, pas d'un découpage à l'autre.

Features les plus utilisées par le modèle : `dest_age_steps`, `dest_gap_last_in`, `dest_in_amount_past` (variables liées au temps et à l'ancienneté du compte). Les features de réseau (fan-in récent, relais, fraudes connues) sont en bas du classement.

### 4.2 Diagnostic du signal (script 30)

| Constat | Chiffres |
|---|---|
| Fraudes par type | 8 213 fraudes : 4 116 CASH_OUT et 4 097 TRANSFER ; taux de fraude 0,18 % (CASH_OUT) et 0,77 % (TRANSFER) |
| Les fraudes visent des comptes neufs | Destinataire jamais vu avant : 67,1 % des fraudes, 18,2 % des transactions légitimes |
| Pas de réseau de destinataires réutilisés | 8 169 destinataires distincts pour 8 213 fraudes ; 0,04 % des fraudes visent un compte ayant déjà émis |
| AUC univariée (val et test) | Nouveauté du compte : 0,25 pour `dest_in_count_past`, `dest_in_distinct_senders_past` et `dest_in_amount_past`, 0,27 pour `dest_age_steps`, 0,29 pour `dest_gap_last_in` (relation inverse, soit ≈ 0,71 à 0,75 une fois inversée) ; réseau et labels connus : 0,49 à 0,50 (aucun signal) |

### 4.3 Dérive (script 30, section 5)

| Tranche de steps | Transactions | Fraudes |
|---|---|---|
| (0, 200] | 1 045 328 | 2 254 |
| (200, 400] | 1 484 208 | 2 223 |
| (400, 500] | 116 243 | 1 084 |
| (500, 600] | 81 080 | 1 052 |
| (600, 743] | 43 550 | 1 600 |

Les transactions légitimes s'effondrent après le step 400 alors que les fraudes restent de l'ordre de 1 000 à 2 000 par tranche. C'est ce qui explique la hausse du taux de fraude (0,21 % → 1,30 % → 3,67 %). Les features qui mesurent le niveau d'activité changent donc de distribution entre train et test, et le modèle peut capter cette dérive plutôt qu'un effet de réseau.

### 4.4 Ablation exploratoire : soldes du destinataire (script 30 `--ablation`)

Un seul essai, sans réglage : ordres de grandeur, pas un résultat final.

| Jeu de variables | Val (PR-AUC) | Test (PR-AUC) |
|---|---|---|
| Comptage seul | 0,025 | 0,047 |
| Comptage + soldes du destinataire (`oldbalanceDest`, `newbalanceDest`, écart au montant, indicateurs de solde nul) | 0,556 | 0,607 |

Les valeurs « comptage seul » diffèrent de celles du 4.1 parce que le protocole est différent (un seul modèle de 200 arbres, sans out-of-fold, autres réglages) : ne pas les mélanger à l'oral.
Hypothèse à vérifier : le saut vient d'un artefact de la simulation, comparable à celui observé par le membre A avec les soldes de l'émetteur (PR-AUC 0,999).

### 4.5 Ablation à protocole identique (script 60)

Pourquoi : dans l'ancienne version de `results/ablation.csv` du membre A, le « comportement seul » (PR-AUC test 0,117) et la fusion (0,604) n'étaient pas entraînés avec les mêmes réglages (nombre d'arbres, pondération des classes, lignes d'entraînement). Le script 60 entraîne tous les modèles avec les mêmes lignes (steps 101 à 500), les mêmes hyperparamètres et le même arrêt précoce : les lignes du tableau ne diffèrent que par les variables utilisées. Les variables de comportement sont celles du notebook du membre A, sans les soldes.

| Modèle (même protocole) | Val PR-AUC | Test PR-AUC | Test rappel à FPR 1 % |
|---|---|---|---|
| Comportement seul | 0,368 | 0,469 | 0,374 |
| Comportement seul, sans l'heure | 0,274 | 0,367 | 0,279 |
| Graphe seul (11 colonnes) | 0,036 | 0,090 | 0,007 |
| Comportement + `score_graphe` | 0,514 | 0,585 | 0,471 |
| Fusion : comportement + graphe | 0,556 | 0,610 | 0,482 |
| Fusion sans colonnes `dest_known_fraud_*` | 0,555 | 0,616 | 0,483 |
| Fusion sans l'heure | 0,401 | 0,540 | 0,415 |

Taux de fraude de référence : val 0,0130 ; test 0,0367.

Lecture :
- Apport du graphe en combinaison avec le comportement : +0,141 de PR-AUC en test (0,469 → 0,610), +0,188 en validation, +0,108 de rappel à FPR 1 %. Sans l'heure, l'apport est de +0,173 en test (0,367 → 0,540).
- Le gain ne dépend pas des colonnes qui utilisent les labels : la fusion sans `dest_known_fraud_*` obtient 0,616.
- Pris seul, le graphe reste faible (0,090) : son apport est complémentaire du comportement.
- L'heure du jour pèse beaucoup (0,610 → 0,540 sans elle) : variable propre à la simulation, à signaler.
- Écart avec l'ancien `results/ablation.csv` du membre A (comportement seul 0,117) : les réglages n'étaient pas les mêmes, et le membre A a depuis corrigé la pondération de classe de son agent. À comparer avec la nouvelle version du fichier (`results/ablation.csv`, `results/baseline.csv`, `results/selection_modele.csv`) avant de figer le tableau du rapport.

### 4.6 Arbitre à règles (script 80), avec les seuils dérivés des coûts

Les seuils viennent des coûts (c_FP = 1, c_FN = 20, c_rev = 0,5, hypothèse confirmée par le membre A ; « vérifier » = revue payée, relecteur supposé correct) : seuil_bas = c_rev / c_FN = 0,025 et seuil_haut = 1 − c_rev / c_FP = 0,5.

| Split | Autoriser | Zone grise | Bloquer |
|---|---|---|---|
| Validation | 76 611 (182 fraudes, 0,24 %) | 4 075 (527 fraudes, 12,9 %) | 394 (343 fraudes) |
| Test | 39 456 (289 fraudes, 0,73 %) | 3 580 (812 fraudes, 22,7 %) | 514 (499 fraudes) |

L'arbitre applique des règles apprises (arbre de profondeur 3) sur la zone grise de la **validation** uniquement, à partir de deux outils calculés sur le passé : historique de l'émetteur et voisinage du destinataire. Il ne lit jamais `isFraud` pour décider. Décision : probabilité estimée < seuil_bas → autoriser ; ≥ seuil_haut → bloquer ; sinon → vérifier.

| Politique sur la zone grise du test | Autorisées | Vérifiées | Bloquées | Fraudes autorisées à tort | Légitimes bloquées | Coût (c_revue = 0,5) |
|---|---|---|---|---|---|---|
| Tout vérifier (sans arbitre) | 0 | 3 580 | 0 | 0 | 0 | 1 790,0 |
| Tout bloquer | 0 | 0 | 3 580 | 0 | 2 768 | 2 768,0 |
| Arbitre à règles | 0 | 3 408 | 172 | 0 | 36 | 1 740,0 |

PR-AUC dans la zone grise : validation (validation croisée) risque seul 0,259 contre arbitre 0,300 ; test risque seul 0,363 contre arbitre 0,420.
Décisions sur le test : 0 autorisée, 3 408 à vérifier (676 fraudes, 2 732 légitimes), 172 bloquées (136 fraudes, 36 légitimes).
Décomposition du coût de l'arbitre : 0 × 20 + 36 × 1 + 3 408 × 0,5 = 1 740.

Lecture et limites :
- **L'arbitre n'autorise aucune transaction en zone grise** : aucune probabilité estimée n'est inférieure à 0,025. Il ne fait que choisir entre vérifier et bloquer. Son seul apport par rapport à « tout vérifier » est de bloquer directement 172 transactions (79 % de fraudes), ce qui économise 50 sur 1 790 (2,8 %).
- Il classe mieux que le risque seul (PR-AUC 0,363 → 0,420), mais ce meilleur classement ne se traduit presque pas en gain de coût.
- **Origine du seuil de 0,025.** Je l'ai adopté après avoir observé, avec le seuil de 1/21 (≈ 0,0476), que l'arbitre autorisait 124 fraudes sur 965 transactions en test (section 4.9). Il découle des coûts (c_rev / c_FN), le membre A l'a validé et recalculé ses zones avec ; une seule valeur a été essayée. À écrire tel quel dans le rapport : correction faite après observation, justifiée par le modèle de coût.
- Le coût d'une revue humaine (0,5) est une hypothèse du projet, confirmée comme telle par le membre A.
- Cette section décrit l'arbitre à règles (`llm_appele` = faux partout) ; l'évaluation du vrai LLM est en section 4.10.

### 4.7 Workflow LangGraph (script 90)

Graphe : `analyste_comportemental` et `detecteur_graphe` s'exécutent en parallèle à partir du départ ; `evaluateur_risque` attend les deux, lit le risque calibré du membre A et détermine la zone ; un routage conditionnel envoie vers `decision_claire` (seuils) ou `arbitre` (zone grise) ; tout passe par `journal`. Schéma Mermaid : `docs/workflow_langgraph.mmd`. L'arbitre est factorisé dans `scripts/arbitre_lib.py`.

- Zone grise complète du test (3 580 transactions), règles seules : 0 autorisée, 3 408 à vérifier, 172 bloquées, coût 1 740 ; décisions, justifications et probabilités identiques à celles du script 80.
- Routage vérifié sur 400 transactions du test : 372 en zone « autoriser », 5 en zone « bloquer », 23 en zone grise (mode « seuils » pour 377, « règles » pour 23) ; coût 112,0, identique aux règles seules.
- Client LLM interchangeable (`--llm aucun | faux | faux_invalide | ollama | ollama_outils`). Le LLM n'est appelé qu'en zone grise, à température 0 ; sa réponse doit être un JSON valide (décision autorisée, justification non vide), sinon l'arbitre se replie sur les règles. Le faux LLM valide la plomberie (200 appels, 200 réponses valides, 0 repli, coût 97,0 identique aux règles) et ne produit aucun résultat à citer ; le faux LLM invalide valide le repli (100 appels, 0 réponse valide, 100 replis, coût 49,0 identique aux règles).
- Le vrai LLM (Ollama, qwen2.5:3b) a finalement pu être téléchargé et évalué sur un échantillon : section 4.10.
- Les « outils » (historique de l'émetteur, voisinage du destinataire) sont des consultations de tables calculées à l'avance sur le passé uniquement. Dans le mode par défaut, les outils sont injectés par le code. Dans le mode `ollama_outils`, le LLM choisit s'il les consulte (section 4.12).

### 4.8 Coût global sur tout le test (script 95)

Test : 43 550 transactions, 1 600 fraudes. Coût = 20 × fraudes autorisées à tort + 1 × légitimes bloquées + c_revue × revues. Les zones claires sont décidées par les seuils, la zone grise par l'arbitre ; hypothèse c_revue = 0,5.

| Politique sur la zone grise | Autorisées | Vérifiées | Bloquées | Fraudes autorisées à tort | Légitimes bloquées | Coût (c_revue = 0,5) |
|---|---|---|---|---|---|---|
| Tout vérifier (sans arbitre) | 39 456 | 3 580 | 514 | 289 | 15 | 7 585,0 |
| Tout bloquer | 39 456 | 0 | 4 094 | 289 | 2 783 | 8 563,0 |
| Arbitre à règles | 39 456 | 3 408 | 686 | 289 | 51 | 7 535,0 |

- Coût selon c_revue (tout vérifier / tout bloquer / arbitre) : 0,25 → 6 690,0 / 8 563,0 / 6 683,0 ; 1,0 → 9 375,0 / 8 563,0 / 9 239,0.
- **Gain de l'arbitre par rapport à « tout vérifier »** : 7,0 sur 6 690,0 (0,1 %) à c_revue = 0,25 ; 50,0 sur 7 585,0 (0,7 %) à 0,5 ; 136,0 sur 9 375,0 (1,5 %) à 1,0. Gain très faible.
- **À c_revue = 1,0, « tout bloquer » est la politique la moins chère** (8 563, contre 9 239 pour l'arbitre et 9 375 pour « tout vérifier ») : quand la revue humaine coûte autant qu'un blocage à tort, bloquer vaut mieux que relire. À écrire comme sensibilité à l'hypothèse sur c_revue.
- Part des fraudes bloquées ou vérifiées : 0,819 pour les trois politiques, puisque l'arbitre n'autorise aucune fraude en zone grise.
- **Les 289 fraudes autorisées en zone claire (coût 5 780, soit 76 % du coût de « tout vérifier ») ne dépendent pas de l'arbitre.** Le passage de `seuil_bas` de 0,0476 à 0,025 n'a déplacé que 19 transactions et 2 fraudes du test vers la zone grise (zone « autoriser » de 39 475 à 39 456 transactions, de 291 à 289 fraudes). Le problème n'est donc pas le seuil mais la calibration sous dérive : 0,24 % de fraudes en zone « autoriser » en validation contre 0,73 % en test. Levier principal pour la partie dérive et recalibrage du membre A.

### 4.9 Pour mémoire : versions précédentes (ne pas citer comme résultats)

Test de sensibilité, utile pour le rapport : le résultat de l'arbitre a changé avec chaque version de ses entrées.

| Version | Seuil bas | Zone grise du test | Autorisées par l'arbitre | Coût zone grise : arbitre / tout vérifier | Coût global : arbitre / tout vérifier |
|---|---|---|---|---|---|
| v1 du risque (agent avec pondération de classe) | 0,0476 | 3 051 (644 fraudes) | 214 (0 fraude) | 1 394,0 / 1 525,5 | 8 902,0 / 9 033,5 |
| v2 du risque (agent corrigé) | 0,0476 | 3 561 (810 fraudes) | 965 (124 fraudes) | 3 728,0 / 1 780,5 | 9 563,0 / 7 615,5 |
| v2 du risque, seuils dérivés des coûts (actuelle) | 0,025 | 3 580 (812 fraudes) | 0 | 1 740,0 / 1 790,0 | 7 535,0 / 7 585,0 |

Lecture : un arbitre qui autorise des transactions en zone grise est fragile sous dérive. Appris sur la validation (12,9 % à 13 % de fraudes en zone grise), il se retrouve en test face à 22,7 %. Avec la v1, 214 autorisations sans fraude donnaient un gain de 9 % en zone grise ; avec la v2 et le même seuil, 124 fraudes sur 965 autorisations retournaient le résultat (surcoût de 25,6 % au global). La politique actuelle est la seule stable, mais son gain est faible.

### 4.10 Vrai LLM en zone grise (qwen2.5:3b via Ollama, 07/12/2026)

Protocole fixé avant les runs : 100 transactions tirées au hasard dans la zone grise du test (`default_rng(0)`, sans regarder les labels), les mêmes dans les deux conditions ; un seul run par condition ; température 0 ; ni modèle ni prompt modifiés après avoir vu les résultats. Condition A : le prompt contient la probabilité des règles et la décision qu'elles suggèrent. Condition B (`--sans-suggestion`) : le prompt ne contient que la probabilité des règles. Matériel : PC portable, CPU seul, 7,4 Go de RAM.

| Sur les mêmes 100 transactions (21 fraudes) | Autorisées | Vérifiées | Bloquées | Coût (c_revue = 0,5) |
|---|---|---|---|---|
| Règles seules | 0 | 98 | 2 (2 fraudes) | 49,0 |
| LLM, condition A (avec la décision suggérée) | 0 | 100 | 0 | 50,0 |
| LLM, condition B (sans la décision suggérée) | 0 | 100 | 0 | 50,0 |
| Tout vérifier | 0 | 100 | 0 | 50,0 |
| Tout bloquer | 0 | 0 | 100 | 79,0 |

- **Fiabilité du format** : 100 appels, 100 réponses valides, 0 repli sur les règles, dans les deux conditions.
- **Le LLM répond « vérifier » 100 fois sur 100**, dans les deux conditions : son résultat est celui de « tout vérifier » (coût 50,0), pas meilleur que les règles (49,0). Accord avec les règles : 98 %.
- **Les deux seules différences** sont deux transactions que les règles bloquaient (probabilité estimée 0,7227) et que le LLM envoie en revue. Les deux sont des fraudes : le LLM perd 1,0 (2 × 0,5). Écart de deux transactions, non significatif.
- **La décision suggérée n'a aucun effet** : les conditions A et B donnent exactement les mêmes décisions. Le modèle a un fort a priori « vérifier » ; ce n'est pas un effet d'ancrage sur la suggestion.
- **Les justifications ne reposent pas sur les coûts.** Elles répètent qu'une revue humaine est nécessaire, y compris pour une probabilité de 0,72, supérieure au seuil de blocage de 0,5. En condition A, l'une d'elles reprend la suggestion « bloquer » pour conclure « vérifier ». Vérification d'honnêteté : en condition B, la probabilité de 0,72 citée par le LLM correspond à `p_arbitre` (0,7227) ; en condition A, le « risque 0,297 » cité pour la transaction 6362598 correspond au risque calibré du fichier du membre A (0,29703). Aucune valeur inventée constatée sur ces exemples (quatre justifications lues, deux par condition).
- **Latence** : 2 194 s (condition A) et 2 052 s (condition B) pour 100 appels, soit environ 21 s par transaction sur CPU. Extrapolé à toute la zone grise du test (3 580 transactions), environ 21 h : le LLM n'est pas utilisable sur toute la zone grise avec ce matériel. Taux d'appels du LLM : 100 % de la zone grise (soit environ 8,2 % des transactions du test d'après la taille de la zone, calcul non mesuré directement). Escalades humaines (« vérifier ») : 100 % des 100 transactions avec le LLM, 98 % avec les règles.

Limites de cette évaluation : un seul modèle (3 milliards de paramètres, quantifié), un seul prompt, 100 transactions et 21 fraudes, un seul run. Résultat exploratoire négatif, à ne pas généraliser à d'autres modèles. L'apport possible du LLM est l'explication en langage naturel (tableau de bord), pas la décision.

### 4.11 Démonstration et tableau de bord

- **Démonstration** (`demo_membre_B.py`, version console, et `demo_membre_B.ipynb`, version notebook) : elle lit les résultats déjà calculés (`data/`, `results/`) et montre le workflow, les zones et la dérive, les alertes, le détail de quatre décisions types (fraude bloquée, légitime bloquée à tort, fraude et légitime envoyées en revue), les coûts, l'essai du LLM, l'ablation du graphe et les limites. Les labels ne sont affichés qu'en évaluation.
- **Tableau de bord Streamlit** (`app_streamlit.py`, lancé par `python -m streamlit run app_streamlit.py`) : cinq onglets conformes au plan (alertes, explications, décision et justification de l'arbitre, taux d'appels du LLM et escalades) : vue d'ensemble (indicateurs, schéma du workflow, zones, dérive), alertes et décisions (zone grise, filtres, tri, recherche, détail d'une décision avec risque, raisons du membre A, probabilité et justification de l'arbitre, décision du LLM si disponible), coûts (graphique par zone pour c_revue = 0,25, 0,5 et 1,0), essai du LLM, apport du graphe. La vérité terrain n'apparaît qu'avec la case « mode évaluation ».
- **Version HTML autonome de secours** (`scripts/110_dashboard_html.py` → `results/dashboard_fraude.html`) : même contenu dans un seul fichier, sans installation, qui fonctionne hors connexion. Utile si Streamlit pose problème le jour de la démonstration.
- **Choix par rapport au plan** : le plan prévoit Streamlit, qui est l'interface principale ; la version HTML a été ajoutée comme solution de secours, sans dépendance.
- **Limite** : les deux outils présentent des résultats déjà calculés ; ils ne classent pas de nouvelles transactions en direct.

### 4.12 Boucle d'outils du LLM (mode `--llm ollama_outils`, 11/12/2026)

**Fichiers.** `scripts/arbitre_agentique.py` (nouveau : outils, boucle, relance), `scripts/test_arbitre_agentique.py` (nouveau : 18 tests aujourd'hui ; 10 dans la première version), `scripts/90_workflow_langgraph.py` (modifié : mode `ollama_outils`, option `--max-turns`, champs d'état et colonnes du journal). Réutilisés sans modification : `scripts/llm_guardrails.py` (contrôle de cohérence) et `scripts/trace_jsonl.py` (trace JSONL), écrits par le membre A.

**Déroulement pour une transaction de la zone grise.** (1) Le LLM reçoit le prompt sans les données des outils et les définitions des deux outils. (2) Il décide s'il les appelle ; l'hôte exécute et réinjecte les résultats. (3) Les outils sont ensuite fermés et la réponse finale est imposée au format JSON par un schéma. (4) `verifier_coherence` compare la décision à `p_arbitre` et aux seuils. (5) Si elle est incohérente, son message est renvoyé au LLM une seule fois. (6) Au second échec, ou si la réponse est invalide, si le plafond de 4 tours est atteint ou si l'appel échoue, la décision des règles est appliquée. Modes de repli enregistrés : `regles(repli_incoherent)`, `regles(repli_invalide)`, `regles(repli_max_turns)`, `regles(repli_erreur_llm)`.

**Statut des essais.** Les essais de cette section ne suivent pas un protocole fixé à l'avance : la version 2 de la boucle a été décidée après avoir vu les échecs de la version 1. Les essais B et C portent sur les mêmes 30 transactions (`default_rng(0)`, sans regarder les labels, 5 fraudes), sans décision suggérée dans le prompt. L'essai A (100 transactions, sans outils) est celui de la section 4.10 ; ses coûts ne sont pas comparables à ceux de B et C.

| Essai | Réponses valides et cohérentes | Replis sur les règles | Tours moyens | Relances | Coût workflow / règles |
|---|---:|---:|---:|---:|---:|
| 3 transactions, avec suggestion (plomberie) | 3 | 0 | 2,00 | 0 | 1,5 / 1,5 |
| B : 30 transactions, version 1 | 9 | 21 | 2,57 | 0 | 14,5 / 14,5 |
| 5 transactions, version 2 (plomberie) | 5 | 0 | 2,00 | 0 | 2,5 / 2,5 |
| C : 30 transactions, version 2 | 30 | 0 | 2,03 | 1 | 14,5 / 14,5 |

**Essai B (version 1) : 21 replis sur 30, durée 5 926 s (environ 99 min).**

| Mode | Transactions | Tours moyens | Latence moyenne (s) | Cause |
|---|---:|---:|---:|---|
| `llm:ollama_outils` | 9 | 2,0 | 131,6 | réponse valide et cohérente |
| `regles(repli_invalide)` | 11 | 3,0 | 205,1 | réponse finale inexploitable |
| `regles(repli_max_turns)` | 5 | 4,0 | 162,2 | le modèle redemande des outils jusqu'au plafond |
| `regles(repli_erreur_llm)` | 5 | 1,2 | 333,2 | délai de 300 s dépassé (`timed out`) |

25 transactions sur 30 ont eu au moins un appel d'outil. Le coût du workflow égale celui des règles parce que tout repli reprend la décision des règles : ce chiffre n'évalue pas le LLM.

**Corrections de la version 2** (décidées après l'essai B) : outils consultables une seule fois (`max_tool_rounds = 1`) ; réponse finale imposée par un schéma JSON (repli sur un JSON simple si Ollama est ancien) ; délai par appel porté de 300 s à 900 s, `keep_alive` de 30 min ; génération limitée à 300 tokens et justification demandée en moins de 40 mots ; consigne « outils une seule fois ».

**Essai C (version 2).**

- 30 réponses valides et cohérentes, 0 repli. Accord avec les règles : 100 % (29 « vérifier » et 1 « bloquer » identiques). Coût 14,5 pour le workflow et pour les règles ; « tout vérifier » 15,0 ; « tout bloquer » 25,0. Aucune décision différente : attendu, car le contrôle du membre A n'accepte que la décision des règles.
- **Outils appelés** : `voisinage_destinataire` seul 13 transactions ; `historique_emetteur` seul 1 ; les deux outils 12 ; les deux outils avec un appel répété 4 (3 avec `voisinage_destinataire` répété, 1 avec quatre appels). Au total : `voisinage_destinataire` pour 29 transactions, `historique_emetteur` pour 17. Les 30 transactions ont eu au moins un appel d'outil. La pertinence du choix n'est pas évaluée.
- **Relance** : 1 transaction. Elle s'est terminée sans repli, donc par une réponse cohérente. Un seul cas : le mécanisme fonctionne, mais aucune conclusion statistique n'est possible.
- **Latence** : 53 s en moyenne par transaction (somme des appels au LLM), soit environ 53 heures pour les 3 580 transactions de la zone grise du test. Le LLM reste inutilisable sur toute la zone grise avec ce matériel.
- **Justifications** (observation sur trois exemples, sans valeur statistique) : 6330651 cite le risque 0,058 et un facteur chiffré ; 6348698 parle d'un « risque calibré élevé » et d'« activités récentes inconnues » ; 6313126 déclare `dest_gap_last_in` « non disponible ». Pour 6313126, la trace montre que `voisinage_destinataire` a été appelé et a renvoyé `dest_gap_last_in` = NaN (destinataire jamais vu : 0 réception passée) ; la formule « non disponible » du LLM est donc exacte.

**Fichiers produits.** `data/decisions_outils_sans_sugg.parquet` et `results/traces_outils_sans_sugg.jsonl` (essai B) ; `data/decisions_outils_v2.parquet` et `results/traces_outils_v2.jsonl` (essai C) ; `data/essai_5.parquet` et `results/traces_essai5.jsonl` (5 transactions) ; `results/llm_analyse_outils_v2.csv` (analyse de l'essai C) ; `results/grille_justifications_outils_v2.csv` (gabarit de 60 justifications ; version notée : `results/grille_justifications_outils_v2_note.csv`). Le script 100 écrit toujours dans `results/llm_analyse.csv` : l'ancien fichier a été restauré avec `git checkout` après copie du nouveau.

**Problèmes rencontrés.** Paquets absents de l'environnement virtuel (`langgraph`, `scikit-learn`) ; `pip install -r requirements.txt` trop long, remplacé par l'installation des seuls paquets nécessaires au script 90. Dans la version du script 90 reçue du membre A, les champs `llm_coherent`, `llm_erreur`, `llm_tours` et `llm_latence_s` n'étaient pas déclarés dans `FraudState` : ils ont été ajoutés avec les nouveaux champs (`outils_appeles`, `llm_relance`, `llm_outils_json`) pour qu'ils figurent dans le journal.

**Conclusion de la section.** Le mécanisme agentique fonctionne avec un petit modèle local à condition de borner la boucle, d'imposer le format de la réponse finale et d'allonger les délais. Il n'améliore pas les décisions : H3 reste non confirmée. Échantillon de 30 transactions et 5 fraudes, un modèle, un run par essai : aucune généralisation.

### 4.13 Protocole H3 : LLM + outils MCP sur 100 transactions (18/12/2026)

**Protocole.** `docs/protocole_H3.md`, fixé avant tout run. Échantillon : le même tirage de 100 transactions de la zone grise du test que l'essai A de la section 4.10 (`default_rng(0)`, 21 fraudes), sans regarder les labels ; conditions appariées règles seules et LLM + outils MCP, un seul run chacune ; `qwen2.5:3b` via Ollama, température 0, `--sans-suggestion`, CPU. Le LLM est servi par le serveur MCP (`scripts/serveur_fraude.py`) via `scripts/client_mcp.py` ; le contrôle de cohérence est assoupli (section 2) : la décision du LLM est acceptée si son coût espéré dépasse celui des règles de 0,5 au plus et si elle respecte le sens des seuils, sinon elle est « absurde » (relance, puis repli).

**Fichiers.** `docs/protocole_H3.md`, `scripts/serveur_fraude.py`, `scripts/client_mcp.py`, `scripts/test_serveur_mcp.py`, `scripts/140_analyse_protocole_h3.py` ; modifiés : `scripts/llm_guardrails.py`, `scripts/arbitre_agentique.py`, `scripts/90_workflow_langgraph.py`, `scripts/test_arbitre_agentique.py`, `requirements.txt`. Données : `data/decisions_protocole_H3_regles.parquet`, `data/decisions_protocole_H3_llm.parquet`, `results/traces_protocole_H3_regles.jsonl`, `results/traces_protocole_H3_llm.jsonl`, `results/protocole_H3_resume.csv`, `results/protocole_H3_resume.json`.

| Sur les mêmes 100 transactions (21 fraudes) | Autorisées | Vérifiées | Bloquées | Coût (c_revue = 0,5) |
|---|---|---|---|---|
| Règles seules | 0 | 98 | 2 | 49,0 |
| LLM + outils MCP (protocole H3) | 0 | 100 | 0 | 50,0 |
| Tout vérifier | 0 | 100 | 0 | 50,0 |
| Tout bloquer | 0 | 0 | 100 | 79,0 |

- **Critère principal.** Écart `coût(LLM) − coût(règles)` = +1,0. Bootstrap par blocs de 24 steps (6 blocs présents dans l'échantillon, 2 000 tirages) : IC 95 % [+0,0 ; +2,0]. La borne basse n'est pas strictement négative : **H3 n'est pas soutenue**. Cet intervalle repose sur 2 divergences seulement et sur 6 blocs : ce n'est **pas une preuve** ni un résultat statistique solide, juste l'absence de preuve d'un gain. Le résultat est le même que dans l'essai sans outils (section 4.10, même échantillon) : le LLM égale « tout vérifier » et ne bat pas les règles.
- **H3 ne pouvait pas être gagnée sur cet échantillon.** Dans ces 100 transactions, les règles n'autorisent aucune transaction (98 vérifiées, 2 bloquées) : le coût est donc presque uniquement du coût de revue (49,0 sur 50,0 pour « tout vérifier »). Le LLM ne peut pas faire mieux que les règles, seulement les égaler ou perdre ; pour gagner, il faudrait autoriser des transactions légitimes, ce qu'aucun des deux politiques ne fait ici.
- **Divergences.** 2 divergences acceptées, toutes deux des fraudes que les règles bloquaient et que le LLM envoie en revue : coût +1,0 (2 × 0,5). Aucune décision absurde sur 100. Accord avec les règles : 98 %.
- **Fiabilité.** 97/100 réponses valides, 3 replis sur les règles (mode `regles(repli_invalide)`), 0 relance ; 97/100 transactions avec au moins un appel d'outil ; 1,97 tour moyen ; 0,4 % d'écart moyen au coût espéré des règles.
- **Latence et jetons.** 61,8 s par transaction en moyenne (6 220 s pour le run, environ 1 h 44) ; 1 098 jetons en entrée et 308 en sortie par transaction en moyenne.
- **File de revue.** 100 entrées (98 des règles, 2 ajoutées par le LLM), coût de revue 50,0 ; coût hors revue égal à 0 pour les deux politiques (aucune autorisation ni blocage).
- **Réserve d'interprétation.** L'échantillon est le même que la section 4.10 (essai A) ; 21 fraudes ; 2 divergences et 6 blocs pour le bootstrap : pas de preuve statistique solide ; un seul modèle, un seul prompt, un seul run ; le choix des outils par le LLM n'est pas évalué ; 3 replis réduisent le nombre de décisions réellement prises par le LLM.

### 4.14 Planificateur : un seul appel LLM produit un plan d'outils (18/12/2026)

**Principe.** `scripts/planificateur.py` met en œuvre la tâche 6. Pour une transaction, un seul appel LLM (`qwen2.5:3b`, température 0, format JSON imposé `PLAN_SCHEMA`) produit un plan `{"steps": [{step, description, tool, args}]}`. Le plan est validé par Pydantic : 1 à 4 étapes numérotées 1..k, `tool` parmi les 4 outils MCP, `args` limité à `transaction_id` et égal à la transaction courante (contexte de validation). En cas d'erreur de validation, le message d'erreur est renvoyé au LLM pour une seule relance ; sinon le plan est refusé. L'hôte exécute ensuite le plan avec les outils MCP, sans aucun appel LLM par étape. Deux outils ont été ajoutés au serveur MCP : `fraudes_connues_destinataire` (labels retardés de 24 steps) et `risque_calibre` (risque calibré et zone).

**Fichiers.** `scripts/planificateur.py`, `scripts/test_planificateur.py` (17 tests à faux LLM), `scripts/150_essai_planificateur.py` ; modifiés : `scripts/serveur_fraude.py`, `scripts/test_serveur_mcp.py`. Sorties : `data/essai_planificateur.parquet`, `results/traces_planificateur.jsonl`.

**Chaînage des étapes (chap. 5 §1.3).** Le plan s'arrête à la première étape en échec : si un outil renvoie une erreur, les étapes suivantes ne sont pas exécutées (ajouté le 19/12/2026, test `test_execution_arrete_apres_echec`). En revanche, la sortie de l'étape k n'alimente pas l'étape k+1 : les quatre outils ne prennent que `transaction_id`, donc chaque étape est une consultation indépendante de la même transaction. Le chaînage de données décrit par le cours n'a pas d'objet ici ; c'est une différence à justifier à l'oral (le planificateur choisit une liste d'outils, pas un pipeline de calculs).

**Essai.** `python scripts/150_essai_planificateur.py --n 20 --sans-suggestion` sur 20 transactions tirées de la zone grise du test (`default_rng(0)`, sans décision suggérée). `python scripts/test_planificateur.py` : OK, 17 tests. `python scripts/test_serveur_mcp.py` : OK, les 4 outils MCP répondent sur une transaction réelle (id lu dans `risque_calibre.parquet`, corrigé le 19/12/2026).

| Mesure | Résultat |
|---|---|
| Plans valides | 20/20 |
| Relances (erreur de validation) | 0 |
| Séquences d'outils distinctes | 6 sur 20 |
| JSON complets distincts | 20 sur 20 (le `transaction_id` diffère : mesure mécanique) |
| Jetons moyens | 468 en entrée, 98 en sortie |
| Latence moyenne | 22,7 s par transaction (471 s pour l'essai) |

Séquences d'outils : `voisinage_destinataire` seul 8 ; `historique_emetteur` seul 4 ; `historique_emetteur` puis `voisinage_destinataire` 3 ; `historique_emetteur`, `voisinage_destinataire` puis `fraudes_connues_destinataire` 3 ; `historique_emetteur`, `voisinage_destinataire` puis `risque_calibre` 1 ; `historique_emetteur` puis `fraudes_connues_destinataire` 1.

**Réserve.** L'essai mesure la validité et la diversité des plans, pas la qualité des décisions : le plan ne décide pas et le planificateur n'est pas branché dans le workflow `90_workflow_langgraph.py`. Un seul modèle, un seul run, 20 transactions.

### 4.15 Topologie superviseur (tâche 10, 19/12/2026)

**Principe.** `scripts/superviseur.py` met en œuvre la topologie superviseur (chapitre 5, tâche 10) : deux agents LLM spécialisés, l'agent comportemental (outil `historique_emetteur`) et l'agent graphe (outil `voisinage_destinataire`). Chaque agent a son propre prompt, son propre outil et un contexte étanche (il ne voit pas l'avis de l'autre). L'arbitre joue le superviseur : il reçoit les deux avis avec leurs justifications, le risque calibré, les raisons et la décision des règles, puis décide avec le contrôle assoupli, une relance et un repli sur les règles.

**Fichiers.** `scripts/superviseur.py`, `scripts/test_superviseur.py` (13 tests à faux LLM), `scripts/170_topologie_superviseur.py`, `docs/topologie_superviseur.mmd`. Sorties : `data/decisions_topologie_superviseur.parquet`, `results/traces_topologie_superviseur.jsonl`.

**Essai.** `python scripts/test_superviseur.py` : OK, 13 tests. `python scripts/170_topologie_superviseur.py --n 30 --sans-suggestion` sur 30 transactions tirées de la zone grise du test (`default_rng(0)`, sans décision suggérée).

| Mesure | Résultat |
|---|---|
| Transactions | 30 |
| Agent comportement | 30/30 avis valides ; 27 `incertain`, 3 `legitime` ; outil appelé 30/30 ; 25,3 s ; 659 jetons entrée / 112 sortie |
| Agent graphe | 30/30 avis valides ; 30 `incertain` ; outil appelé 30/30 ; 17,9 s ; 632 jetons entrée / 68 sortie |
| Accord comportement / graphe | 27/30 (3 désaccords) |
| Superviseur | 30/30 décisions `verifier` ; mode `llm:ollama_outils` 30/30 (0 repli) ; 21,8 s ; 450 jetons entrée / 66 sortie |
| Écart moyen au coût des règles | 0,007 |
| Divergences acceptées / absurdes | 1 / 0 |
| Latence moyenne par transaction | 65,0 s (1 978 s pour le run, environ 33 min) |
| Coût sur l'échantillon (c_revue = 0,5) | superviseur 15,0 ; règles seules 14,5 |

- **Lecture.** Les deux agents et le superviseur répondent de façon valide sur les 30 transactions, sans repli, et les deux agents appellent leur outil 30 fois sur 30. Le superviseur choisit toujours `verifier`. Les règles donnent aussi `verifier` pour 29 transactions sur 30 ; la 30e décision diffère et coûte 0 pour les règles contre 0,5 pour le superviseur. Le superviseur ne bat donc pas les règles sur cet échantillon : la topologie montre surtout que le mécanisme fonctionne (agents séparés, avis transmis, garde-fou).
- **Réserve.** 30 transactions, un seul modèle, un seul prompt, un seul run ; le coût est presque uniquement du coût de revue (30 revues sur 30) ; la qualité des avis des agents n'est pas évaluée séparément ; résultat non généralisable.

### 4.16 Courbe des jetons par tour (tâche 11, 19/12/2026)

**Principe.** `scripts/165_courbe_tokens.py` lit une ou plusieurs traces JSONL (champ `llm_tokens_json` ou `plan_tokens_json`) et calcule les jetons moyens par tour de la boucle LLM. Il écrit `results/tokens_par_tour.csv` et, si matplotlib est installé, la figure `results/tokens_par_tour.png`.

**Commande.** `python scripts/165_courbe_tokens.py results/traces_protocole_H3_llm.jsonl` (traces du protocole H3, 100 transactions).

| Tour | Appels | Jetons entrée moyens | Jetons sortie moyens | Jetons total moyens |
|---|---|---|---|---|
| 1 | 100 | 524 | 260 | 784 |
| 2 | 97 | 592 | 50 | 642 |

- **Lecture.** Le tour 1 est l'appel qui choisit les outils : il produit en moyenne 260 jetons de sortie. 97 transactions sur 100 font un tour 2 : le prompt grossit (592 jetons d'entrée, environ +68) et la sortie tombe à 50 jetons, car le tour 2 ne fait plus que rendre la décision finale. 3 transactions s'arrêtent au tour 1.
- **Réserve.** Une seule trace (protocole H3), un seul modèle ; la figure n'a pas pu être tracée sur le poste de calcul (matplotlib absent), seul le CSV est produit.

### 4.17. Chapitre 5 : superviseur planificateur

- Scripts : `plan_agents.py`, `190_workflow_planifie.py`, `191_eval_demandes.py`, `diag_plan.py`, `test_plan_agents.py` (19 tests).
- Run de 30 transactions : 4007 s au total. Sorties : `data/decisions_workflow_planifie.parquet`, `results/traces_workflow_planifie.jsonl`.
- Démo avec LLM simulé : `data/demo_hitl.parquet`, `results/demo_hitl.jsonl`.
- Prévoir environ 67 minutes pour le run complet sur ce PC (et non 45).

## 5. Constats confirmés

- [x] Les fraudes visent surtout des comptes neufs.
- [x] Les destinataires de fraude ne sont presque jamais réutilisés : pas de réseau de type collecteur.
- [x] Pris seul, `score_graphe` donne un signal faible (PR-AUC test ≈ 1,8 fois le taux de fraude).
- [x] Combiné au comportement, le graphe apporte un gain en fusion : +0,141 de PR-AUC en test à protocole identique (section 4.5).
- [x] L'heure du jour (`step % 24`) est une variable propre à la simulation : le trafic légitime suit un cycle jour/nuit, pas la fraude ; sans elle, la fusion passe de 0,610 à 0,540 en test (section 4.5).
- [x] Les soldes du destinataire donnent un signal très fort (à traiter en ablation « avec / sans »).
- [x] Dérive : le volume légitime s'effondre après le step 400.
- [x] Le graphe est un ensemble d'étoiles : PageRank équivaut au degré entrant et Louvain redonne les composantes connexes (section 6).
- [x] Un LLM de 3 milliards de paramètres (qwen2.5:3b) répond « vérifier » pour 100 % de 100 transactions de la zone grise, avec ou sans la décision suggérée : il égale « tout vérifier » et ne bat pas les règles (section 4.10).
- [x] Avec les seuils dérivés des coûts, l'arbitre à règles n'autorise rien en zone grise et égale presque « tout vérifier » (gain de 0,7 % du coût global à c_revue = 0,5, sections 4.6 et 4.8).
- [x] Avec la boucle d'outils, `qwen2.5:3b` appelle des outils de lui-même (30 transactions sur 30 en version 2, avec des choix différents d'une transaction à l'autre) mais reproduit les règles à 100 %, parce que le contrôle de cohérence n'accepte que cette décision ; la fiabilité dépend des garde-fous (outils consultés une fois, réponse JSON imposée, délai 900 s) : 21 replis sur 30 en version 1, 0 en version 2 (section 4.12).
- [x] Avec le contrôle assoupli et les outils MCP (protocole H3, 100 transactions), le LLM diverge 2 fois des règles (règles `bloquer` → LLM `verifier`), sans décision absurde ; coût 50,0 contre 49,0 pour les règles, IC 95 % [+0,0 ; +2,0] : H3 n'est toujours pas soutenue (section 4.13).
- [x] Latence avec outils : environ 53 s par transaction en version 2, 61,8 s avec le serveur MCP ; environ 53 h pour toute la zone grise du test (extrapolation).
- [x] Planificateur (section 4.14) : un seul appel LLM produit un plan JSON valide pour 20 transactions sur 20 (0 relance), avec 6 séquences d'outils distinctes ; les plans ne sont pas des décisions, le planificateur n'est pas branché dans le workflow (section 4.14). Le plan s'arrête à la première étape en échec ; pas de chaînage de données entre étapes (les outils ne prennent que `transaction_id`).
- [x] Topologie superviseur (section 4.15) : sur 30 transactions, les deux agents et le superviseur répondent 30 fois sur 30 sans repli, chacun appelle son outil 30 fois sur 30 ; le superviseur choisit toujours `verifier` et coûte 15,0 contre 14,5 pour les règles (écart +0,5) : pas de gain de coût.

## 6. Pourquoi PageRank et communautés n'ont pas été ajoutés aux features

Le membre A avait cité PageRank et la communauté parmi les features possibles. Le script 50 (`scripts/50_structure_graphe.py`) mesure la structure du graphe complet de PaySim (transactions TRANSFER et CASH_OUT) :

| Mesure | Résultat |
|---|---|
| Graphe | 3 277 509 noeuds et 2 770 409 arêtes |
| Composantes connexes (faibles) | 507 100 ; la plus grande compte 90 noeuds (pas de composante géante) |
| Répartition | 127 990 composantes de taille 2, 79 088 de taille 3, 300 022 de taille 4 ou plus |
| Corrélation de Spearman PageRank / degré entrant (destinataires) | 1,000 |
| Communautés Louvain | 507 100 : exactement les composantes connexes (taille médiane 4, maximum 90) |
| Corrélation de Spearman taille de communauté / degré entrant (destinataires) | 0,995 |

Interprétation : le graphe est un ensemble d'étoiles indépendantes (presque tous les émetteurs n'ont qu'une transaction ; les destinataires de fraude sont presque toujours distincts). PageRank n'y est qu'un reclassement du degré entrant, et la communauté de Louvain n'est que la taille de l'étoile. Les ajouter n'apporterait aucune information par rapport aux features de comptage déjà livrées.

Précision de méthode : ce diagnostic utilise le graphe complet, donc le futur. Il décrit la structure du jeu de données, mais ne doit jamais servir à fabriquer des features (fuite). Pour une feature de graphe valide, il faudrait des instantanés calculés avec les seules arêtes passées (toutes les 24 steps).

À revoir si le projet passe à un jeu de données doté d'une vraie structure (IEEE-CIS : cartes, emails, appareils partagés).

## 7. Limites et hypothèses à écrire dans le rapport

- Sur PaySim, le graphe est très peu structuré : résultat négatif à présenter comme tel (section 6).
- Les « features de graphe » livrées sont des comptages sur le graphe temporel implicite (pandas, numpy). Elles ne reposent ni sur Neo4j ni sur NetworkX. PageRank et communautés sont absents du livrable, par choix argumenté.
- Les labels « connus avec retard » de val et test proviennent d'autres lignes de val et test (cohérent avec le contrat, mais c'est une hypothèse de rétroaction des labels).
- Le taux de fraude change fortement entre train, val et test : comparer les métriques à la prévalence.
- Les features `dest_age_steps` et `dest_gap_last_in` sont corrélées au temps, donc à la dérive.
- Scripts exécutés avec Python 3.14 et pandas 3.0.0 ; `random_state=42` fixé, mais de petites différences numériques sont possibles entre machines (threads, versions).
- Le diagnostic des soldes du destinataire est un essai unique, non optimisé.
- Variables propres à la simulation PaySim (heure du jour, soldes) : elles rendent la fraude plus facile à détecter et doivent être traitées en ablation. La colonne `score_comportement_bal` de `behavior_scores.parquet` utilise les soldes de l'émetteur : ne pas l'utiliser dans la fusion ni dans l'arbitre.
- Dans le mode par défaut, les outils de l'arbitre sont des tables précalculées dont les résultats sont injectés dans le contexte (le LLM ne choisit pas l'outil). Dans le mode `ollama_outils`, le LLM choisit s'il les consulte (une seule fois), mais ni le flux du workflow, ni le nombre de tours, ni la règle de repli.
- **Le gain de l'arbitre à règles est très faible** : coût global 7 535 contre 7 585 pour « tout vérifier » à c_revue = 0,5 (0,7 %). Il n'autorise aucune transaction en zone grise. Appris sur la validation (12,9 % de fraudes en zone grise) et appliqué à un test à 22,7 %, il est sensible à la dérive : avec le seuil de 0,0476, il perdait de l'argent (section 4.9). Le seuil de 0,025, dérivé des coûts, a été adopté après cette observation.
- Les 289 fraudes autorisées en zone claire (coût 5 780, 76 % du coût global) dominent le coût et ne dépendent pas de l'arbitre : le seuil bas, même abaissé à 0,025, ne tient pas sous dérive (0,24 % de fraudes en zone « autoriser » en validation, 0,73 % en test).
- Le coût d'une revue humaine (0,5) est une hypothèse du projet, confirmée par le membre A comme telle ; la revue est supposée correcte. Les conclusions sur l'arbitre dépendent de ce paramètre.
- Évaluation du LLM exploratoire : un seul modèle de 3 milliards de paramètres sur CPU, un seul prompt, 100 transactions (21 fraudes), un seul run ; latence d'environ 21 s par transaction, qui interdit un usage sur toute la zone grise avec ce matériel.
- Boucle d'outils (section 4.12) : échantillon de 30 transactions et 5 fraudes ; version 2 décidée après avoir vu les échecs de la version 1 ; un seul run par essai ; le contrôle de cohérence strict n'accepte que la décision des règles ; le choix des outils n'est pas évalué ; une seule relance observée ; 53 s par transaction.
- Protocole H3 (section 4.13) : 100 transactions (21 fraudes), un seul modèle, un seul prompt, un seul run, 3 replis ; le contrôle assoupli permet de diverger des règles (2 divergences, 0 absurde), mais l'IC 95 % de l'écart de coût [+0,0 ; +2,0] ne montre pas de gain ; bootstrap par blocs de 24 steps (6 blocs, 2 000 tirages) ; le choix des outils n'est pas évalué ; latence 61,8 s par transaction.
- Le tableau de bord (Streamlit, avec une version HTML de secours) et la démonstration affichent des résultats déjà calculés : ils ne traitent pas de nouvelles transactions en direct.
- Neo4j, GDS et Cypher n'ont pas été utilisés (plan B prévu par le plan : pandas, numpy, igraph) : l'arbitre n'a pas de requêtes Cypher et l'apport d'une base de graphe native n'a pas été mesuré. Sur PaySim, dont le graphe est un ensemble d'étoiles, il serait probablement faible : hypothèse non testée.
- Les fichiers `.parquet` du dépôt sont gérés par Git LFS : un clone sans `git lfs pull` ne contient que des pointeurs de quelques centaines d'octets.
- Planificateur (section 4.14) : l'essai mesure la validité et la diversité des plans, pas la qualité des décisions ; le plan ne décide pas et le planificateur n'est pas branché dans `90_workflow_langgraph.py` ; un seul modèle, un seul run, 20 transactions.
- Topologie superviseur (section 4.15) : 30 transactions, un seul modèle, un seul run ; les deux agents et le superviseur répondent 30 fois sur 30 sans repli, mais le superviseur choisit toujours `verifier` (coût 15,0 contre 14,5 pour les règles) ; la qualité des avis des agents n'est pas évaluée ; latence de 65,0 s par transaction ; résultat non généralisable.

## 8. Questions ouvertes (à trancher avec le membre A)

- [x] Qui traite les soldes du destinataire (`oldbalanceDest`, `newbalanceDest`) ? Le contrat attribue les « soldes » au membre A sans préciser émetteur ou destinataire. Si personne ne les traite, l'écrire dans les limites.
- [x] Option hybride avec IEEE-CIS : abandonnée d'un commun accord (délai du 12/12) ; à citer comme perspective.
- [x] Absence de PageRank et de communauté dans le livrable : acceptée par le membre A (section 6).
- [x] Ablation du rapport : le membre A garde ses chiffres (comportement seul 0,520 : tout le train, 40 arbres fixes) et cite les miens avec mon protocole (0,469 : pas de 100 steps et arrêt précoce).
- [x] Coût d'une revue humaine : 0,5, confirmé comme hypothèse. « Vérifier » = revue payée à 0,5, relecteur supposé correct.
- [x] Seuil d'autorisation : seuil_bas = c_rev / c_FN = 0,025 ; seuil_haut = 1 − c_rev / c_FP = 0,5. Le membre A a recalculé ses zones et ajouté `c_rev` à `seuils.json`.
- [x] Fichiers `data/*.parquet` : suivis par Git LFS (décision du membre A), à conserver ainsi. Les fichiers fournis ou livrés (`paysim_split`, `behavior_scores`, `risque_calibre`, `decisions_arbitre`, `decisions_llm`) sont dans le dépôt ; seuls `graph_features_base.parquet` et `graph_features.parquet` ne sont pas versionnés : ils se régénèrent avec les scripts 10 et 20 (voir `README.md`).
- [x] Interface entre l'évaluateur (A) et l'arbitre (B) : `risque_calibre.parquet` (`transaction_id`, `split`, `isFraud`, `risque`, `raisons`) et `seuils.json`, vérifiés par le script 70.
- [x] Contrôle de cohérence : rendu moins strict (18/12/2026, sans attendre la validation du membre A) : marge de 0,5 sur le coût espéré et respect du sens des seuils (`controler_decision`). Le LLM peut diverger des règles ; 2 divergences acceptées, 0 absurde sur 100 (section 4.13).

## 9. À faire

### Livraison de la partie graphe et de l'arbitre
- [x] Partie graphe, ablation (script 60), vérification de `risque_calibre` (script 70), arbitre (script 80), workflow (script 90), coût global (script 95) : exécutés, journalisés, pull requests #1 et #2 fusionnées.
- [x] Scripts 70 à 95 relancés avec les seuils dérivés des coûts (`seuils.json` du membre A avec `c_rev`).
- [x] Commiter et pousser les logs et résultats actuels (`git add scripts docs results README_membre_B.md`), puis ouvrir la pull request.
- [x] Envoyer `data/decisions_arbitre.parquet` (seuils dérivés des coûts) au membre A.
- [x] Livrer le résultat : le membre A relance les scripts 10, 20 puis 40 de son côté, ou récupère `data/graph_features.parquet` par clé USB.

### Vrai LLM
- [x] Ollama installé, modèle `qwen2.5:3b` téléchargé, test à 20 transactions (511 s, 20 réponses valides), puis 100 transactions dans chaque condition (avec et sans décision suggérée) ; analyse par `scripts/100_analyse_llm.py` (section 4.10).
- [x] Variante où le LLM choisit lui-même les outils : réalisée (section 4.12), après une première décision de l'abandonner. Outils `historique_emetteur` et `voisinage_destinataire` via `/api/chat`, plafond de tours, une relance, repli sur les règles, trace JSONL, 10 tests.
- [x] Essais sur 30 transactions (versions 1 et 2) et analyse par le script 100.
- [x] Gabarit de la grille 0/1 des justifications généré (60 lignes).
- [x] Grille notée : `results/grille_justifications_outils_v2_note.csv` (60 justifications, 240 notes) ; moyennes dans la section 6.6 du rapport. Notation : notée par Wijdane Bassiry et Grandi Soukaina, chacun sur l'ensemble des 60 lignes.
- [x] Transaction 6313126 : `voisinage_destinataire` a bien été appelé et a renvoyé `dest_gap_last_in` = NaN (destinataire jamais vu) ; la justification « non disponible » du LLM est exacte.
- [x] `python -m pytest scripts/test_arbitre_agentique.py` : 10 tests passent sur le poste (11/12/2026).
- [x] Planificateur (tâche 6) : `scripts/planificateur.py` (un appel LLM par transaction, plan JSON validé par Pydantic, une relance, exécution par l'hôte via MCP), 2 outils MCP ajoutés, 17 tests (`scripts/test_planificateur.py`), essai sur 20 transactions (section 4.14).
- [x] Topologie superviseur (tâche 10) : `scripts/superviseur.py` (deux agents spécialisés, superviseur), 13 tests (`scripts/test_superviseur.py`), essai réel sur 30 transactions (section 4.15).
- [x] Courbe des jetons par tour (tâche 11) : `scripts/165_courbe_tokens.py`, `results/tokens_par_tour.csv` (tour 1 : 100 appels, 784 jetons ; tour 2 : 97 appels, 642 jetons ; section 4.16).

### Démonstration et mesures
- [x] Démonstration (console et notebook) et tableau de bord HTML autonome (section 4.11).
- [x] Tableau de bord Streamlit lancé avec `python -m streamlit run app_streamlit.py` : les cinq onglets s'affichent sans erreur sur les vraies données (10/12/2026).
- [x] Question de recherche et réponses de l'étude rédigées (`docs/question_de_recherche.md`),validée par le membre A
- [x] Mesures : taux d'appels du LLM (100 % de la zone grise, environ 8,2 % des transactions du test), escalades humaines (100 % avec le LLM, 98 % avec les règles sur l'échantillon), coût, latence (section 4.10).
- [x] Tableau final « fusion + arbitre » avec le membre A (coût global : script 95).

### Rendu
- [x] Rédiger la section du rapport (architecture, graphe, partie agentique, limites).
- [x] Mettre à jour `docs/rapport_B.md` (sections 4.4, 4.5, 6, 7, 9, 10) et remplacer « système multi-agents » dans `app_streamlit.py`.
- [x] Mettre à jour `docs/question_de_recherche.md` (réponse à H3, 18/12/2026), `docs/rapport_B.md` et `docs/tableau_final.md` avec le protocole H3 (section 4.13).
- [x] Mettre à jour les tableaux du `README.md` (résultats, LLM/protocole H3, planificateur, topologie superviseur, commandes de reproduction) et `docs/rapport_B.md`.
- [x] Mettre à jour le journal, le rapport et le README avec les chiffres de la topologie superviseur (section 4.15).
- [ ] Faire relire les sections 4.12, 4.13 et 4.14 par le membre A.
- [x] Commiter les tâches 1 à 7 (serveur MCP, orchestrateur, protocole H3, garde-fou assoupli, analyse, planificateur) sur la branche `membre-b` (commit `2b43c2f`, 19/12/2026), tests unitaires passés avant fusion.
- [x] Pousser les scripts, les traces et les résultats sur `origin/membre-b` (19/12/2026), branche `tache1-mcp` supprimée ; les Parquet de `data/` restent non versionnés.
- [ ] Faire relire par le membre A et ouvrir une pull request `membre-b` → `main` si demandé.
- [ ] Relecture croisée avec le membre A et préparation de la démonstration.

## 10. Reproduire les résultats

```powershell
pip install -r requirements.txt
git lfs pull
python scripts/10_features_destinataire.py
python scripts/20_score_graphe_oof.py
python scripts/30_diagnostic_signal.py --ablation
python scripts/40_verifier_livrable.py
python scripts/50_structure_graphe.py
python scripts/60_ablation_meme_protocole.py
python scripts/70_verifier_risque.py
python scripts/80_arbitre_regles.py
python scripts/90_workflow_langgraph.py
python scripts/95_cout_global.py
python scripts/100_analyse_llm.py data/decisions_llm.parquet --nom llm_avec_suggestion   # après un run du script 90 avec --llm ollama
python test_outils.py                        # le modèle sait-il appeler un outil ? (Ollama doit tourner)
python -m pytest scripts/test_arbitre_agentique.py   # 18 tests de la boucle d'outils, sans Ollama
python scripts/test_serveur_mcp.py           # serveur MCP : outils, ressources, prompt
python scripts/90_workflow_langgraph.py --llm ollama_outils --n 30 --sans-suggestion --trace-jsonl results/traces_outils_v2.jsonl --sortie data/decisions_outils_v2.parquet   # environ 30 min
python scripts/100_analyse_llm.py data/decisions_outils_v2.parquet --nom llm_outils_v2   # écrit results/llm_analyse.csv : le copier avant de le restaurer
python scripts/130_eval_justifications.py data/decisions_arbitre.parquet data/decisions_outils_v2.parquet --sortie results/grille_justifications_outils_v2.csv
python scripts/test_planificateur.py            # 17 tests du planificateur, sans Ollama
python scripts/150_essai_planificateur.py --n 20 --sans-suggestion   # planificateur, environ 8 min (Ollama doit tourner)
python scripts/test_superviseur.py            # 13 tests de la topologie superviseur, sans Ollama
python scripts/170_topologie_superviseur.py --n 30 --sans-suggestion   # topologie superviseur, environ 33 min (Ollama doit tourner)
python scripts/165_courbe_tokens.py results/traces_protocole_H3_llm.jsonl   # courbe des jetons par tour (tâche 11)
python scripts/90_workflow_langgraph.py --llm aucun --n 100 --sortie data/decisions_protocole_H3_regles.parquet --trace-jsonl results/traces_protocole_H3_regles.jsonl
python scripts/90_workflow_langgraph.py --llm ollama_outils --n 100 --sans-suggestion --sortie data/decisions_protocole_H3_llm.parquet --trace-jsonl results/traces_protocole_H3_llm.jsonl   # protocole H3, environ 1 h 45 (Ollama doit tourner)
python scripts/140_analyse_protocole_h3.py   # bootstrap par blocs de 24 steps, 2 000 tirages
python scripts/90_workflow_langgraph.py --llm ollama_outils --n 5 --sans-suggestion --sortie data/test_tache7.parquet --trace-jsonl results/test_tache7.jsonl   # tâche 7, environ 7 min (Ollama doit tourner)
python scripts/test_plan_agents.py                              # 19 tests
python scripts/190_workflow_planifie.py --llm faux --n 20       # plomberie, sans Ollama
python scripts/190_workflow_planifie.py --n 30                  # Ollama, environ 67 min
python -m streamlit run app_streamlit.py     # tableau de bord Streamlit
python scripts/110_dashboard_html.py        # version HTML de secours : ouvrir results/dashboard_fraude.html
python demo_membre_B.py                      # démonstration en console