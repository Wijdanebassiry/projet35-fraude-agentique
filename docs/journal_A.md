# Journal de bord A — modèle et évaluation

Dernière mise à jour : 20/12/2026. Les résultats des sections jusqu'à « Limite des soldes PaySim » ont été régénérés après le recalcul des features de graphe de B ; les sections suivantes (incertitude, fraudes manquées, juge LLM, biais de position) ajoutent les scripts 160 à 182.

## Données et protocole

- PaySim filtré aux transactions `TRANSFER` et `CASH_OUT` : 2 770 409 lignes.
- Identifiant `transaction_id` conservé comme position dans le CSV PaySim d’origine.
- Split temporel figé : train `step <= 500`, validation `501–600`, test `> 600`.
- Le test sert à rapporter les performances, pas à choisir le modèle ou les seuils.
- Variables comportementales principales : type, log du montant, heure, nombre de transactions antérieures de l’émetteur, nouveau compte émetteur et délai depuis son dernier transfert. Les variables de soldes sont exclues du modèle principal.

## Modèles et choix

L’agent comportemental exporte `score_comportement`. La version retenue utilise 40 arbres fixes et aucun poids de classe. Le score du train est calculé par fenêtres temporelles croissantes; validation et test sont prédits par un modèle entraîné sur tout le train.

L’évaluateur de risque fusionne les variables comportementales, `score_comportement` et les features de graphe livrées par B. Trois configurations LightGBM ont été comparées et le choix a été fait sur la PR-AUC de validation. La configuration retenue est le poids de classe en racine carrée, avec 836 arbres. Les résultats de cette configuration sont PR-AUC test = 0,626 et rappel à FPR 1 % = 0,501.

Pour la comparaison contrôlée entre comportement, graphe et fusion, le tableau de référence est l’ablation à protocole identique de B : 0,469 / 0,374 pour comportement seul, 0,090 / 0,007 pour graphe seul et 0,610 / 0,482 pour fusion (PR-AUC / rappel). Ces valeurs diffèrent de certains résultats du notebook A parce que les protocoles et réglages ne sont pas identiques; ne pas les mélanger sans note.

## Calibration et seuils

Le risque brut est calibré par régression isotone ajustée sur la validation. Les coûts de référence sont `c_FP = 1`, `c_FN = 20` et `c_revue = 0,5` (hypothèse du projet). Ils donnent `seuil_bas = c_revue / c_FN = 0,025` et `seuil_haut = 1 − c_revue / c_FP = 0,5`. Le seuil bas a été adopté après avoir constaté la sensibilité de la version précédente à la dérive; il est dérivé des coûts, pas choisi pour minimiser le coût sur le test.

Sur le test, le risque moyen calibré est 0,0255, contre un taux de fraude observé de 0,0367. Les zones comptent 39 456 transactions à autoriser (289 fraudes), 3 580 grises (812 fraudes) et 514 à bloquer (499 fraudes).

## Explicabilité SHAP

Le notebook calcule les contributions natives de LightGBM (`pred_contrib=True`). Le résumé global ajouté utilise la moyenne des contributions absolues sur le test uniquement; il sert à expliquer le modèle, pas à le sélectionner. Le top 3 est : `dest_gap_last_in` (1,013), `is_transfer` (0,840), `hour` (0,449). Le graphique et les valeurs sont dans `results/shap_importance.png` et `results/shap_importance.csv`. Les contributions décrivent le modèle et ne prouvent pas un effet causal.

## Dérive temporelle

La fraude en zone « autoriser » passe de 0,24 % en validation à 0,73 % en test; en zone grise, elle passe de 12,93 % à 22,68 %. Le coût statique et le coût recalibré varient selon les fenêtres :

- Steps 601–650 : 2 628 (statique) contre 2 662,5 (recalibré).
- Steps 651–700 : 2 886,5 contre 2 965.
- Steps 701–743 : 2 070,5 contre 2 009,5.

La recalibration n’améliore donc pas uniformément le coût. Le coût global reste dominé par les 289 fraudes autorisées en zone claire (5 780), hors de portée de l’arbitre de zone grise.

## Sensibilité à `c_FN`

