# Partie A — méthode ML, calibration et dérive

## Données et séparation temporelle

L’étude utilise PaySim et conserve seulement les transactions `TRANSFER` et `CASH_OUT` (2 770 409 lignes). L’identifiant est la position originale dans le CSV. Les données sont triées par `(step, transaction_id)` et partagées selon un split temporel : entraînement jusqu’au step 500, validation des steps 501 à 600, puis test au-delà de 600. Les résultats du test sont réservés à l’évaluation finale.

## Signal comportemental et fusion

Le signal comportemental inclut le type de transaction, le log du montant, l’heure, le nombre d’opérations antérieures de l’émetteur, le caractère nouveau de l’émetteur et le délai depuis sa dernière opération. Le modèle exporte `score_comportement`; la version retenue utilise LightGBM, 40 arbres et aucun poids de classe. Les scores d’entraînement sont calculés par fenêtres temporelles croissantes afin d’éviter de noter une observation avec un modèle ayant vu le futur.

L’évaluateur fusionne les variables comportementales, le score comportemental et les features de graphe produites par B. Trois réglages de LightGBM ont été comparés sur la validation; le réglage retenu est le poids de classe en racine carrée, avec 836 arbres. Il atteint une PR-AUC de 0,626 et un rappel de 0,501 à FPR 1 % sur le test. Pour l’ablation à protocole identique, la comparaison commune retenue est 0,469 de PR-AUC pour comportement seul, 0,090 pour graphe seul et 0,610 pour fusion; les rappels correspondants sont 0,374, 0,007 et 0,482. Les chiffres de la comparaison contrôlée et ceux du modèle final A décrivent des configurations distinctes et sont étiquetés comme telles dans le tableau.

## Calibration, seuils et coût

Une régression isotone, ajustée sur la validation, transforme le score brut en risque calibré. Avec `c_FP = 1`, `c_FN = 20` et `c_revue = 0,5`, les seuils dérivés des coûts sont 0,025 pour autoriser et 0,5 pour bloquer. Entre les seuils, la transaction est transmise à l’arbitre. Le seuil bas est motivé par la fragilité du réglage précédent sous dérive; il n’a pas été choisi en minimisant le coût test.

L’arbitre à règles réduit le coût global à 7 535, contre 7 585 pour vérifier toute la zone grise (gain de 0,7 %) et 8 563 pour tout bloquer (gain d’environ 12 %). Il n’autorise rien dans la zone grise. Les 289 fraudes autorisées dans la zone claire représentent 5 780 unités de coût et limitent le gain possible de l’arbitre.

## Explicabilité et limites

Le résumé SHAP global du modèle final est calculé avec les contributions natives de LightGBM sur le test. Les variables dominantes sont l’intervalle depuis la dernière réception du destinataire (`dest_gap_last_in`), le type de transaction (`is_transfer`) et l’heure (`hour`). Le graphique est fourni dans `results/shap_importance.png`. Ces importances décrivent le modèle, sans établir de causalité.

Le taux de fraude augmente entre validation et test dans la zone « autoriser » (0,24 % à 0,73 %) et dans la zone grise (12,93 % à 22,68 %). La recalibration n’améliore pas le coût dans toutes les fenêtres. De plus, les soldes PaySim font monter les métriques à 1,0; ils sont donc exclus du modèle principal et signalés comme artefact du simulateur.

## Incertitude du gain et fraudes manquées

Un bootstrap des 43 550 transactions du test (2 000 tirages) situe le gain de l'arbitre sur « tout vérifier » à 50 (IC 95 % [37 ; 63], soit 0,7 %) à `c_revue = 0,5` : petit, mais distinguable de zéro. À `c_revue = 0,25` il ne l'est pas (7, IC [−4 ; 17]) ; à `c_revue = 1`, l'arbitre gagne 136 sur « tout vérifier » mais coûte 676 de plus que « tout bloquer » : les seuils sont réglés pour `c_revue = 0,5`. Le rééchantillonnage est i.i.d. et ignore la dérive temporelle.

Les 289 fraudes autorisées en zone claire sont toutes des CASH_OUT. Leur taux (18,1 % des fraudes du test) est proche de celui de la validation (17,3 %) ; ce qui change est la prévalence (1,30 % en validation, 3,67 % en test), que la calibration, ajustée sur la validation, sous-estime (117 fraudes attendues, 289 observées). Une revue ne se justifie qu'au-delà d'un taux de fraude de 25 ‰ (`c_revue / c_FN`) ; une seule tranche étroite de la zone claire le dépasse, pour un gain potentiel d'environ 0,7 % du coût : abaisser le seuil ne résoudrait presque rien, seul un meilleur signal le ferait. 58,5 % de ces fraudes manquées se trouvent dans des steps de 30 transactions ou moins, presque exclusivement frauduleux, très vraisemblablement un artefact de la simulation ; le volume de transactions n'est pas utilisable en temps réel et n'est pas ajouté au modèle.

## Évaluation des justifications

Un juge `qwen2.5:3b` à grille binaire (ancrage, cohérence, absence d'invention, lisibilité), sortie validée par un schéma pydantic, a noté les 60 justifications de la grille humaine. Format valide dans 100 % des cas, mais accord faible avec les humains : aucun des 6 cas d'invention relevés n'est retrouvé (kappa 0,00) et 21 justifications d'ancrage jugées correctes par les humains sont signalées à tort (kappa 0,24 sur 60 lignes). Enrichir le contexte du juge n'améliore pas ces résultats. Comparer les justifications par paires est pire : sur 30 paires présentées dans les deux ordres, le juge choisit la deuxième position dans les deux ordres pour 24 paires. La relecture humaine reste la référence. Limites : le juge est le même modèle que le générateur, et la grille humaine a été pré-remplie avec l'aide d'une IA puis relue.



## Planification et agents spécialisés (chapitre 5)

Un superviseur LLM planifie l'analyse d'une transaction en zone grise sous forme de plan JSON validé par Pydantic, chaque étape étant déléguée à l'un de trois agents spécialisés ; les résultats sont transmis d'une étape à la suivante, un contrôle métier déterministe vérifie que le plan respecte la demande de l'analyste, et toute décision irréversible attend la validation d'un humain. Sur 10 nouvelles formulations de demande (30 plans, qwen2.5:3b), 50 % des plans sont conformes du premier coup, 73 % après une relance qui renvoie le message d'erreur, et 97 % après une relance qui dit quoi corriger. Aucun plan n'est invalide au sens du schéma : les échecs sont des oublis d'agent quand la demande est vague. Nous avons choisi un plan en JSON plutôt qu'en code (Code as Action) parce que les actions sont des opérations métier à effet de bord, qui doivent rester auditables et validables. Limites : l'échantillon effectif est d'environ dix formulations, et la mesure porte sur la conformité du plan, pas sur un gain de coût.