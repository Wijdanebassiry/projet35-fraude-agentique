# Journal de bord, membre B (système : graphe, score_graphe, partie agentique)

Projet 35 : détection de fraude transactionnelle multi-signaux.
Dernière mise à jour : 04/12/2026. Scripts 10 à 50 exécutés les 22 et 23/11/2026 ; scripts 60 à 80 exécutés ensuite (voir les logs).
Ce journal sert de base à la section « architecture, graphe, partie agentique, limites » du rapport.

## 1. Environnement utilisé

| Élément | Valeur |
|---|---|
| Système | Windows (PowerShell) |
| Python utilisé pour les scripts | 3.14.0 (installation globale, paquets en mode utilisateur) |
| Bibliothèques | pandas 3.0.0, numpy 2.4.0, scipy 1.17.0, scikit-learn 1.8.0, pyarrow 26.0.1, lightgbm 4.7.0, igraph (script 50 uniquement) |
| Environnement virtuel `.venv-b` | Python 3.12.7, non utilisé pour ces exécutions |
| Données | `data/paysim_split.parquet` (2 770 409 lignes, 126 171 146 octets) et `data/behavior_scores.parquet`, fournis par le membre A |

## 2. Décisions prises

- **Neo4j et Docker mis en pause.** Le téléchargement de l'image (~313 Mo) n'a pas pu aboutir : la connexion plafonnait à environ 17 Ko/s et coupait régulièrement. Les features sont donc calculées en pandas/numpy. Neo4j reste un objectif si l'image peut être récupérée (par exemple via une archive `docker save` du membre A).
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
| Script 60 : ablation à protocole identique (comportement, graphe, fusion) | Exécuté, résultats en section 4.5 |
| Script 70 : conformité de `risque_calibre.parquet` (colonnes, splits, zones du test : 39 847 / 3 051 / 652) | Conforme au notebook du membre A |
| Script 80 : arbitre à règles, journal des décisions de la zone grise du test (3 051 lignes, aucune colonne `isFraud`, mêmes `transaction_id` que la zone grise) | Exécuté, résultats en section 4.6 |
| Script 90 : workflow LangGraph ; zone grise complète en règles seules : décisions, justifications et probabilités identiques au script 80 | Cohérent (vrai), résultats en section 4.7 |
| Script 90 : routage sur 400 transactions du test (372 zone « autoriser », 6 « bloquer », 22 grise) ; faux LLM valide (200 réponses valides) ; faux LLM invalide (repli sur les règles) | Fonctionne, voir `docs/logs/sortie_90.txt` |
| Script 95 : coût global sur tout le test (zones claires + zone grise) | Résultats en section 4.8 |

Fichiers de preuve : `docs/logs/sortie_10.txt`, `sortie_20.txt`, `sortie_30.txt`, `sortie_40.txt`, `sortie_50.txt`, `sortie_60.txt`, `sortie_70.txt`, `sortie_80.txt`, `sortie_90.txt`.

## 4. Résultats

### 4.1 score_graphe seul (script 20)

| Découpage | PR-AUC | Taux de fraude | PR-AUC / taux de fraude | Rappel à FPR 1 % |
|---|---|---|---|---|
| Train (out-of-fold) | 0,005 | 0,0021 | ≈ 2,4 | 0,009 |
| Val (steps 501 à 600) | 0,030 | 0,0130 | ≈ 2,3 | 0,005 |
| Test (steps > 600) | 0,065 | 0,0367 | ≈ 1,8 | 0,007 |

Repère fourni par le membre A pour le comportement seul : PR-AUC test 0,11 et rappel à FPR 1 % de 0.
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

Pourquoi : dans `results/ablation.csv` du membre A, le « comportement seul » (PR-AUC test 0,117) et la fusion (0,604) ne sont pas entraînés avec les mêmes réglages (nombre d'arbres, pondération des classes, lignes d'entraînement). Le script 60 entraîne tous les modèles avec les mêmes lignes (steps 101 à 500), les mêmes hyperparamètres et le même arrêt précoce : les lignes du tableau ne diffèrent que par les variables utilisées. Les variables de comportement sont celles du notebook du membre A, sans les soldes.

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
- Écart avec `results/ablation.csv` du membre A (comportement seul 0,117) : les réglages ne sont pas les mêmes. À discuter avec le membre A pour refaire l'ablation du rapport à protocole identique.