`results/sensibilite_c_FN.csv` varie le coût d’une fraude non détectée à 10, 20 et 50 en conservant fixes les décisions et les seuils du scénario de référence (`c_FN = 20`). Cette analyse isole l’effet du coefficient sur le coût; elle ne prétend pas recalculer les seuils optimaux pour chaque nouvelle valeur.

## Limite des soldes PaySim

L’ajout des soldes porte la PR-AUC et le rappel à 1,0 sur le test. C’est un artefact très fort du simulateur PaySim; ces variables sont donc exclues des résultats principaux et conservées comme analyse de limite/robustesse.

## Incertitude du gain de l'arbitre (script 160)

Question : le gain de l'arbitre à règles (7 535 contre 7 585 pour « tout vérifier » à `c_revue = 0,5`) est-il autre chose que du bruit d'échantillonnage ? Méthode : le coût de chaque transaction du test (43 550 transactions, 1 600 fraudes) est calculé sous chaque politique, puis les transactions sont rééchantillonnées avec remise (2 000 tirages, graine 0) ; l'intervalle à 95 % est donné par les percentiles 2,5 et 97,5 de l'écart « référence − arbitre ». Résultats dans `results/bootstrap_cout.csv`.

| `c_revue` | Référence | Gain observé de l'arbitre | IC 95 % |
|---:|---|---:|---|
| 0,25 | tout vérifier | 7 | [−4,0 ; 17,2] (inclut 0) |
| 0,25 | tout bloquer | 1 880 | [1 802,2 ; 1 960,3] |
| 0,50 | tout vérifier | 50 | [37,0 ; 63,0] |
| 0,50 | tout bloquer | 1 028 | [972,0 ; 1 079,5] |
| 1,00 | tout vérifier | 136 | [114,0 ; 160,0] |
| 1,00 | tout bloquer | −676 | [−728,0 ; −628,0] |

Lecture : à `c_revue = 0,5` le gain sur « tout vérifier » (0,7 %) est petit mais distinguable de zéro ; à 0,25 il ne l'est pas ; à 1,0 il est de 1,5 % sur « tout vérifier », mais l'arbitre coûte 676 de plus que « tout bloquer » : les seuils sont dérivés de `c_revue = 0,5` et ne sont pas optimaux ailleurs. Limite : le rééchantillonnage est i.i.d. ; il ignore la dérive temporelle et les clients qui reviennent, et ne mesure que le bruit d'échantillonnage, pas l'incertitude sur `c_FN`, `c_FP` et `c_revue`.

## Fraudes manquées en zone claire (scripts 175 à 177)

Les 289 fraudes du test dont le risque calibré est sous 0,025 sont autorisées sans passer par l'arbitre ; elles coûtent 5 780 sur 7 535. Les scripts 175 (concentration et calibration), 176 (steps de fin de période) et 177 (volume de transactions par step) décrivent ces cas. Ce sont des diagnostics sur le test : aucune correction n'en a été tirée.

