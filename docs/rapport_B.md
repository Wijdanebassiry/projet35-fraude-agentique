# Partie B : architecture du système, analyse par graphe et orchestration agentique

## 1. Introduction

Dans le cadre du projet de détection de fraude transactionnelle multi-signaux, notre objectif est de développer un système capable d'analyser les transactions financières en combinant plusieurs sources d'information.

La partie B porte principalement sur la représentation des transactions sous forme de graphe, l'extraction de caractéristiques relationnelles, l'orchestration des composants avec LangGraph et la prise de décision à l'aide d'un arbitre combinant des règles et un modèle de langage (LLM).

Cette partie complète le travail du membre A, qui est responsable du modèle comportemental et de l'évaluateur de risque. Les deux contributions sont réunies afin de produire un système global de détection et de décision.

### 1.1. Question de recherche et hypothèses

**Question.** Sur PaySim, dans quelle mesure l'ajout d'un signal de graphe au signal comportemental améliore-t-il la détection de fraude ? L'arbitrage des cas incertains réduit-il le coût par rapport aux politiques « tout vérifier » et « tout bloquer », malgré la dérive temporelle ? Enfin, le LLM fait-il mieux que les règles sur l'échantillon testé ?

- **H1.** À protocole identique, l'ajout du signal de graphe au signal comportemental améliore la PR-AUC et le rappel à FPR 1 %.
- **H2.** À coûts de référence fixés, l'arbitre en zone grise réduit le coût global par rapport à « tout vérifier » et « tout bloquer », mais le gain dépend de la dérive et du coût de revue.
- **H3.** Sur l'échantillon exploratoire de 100 transactions grises, le LLM améliore les décisions des règles.

**Protocole.** PaySim, découpage temporel train / validation / test, caractéristiques calculées sans fuite temporelle. Coût = c_FN × fraudes autorisées à tort + c_FP × légitimes bloquées + c_revue × revues, avec c_FN = 20, c_FP = 1 et c_revue = 0,5 (hypothèse du projet). Les réponses aux trois hypothèses sont données dans la conclusion et dans `docs/question_de_recherche.md`.

## 2. Architecture générale du système

### 2.1. Principe de l'architecture

Le système repose sur plusieurs composants qui interviennent successivement dans l'analyse d'une transaction.

Deux analyses sont réalisées en parallèle :

- **L'analyse comportementale**, développée par le membre A, étudie les caractéristiques de la transaction et l'historique de l'émetteur.
- **L'analyse par graphe**, développée par le membre B, exploite les relations entre les comptes et l'historique des transactions reçues et émises.

Les résultats de ces deux analyses sont ensuite transmis à l'évaluateur de risque développé par le membre A. Celui-ci combine les différents signaux et produit un risque calibré.

Selon ce risque, la transaction est orientée vers une décision directe ou vers un arbitre.

### 2.2. Les différentes zones de décision

Le système distingue trois zones :

- **Zone d'autorisation :** le risque est inférieur au seuil bas. La transaction est autorisée.
- **Zone de blocage :** le risque est supérieur ou égal au seuil haut. La transaction est bloquée.
- **Zone grise :** le risque se situe entre les deux seuils. La transaction est transmise à l'arbitre pour une analyse complémentaire.

Cette organisation permet de concentrer les traitements supplémentaires sur les transactions présentant une incertitude plus importante.

## 3. Détection des anomalies par graphe

### 3.1. Représentation des transactions sous forme de graphe

Les données PaySim décrivent des transactions entre des comptes émetteurs et des comptes destinataires. Elles peuvent être représentées par un graphe orienté :

- Les nœuds représentent les comptes.
- Les arêtes représentent les transactions.
- Le sens des arêtes indique le transfert d'argent de l'émetteur vers le destinataire.

Cette représentation permet d'étudier les relations entre les comptes et de construire des variables décrivant leur activité transactionnelle.

### 3.2. Construction des caractéristiques relationnelles

Dans l'implémentation finale, les caractéristiques du graphe sont calculées avec Python, Pandas et NumPy. Dix variables relationnelles sont produites, auxquelles s'ajoute le score `score_graphe` (section 3.4).