### 4.6 Arbitre v1 à règles (script 80)

Zone grise définie par `seuils.json` (c_FP = 1, c_FN = 20, seuil_bas = 1/21 ≈ 0,0476, seuil_haut = 0,5) : validation 3 179 lignes (446 fraudes), test 3 051 lignes (644 fraudes). L'arbitre applique des règles apprises (arbre de profondeur 3) sur la zone grise de la **validation** uniquement, à partir de deux outils calculés sur le passé : historique de l'émetteur et voisinage du destinataire. Il ne lit jamais `isFraud` pour décider. Décision : probabilité estimée < seuil_bas → autoriser ; ≥ seuil_haut → bloquer ; sinon → vérifier.

| Politique sur la zone grise du test | Autorisées | Vérifiées | Bloquées | Fraudes autorisées à tort | Légitimes bloquées | Coût (c_revue = 0,5) |
|---|---|---|---|---|---|---|
| Tout vérifier (sans arbitre) | 0 | 3 051 | 0 | 0 | 0 | 1 525,5 |
| Tout bloquer | 0 | 0 | 3 051 | 0 | 2 407 | 2 407,0 |
| Arbitre à règles | 214 | 2 734 | 103 | 0 | 27 | 1 394,0 |

PR-AUC dans la zone grise : validation (validation croisée) risque seul 0,235 contre arbitre 0,278 ; test risque seul 0,265 contre arbitre 0,350.
Décisions sur le test : 214 autorisées (0 fraude), 2 734 à vérifier (568 fraudes), 103 bloquées (76 fraudes, 27 légitimes).

Lecture et limites :
- L'arbitre à règles ne tranche que 317 transactions sur 3 051 (environ 10 %) ; le coût baisse d'environ 9 %. Gain modeste, résultat honnête avec les signaux disponibles.
- Le coût d'une revue humaine (0,5) est une hypothèse, cohérente avec `seuil_haut` : à confirmer avec le membre A.
- Aucune fraude parmi les 214 autorisées, sur un petit effectif : ne pas en faire une garantie.
- L'arbre est petit et appris sur une seule période ; la dérive (14 % de fraude en zone grise en validation, 21 % en test) rend les probabilités estimées moins fiables sur le test.
- Version sans LLM (`llm_appele` = faux partout) : la version avec LLM reste à construire.

### 4.7 Workflow LangGraph (script 90)

Graphe : `analyste_comportemental` et `detecteur_graphe` s'exécutent en parallèle à partir du départ ; `evaluateur_risque` attend les deux, lit le risque calibré du membre A et détermine la zone ; un routage conditionnel envoie vers `decision_claire` (seuils) ou `arbitre` (zone grise) ; tout passe par `journal`. Schéma Mermaid : `docs/workflow_langgraph.mmd`. L'arbitre est factorisé dans `scripts/arbitre_lib.py`.

