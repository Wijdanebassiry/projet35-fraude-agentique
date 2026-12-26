# Partie B : architecture du système, analyse par graphe et orchestration agentique

## 1. Introduction

Dans le cadre du projet de détection de fraude transactionnelle multi-signaux, notre objectif est de développer un système capable d'analyser les transactions financières en combinant plusieurs sources d'information.

La partie B porte principalement sur la représentation des transactions sous forme de graphe, l'extraction de caractéristiques relationnelles, l'orchestration des composants avec LangGraph et la prise de décision à l'aide d'un arbitre combinant des règles et un modèle de langage (LLM).

Cette partie complète le travail du membre A, qui est responsable du modèle comportemental et de l'évaluateur de risque. Les deux contributions sont réunies afin de produire un système global de détection et de décision.

### 1.1. Question de recherche et hypothèses

**Question.** Sur PaySim, dans quelle mesure l'ajout d'un signal de graphe au signal comportemental améliore-t-il la détection de fraude ? L'arbitrage des cas incertains réduit-il le coût par rapport aux politiques « tout vérifier » et « tout bloquer », malgré la dérive temporelle ? Enfin, le LLM fait-il mieux que les règles sur l'échantillon testé ?

- **H1.** À protocole identique, l'ajout du signal de graphe au signal comportemental améliore la PR-AUC et le rappel à FPR 1 %.
- **H2.** À coûts de référence fixés, l'arbitre en zone grise réduit le coût global par rapport à « tout vérifier » et « tout bloquer », mais le gain dépend de la dérive et du coût de revue.
- **H3.** Sur des échantillons de la zone grise (essais exploratoires, puis protocole H3 : 100 transactions avec outils MCP et contrôle de cohérence assoupli), le LLM améliore les décisions des règles.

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

## 4. Workflow à faible autonomie avec deux analyses parallèles

### 4.1. Présentation de LangGraph

LangGraph est utilisé pour organiser les différentes étapes du traitement sous forme de workflow.

Le système repose sur un état partagé nommé `FraudState`. Cet état permet de transmettre les informations nécessaires entre les différents composants : l'identifiant de la transaction, les résultats des deux analyses (comportement et graphe), le risque calibré et ses raisons principales, la zone de décision, la probabilité et la décision de l'arbitre, la justification, l'outil utilisé, l'indicateur d'appel au LLM et la validité de sa réponse, ainsi que le mode de décision (seuils, règles, LLM ou repli). En mode agentique (section 4.5), l'état contient aussi le nombre de tours, la latence cumulée des appels au LLM, la liste des outils appelés, l'indicateur de relance, la cohérence de la réponse et le message d'erreur éventuel.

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

Lorsque la transaction appartient à la zone grise, elle est transmise à l'arbitre. Celui-ci exploite les informations disponibles pour proposer une décision. Il applique des règles apprises sur la validation ; un LLM peut y être ajouté en option, avec ou sans accès à des outils (sections 4.4 et 4.5).

**e. Journalisation**

Le dernier composant conserve les informations relatives au traitement et à la décision obtenue.

### 4.3. Routage conditionnel

Le workflow utilise un mécanisme de routage conditionnel.

Si le risque appartient à une zone claire, une décision directe est appliquée. Si le risque appartient à la zone grise, le traitement est transmis à l'arbitre.

Cette organisation évite de solliciter systématiquement le mécanisme d'arbitrage pour toutes les transactions.

### 4.4. Outils et circulation des informations

Quatre outils donnent accès aux données de la transaction en cours. Deux existent depuis la boucle d'outils :

- `outil_historique_emetteur` : type de la transaction (TRANSFER ou CASH_OUT), logarithme du montant, heure, nombre de transactions passées de l'émetteur et heures écoulées depuis sa dernière transaction ;
- `outil_voisinage_destinataire` : nombre de réceptions passées, émetteurs distincts, montant déjà reçu, réceptions sur 24 pas de temps, ancienneté du compte, délai depuis la dernière réception et envois passés.

Deux autres ont été ajoutés pour le planificateur (section 5.5) :

- `fraudes_connues_destinataire` : nombre et part de fraudes déjà connues du destinataire, avec le retard de 24 pas de temps ;
- `risque_calibre` : risque calibré, zone de décision et raisons principales (3 variables qui augmentent le plus le risque, avec leur contribution).

Ces outils lisent des tables calculées uniquement à partir des transactions antérieures (section 3.3), sans interroger Neo4j (section 3.6). Ils sont utilisés de deux façons selon le mode d'exécution :

- **Mode par défaut (règles seules, ou LLM sans outils).** Le code appelle systématiquement les deux premières fonctions et injecte leurs résultats dans le contexte. L'arbitre ne choisit pas l'outil. C'est le mode de l'essai de la section 6.3.
- **Mode agentique (`--llm ollama_outils`).** Les outils et les seuils sont servis par un serveur MCP en stdio (`scripts/serveur_fraude.py`, FastMCP) : outils `historique_emetteur`, `voisinage_destinataire`, `fraudes_connues_destinataire` et `risque_calibre`, ressource `fraude://seuils.json`, ressource `fraude://transaction/{id}/risque`, prompt `expliquer`. Le client (`scripts/client_mcp.py`) lit les schémas depuis `list_tools()` ; le LLM décide d'appeler les outils ou non (section 4.5). Version du SDK : `mcp>=1.30,<2`. Le cours (chapitre 4) cite le SDK 2.x ; le code utilise l'API FastMCP 1.x, écrite et testée avec cette version sur Python 3.14, et le SDK 2.x n'a pas été validé ici. Le `transaction_id` est masqué au LLM et injecté par l'hôte ; les arguments fournis par le LLM sont refusés et journalisés. Dans le mode boucle d'outils comme dans le planificateur (section 5.5), les quatre outils du serveur sont proposés au LLM.

