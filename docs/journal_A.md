# Journal de bord A — modèle et évaluation

Dernière mise à jour : 10/12/2026. Les résultats ci-dessous ont été régénérés après le recalcul des features de graphe de B.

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