- Zone grise complète du test (3 051 transactions), règles seules : 214 autorisées, 2 734 à vérifier, 103 bloquées, coût 1 394 ; décisions, justifications et probabilités identiques à celles du script 80.
- Routage vérifié sur 400 transactions du test : 372 en zone « autoriser », 6 en zone « bloquer », 22 en zone grise.
- Client LLM interchangeable (`--llm aucun | faux | faux_invalide | ollama`). Le LLM n'est appelé qu'en zone grise, à température 0 ; sa réponse doit être un JSON valide (décision autorisée, justification non vide), sinon l'arbitre se replie sur les règles. Le faux LLM valide la plomberie (200 appels, 200 réponses valides) et ne produit aucun résultat à citer ; le faux LLM invalide valide le repli.
- Le vrai LLM (Ollama) n'est pas encore testé.
- Les « outils » (historique de l'émetteur, voisinage du destinataire) sont des consultations de tables calculées à l'avance sur le passé uniquement : leurs résultats sont injectés dans le contexte de l'arbitre, le LLM ne choisit pas quel outil appeler. Variante plus agentique possible : un premier appel où le LLM choisit les outils, puis un second avec leurs résultats.

### 4.8 Coût global sur tout le test (script 95)

Coût = 20 × fraudes autorisées à tort + 1 × légitimes bloquées + c_revue × revues. Les zones claires sont décidées par les seuils, la zone grise par l'arbitre ; hypothèse c_revue = 0,5 (à confirmer avec le membre A).

| Politique sur la zone grise | Autorisées | Vérifiées | Bloquées | Fraudes autorisées à tort | Légitimes bloquées | Coût (c_revue = 0,5) |
|---|---|---|---|---|---|---|
| Tout vérifier (sans arbitre) | 39 847 | 3 051 | 652 | 372 | 68 | 9 033,5 |
| Tout bloquer | 39 847 | 0 | 3 703 | 372 | 2 475 | 9 915,0 |
| Arbitre à règles | 40 061 | 2 734 | 755 | 372 | 95 | 8 902,0 |

- Gain de l'arbitre par rapport à « tout vérifier » : 131,5 sur 9 033,5 (1,5 %) à c_revue = 0,5 ; 52,3 sur 8 270,8 (0,6 %) à 0,25 ; 290,0 sur 10 559,0 (2,7 %) à 1,0.
- Les 372 fraudes autorisées en zone claire (coût 7 440) dominent le coût et ne dépendent pas de l'arbitre : le gain de l'arbitre en zone grise reste marginal à l'échelle du test.
- La part des fraudes bloquées ou vérifiées est identique pour les trois politiques (0,767), puisque l'arbitre n'autorise aucune fraude en zone grise.

## 5. Constats confirmés

- [x] Les fraudes visent surtout des comptes neufs.
- [x] Les destinataires de fraude ne sont presque jamais réutilisés : pas de réseau de type collecteur.
- [x] Pris seul, `score_graphe` donne un signal faible (PR-AUC test ≈ 1,8 fois le taux de fraude).
- [x] Combiné au comportement, le graphe apporte un gain en fusion : +0,141 de PR-AUC en test à protocole identique (section 4.5).
- [x] L'heure du jour (`step % 24`) est une variable propre à la simulation : le trafic légitime suit un cycle jour/nuit, pas la fraude ; sans elle, la fusion passe de 0,610 à 0,540 en test (section 4.5).
- [x] Les soldes du destinataire donnent un signal très fort (à traiter en ablation « avec / sans »).
- [x] Dérive : le volume légitime s'effondre après le step 400.
- [x] Le graphe est un ensemble d'étoiles : PageRank équivaut au degré entrant et Louvain redonne les composantes connexes (section 6).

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
- Les outils de l'arbitre sont des tables précalculées dont les résultats sont injectés dans le contexte (le LLM ne choisit pas l'outil) ; le vrai LLM n'est pas encore évalué.
- Le gain de l'arbitre en zone grise (1,5 % du coût global à c_revue = 0,5) est marginal : l'essentiel du coût vient des fraudes autorisées en zone claire (372, soit 7 440).
- Les fichiers `.parquet` du dépôt sont gérés par Git LFS : un clone sans `git lfs pull` ne contient que des pointeurs de quelques centaines d'octets.

## 8. Questions ouvertes (à trancher avec le membre A)

