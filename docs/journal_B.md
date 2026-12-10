# Journal de bord, membre B (système : graphe, score_graphe, partie agentique)

Projet 35 : détection de fraude transactionnelle multi-signaux.
Dernière mise à jour : 10/12/2026. Scripts 10 à 50 exécutés les 22 et 23/11/2026 ; script 60 inchangé (il entraîne ses propres modèles) ; scripts 70 à 95 relancés avec les seuils dérivés des coûts (`seuil_bas` = c_rev / c_FN = 0,025, `seuil_haut` = 0,5, clé `c_rev` ajoutée à `seuils.json` par le membre A). `risque_calibre.parquet` (version 2, agent comportemental corrigé par le membre A) n'a pas changé. Le vrai LLM (qwen2.5:3b via Ollama) a été évalué le 07/12/2026 sur 100 transactions de la zone grise (section 4.10). Les sections 4.6 à 4.8 et 4.10 contiennent les chiffres actuels ; les versions précédentes ne figurent qu'en 4.9, pour mémoire.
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
- Client LLM interchangeable (`--llm aucun | faux | faux_invalide | ollama`). Le LLM n'est appelé qu'en zone grise, à température 0 ; sa réponse doit être un JSON valide (décision autorisée, justification non vide), sinon l'arbitre se replie sur les règles. Le faux LLM valide la plomberie (200 appels, 200 réponses valides, 0 repli, coût 97,0 identique aux règles) et ne produit aucun résultat à citer ; le faux LLM invalide valide le repli (100 appels, 0 réponse valide, 100 replis, coût 49,0 identique aux règles).
- Le vrai LLM (Ollama, qwen2.5:3b) a finalement pu être téléchargé et évalué sur un échantillon : section 4.10.
- Les « outils » (historique de l'émetteur, voisinage du destinataire) sont des consultations de tables calculées à l'avance sur le passé uniquement : leurs résultats sont injectés dans le contexte de l'arbitre, le LLM ne choisit pas quel outil appeler. Variante plus agentique possible : un premier appel où le LLM choisit les outils, puis un second avec leurs résultats.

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
- Les outils de l'arbitre sont des tables précalculées dont les résultats sont injectés dans le contexte (le LLM ne choisit pas l'outil).
- **Le gain de l'arbitre à règles est très faible** : coût global 7 535 contre 7 585 pour « tout vérifier » à c_revue = 0,5 (0,7 %). Il n'autorise aucune transaction en zone grise. Appris sur la validation (12,9 % de fraudes en zone grise) et appliqué à un test à 22,7 %, il est sensible à la dérive : avec le seuil de 0,0476, il perdait de l'argent (section 4.9). Le seuil de 0,025, dérivé des coûts, a été adopté après cette observation.
- Les 289 fraudes autorisées en zone claire (coût 5 780, 76 % du coût global) dominent le coût et ne dépendent pas de l'arbitre : le seuil bas, même abaissé à 0,025, ne tient pas sous dérive (0,24 % de fraudes en zone « autoriser » en validation, 0,73 % en test).
- Le coût d'une revue humaine (0,5) est une hypothèse du projet, confirmée par le membre A comme telle ; la revue est supposée correcte. Les conclusions sur l'arbitre dépendent de ce paramètre.
- Évaluation du LLM exploratoire : un seul modèle de 3 milliards de paramètres sur CPU, un seul prompt, 100 transactions (21 fraudes), un seul run ; latence d'environ 21 s par transaction, qui interdit un usage sur toute la zone grise avec ce matériel.
- Le tableau de bord (Streamlit, avec une version HTML de secours) et la démonstration affichent des résultats déjà calculés : ils ne traitent pas de nouvelles transactions en direct.
- Neo4j, GDS et Cypher n'ont pas été utilisés (plan B prévu par le plan : pandas, numpy, igraph) : l'arbitre n'a pas de requêtes Cypher et l'apport d'une base de graphe native n'a pas été mesuré. Sur PaySim, dont le graphe est un ensemble d'étoiles, il serait probablement faible : hypothèse non testée.
- Les fichiers `.parquet` du dépôt sont gérés par Git LFS : un clone sans `git lfs pull` ne contient que des pointeurs de quelques centaines d'octets.

## 8. Questions ouvertes (à trancher avec le membre A)