La cohérence du workflow a été vérifiée : sur toute la zone grise du test, ses décisions, justifications et probabilités sont identiques à celles du script d'arbitrage autonome (mode par défaut).

### 4.5. Boucle d'outils du LLM (mode agentique optionnel)

Ce mode met en œuvre les motifs Tool Use (chapitre 3 du cours) et Réflexion avec rétroaction externe (chapitre 2). Il est implémenté dans `scripts/arbitre_agentique.py` et activé par `--llm ollama_outils`. Comme dans les autres modes, le LLM n'est appelé qu'en zone grise, à température 0. Le déroulement pour une transaction est le suivant :

1. **Déclaration des outils.** Le LLM reçoit, par l'API `/api/chat` d'Ollama, la définition des outils (deux lors des essais de la section 6.5 ; les quatre outils du serveur MCP depuis). Le code Python des fonctions ne lui est jamais envoyé : la description joue le rôle de prompt technique. Les outils n'ont aucun paramètre : l'hôte les lie à la transaction en cours, de sorte que le LLM ne peut lire ni une autre transaction ni des données futures (principe du moindre privilège).
2. **Consultation des outils.** Au premier tour, le LLM décide s'il appelle des outils. L'hôte exécute les appels demandés et réinjecte les résultats dans l'historique de la conversation. Les outils ne sont proposés qu'une seule fois (`max_tool_rounds = 1`) ; si le modèle en redemande ensuite, il est invité à répondre.
3. **Réponse finale contrainte.** Au tour suivant, sans outils, le format de la réponse est imposé à Ollama par un schéma JSON (une décision parmi `autoriser`, `verifier`, `bloquer` et une justification), puis validé par `lire_reponse_llm`. Si la version d'Ollama n'accepte pas de schéma, le code retombe sur un JSON simple.
4. **Contrôle de cohérence.** La fonction `controler_decision` (`scripts/llm_guardrails.py`, membre A) compare la décision à la probabilité `p_arbitre` et aux seuils : en dessous du seuil bas, la décision attendue est `autoriser` ; à partir du seuil haut, `bloquer` ; entre les deux, `verifier`. Depuis le 18/12/2026, le contrôle est assoupli : une décision dont le coût espéré dépasse celui des règles de plus de 0,5 (marge d'une revue) ou qui contredit le sens des seuils est jugée absurde et refusée ; sinon elle est acceptée, avec l'écart `ecart_regles` enregistré. L'ancienne fonction stricte `verifier_coherence` est conservée. Les essais A, B et C ci-dessous ont utilisé le contrôle strict ; le protocole H3 (section 6.8) utilise le contrôle assoupli.
5. **Une seule relance.** Si la décision est refusée, le message d'erreur est renvoyé au LLM, qui dispose d'un seul nouvel essai.
6. **Repli sur les règles.** Si la réponse reste incohérente, est invalide, si le plafond de `max_turns = 4` tours est atteint ou si l'appel échoue (délai dépassé, Ollama arrêté), la décision des règles est appliquée. Le mode est alors noté `regles(repli_incoherent)`, `regles(repli_invalide)`, `regles(repli_max_turns)` ou `regles(repli_erreur_llm)`. Aucune de ces situations ne provoque d'exception.

Dix-huit tests unitaires (`scripts/test_arbitre_agentique.py`), qui utilisent un faux LLM et ne nécessitent pas Ollama, vérifient notamment l'appel d'outil, la relance puis la correction, le repli après deux incohérences, le plafond de tours, la réponse invalide, l'outil inconnu, l'erreur réseau, la fermeture des outils après la consultation, l'application du schéma de réponse, l'écart de coût acceptable, la décision absurde, les seuils et les jetons par tour. Le serveur MCP est testé séparément (`scripts/test_serveur_mcp.py`).

**Positionnement.** Le système reste un workflow à faible autonomie : l'enchaînement des nœuds, le seuil de la zone grise, le nombre de tours et la règle de repli sont fixés par le code. Le LLM décide uniquement s'il consulte les outils et rédige la justification. Le chapitre 1 du cours recommande ce niveau pour un usage de production, où la prévisibilité et le coût bornés priment. Avec le contrôle strict des essais A à C, une décision acceptée était toujours celle des règles. Avec le contrôle assoupli, le LLM peut s'écarter de la politique de coût dans la limite de 0,5 ; le protocole H3 (section 6.8) mesure cet écart.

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

### 5.5. Planificateur : un plan d'outils produit par un seul appel LLM

Le planificateur est une variante de l'orchestration agentique : au lieu de laisser le LLM appeler les outils un par un dans une boucle, un seul appel LLM produit un plan JSON de la forme `{"steps": [{step, description, tool, args}]}` pour la transaction courante. Le plan est validé par Pydantic : 1 à 4 étapes numérotées 1..k, outil choisi parmi les 4 outils MCP, seul argument autorisé `transaction_id`, qui doit être égal à la transaction courante. En cas d'erreur de validation, le message d'erreur est renvoyé au LLM pour une seule relance ; sinon le plan est refusé. L'hôte exécute ensuite le plan avec les outils MCP, sans aucun appel LLM par étape : le choix des outils est délégué au LLM, mais l'exécution reste sous le contrôle du code.

Deux outils ont été ajoutés au serveur MCP pour ce planificateur : `fraudes_connues_destinataire` (nombre et part de fraudes déjà connues du destinataire, labels retardés de 24 pas de temps) et `risque_calibre` (risque calibré, zone de décision et raisons principales). Le module `scripts/planificateur.py` est couvert par 17 tests à faux LLM (`scripts/test_planificateur.py`).

**Chaînage et arrêt (chapitre 5, section 1.3).** Le plan s'arrête à la première étape en échec : si un outil renvoie une erreur, l'hôte n'exécute pas les étapes suivantes (test `test_execution_arrete_apres_echec`). En revanche, la sortie de l'étape k n'alimente pas l'étape k+1 : les quatre outils ne prennent que `transaction_id`, donc chaque étape est une consultation indépendante de la même transaction. Le chaînage de données prévu par le cours n'a pas d'objet dans ce système : le plan est une liste d'outils à consulter, pas un pipeline de calculs. Le test du serveur (`scripts/test_serveur_mcp.py`), corrigé pour prendre l'identifiant d'une transaction présente dans `risque_calibre.parquet`, passe sur les 4 outils.

L'essai (`scripts/150_essai_planificateur.py --n 20 --sans-suggestion`) porte sur 20 transactions tirées de la zone grise du test, avec `qwen2.5:3b` à température 0 et sans décision suggérée.

| Mesure | Résultat |
|---|---|
| Plans valides | 20/20 |
| Relances après erreur de validation | 0 |
| Séquences d'outils distinctes | 6 sur 20 |
| JSON complets distincts | 20 sur 20 (le `transaction_id` diffère : mesure mécanique) |
| Jetons moyens | 468 en entrée, 98 en sortie |
| Latence moyenne | 22,7 s par transaction |

Les 6 séquences sont : `voisinage_destinataire` seul (8 transactions), `historique_emetteur` seul (4), `historique_emetteur` puis `voisinage_destinataire` (3), `historique_emetteur`, `voisinage_destinataire` puis `fraudes_connues_destinataire` (3), `historique_emetteur`, `voisinage_destinataire` puis `risque_calibre` (1), `historique_emetteur` puis `fraudes_connues_destinataire` (1). Le LLM adapte donc le plan à la transaction.

**Limites.** L'essai mesure la validité et la diversité des plans, pas la qualité des décisions : le plan ne décide pas, et le planificateur n'est pas branché dans le workflow `90_workflow_langgraph.py`. Un seul modèle, un seul prompt, un seul run, 20 transactions : résultat non généralisable.

Ces limites concernent ce planificateur d'outils. Le superviseur planificateur d'agents (section 5.8) est, lui, exécuté dans un graphe LangGraph et transmet les résultats d'une étape à la suivante.

### 5.6. Topologie superviseur (tâche 10)

Une seconde topologie, dite superviseur, a été testée (chapitre 5, tâche 10 ; `scripts/superviseur.py`). Deux agents LLM spécialisés traitent la même transaction : l'agent comportemental (outil `historique_emetteur`) et l'agent graphe (outil `voisinage_destinataire`). Chaque agent a son propre prompt, son propre outil et un contexte étanche : il ne voit pas l'avis de l'autre. L'arbitre joue ensuite le superviseur : il reçoit les deux avis avec leurs justifications, le risque calibré, les raisons et la décision des règles, puis décide avec le contrôle assoupli, une relance et un repli sur les règles. Le module est couvert par 13 tests à faux LLM (`scripts/test_superviseur.py`).

L'essai (`scripts/170_topologie_superviseur.py --n 30 --sans-suggestion`) porte sur 30 transactions tirées de la zone grise du test (`default_rng(0)`), avec `qwen2.5:3b` à température 0.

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

- **Lecture.** Les deux agents et le superviseur répondent de façon valide sur les 30 transactions, sans repli, et chaque agent appelle son outil 30 fois sur 30. Le superviseur choisit toujours `verifier`. Les règles donnent aussi `verifier` pour 29 transactions sur 30 ; la 30e décision diffère et coûte 0 pour les règles contre 0,5 pour le superviseur. Le superviseur ne bat donc pas les règles sur cet échantillon : la topologie montre surtout que le mécanisme fonctionne (agents séparés, avis transmis, garde-fou).
- **Limites.** 30 transactions, un seul modèle, un seul prompt, un seul run ; le coût est presque uniquement du coût de revue (30 revues sur 30) ; la qualité des avis des agents n'est pas évaluée séparément ; résultat non généralisable.

### 5.7. Courbe des jetons par tour (tâche 11)

Le script `scripts/165_courbe_tokens.py` lit les traces JSONL du workflow et calcule les jetons moyens par tour de la boucle LLM. Appliqué aux traces du protocole H3 (`results/traces_protocole_H3_llm.jsonl`, 100 transactions), il produit `results/tokens_par_tour.csv` :

| Tour | Appels | Jetons entrée moyens | Jetons sortie moyens | Jetons total moyens |
|---|---|---|---|---|
| 1 | 100 | 524 | 260 | 784 |
| 2 | 97 | 592 | 50 | 642 |

- **Lecture.** Le tour 1, qui choisit les outils, génère en moyenne 260 jetons de sortie. 97 transactions sur 100 font un tour 2 : le prompt grossit (592 jetons d'entrée) et la sortie tombe à 50 jetons, car le tour 2 ne fait plus que rendre la décision finale. 3 transactions s'arrêtent au tour 1.
- **Limites.** Une seule trace (protocole H3), un seul modèle ; la figure `results/tokens_par_tour.png` n'a pas été tracée (matplotlib absent sur le poste de calcul).

### 5.8. Superviseur planificateur et système multi-agents

**Rôles.** Le superviseur produit un plan JSON des agents à solliciter, puis conclut. Trois agents spécialisés ont chacun leur prompt et un seul outil MCP : l'agent comportemental (`historique_emetteur`), l'agent graphe (`voisinage_destinataire`) et l'agent évaluateur de risque (`risque_calibre`). L'hôte exécute les étapes dans l'ordre du plan et transmet à l'étape suivante l'avis et la justification des étapes précédentes.

**Choix de topologie.**

| Topologie | Intérêt | Limite dans notre cas |
|---|---|---|
| Linéaire | simple et prévisible | ordre fixe, ne s'adapte pas à la demande |
| Superviseur (retenue) | plan adapté, contrôle central, traçabilité | appels LLM supplémentaires |
| Hiérarchie profonde | découpe les tâches volumineuses | inutile avec trois agents |
| Tous-à-tous | échanges libres | coût et comportement difficiles à borner |

**Garde-fous.** Contrat Pydantic et contrôle métier du plan, une relance du plan, une relance d'un agent non ancré, trois tours au plus, budget de 8000 jetons, arrêt à la première étape en échec avec repli sur les règles. Toute proposition « bloquer » ou « autoriser » exige une validation humaine.

**Résultats** (30 transactions de la zone grise du test, qwen2.5:3b, CPU, un run).

| Mesure | Règles | Ancien superviseur | Superviseur planificateur |
|---|---|---|---|
| Coût sur l'échantillon | 14,5 | 15,0 | 15,0 |
| Latence moyenne par transaction | non mesurée | 65 s | 132 s |
| Jetons moyens par transaction | 0 | 1987 | 3013 |

- 28 plans sur 30 sont conformes, dont 17 au premier essai. Les 2 refus portent sur la même formulation de demande « destinataire ».
- 49 étapes exécutées, 48 avis valides, 45 ancrés dans un fait de l'outil, 16 relances d'agent (graphe 8, comportement 7, évaluateur 1).
- 44 avis valides sur 48 sont « incertain ».
- Le superviseur propose « vérifier » dans les 30 cas. Aucune validation humaine n'a été demandée avec le modèle réel.
- Le mécanisme de validation a été testé avec un LLM simulé (transaction 6301227, « bloquer » approuvé au clavier). Ce test ne dit rien du comportement du modèle.

**Conclusion.** Le système adapte les agents sollicités à la demande, mais n'améliore pas la décision sur cet échantillon et coûte plus de temps et de jetons que l'ancien superviseur.

**Limites.** Les 30 transactions avaient déjà été observées. Les 10 formulations du run sont celles qui ont servi à la mise au point ; la mesure sur formulations nouvelles est dans le rapport du membre A. Le message de relance indique au modèle quels agents ajouter ou retirer. Le superviseur ne peut pas redemander une analyse à un agent : seule une relance locale existe. La validation « en attente » est un statut, sans file de revue persistante.

## 6. Expérimentation avec un modèle de langage

### 6.1. Objectif de l'expérimentation

Un modèle de langage a été intégré de manière optionnelle dans l'arbitre afin d'étudier son utilité dans l'analyse des transactions ambiguës.

L'objectif est double : déterminer si un LLM peut exploiter le contexte fourni par le workflow pour proposer une décision accompagnée d'une justification compréhensible, et vérifier si un mécanisme d'outils borné et contrôlé fonctionne de façon fiable avec un petit modèle local.

### 6.2. Configuration

Les quatre essais utilisent Ollama avec le modèle `qwen2.5:3b`, sur un ordinateur portable sans carte graphique (CPU, 7,4 Go de RAM). Le LLM n'est appelé que pour les transactions de la zone grise du test, à température 0.

| Essai | Mode | Échantillon | Prompt |
|---|---|---|---|
| A | LLM sans outils (contexte injecté par le code) | 100 transactions, 21 fraudes | avec, puis sans la décision suggérée par les règles |
| B | Boucle d'outils, version 1 | 30 transactions, 5 fraudes | sans décision suggérée |
| C | Boucle d'outils, version 2 | mêmes 30 transactions | sans décision suggérée |
| D (protocole H3) | Outils MCP, contrôle de cohérence assoupli | 100 transactions, 21 fraudes (même tirage que A) | sans décision suggérée |

Les échantillons sont tirés au hasard dans la zone grise avec une graine fixe, sans regarder les labels. Les essais B et C portent sur les mêmes 30 transactions, ce qui permet de les comparer directement ; l'essai A porte sur un autre échantillon, et ses coûts ne sont pas comparables à ceux de B et C.

**Statut des essais.** Le protocole de l'essai A a été fixé avant les essais : un seul run par condition, sans modification du modèle ni du prompt après lecture des résultats. En revanche, les changements de la version 2 de la boucle d'outils (essai C) ont été décidés après avoir observé les échecs de la version 1 (essai B). Les essais B et C sont des étapes d'ingénierie exploratoires, pas des expériences à protocole figé. L'essai D suit un protocole figé avant le run (`docs/protocole_H3.md`) ; il utilise le même tirage que l'essai A, ce qui permet de comparer directement avec et sans outils.

La réponse du LLM est soumise à une validation (JSON valide, décision autorisée, justification non vide) et, dans les essais B et C, au contrôle de cohérence strict de la section 4.5 ; l'essai D utilise le contrôle assoupli. Le repli a aussi été vérifié avec un faux LLM renvoyant des réponses inexploitables (100 replis sur 100).

### 6.3. Essai A : LLM sans outils, 100 transactions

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
- Le temps de traitement est d'environ 21 secondes par transaction sur CPU (2 194 s et 2 052 s pour 100 appels).

Ce premier essai ne démontre pas d'amélioration de la qualité des décisions par rapport aux règles. Il illustre toutefois le type de cas que le contrôle de cohérence de la section 4.5 est conçu pour détecter (p = 0,72, « vérifier » proposé alors que le seuil de blocage est 0,5).

### 6.4. Essai B : boucle d'outils, version 1

Cet essai a duré 5 926 secondes (environ 99 minutes) pour 30 transactions. Sur les 30 transactions, 25 ont comporté au moins un appel d'outil du LLM, avec 2,57 tours en moyenne et aucune relance. Le coût du workflow est de 14,5, identique à celui des règles seules, mais ce chiffre n'a pas de valeur d'évaluation du LLM : 21 transactions sur 30 sont retombées sur la décision des règles.

| Mode | Transactions | Tours moyens | Latence moyenne (s) | Cause |
|---|---:|---:|---:|---|
| `llm:ollama_outils` | 9 | 2,0 | 131,6 | réponse valide et cohérente |
| `regles(repli_invalide)` | 11 | 3,0 | 205,1 | réponse finale inexploitable |
| `regles(repli_max_turns)` | 5 | 4,0 | 162,2 | le modèle redemande des outils jusqu'au plafond de 4 tours |
| `regles(repli_erreur_llm)` | 5 | 1,2 | 333,2 | délai de 300 s dépassé (`timed out`) |

Les mécanismes de repli ont donc joué leur rôle : aucune panne du workflow et aucune décision absurde. En revanche, le petit modèle ne tient pas de façon fiable une conversation à plusieurs étapes dans ces conditions (CPU, délai de 300 s par appel).

### 6.5. Essai C : boucle d'outils, version 2

Trois causes d'échec de l'essai B ont été traitées :

- **Boucle d'outils** : les outils ne sont consultables qu'une seule fois, puis la réponse est demandée sans outils.
- **Réponse invalide** : la réponse finale est imposée au format JSON par un schéma transmis à Ollama, avec une justification demandée en moins de 40 mots et une limite de 300 tokens générés.
- **Délais** : le délai par appel passe à 900 s et le modèle est gardé en mémoire (`keep_alive`).

| Sur les mêmes 30 transactions (5 fraudes) | Essai B | Essai C |
|---|---:|---:|
| Réponses valides et cohérentes | 9 | 30 |
| Replis sur les règles | 21 | 0 |
| Tours moyens | 2,57 | 2,03 |
| Relances | 0 | 1 |
| Coût du workflow / règles seules | 14,5 / 14,5 | 14,5 / 14,5 |

Autres mesures de l'essai C :

- Coûts de référence sur ces 30 transactions : « tout vérifier » 15,0 et « tout bloquer » 25,0.
- Accord LLM / règles : 100 %, soit 29 décisions « vérifier » et 1 « bloquer » identiques aux règles. Il n'y a aucune décision différente. Ce résultat est attendu, car le contrôle de cohérence accepte seulement la décision des règles.
- Latence moyenne : 53 secondes par transaction, contre 131 à 333 secondes dans l'essai B. Une extrapolation à toute la zone grise du test (3 580 transactions) donne environ 53 heures.
- Une transaction a nécessité une relance. Elle s'est terminée par une réponse cohérente, puisqu'aucun repli n'a eu lieu. C'est le seul cas observé du mécanisme de réflexion avec rétroaction externe : il montre que le mécanisme fonctionne mais ne permet aucune conclusion statistique.

**Usage des outils.** Les 30 transactions ont comporté au moins un appel d'outil. Deux outils étaient alors proposés au LLM ; il ne les a pas appelés systématiquement :

| Outils appelés par le LLM | Transactions |
|---|---:|
| `voisinage_destinataire` seul | 13 |
| `historique_emetteur` seul | 1 |
| les deux outils | 12 |
| les deux outils, avec un appel répété (jusqu'à 4 appels) | 4 |

Au total, `voisinage_destinataire` a été consulté pour 29 transactions et `historique_emetteur` pour 17. Le LLM ne se limite donc pas à une séquence fixe, mais son choix n'a pas été évalué : nous ne savons pas si les outils choisis étaient les plus pertinents pour la décision.

### 6.6. Qualité des justifications

La décision étant la même que celle des règles, c'est la justification qui distingue le LLM. Une grille binaire 0/1 (quatre critères : ancrage dans les données, cohérence avec la décision, absence d'affirmation inventée, lisibilité) a été appliquée aux 60 justifications (`results/grille_justifications_outils_v2_note.csv` : 30 produites par les règles et 30 par le LLM, sur les mêmes transactions). Notation : grille remplie par Wijdane Bassiry et Grandi Soukaina, chacun sur l'ensemble des 60 lignes ; les désaccords ont été discutés et tranchés ensemble.

| Source | Ancrage | Cohérence | Sans invention | Lisibilité |
|---|---:|---:|---:|---:|
| Règles | 1,00 | 1,00 | 1,00 | 1,00 |
| LLM | 0,80 | 1,00 | 0,80 | 1,00 |

Les justifications des règles sortent d'un gabarit déterministe qui cite toujours des valeurs réelles : le score maximal est attendu. Pour le LLM, le nombre de justifications notées 0 sur 30 est de 6 pour l'ancrage, 0 pour la cohérence, 6 pour l'absence d'invention et 0 pour la lisibilité. La notation est subjective et porte sur 30 justifications : elle indique une tendance, pas une mesure précise.

À titre d'observation qualitative (trois justifications de l'essai C, sans valeur statistique) :

- transaction 6330651 : cite le risque calibré (0,058) et un facteur chiffré du modèle de risque ;
- transaction 6348698 : parle d'un « risque calibré élevé » et d'« activités récentes inconnues », sans valeur précise, alors que la transaction est en zone grise ;
- transaction 6313126 : indique que `dest_gap_last_in` est « non disponible ». Ce n'est pas une erreur : la trace montre que `voisinage_destinataire` a été appelé et a renvoyé une valeur manquante pour cette variable, le destinataire n'ayant jamais reçu de transaction (0 réception passée, ancienneté 0).

La qualité des explications est donc inégale. La grille ci-dessus en donne une mesure approximative.

### 6.7. Bilan de l'expérimentation

Ces essais ne démontrent aucune amélioration de la qualité des décisions par rapport aux règles : le LLM reproduit les règles (98 % puis 100 % d'accord) ou les imite presque entièrement. Même avec le contrôle assoupli et les outils MCP (essai D), il ne diverge que 2 fois sur 100, sans gain de coût : écart +1,0, IC 95 % [+0,0 ; +2,0]. Cet intervalle (2 divergences, 6 blocs) n'est pas une preuve solide ; de plus, les règles n'autorisent aucune des 100 transactions, donc H3 ne pouvait pas être gagnée sur cet échantillon : le coût est presque uniquement du coût de revue. Le coût en temps reste élevé (61,8 s par transaction). Les essais montrent en revanche que le mécanisme agentique est réalisable avec un petit modèle local : outils servis par un serveur MCP, appel d'outils décidé par le LLM, relance après refus et repli sur les règles, à condition de borner la boucle, d'imposer le format de la réponse finale et d'allonger les délais. Les échantillons (100 transactions, 21 fraudes), un seul modèle de 3 milliards de paramètres et un seul run par essai interdisent toute généralisation. La topologie superviseur (section 5.6) fonctionne aussi sur le plan technique : sur 30 transactions, les deux agents et le superviseur répondent 30 fois sur 30 sans repli, mais le superviseur choisit toujours `verifier` et coûte 15,0 contre 14,5 pour les règles. L'intérêt possible du LLM serait l'explication en langage naturel plutôt que la décision.

### 6.8. Essai D : protocole H3, outils MCP et contrôle assoupli

L'essai D applique le protocole fixé avant le run (`docs/protocole_H3.md`). Objectif : savoir si le LLM peut faire mieux que les règles quand il peut réellement s'en écarter. Les outils sont servis par un serveur MCP en stdio (`scripts/serveur_fraude.py`) et le contrôle de cohérence est assoupli (section 4.5). Échantillon : le même tirage de 100 transactions de la zone grise que l'essai A de la section 6.2 (21 fraudes), `qwen2.5:3b`, température 0, sans décision suggérée, un seul run par condition.

| Sur les mêmes 100 transactions (21 fraudes) | Autorisées | Vérifiées | Bloquées | Coût (c_revue = 0,5) |
|---|---|---|---|---|
| Règles seules | 0 | 98 | 2 | 49,0 |
| LLM + outils MCP | 0 | 100 | 0 | 50,0 |
| Tout vérifier | 0 | 100 | 0 | 50,0 |
| Tout bloquer | 0 | 0 | 100 | 79,0 |

- **Critère principal.** Écart de coût `coût(LLM) − coût(règles)` = +1,0. L'intervalle de confiance à 95 % du bootstrap par blocs de 24 pas de temps (6 blocs présents dans l'échantillon, 2 000 tirages) est [+0,0 ; +2,0]. La borne basse n'est pas strictement négative : **H3 n'est pas soutenue**. Cet intervalle repose sur 2 divergences seulement et sur 6 blocs : ce n'est **pas une preuve** ni un résultat statistique solide, seulement l'absence de preuve d'un gain. Le LLM égale « tout vérifier » et ne bat pas les règles, comme dans l'essai sans outils (section 6.2, même échantillon).
- **H3 ne pouvait pas être gagnée sur cet échantillon.** Les règles n'autorisent aucune des 100 transactions (98 vérifiées, 2 bloquées) : le coût est presque uniquement du coût de revue (49,0, contre 50,0 pour « tout vérifier »). Le LLM ne peut pas gagner, seulement égaler ou perdre ; il faudrait autoriser des transactions légitimes pour réduire le coût.
- **Divergences.** 2 divergences acceptées, toutes deux des fraudes que les règles bloquaient et que le LLM envoie en revue, soit +1,0 de coût. Aucune décision absurde (écart de coût espéré supérieur à 0,5 ou décision contraire aux seuils) sur 100. Accord avec les règles : 98 %.
- **Fiabilité.** 97/100 réponses valides, 3 replis sur les règles (`regles(repli_invalide)`), 0 relance. 97/100 transactions avec au moins un appel d'outil, 1,97 tour en moyenne.
- **Latence et jetons.** 61,8 s par transaction en moyenne (6 220 s pour le run, environ 1 h 44) ; 1 098 jetons en entrée et 308 en sortie par transaction.
- **File de revue.** 100 entrées (98 des règles, 2 ajoutées par le LLM), coût de revue 50,0 ; aucune autorisation ni blocage, donc aucun coût hors revue.
- **Limites.** Même échantillon que la section 6.2 (essai A) ; un seul modèle, un seul prompt, un seul run, 21 fraudes ; 2 divergences et 6 blocs pour le bootstrap : pas de preuve statistique solide ; le choix des outils n'est pas évalué ; 3 replis réduisent le nombre de décisions prises par le LLM. Résultat non généralisable.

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
- La cohérence de la réponse du LLM et le message d'erreur éventuel.
- Le nombre de tours, la latence cumulée des appels au LLM, la liste des outils appelés (`outils_appeles`), l'indicateur de relance (`llm_relance`) et le détail des appels d'outils avec leurs résultats (`llm_outils_json`).

Ces informations sont conservées dans le tableau de décisions (Parquet) et dans une trace au format JSON Lines (`scripts/trace_jsonl.py`) à raison d'une ligne par transaction, avec un horodatage. Les traces des essais de la section 6 sont `results/traces_outils_sans_sugg.jsonl` (essai B), `results/traces_outils_v2.jsonl` (essai C) et `results/traces_protocole_H3_llm.jsonl` (essai D) ; celle de la topologie superviseur (section 5.6) est `results/traces_topologie_superviseur.jsonl` et celle du superviseur planificateur (section 5.8) est `results/traces_workflow_planifie.jsonl`. Cette journalisation facilite l'analyse des résultats, la vérification des décisions (par exemple la lecture des appels d'outils d'une transaction mal expliquée) et la préparation de la démonstration.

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

Dans le mode par défaut, les outils de l'arbitre sont des tables précalculées dont les résultats sont injectés dans le contexte ; l'arbitre ne choisit pas l'outil à appeler. Dans le mode agentique, le LLM choisit s'il les consulte, mais pas la séquence du workflow, ni le nombre de tours, ni la règle de repli.

### 9.4. Limites du LLM

L'essai sur 100 transactions montre que le modèle testé adopte systématiquement la décision « vérifier », avec ou sans la décision suggérée par les règles.

Avec la boucle d'outils stricte (essai C), la décision du LLM ne peut pas différer de celle des règles. Le contrôle a donc été assoupli et le protocole H3 exécuté (essai D, section 6.8) : le LLM peut diverger dans la limite d'un écart de coût espéré de 0,5. Il diverge effectivement 2 fois sur 100, sans décision absurde, mais sans gain de coût : 50,0 contre 49,0 pour les règles, IC 95 % [+0,0 ; +2,0]. Cet IC repose sur 2 divergences et 6 blocs : pas de preuve statistique solide. De plus, les règles n'autorisent aucune des 100 transactions, donc H3 ne pouvait pas être gagnée sur cet échantillon. La question « le LLM décide-t-il mieux que les règles ? » reçoit donc une réponse négative sur cet échantillon, avec la qualité de la justification comme seul apport distinct.

La fiabilité du mécanisme dépend du modèle : avec la première version de la boucle, 21 transactions sur 30 sont retombées sur les règles ; les corrections de la version 2 (30/30 valides) ont été décidées après ces résultats. Avec le serveur MCP et le contrôle assoupli, 97 réponses sur 100 sont valides (3 replis).

Le temps de réponse sur CPU reste une limite pratique : environ 53 secondes par transaction avec les outils (61,8 s avec le serveur MCP), soit environ 53 heures pour toute la zone grise du test. Le choix d'outils du LLM n'est pas évalué, et un seul cas de relance a été observé.

La topologie superviseur (section 5.6) ajoute deux agents et un superviseur : sur 30 transactions, la fiabilité est bonne (30/30 réponses valides, 0 repli), mais la latence monte à 65,0 s par transaction et le superviseur choisit toujours `verifier`, sans gain de coût (15,0 contre 14,5 pour les règles).

Des expérimentations complémentaires avec d'autres modèles, des prompts différents et des critères d'évaluation plus approfondis seraient nécessaires avant d'envisager son utilisation dans une prise de décision réelle.

### 9.5. Limites du jeu de données et des hypothèses

PaySim est un environnement de simulation. Certaines caractéristiques propres au simulateur, notamment l'heure de la journée et les soldes, peuvent rendre la détection artificiellement facile.

Le coût d'une revue humaine (0,5) est une hypothèse du projet, et la revue est supposée toujours correcte. Les résultats doivent donc être interprétés dans le contexte de ce jeu de données et ne peuvent pas être directement généralisés à des transactions bancaires réelles.

### 9.6. Écarts par rapport au plan de travail

| Élément du plan | Réalisation |
|---|---|
| Neo4j Community et Graph Data Science | Non utilisés (téléchargement impossible) ; repli prévu par le plan : Pandas, NumPy, igraph |
| Outils de l'arbitre : requêtes Cypher et historique | Deux fonctions Python sur des tables précalculées (historique de l'émetteur, voisinage du destinataire), sans Cypher ; exposées au LLM comme outils en mode agentique |
| Arbitre avec outils, journal des décisions | Boucle d'outils bornée (`max_turns`), une relance après incohérence, repli sur les règles, trace JSONL |
| PageRank, Louvain, composantes connexes | Mesurés (igraph) mais non livrés comme variables : redondants avec le degré entrant |
| Option hybride avec IEEE-CIS | Abandonnée d'un commun accord (délai) |
| Interface Streamlit | Réalisée, avec une version HTML autonome en secours |
| LLM en zone grise | Testé sur 100 transactions sans outils, sur 30 transactions avec la boucle d'outils en deux versions, puis sur 100 transactions avec les outils MCP et le contrôle assoupli (protocole H3, qwen2.5:3b) |
| Outils de l'arbitre en mode agentique | Servis par un serveur MCP en stdio (`scripts/serveur_fraude.py`), avec client MCP, ressources et prompt ; contrôle de cohérence assoupli (`controler_decision`) |
| Planificateur (chapitre 5) | Un appel LLM par transaction produit un plan JSON validé par Pydantic (une relance), exécuté par l'hôte via MCP ; 4 outils MCP ; arrêt à la première étape en échec, pas de chaînage de données entre étapes (outils limités à `transaction_id`) ; essai sur 20 transactions (section 5.5) |
| Topologie superviseur (chapitre 5, tâche 10) | Deux agents LLM spécialisés (prompt, outil et contexte propres) et un superviseur qui reçoit les deux avis ; 13 tests ; essai sur 30 transactions : 30/30 réponses valides, 0 repli, coût 15,0 contre 14,5 pour les règles (section 5.6) |
| Courbe des jetons par tour (chapitre 5, tâche 11) | `scripts/165_courbe_tokens.py` ; traces du protocole H3 (100 transactions) : tour 1 = 100 appels, 784 jetons moyens ; tour 2 = 97 appels, 642 jetons moyens (section 5.7) |
| Superviseur planificateur (chapitre 5) | Plan JSON sur trois agents, exécution étape par étape, validation humaine ; 28/30 plans conformes, coût 15,0 contre 14,5 pour les règles (section 5.8) |