- [ ] Qui traite les soldes du destinataire (`oldbalanceDest`, `newbalanceDest`) ? Le contrat attribue les « soldes » au membre A sans préciser émetteur ou destinataire.
- [ ] Passage à l'option hybride avec IEEE-CIS pour disposer d'un vrai graphe (cartes, emails, appareils partagés) ?
- [ ] Le membre A accepte-t-il l'absence de PageRank et de communauté dans le livrable (section 6) ?
- [ ] Ablation du rapport : la refaire à protocole identique (script 60) plutôt que de comparer des modèles réglés différemment.
- [ ] Comment le membre A compte-t-il la décision « verifier » dans sa ligne « fusion + arbitre » (alerte, ou revue humaine à un coût) ? Mon hypothèse : coût de revue 0,5.
- [ ] Les fichiers `data/*.parquet` semblent suivis par Git dans le dépôt : les retirer du suivi (`git rm --cached`) et les échanger hors GitHub.
- [x] Interface entre l'évaluateur (A) et l'arbitre (B) : `risque_calibre.parquet` (`transaction_id`, `split`, `isFraud`, `risque`, `raisons`) et `seuils.json` (c_FP, c_FN, seuil_bas, seuil_haut), vérifiés par le script 70.
- [ ] Coût d'une revue humaine : 0,5 supposé ; le gain de l'arbitre varie de 0,6 % à 2,7 % selon que c_revue vaut 0,25 ou 1 (section 4.8).

## 9. À faire

### Livraison de la partie graphe
- [x] Compléter le `.gitignore` (`.venv-b/`, `.env`, `data/*.parquet`, etc.) et vérifier avec `git check-ignore -v`.
- [x] Branche `membre-b` : fichiers ajoutés explicitement (jamais `git add .`), commit et push.
- [x] Ajouter `scripts/50_structure_graphe.py`, `docs/logs/sortie_50.txt`, le README et `requirements.txt` (ligne `igraph`), logs convertis en UTF-8.
- [x] Script 60 exécuté, section 4.5 remplie, `results/ablation_meme_protocole.csv` produit.
- [x] `data/risque_calibre.parquet` récupéré et vérifié (script 70).
- [x] Arbitre à règles (script 80) exécuté, journal `data/decisions_arbitre.parquet` produit.
- [ ] Envoyer `data/decisions_arbitre.parquet` au membre A avec la précision « version à règles, sans LLM, coût de revue 0,5 supposé ».
- [ ] Ouvrir la pull request vers la branche principale et la faire relire.
- [ ] Envoyer le message au membre A avec les résultats et les questions de la section 8.
- [ ] Livrer le résultat : le membre A relance les scripts 10, 20 puis 40 de son côté, ou récupère `data/graph_features.parquet` par clé USB.

### Décisions à deux
- [ ] Soldes du destinataire : qui les traite, et ablation « avec / sans » dans le rapport.
- [ ] Option hybride avec IEEE-CIS : décider (éventuellement avec l'encadrante).

### S5 et S6 : workflow agentique
- [ ] Définir avec le membre A le fichier de risque calibré (`transaction_id`, `risque`, raisons principales) et les bornes de la zone grise.
- [x] Workflow LangGraph de bout en bout (script 90, `FraudState`, deux agents en parallèle, évaluateur, routage, arbitre, journal) : cohérent avec le script 80.
- [x] Arbitre en zone claire et règles en zone grise sans LLM (script 80).
- [x] Outils de l'arbitre : historique de l'émetteur et voisinage du destinataire (tables précalculées sur le passé, résultats injectés dans le contexte).
- [ ] Variante plus agentique : le LLM choisit les outils à appeler (premier appel), puis décide (second appel).
- [x] Client LLM interchangeable avec faux LLM (plomberie) et faux LLM invalide (repli), validés.
- [ ] Vrai LLM en zone grise : installer Ollama et un modèle, tester `--llm ollama --n 20` (mesurer le temps par appel) puis `--n 300`, avec `--sortie data/decisions_llm.parquet` pour ne pas écraser le journal ; comparer aux règles sur les mêmes transactions.
- [x] Journal des décisions (une ligne par transaction traitée : zone, décision, justification, outil, appel du LLM, probabilité).
- [ ] Tableau final « fusion + arbitre » avec le membre A (coût global : script 95).

### S7 : tableau de bord et mesures
- [ ] Interface Streamlit : alertes, détail d'une transaction, décision et justification.
- [ ] Mesures : taux d'appels du LLM, taux d'escalades humaines, coût total.

### S8 : rendu
- [ ] Rédiger la section du rapport (architecture, graphe, partie agentique, limites).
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
```
(le script 50 demande `igraph` : `pip install igraph`)