L'analyse porte sur l'activité historique des destinataires :

- `dest_in_count_past` : nombre de transactions reçues précédemment par le destinataire.
- `dest_in_distinct_senders_past` : nombre d'émetteurs distincts ayant déjà envoyé de l'argent au destinataire.
- `dest_in_amount_past` : montant cumulé des transactions reçues précédemment.
- `dest_in_count_24` et `dest_in_amount_24` : nombre et montant des transactions reçues dans la fenêtre temporelle récente.
- `dest_age_steps` : ancienneté du destinataire dans l'historique observé.
- `dest_gap_last_in` : intervalle depuis la dernière réception.
- `dest_out_count_past` : nombre de transactions émises précédemment par le destinataire.
- `dest_known_fraud_count` et `dest_known_fraud_share` : nombre et part de fraudes déjà connues parmi les transactions reçues par le destinataire, avec le retard de 24 steps décrit en 3.3.

Ces caractéristiques permettent de décrire le comportement relationnel des comptes et de détecter des activités potentiellement inhabituelles.

### 3.3. Prévention de la fuite de données temporelle

Un point essentiel de cette étape est d'éviter l'utilisation d'informations provenant du futur.

Les transactions sont traitées selon leur ordre chronologique, défini par `step` et `transaction_id`. Pour une transaction donnée, seules les transactions antérieures sont utilisées dans le calcul des caractéristiques.

Les informations relatives aux fraudes sont également exploitées avec un retard de 24 steps, conformément au principe de disponibilité différée des labels.

Pour le jeu d'entraînement, le score graphe est calculé selon une approche out-of-fold utilisant cinq blocs temporels contigus de 100 steps.

Enfin, le script de construction des caractéristiques réalise un contrôle manuel sur 150 observations afin de vérifier la cohérence des valeurs calculées.

### 3.4. Modèle de scoring graphe et apport en fusion

Les caractéristiques extraites sont utilisées pour entraîner un modèle LightGBM. Celui-ci produit un score nommé `score_graphe`, compris entre 0 et 1, qui représente le signal de risque issu des informations relationnelles. Ce score est transmis à l'évaluateur de risque afin d'être combiné avec les caractéristiques comportementales et les autres variables disponibles.

Pour mesurer l'apport du graphe, tous les modèles ont été entraînés avec les mêmes lignes, les mêmes hyperparamètres et le même arrêt précoce. Seules les variables utilisées changent (taux de fraude du test : 3,67 %).

| Modèle (même protocole) | PR-AUC validation | PR-AUC test | Rappel à FPR 1 % (test) |
|---|---:|---:|---:|
| Comportement seul | 0,368 | 0,469 | 0,374 |
| Comportement seul, sans l'heure | 0,274 | 0,367 | 0,279 |
| Graphe seul (10 variables + `score_graphe`) | 0,036 | 0,090 | 0,007 |
| Comportement + `score_graphe` | 0,514 | 0,585 | 0,471 |
| **Fusion : comportement + graphe** | **0,556** | **0,610** | **0,482** |
| Fusion sans les variables `dest_known_fraud_*` | 0,555 | 0,616 | 0,483 |
| Fusion sans l'heure | 0,401 | 0,540 | 0,415 |

*Note : le membre A obtient 0,520 de PR-AUC test pour le comportement seul, avec un autre protocole (tout le train, 40 arbres fixes). Le tableau ci-dessus est à protocole identique pour tous les modèles.*

Lecture des résultats :