## 10. Conclusion

La partie B a permis de développer les composants liés à l'analyse transactionnelle par graphe, à l'orchestration du workflow et à la prise de décision dans les situations ambiguës. Les analyses comportementale et graphe sont deux composants Python spécialisés ; dans le workflow principal, elles ne sont pas des agents LLM.

Réponses aux hypothèses de départ :

- **H1, confirmée avec une nuance.** Le signal graphe, faible seul, améliore la détection en fusion (PR-AUC du test de 0,469 à 0,610, rappel à FPR 1 % de 0,374 à 0,482). Ce gain vient surtout de l'ancienneté et de l'activité des comptes destinataires, pas d'un effet de réseau.
- **H2, confirmée très faiblement et de façon fragile.** À la valeur de référence, l'arbitre à règles réduit le coût global de 0,7 % par rapport à « tout vérifier » (7 535 contre 7 585). Le résultat dépend du coût d'une revue et de la version du risque calibré, et l'essentiel du coût (5 780 unités) vient de fraudes autorisées en zone claire, hors de portée de l'arbitre.
- **H3, non confirmée.** Sans outils, le LLM testé répond « vérifier » dans 100 % des cas sur 100 transactions (coût 50 contre 49). Avec la boucle d'outils stricte, il reproduit les règles à 100 % sur 30 transactions. Avec le protocole H3 (100 transactions, outils MCP, contrôle assoupli, même échantillon que 6.2), il diverge 2 fois des règles, sans décision absurde, mais avec un coût de 50,0 contre 49,0 (écart +1,0 ; IC 95 % [+0,0 ; +2,0]). Cet IC repose sur 2 divergences et 6 blocs : pas de preuve statistique solide. Les règles n'autorisant aucune des 100 transactions, le coût est presque uniquement du coût de revue : H3 ne pouvait pas être gagnée sur cet échantillon. Dans tous les cas, il n'améliore pas les décisions des règles, à un coût en temps élevé.

