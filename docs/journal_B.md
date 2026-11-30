# Journal de bord, membre B (système : graphe, score_graphe, partie agentique)

Projet 35 : détection de fraude transactionnelle multi-signaux.
Dernière mise à jour : 29/11/2026. Exécutions réalisées les 22 et 23/11/2026.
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
| Script 60 : ablation à protocole identique (comportement, graphe, fusion) | À exécuter, résultats en section 4.5 |

Fichiers de preuve : `docs/logs/sortie_10.txt`, `sortie_20.txt`, `sortie_30.txt`, `sortie_40.txt`, `sortie_50.txt`, `sortie_60.txt` (à créer).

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

Pourquoi : dans `results/ablation.csv` du membre A, le « comportement seul » (PR-AUC test 0,117) et la fusion (0,604) ne sont pas entraînés avec les mêmes réglages (nombre d'arbres, pondération des classes, lignes d'entraînement). Le script 60 les entraîne tous avec les mêmes lignes (steps 101 à 500), les mêmes hyperparamètres et le même arrêt précoce, pour que les lignes du tableau ne diffèrent que par les variables utilisées.

À remplir avec la sortie du script 60 (`results/ablation_meme_protocole.csv`) :

| Modèle (même protocole) | Val PR-AUC | Test PR-AUC | Test rappel à FPR 1 % |
|---|---|---|---|
| Comportement seul | | | |
| Comportement seul, sans l'heure | | | |
| Graphe seul (11 colonnes) | | | |
| Comportement + `score_graphe` | | | |
| Fusion : comportement + graphe | | | |
| Fusion sans colonnes `dest_known_fraud_*` | | | |
| Fusion sans l'heure | | | |

Taux de fraude de référence : val 0,0130 ; test 0,0367.
À interpréter une fois le tableau rempli : écart entre le comportement seul et la fusion (apport réel du graphe), effet de l'heure du jour, effet des colonnes de labels.

## 5. Constats confirmés

- [x] Les fraudes visent surtout des comptes neufs.
- [x] Les destinataires de fraude ne sont presque jamais réutilisés : pas de réseau de type collecteur.
- [x] Pris seul, `score_graphe` donne un signal faible (PR-AUC test ≈ 1,8 fois le taux de fraude).
- [ ] Combiné au comportement, le graphe apporte un gain en fusion : à confirmer avec le script 60 (section 4.5).
- [ ] L'heure du jour (`step % 24`) est une variable propre à la simulation : le trafic légitime suit un cycle jour/nuit, pas la fraude. À quantifier avec le script 60 (ligne « sans l'heure »).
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
- Les fichiers `.parquet` du dépôt sont gérés par Git LFS : un clone sans `git lfs pull` ne contient que des pointeurs de quelques centaines d'octets.

## 8. Questions ouvertes (à trancher avec le membre A)

- [ ] Qui traite les soldes du destinataire (`oldbalanceDest`, `newbalanceDest`) ? Le contrat attribue les « soldes » au membre A sans préciser émetteur ou destinataire.
- [ ] Passage à l'option hybride avec IEEE-CIS pour disposer d'un vrai graphe (cartes, emails, appareils partagés) ?
- [ ] Le membre A accepte-t-il l'absence de PageRank et de communauté dans le livrable (section 6) ?
- [ ] Ablation du rapport : la refaire à protocole identique (script 60) plutôt que de comparer des modèles réglés différemment.
- [ ] Les fichiers `data/*.parquet` semblent suivis par Git dans le dépôt : les retirer du suivi (`git rm --cached`) et les échanger hors GitHub.
- [ ] Interface entre l'évaluateur (A) et l'arbitre (B) : colonnes du fichier de risque calibré et bornes de la zone grise (voir section 9).

## 9. À faire

### Livraison de la partie graphe
- [x] Compléter le `.gitignore` (`.venv-b/`, `.env`, `data/*.parquet`, etc.) et vérifier avec `git check-ignore -v`.
- [x] Branche `membre-b` : fichiers ajoutés explicitement (jamais `git add .`), commit et push.
- [x] Ajouter `scripts/50_structure_graphe.py`, `docs/logs/sortie_50.txt`, le README et `requirements.txt` (ligne `igraph`), logs convertis en UTF-8.
- [ ] Ajouter `scripts/60_ablation_meme_protocole.py`, l'exécuter, remplir la section 4.5 et ajouter `docs/logs/sortie_60.txt` et `results/ablation_meme_protocole.csv`.
- [ ] Récupérer `data/risque_calibre.parquet` avec `git lfs pull`, puis vérifier ses colonnes (`transaction_id`, `split`, `isFraud`, `risque`, `raisons`).
- [ ] Ouvrir la pull request vers la branche principale et la faire relire.
- [ ] Envoyer le message au membre A avec les résultats et les questions de la section 8.
- [ ] Livrer le résultat : le membre A relance les scripts 10, 20 puis 40 de son côté, ou récupère `data/graph_features.parquet` par clé USB.

### Décisions à deux
- [ ] Soldes du destinataire : qui les traite, et ablation « avec / sans » dans le rapport.
- [ ] Option hybride avec IEEE-CIS : décider (éventuellement avec l'encadrante).

### S5 et S6 : workflow agentique
- [ ] Définir avec le membre A le fichier de risque calibré (`transaction_id`, `risque`, raisons principales) et les bornes de la zone grise.
- [ ] Écrire l'état partagé (`FraudState`) et le workflow LangGraph : deux agents d'analyse en parallèle, évaluateur, arbitre.
- [ ] Arbitre en zone claire : règles de seuil sans LLM.
- [ ] Outils de l'arbitre : historique du compte et voisinage du destinataire (pandas, ou requêtes Cypher si Neo4j est récupéré).
- [ ] Zone grise : appel d'un LLM (Ollama en local ou API gratuite), code écrit pour pouvoir changer de modèle en une ligne, avec un faux LLM pour tester hors connexion.
- [ ] Journal des décisions (une ligne par transaction traitée : scores, décision, justification).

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
```
(le script 50 demande `igraph` : `pip install igraph`)