- **Pris seul, le signal graphe est faible** (PR-AUC 0,090, rappel de 0,007 à FPR 1 %). Ce modèle reçoit les dix variables et le score `score_graphe`, qui est lui-même la sortie hors échantillon d'un premier modèle entraîné sur ces mêmes variables : il n'apporte donc pas d'information nouvelle.
- **En combinaison, il améliore la détection** : la PR-AUC du test passe de 0,469 à 0,610 (+0,141) et le rappel à FPR 1 % de 0,374 à 0,482 (+0,108). Le gain ne dépend pas des variables qui utilisent les labels retardés (0,616 sans elles).
- **Nature du gain.** Les variables les plus utiles décrivent l'ancienneté et l'activité du compte destinataire (jamais vu, dernière réception, montants cumulés), pas un effet de réseau. Elles sont aussi liées au temps, donc à la dérive du jeu de données.
- **Le modèle de fusion confirme cette lecture** : sur la figure SHAP fournie par le membre A (dix premières variables du modèle de fusion, test), six des dix variables viennent de l'historique du destinataire ou du score graphe (`dest_gap_last_in` en première position, puis `dest_in_amount_past`, `dest_age_steps`, `score_graphe`, `dest_in_count_past` et `dest_in_amount_24`). Les autres sont `is_transfer`, `hour`, `log_amount` et `score_comportement`.
- **L'heure du jour** (`hour`), variable propre à la simulation, occupe la troisième place. Sans elle, la fusion passe de 0,610 à 0,540 de PR-AUC : c'est un artefact de PaySim à garder en tête.

### 3.5. Analyse de la structure du graphe

L'étude de la structure du graphe complet de PaySim (3 277 509 nœuds et 2 770 409 arêtes) montre une organisation composée de structures en étoile : 507 100 composantes connexes, la plus grande ne comptant que 90 nœuds, et aucune composante géante.

Dans cette structure, PageRank et Louvain n'apportent aucune information supplémentaire par rapport au degré entrant :

- la corrélation de Spearman entre PageRank et degré entrant des destinataires vaut 1,000 ;
- les communautés détectées par Louvain coïncident exactement avec les composantes connexes, et la taille de communauté est corrélée à 0,995 avec le degré entrant.

Ces algorithmes n'ont donc pas été ajoutés aux caractéristiques livrées. Ce diagnostic utilise le graphe complet, donc le futur : il décrit la structure du jeu de données et n'a jamais servi à fabriquer des caractéristiques, pour éviter toute fuite.

### 3.6. Choix technique : pas de Neo4j

Le plan de travail prévoyait Neo4j Community avec la bibliothèque Graph Data Science, et un repli sur NetworkX ou igraph en cas de difficulté d'installation. Le téléchargement de l'image Docker (environ 313 Mo) n'a pas pu aboutir avec la connexion disponible (débit d'environ 17 Ko/s, coupures répétées). Le repli a donc été appliqué : les caractéristiques sont calculées en Python, Pandas et NumPy, et les mesures de structure avec igraph.

Conséquences : l'arbitre ne dispose pas de requêtes Cypher, et l'apport d'une base de graphe native n'a pas été mesuré. Sur PaySim, dont le graphe est un ensemble d'étoiles, cet apport serait probablement faible, mais c'est une hypothèse qui n'a pas été testée.

## 4. Orchestration multi-agents avec LangGraph

### 4.1. Présentation de LangGraph

LangGraph est utilisé pour organiser les différentes étapes du traitement sous forme de workflow.

Le système repose sur un état partagé nommé `FraudState`. Cet état permet de transmettre les informations nécessaires entre les différents composants : l'identifiant de la transaction, les résultats des deux analyses (comportement et graphe), le risque calibré et ses raisons principales, la zone de décision, la probabilité et la décision de l'arbitre, la justification, l'outil utilisé, l'indicateur d'appel au LLM et la validité de sa réponse, ainsi que le mode de décision (seuils, règles, LLM ou repli).

L'utilisation d'un état partagé facilite la coordination des analyses et le suivi du traitement de chaque transaction.

### 4.2. Organisation des nœuds du workflow
![Figure 1 : workflow LangGraph](workflow_langgraph.png)

*Figure 1 : schéma du workflow (source : `docs/workflow_langgraph.mmd`).*

Le workflow est composé de plusieurs nœuds :

**a. Analyste comportemental**

Ce composant exploite les informations comportementales de la transaction et l'historique de l'émetteur.

**b. Détecteur de graphe**

Ce composant exploite les caractéristiques relationnelles du destinataire, calculées à partir des transactions antérieures.

Les deux analyses sont exécutées en parallèle.

**c. Évaluateur de risque**