LangGraph organise les différentes étapes du traitement, depuis les analyses parallèles jusqu'à la décision et à la journalisation, avec un repli sur les règles si le LLM échoue. Le flux est fixé par le code : le système est à faible autonomie. Dans son mode agentique optionnel, les outils sont servis par un serveur MCP et le LLM choisit s'il les consulte, dans une boucle bornée avec une relance unique et un repli sur les règles. Dans la variante planificatrice (section 5.5), un seul appel LLM produit un plan d'outils valide (20/20 sur 20 transactions), que l'hôte exécute ensuite sans appel LLM par étape ; la qualité des décisions n'est pas mesurée. Une topologie superviseur (section 5.6) a aussi été testée sur 30 transactions : les agents et le superviseur répondent sans repli (30/30), mais le superviseur choisit toujours `verifier` et ne bat pas les règles (15,0 contre 14,5). Enfin, un superviseur planificateur (section 5.8) adapte les agents sollicités à la demande (28 plans conformes sur 30), sans améliorer la décision (15,0 contre 14,5) et à un coût en temps plus élevé.

Ces résultats montrent l'intérêt d'une architecture multi-signaux pour la détection, tout en soulignant que le gain décisionnel obtenu reste limité et sensible à la dérive. Les principales pistes d'amélioration sont le recalibrage des seuils sous dérive, l'évaluation d'autres modèles de langage et le test sur un jeu de données dont le graphe est plus riche.