- [x] Qui traite les soldes du destinataire (`oldbalanceDest`, `newbalanceDest`) ? Le contrat attribue les « soldes » au membre A sans préciser émetteur ou destinataire. Si personne ne les traite, l'écrire dans les limites.
- [x] Option hybride avec IEEE-CIS : abandonnée d'un commun accord (délai du 12/12) ; à citer comme perspective.
- [x] Absence de PageRank et de communauté dans le livrable : acceptée par le membre A (section 6).
- [x] Ablation du rapport : le membre A garde ses chiffres (comportement seul 0,520 : tout le train, 40 arbres fixes) et cite les miens avec mon protocole (0,469 : pas de 100 steps et arrêt précoce).
- [x] Coût d'une revue humaine : 0,5, confirmé comme hypothèse. « Vérifier » = revue payée à 0,5, relecteur supposé correct.
- [x] Seuil d'autorisation : seuil_bas = c_rev / c_FN = 0,025 ; seuil_haut = 1 − c_rev / c_FP = 0,5. Le membre A a recalculé ses zones et ajouté `c_rev` à `seuils.json`.
- [x] Fichiers `data/*.parquet` : suivis par Git LFS (décision du membre A), à conserver ainsi. Les fichiers fournis ou livrés (`paysim_split`, `behavior_scores`, `risque_calibre`, `decisions_arbitre`, `decisions_llm`) sont dans le dépôt ; seuls `graph_features_base.parquet` et `graph_features.parquet` ne sont pas versionnés : ils se régénèrent avec les scripts 10 et 20 (voir `README.md`).
- [x] Interface entre l'évaluateur (A) et l'arbitre (B) : `risque_calibre.parquet` (`transaction_id`, `split`, `isFraud`, `risque`, `raisons`) et `seuils.json`, vérifiés par le script 70.

## 9. À faire

### Livraison de la partie graphe et de l'arbitre
- [x] Partie graphe, ablation (script 60), vérification de `risque_calibre` (script 70), arbitre (script 80), workflow (script 90), coût global (script 95) : exécutés, journalisés, pull requests #1 et #2 fusionnées.
- [x] Scripts 70 à 95 relancés avec les seuils dérivés des coûts (`seuils.json` du membre A avec `c_rev`).
- [x] Commiter et pousser les logs et résultats actuels (`git add scripts docs results README_membre_B.md`), puis ouvrir la pull request.
- [x] Envoyer `data/decisions_arbitre.parquet` (seuils dérivés des coûts) au membre A.
- [x] Livrer le résultat : le membre A relance les scripts 10, 20 puis 40 de son côté, ou récupère `data/graph_features.parquet` par clé USB.

### Vrai LLM
- [x] Ollama installé, modèle `qwen2.5:3b` téléchargé, test à 20 transactions (511 s, 20 réponses valides), puis 100 transactions dans chaque condition (avec et sans décision suggérée) ; analyse par `scripts/100_analyse_llm.py` (section 4.10).
-[x] Variante où le LLM choisit lui-même les outils : abandonnée (le LLM ne bat pas les règles, et la latence interdit des appels supplémentaires). À citer comme perspective.

### Démonstration et mesures
- [x] Démonstration (console et notebook) et tableau de bord HTML autonome (section 4.11).
- [x] Tableau de bord Streamlit lancé avec `python -m streamlit run app_streamlit.py` : les cinq onglets s'affichent sans erreur sur les vraies données (10/12/2026).
- [x] Question de recherche et réponses de l'étude rédigées (`docs/question_de_recherche.md`),validée par le membre A
- [x] Mesures : taux d'appels du LLM (100 % de la zone grise, environ 8,2 % des transactions du test), escalades humaines (100 % avec le LLM, 98 % avec les règles sur l'échantillon), coût, latence (section 4.10).
- [x] Tableau final « fusion + arbitre » avec le membre A (coût global : script 95).

### Rendu
- [x] Rédiger la section du rapport (architecture, graphe, partie agentique, limites).
- [ ] Relecture croisée avec le membre A et préparation de la démonstration.

## 10. Reproduire les résultats

```powershell
pip install -r requirements.txt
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
python -m streamlit run app_streamlit.py     # tableau de bord Streamlit
python scripts/110_dashboard_html.py        # version HTML de secours : ouvrir results/dashboard_fraude.html
python demo_membre_B.py                      # démonstration en console
```
(le script 50 demande `igraph` : `pip install igraph`)