Ce nœud récupère le risque calibré fourni par le membre A et détermine la zone de décision en utilisant les seuils définis dans le fichier de configuration.

**d. Arbitre**

Lorsque la transaction appartient à la zone grise, elle est transmise à l'arbitre. Celui-ci exploite les informations disponibles pour proposer une décision.

**e. Journalisation**

Le dernier composant conserve les informations relatives au traitement et à la décision obtenue.

### 4.3. Routage conditionnel

Le workflow utilise un mécanisme de routage conditionnel.

Si le risque appartient à une zone claire, une décision directe est appliquée. Si le risque appartient à la zone grise, le traitement est transmis à l'arbitre.

Cette organisation évite de solliciter systématiquement le mécanisme d'arbitrage pour toutes les transactions.

### 4.4. Outils et circulation des informations

Les composants disposent de fonctions permettant de récupérer des informations historiques sur l'émetteur (`outil_historique_emetteur`) et sur le destinataire (`outil_voisinage_destinataire`).

Dans l'implémentation finale, ces informations proviennent de tables calculées à partir des transactions passées, puis sont injectées dans le contexte du workflow. Cette version utilise donc des fonctions Python et des tables pré-calculées : l'arbitre ne choisit pas lui-même l'outil à appeler et ne repose pas sur une interrogation autonome de Neo4j.

La cohérence du workflow a été vérifiée : sur toute la zone grise du test, ses décisions, justifications et probabilités sont identiques à celles du script d'arbitrage autonome.

## 5. Arbitre et mécanisme de prise de décision

### 5.1. Rôle de l'arbitre

L'arbitre intervient dans la zone grise, lorsque le risque calculé ne permet pas de prendre une décision directe.

Il exploite les informations disponibles et un arbre de décision de profondeur 3 (huit feuilles), entraîné uniquement sur la zone grise de la validation (4 075 transactions, 527 fraudes). Il ne lit jamais les labels de fraude pour décider.

Trois décisions sont possibles :

- `autoriser` : accepter la transaction.
- `verifier` : transmettre la transaction pour une revue humaine.
- `bloquer` : refuser la transaction.

### 5.2. Prise de décision fondée sur les coûts

Les seuils de décision sont définis à partir des coûts associés aux erreurs et à la revue. Dans le scénario de référence, les paramètres sont :

- coût d'un faux positif (légitime bloquée) : c_FP = 1 ;
- coût d'une fraude non détectée : c_FN = 20 ;
- coût d'une revue : c_rev = 0,5 (hypothèse du projet).

Les seuils obtenus sont :

- seuil bas = c_rev / c_FN = 0,5 / 20 = 0,025 ;
- seuil haut = 1 − c_rev / c_FP = 1 − 0,5 = 0,5.

Le système autorise les transactions dont le risque est inférieur à 0,025, bloque celles dont le risque est supérieur ou égal à 0,5 et transmet les transactions intermédiaires à l'arbitre.