- **Taux de fraudes manquées stable, prévalence en hausse.** La part des fraudes qui se trouvent en zone claire est de 17,3 % en validation (182 sur 1 052) et de 18,1 % en test (289 sur 1 600). La prévalence passe de 1,30 % (1 052 sur 81 080) en validation à 3,67 % (1 600 sur 43 550) en test.
- **Calibration en zone claire.** Validation : 182 fraudes attendues (somme des risques calibrés), 182 observées ; ce ratio de 1,00 est attendu par construction, la régression isotone étant ajustée sur la validation. Test : 117,4 attendues, 289 observées (ratio 2,46) ; taux observé 7,32 ‰ contre 2,98 ‰ attendu. La calibration sous-estime donc le risque quand la prévalence monte.
- **Un seul type de fraude manqué.** Les 289 fraudes sont toutes des CASH_OUT (9,1 ‰ des 31 749 CASH_OUT de la zone claire) ; aucun des 7 707 TRANSFER de la zone claire n'est une fraude.
- **Un seuil plus bas ne règle presque rien.** Une revue ne vaut le coût que si le taux de fraude dépasse `c_revue / c_FN = 25 ‰`. Dans la zone claire du test, seule la tranche de risque [0,01 ; 0,015) le dépasse (292 transactions, 10 fraudes, 34,3 ‰) ; la tranche [0,005 ; 0,01) est à 13,1 ‰ et la tranche [0,002 ; 0,005), qui contient 161 des 289 fraudes, à 7,5 ‰. Revoir la seule tranche rentable aurait économisé environ 54 sur le test (10 × 20 − 292 × 0,5), soit 0,7 % du coût global : un ordre de grandeur calculé a posteriori, pas un réglage retenu.
- **Steps à très faible volume.** Dans le test, 169 des 289 fraudes manquées (58,5 %) se trouvent dans des steps de 30 transactions ou moins, où 95,9 % des transactions sont des fraudes (1 089 transactions, 1 044 fraudes). Le même régime existe en validation (490 transactions, 468 fraudes, 95,5 % ; 67 des 182 fraudes manquées, 36,8 %), mais il pèse plus en test : 65 % des fraudes du test sont dans ces steps, contre 44 % en validation. Les 24 derniers steps du test comptent 282 transactions, toutes frauduleuses ; 52 sont en zone claire (toutes CASH_OUT, risque calibré de 0,0009 à 0,0095).
- **Le volume n'est pas une variable utilisable.** Le volume du step courant n'est connu qu'après coup. La version causale (volume du step précédent) discrimine peu : en test, 44,4 ‰ de fraude après un step de 30 transactions ou moins contre 16,5 ‰ après un step de plus de 500 ; en validation, 13,2 ‰ contre 8,7 ‰. Ce volume reflète vraisemblablement la façon dont PaySim injecte les fraudes ; comme les soldes, il n'est pas ajouté au modèle principal.

Fichiers : `results/analyse_zone_claire.csv`, `results/calibration_zone_claire.csv`, `results/zoom_steps_zone_claire.csv`, `results/volume_par_step.csv`.

## Juge LLM à grille binaire (scripts 180 et 181)

Chacune des 60 justifications de la grille humaine (30 des règles, 30 du LLM avec outils) est notée isolément par `qwen2.5:3b` sur les quatre critères de `docs/grille_justifications.md` (ancrage, cohérence, absence d'invention, lisibilité). La sortie est contrainte par un schéma pydantic `Literal[0, 1]` ; le juge reçoit les faits de la transaction (risque, raisons SHAP, `p_arbitre`, seuils, résultats des outils), jamais le label de fraude. Résultats dans `results/juge_llm_notes.csv` et `results/juge_llm_accord.csv` (v1, référence), `…_v2.csv` (v2).

- **Format.** 60 réponses valides sur 60 dans les deux versions, sans relance (environ 7 s par jugement).
- **v1 (référence).** Cohérence et lisibilité : tout à 1 des deux côtés (aucune variance, kappa non défini). Absence d'invention : la grille humaine relève 6 défauts (tous sur les justifications du LLM) ; le juge met 1 partout et n'en retrouve aucun (kappa 0,00). Ancrage : le juge retrouve les 6 défauts mais en signale 21 de plus que la grille humaine juge corrects (sur les 30 lignes du LLM, précision 6 sur 27) ; accord brut 0,65, kappa 0,24 sur 60 lignes (0,05 sur les seules lignes du LLM). Score moyen sur 4 : règles 4,00 (humain) et 4,00 (juge) ; LLM 3,60 (humain) et 3,10 (juge).
- **v2 (contexte enrichi : coûts, définition de `p_arbitre`, glose des contributions SHAP et de la valeur −1).** Le contexte a été corrigé après lecture des désaccords de la v1 ; la v2 est donc réglée sur les mêmes 60 lignes et ne sert pas de référence. Elle n'améliore rien : ancrage accord 0,55 et kappa 0,08 ; le juge ne retrouve plus que 4 des 6 défauts, signale 25 fausses alertes dont 8 sur des justifications des règles ; absence d'invention : 0 défaut sur 6 retrouvé, une fausse alerte (kappa −0,03) ; une justification du LLM (6301227) reçoit 0 aux quatre critères.
- **Lecture.** Avec un modèle de 3 milliards de paramètres, le juge ne peut pas remplacer la relecture humaine, et enrichir son contexte n'y change rien. Il conserve toutefois le classement « règles meilleures que LLM ».
- **Limites.** Le juge est le même modèle que celui qui a écrit les justifications du LLM. La grille humaine a été pré-remplie avec l'aide d'une IA puis relue par les deux membres : elle n'est pas totalement indépendante. Seuls 6 défauts humains sont disponibles pour l'ancrage et 6 pour l'absence d'invention, donc les kappa sont très instables.
- **Relecture des désaccords** (27 cas, verdicts et raisons dans `results/desaccords_juge_verdicts.csv`). Relecture réalisée avec l'aide d'un assistant IA, les faits des traces sous les yeux, puis revérifiée par nous sur 16 cas (5 par A : 6272958, 6300615, 6259549, 6298435, 6283440 ; 11 par B : 6348698, 6362403, 6296135, 6281987, 6330651, 6313126, 6339946, 6282202, 6357739, 6320721, 6281785 ; colonne `relu_par` du CSV) : accord avec l'assistant sur 14 cas, deux désaccords. Pour 6283440, l'assistant avait retenu « la grille humaine a raison » et nous avons retenu « ambigu » (les valeurs citées existent, mais `log_amount` est présenté comme un montant et la valeur −1 comme un historique négatif). Pour 6313126, B a jugé « le juge a raison » parce que les coûts « 20 » et « 1 » ne figurent pas dans les faits affichés ; ils figurent pourtant dans le prompt reçu par le LLM (`scripts/arbitre_agentique.py`, ligne 52), et le critère d'ancrage compte le prompt : le verdict « la grille humaine a raison » est maintenu, mais le cas montre que le contexte donné au juge était incomplet. *Absence d'invention* (6 cas, grille humaine 0 / juge 1) : la grille humaine a raison dans les 6 cas, dont 2 plus discutables (6348698 et 6281987, où « risque élevé » et « activité récente » reposent sur une interprétation) ; les 4 autres sont des contradictions nettes avec les sorties des outils (par exemple « l'origine n'est pas un transfert » alors que `is_transfer = 1`). *Ancrage* (21 cas, grille humaine 1 / juge 0) : la grille humaine a raison dans 18 cas, le juge dans 1 cas (6259549 : « faible risque » à 0,284 et « les outils ont indiqué pas de signes de fraude », ce que les sorties ne disent pas), et 2 cas sont ambigus (6298435 et 6283440). Les fausses alertes viennent de formulations vagues que le juge ne peut pas vérifier (« pas de changement significatif dans les autres facteurs ») et, en v1, de l'absence des coûts `c_FN = 20` et `c_FP = 1` dans son contexte. Deux justifications notées 1 en absence d'invention mériteraient peut-être un 0 : 6283440 et 6259549. La grille n'a pas été modifiée après la comparaison. Seuls 16 des 27 cas ont été revérifiés par nous ; les 11 autres verdicts sont ceux de l'assistant.

## Biais de position du juge (script 182)

Le même juge compare les justifications des règles et du LLM par paires, en choix forcé, chaque paire étant présentée dans les deux ordres (30 paires, 60 jugements, `results/biais_position.csv`). Il choisit la deuxième position (B) dans les deux ordres pour 24 paires sur 30 et la première (A) dans aucune ; son verdict n'est stable (même justification dans les deux ordres) que pour 6 paires (3 règles, 3 LLM) ; la part de « A » sur les 60 jugements est de 0,10. Le verdict dépend donc de l'ordre, comme l'annonce le chapitre 2, mais dans le sens inverse de celui du cours (préférence pour la deuxième option). C'est ce qui motive la notation isolée par grille binaire ; celle-ci évite le biais par construction mais ne détecte pas les inventions. Limites : un seul modèle, un seul prompt, température 0, 30 paires, pas d'option « égalité ».

## Choix de ne pas implémenter Code as Action

Le registre de l'agent contient quatre outils fixes qui ne prennent que `transaction_id` : il n'y a pas d'explosion d'outils à résoudre. Les actions (vérifier, bloquer) sont des opérations métier à effet de bord, qui relèvent du plan JSON auditable et validable (chapitre 5, « Plan JSON ou plan en code ? »). Exécuter du code généré aurait exigé une sandbox isolée (conteneur Docker ou micro-VM) ; `exec()` n'en est pas une (chapitre 3). Les analyses de ce journal sont des scripts écrits et relus par nous, pas du code généré par le LLM.

## Planification multi-agents : le plan respecte-t-il la demande ? (scripts 190 et 191)

**Mécanisme** (`scripts/plan_agents.py`, `scripts/190_workflow_planifie.py`). Le superviseur (LLM) produit un plan JSON `{step, description, agent, args}` sur un registre de trois agents spécialisés (`comportement`, `graphe`, `evaluateur`, un outil MCP chacun), validé par Pydantic (agent inconnu, étape en double, argument interdit, numérotation). Un contrôle métier déterministe vérifie que le plan respecte la demande de l'analyste (agent obligatoire absent, agent non autorisé) ; en cas d'écart, l'erreur est renvoyée au LLM pour une relance. Les étapes s'exécutent en boucle dans LangGraph, la sortie de l'étape k est transmise à l'étape k+1, et l'exécution s'arrête à la première étape en échec ; un contrôle d'ancrage déterministe exige que la justification d'un agent cite un fait du résultat de son outil. Le superviseur conclut, puis toute décision irréversible (bloquer, autoriser) attend une validation humaine : tant qu'elle manque, la décision effective reste « verifier ». Tests : `scripts/test_plan_agents.py` (19 tests, sans Ollama ni données).

**Mesure** (`scripts/191_eval_demandes.py`, qwen2.5:3b, température 0). Dix demandes (5 types × 2 formulations) × 3 transactions de la zone grise, soit 30 plans par run ; seul le plan est généré.

| Jeu de demandes | Message de relance | Valides et conformes en ≤ 1 essai | ≤ 2 essais | ≤ 3 essais |
|---|---|---:|---:|---:|
| Mise au point (10 premières phrases) | erreur seule | 19/30 (63 %) | 24/30 (80 %) | non mesuré |
| Validation (10 nouvelles phrases) | erreur seule | 15/30 (50 %) | 22/30 (73 %) | 27/30 (90 %) |
| Validation (10 nouvelles phrases) | consigne explicite | 15/30 (50 %) | 29/30 (97 %) | 29/30 (97 %) |

Lecture :
- **Aucun plan invalide au sens Pydantic** sur les 90 plans générés : le schéma JSON contraint la forme pendant la génération. Les seuls échecs sont des **omissions d'agent obligatoire** (jamais d'agent interdit) : « forme garantie, sens non garanti » (chapitre 3).
- Le modèle respecte les restrictions (« seulement l'émetteur », « seulement le destinataire ») du premier coup, mais oublie des agents quand la demande en exige plusieurs et reste vague (« analyse complètement », « compare l'émetteur et le destinataire, puis explique le risque »).
- **Diagnostic** (`scripts/diag_plan.py`) : avec le message d'erreur seul, le modèle renvoie à la 2e tentative exactement le même plan que la 1re (température 0) et ne corrige qu'à la 3e. Le message d'erreur a donc été remplacé par une consigne impérative construite par l'hôte (« Ajoute une étape pour chacun de ces agents manquants : … ; garde les étapes déjà correctes »).
- **Validation** : le message explicite a été conçu après observation des échecs du premier jeu ; il est évalué sur un second jeu de 10 formulations jamais utilisées pendant la mise au point. Avec une seule relance, 29 plans sur 30 sont conformes (97 %), contre 22 sur 30 (73 %) avec le message d'erreur seul ; le message d'erreur seul n'atteint 90 % qu'avec une relance de plus. Il est retenu par défaut avec 2 tentatives.
- **Un cas a régressé** : pour « Seul le destinataire m'intéresse ici… » sur la transaction 6296361, le message d'erreur seul réussissait à la 2e tentative et le message explicite échoue aux 3 (plan refusé, repli sur les règles). L'amélioration n'est donc pas uniforme.

**Limites.** Les trois transactions d'une même phrase donnent presque le même plan (température 0) : l'échantillon effectif est d'environ 10 phrases par jeu, non 30. Un seul modèle, un seul run par configuration. Le premier essai passe de 63 % (jeu de mise au point) à 50 % (jeu de validation), un écart que cet effectif ne permet pas d'interpréter. Cette mesure porte sur la conformité du plan à la demande, pas sur la qualité de la décision finale, qui reste évaluée par le coût. [À COMPLÉTER : résultats du run du workflow complet `190_workflow_planifie.py` avec Ollama.]