*Précision de méthode.* Le seuil bas avait d'abord été fixé à c_FP / (c_FP + c_FN) = 1/21 ≈ 0,0476, formule qui ignore l'option « vérifier ». Après avoir observé qu'avec ce seuil l'arbitre autorisait 124 fraudes sur 965 transactions du test, nous avons recalculé le seuil en tenant compte du coût de la revue (autoriser n'est préférable à vérifier que si 20 × p < 0,5, soit p < 0,025). La correction est justifiée par le modèle de coût, une seule valeur a été essayée, mais elle a été décidée après avoir vu les résultats.

### 5.3. Résultats de l'arbitre

Sur le jeu de test (43 550 transactions, 1 600 fraudes), la répartition est la suivante :

- Zone d'autorisation : 39 456 transactions, dont 289 fraudes.
- Zone grise : 3 580 transactions, dont 812 fraudes.
- Zone de blocage : 514 transactions, dont 499 fraudes.

Coût global selon le coût d'une revue (les zones claires sont décidées par les seuils dans toutes les lignes) :

| Coût d'une revue | Tout vérifier | Tout bloquer | Arbitre à règles |
|---|---:|---:|---:|
| 0,25 | 6 690 | 8 563 | 6 683 |
| **0,5 (référence)** | 7 585 | 8 563 | **7 535** |
| 1,0 | 9 375 | 8 563 | 9 239 |

À la valeur de référence de 0,5, l'arbitre à règles obtient le coût global le plus faible parmi les trois politiques : il gagne 50 unités, soit environ 0,7 %, par rapport à « tout vérifier » (et 1 028 unités, soit 12,0 %, par rapport à « tout bloquer »). Le gain est de 0,1 % à 0,25 et de 1,5 % à 1,0, et à 1,0 la politique « tout bloquer » devient la moins chère : le classement dépend de l'hypothèse sur le coût d'une revue.

**D'où vient ce gain ?** L'arbitre n'autorise aucune transaction de la zone grise (toutes les probabilités estimées dépassent 0,025). Il envoie 3 408 transactions en revue et en bloque directement 172, dont 136 fraudes (79 %). Ce blocage direct évite 172 revues (86 unités) pour un coût de 36 légitimes bloquées : d'où les 50 unités gagnées. Dans la zone grise du test, il classe mieux que le risque seul (PR-AUC 0,420 contre 0,363).

Cette amélioration reste limitée. Les 289 fraudes autorisées dans la zone claire représentent 5 780 unités de coût, soit 76 % du coût de « tout vérifier ». Ces fraudes ne peuvent pas être corrigées par l'arbitre, puisque celui-ci intervient uniquement dans la zone grise.

### 5.4. Sensibilité de l'arbitre à la dérive et à la version du risque

Le résultat de l'arbitre a changé avec chaque version de ses entrées :

| Version | Seuil bas | Autorisées par l'arbitre | Coût global : arbitre / tout vérifier |
|---|---:|---|---:|
| Première version du risque (agent avec pondération de classe) | 0,0476 | 214 (0 fraude) | 8 902 / 9 033,5 |
| Risque corrigé, même seuil | 0,0476 | 965 (124 fraudes) | 9 563 / 7 615,5 |
| Risque corrigé, seuils dérivés des coûts (version finale) | 0,025 | 0 | 7 535 / 7 585 |

Un arbitre qui autorise des transactions en zone grise est donc fragile sous dérive. Appris sur la validation, où la zone grise compte 12,9 % de fraudes, il est appliqué à un test où elle en compte 22,7 %. La dérive touche aussi les zones claires : la fraude en zone « autoriser » passe de 0,24 % en validation à 0,73 % en test, et le taux de fraude global de 0,21 % (entraînement) à 3,67 % (test). Les seuils, calés sur la validation, tiennent donc mal sur le test, ce qui explique les 289 fraudes autorisées.

## 6. Expérimentation avec un modèle de langage

### 6.1. Objectif de l'expérimentation

Un modèle de langage a été intégré de manière optionnelle dans l'arbitre afin d'étudier son utilité dans l'analyse des transactions ambiguës.

L'objectif est de déterminer si un LLM peut exploiter le contexte fourni par le workflow pour proposer une décision accompagnée d'une justification compréhensible.

### 6.2. Configuration

L'expérimentation utilise Ollama avec le modèle `qwen2.5:3b`, sur un ordinateur portable, sans carte graphique (CPU, 7,4 Go de RAM).

Le LLM est appelé uniquement pour les transactions de la zone grise, à température 0. Il reçoit un contexte contenant les informations disponibles. Deux conditions ont été testées sur les mêmes 100 transactions, tirées au hasard dans la zone grise du test : avec, puis sans la décision suggérée par les règles. Le protocole a été fixé avant les essais : un seul run par condition, sans modification du modèle ni du prompt après lecture des résultats.

La réponse est soumise à une validation (JSON valide, décision autorisée, justification non vide). Si elle est invalide, le système utilise la décision de repli produite par les règles. Le repli a été vérifié avec un faux LLM renvoyant des réponses inexploitables (100 replis sur 100).

### 6.3. Résultats

| Sur les mêmes 100 transactions (21 fraudes) | Coût |
|---|---:|
| Règles seules | 49,0 |
| LLM avec la décision suggérée | 50,0 |
| LLM sans la décision suggérée | 50,0 |
| Tout vérifier | 50,0 |
| Tout bloquer | 79,0 |

- Les 100 appels ont donné 100 réponses valides, sans aucun repli.
- Le modèle a proposé la décision « vérifier » dans les 100 cas, dans les deux conditions : son résultat est celui de « tout vérifier », et il ne bat pas les règles.
- Il est d'accord avec les règles à 98 %. Les deux seules différences concernent deux fraudes que les règles bloquaient (probabilité estimée de 0,72) et qu'il a envoyées en revue, ce qui coûte 1,0 de plus.
- Les justifications répètent qu'une revue humaine est nécessaire, y compris pour une probabilité de 0,72, supérieure au seuil de blocage : elles ne s'appuient pas sur les coûts.
- Le temps de traitement est d'environ 21 secondes par transaction sur CPU (2 194 s et 2 052 s pour 100 appels), soit environ 21 heures pour toute la zone grise du test (3 580 transactions).

Cette expérience ne démontre pas d'amélioration de la qualité des décisions par rapport aux règles. Elle est exploratoire : un seul modèle de 3 milliards de paramètres, un seul prompt, 100 transactions dont 21 fraudes, un seul run. Elle montre la faisabilité technique de l'intégration d'un LLM, ainsi que ses limites en matière de pertinence décisionnelle et de temps de réponse. Son intérêt possible serait l'explication en langage naturel plutôt que la décision.

## 7. Journalisation et traçabilité des décisions

Le workflow conserve les informations nécessaires au suivi des décisions.

Le journal contient notamment :

- L'identifiant de la transaction.
- La zone de risque.
- La décision finale.
- La justification associée.
- L'outil utilisé.
- L'indication d'un éventuel appel au LLM.
- La validité de la réponse du LLM.
- Le score produit par l'arbitre.

Cette journalisation facilite l'analyse des résultats, la vérification des décisions et la préparation de la démonstration.

Les labels de fraude ne sont pas utilisés par les nœuds de décision du workflow ; ils sont réservés à l'évaluation finale.

## 8. Tableau de bord et démonstration

Un tableau de bord Streamlit (`app_streamlit.py`) présente les résultats en cinq onglets : vue d'ensemble (indicateurs, schéma du workflow, répartition par zone, dérive), alertes et décisions (transactions de la zone grise, filtres, tri, recherche, détail d'une décision avec le risque, les raisons du membre A, la probabilité et la justification de l'arbitre, et la décision du LLM quand elle existe), coûts (selon le coût d'une revue), essai du LLM et apport du graphe. Les labels n'apparaissent qu'avec un « mode évaluation ». Le tableau de bord mesure notamment le taux d'appels du LLM et les escalades humaines.

Une version HTML autonome (`results/dashboard_fraude.html`, sans installation, hors connexion) et une démonstration en console ou en notebook (`demo_membre_B.py`, `demo_membre_B.ipynb`) offrent le même contenu et servent de solution de secours.

Ces outils affichent des résultats déjà calculés : ils ne traitent pas de nouvelles transactions en direct.

## 9. Limites et perspectives d'amélioration

### 9.1. Limites de la représentation du graphe

La structure du graphe PaySim est principalement composée de structures en étoile. Cette particularité limite l'intérêt de certains algorithmes de graphes et peut réduire la richesse des informations relationnelles extraites.

L'utilisation d'un graphe plus complexe ou de données transactionnelles réelles pourrait permettre d'étudier des relations plus riches entre les comptes.

### 9.2. Limites du modèle graphe

Les performances du modèle graphe seul restent faibles. Cela montre que les caractéristiques relationnelles utilisées ne sont pas suffisamment discriminantes lorsqu'elles sont exploitées indépendamment. Leur apport en fusion vient surtout de variables d'ancienneté et d'activité du compte destinataire.

Une amélioration pourrait consister à enrichir les caractéristiques temporelles et relationnelles, puis à étudier leur apport dans la fusion avec les autres signaux.

### 9.3. Limites de l'arbitre

Le gain de coût obtenu par l'arbitre à règles reste modeste (0,7 % à la valeur de référence) et son classement par rapport aux autres politiques dépend du coût d'une revue. Son efficacité dépend de la qualité du risque calibré, des seuils et de la stabilité des données dans le temps : il a été appris sur une seule période (la validation) et son résultat a changé de signe avec la version du risque (section 5.4).

La présence de fraudes dans la zone d'autorisation (289) montre qu'une amélioration du traitement de la zone grise ne suffit pas à résoudre toutes les erreurs du système. Un recalibrage des seuils sous dérive serait nécessaire.

Les outils de l'arbitre sont des tables précalculées dont les résultats sont injectés dans le contexte ; l'arbitre ne choisit pas l'outil à appeler.

### 9.4. Limites du LLM

L'expérience menée sur 100 transactions montre que le modèle testé adopte systématiquement la décision « vérifier », avec ou sans la décision suggérée par les règles.

Son temps de réponse élevé sur CPU constitue également une limite pratique.

Des expérimentations complémentaires avec d'autres modèles, des prompts différents et des critères d'évaluation plus approfondis seraient nécessaires avant d'envisager son utilisation dans une prise de décision réelle.

### 9.5. Limites du jeu de données et des hypothèses

PaySim est un environnement de simulation. Certaines caractéristiques propres au simulateur, notamment l'heure de la journée et les soldes, peuvent rendre la détection artificiellement facile.

Le coût d'une revue humaine (0,5) est une hypothèse du projet, et la revue est supposée toujours correcte. Les résultats doivent donc être interprétés dans le contexte de ce jeu de données et ne peuvent pas être directement généralisés à des transactions bancaires réelles.

### 9.6. Écarts par rapport au plan de travail

| Élément du plan | Réalisation |
|---|---|
| Neo4j Community et Graph Data Science | Non utilisés (téléchargement impossible) ; repli prévu par le plan : Pandas, NumPy, igraph |
| Outils de l'arbitre : requêtes Cypher et historique | Fonctions Python sur des tables précalculées, sans Cypher |
| PageRank, Louvain, composantes connexes | Mesurés (igraph) mais non livrés comme variables : redondants avec le degré entrant |
| Option hybride avec IEEE-CIS | Abandonnée d'un commun accord (délai) |
| Interface Streamlit | Réalisée, avec une version HTML autonome en secours |
| LLM en zone grise | Testé sur un échantillon de 100 transactions (qwen2.5:3b) |

## 10. Conclusion

La partie B a permis de développer les composants liés à l'analyse transactionnelle par graphe, à l'orchestration multi-agents et à la prise de décision dans les situations ambiguës.

Réponses aux hypothèses de départ :

- **H1, confirmée avec une nuance.** Le signal graphe, faible seul, améliore la détection en fusion (PR-AUC du test de 0,469 à 0,610, rappel à FPR 1 % de 0,374 à 0,482). Ce gain vient surtout de l'ancienneté et de l'activité des comptes destinataires, pas d'un effet de réseau.
- **H2, confirmée très faiblement et de façon fragile.** À la valeur de référence, l'arbitre à règles réduit le coût global de 0,7 % par rapport à « tout vérifier » (7 535 contre 7 585). Le résultat dépend du coût d'une revue et de la version du risque calibré, et l'essentiel du coût (5 780 unités) vient de fraudes autorisées en zone claire, hors de portée de l'arbitre.
- **H3, non confirmée.** Le LLM testé répond « vérifier » dans 100 % des cas sur l'échantillon, sans améliorer les décisions des règles, à un coût en temps élevé.

L'utilisation de LangGraph a permis d'organiser les différentes étapes du traitement, depuis les analyses parallèles jusqu'à la décision et à la journalisation, avec un repli sur les règles si le LLM échoue.

Ces résultats montrent l'intérêt d'une architecture multi-signaux pour la détection, tout en soulignant que le gain décisionnel obtenu reste limité et sensible à la dérive. Les principales pistes d'amélioration sont le recalibrage des seuils sous dérive, l'évaluation d'autres modèles de langage et le test sur un jeu de données dont le graphe est plus riche.
