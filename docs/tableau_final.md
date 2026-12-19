# Tableau final des résultats

| Modèle / politique | PR-AUC test | Rappel à FPR 1 % | Coût global | Appels LLM |
|---|---:|---:|---:|---:|
| Comportement seul — ablation commune | 0,469 | 0,374 | n.a. | 0 % |
| Graphe seul — ablation commune | 0,090 | 0,007 | n.a. | 0 % |
| Fusion — ablation commune | 0,610 | 0,482 | n.a. | 0 % |
| Fusion finale A + arbitre à règles | 0,626* | 0,501* | 7 535 | 0 % |
| Fusion finale A + LLM (échantillon de 100) | 0,626* | 0,501* | n.a. (50 sur l’échantillon) | 100 % de l’échantillon |
| Fusion A + LLM avec outils (30 transactions, sans décision suggérée) | 0,626* | 0,501* | n.a. (14,5 sur l’échantillon, contre 14,5 pour les règles) | 100 % de l’échantillon |
| Fusion A + LLM avec outils MCP — protocole H3 (100 transactions, contrôle assoupli) | 0,626* | 0,501* | n.a. (50,0 sur l’échantillon, contre 49,0 pour les règles ; écart +1,0, IC 95 % [0,0 ; 2,0]) | 100 % de l’échantillon |

**Notes.** Les trois premières lignes viennent de l’ablation à protocole identique. Les lignes avec astérisque utilisent le modèle final A sélectionné sur la validation (configuration C, poids de classe en racine carrée); les métriques sont celles du score de fusion, qui ne change pas lorsque l’arbitre prend une décision. Le coût de 7 535 est global sur le test à `c_revue = 0,5`; « tout vérifier » coûte 7 585 et « tout bloquer » 8 563. Pour le LLM, le coût de 50 et les 100 appels portent uniquement sur les 100 transactions testées : 2,8 % de la zone grise et environ 0,2 % du test. La ligne « avec outils » porte sur 30 autres transactions (5 fraudes) ; son coût égale celui des règles parce que le contrôle de cohérence strict n’accepte que la décision des règles. La ligne « protocole H3 » reprend les mêmes 100 transactions que la ligne sans outils (21 fraudes), avec le contrôle assoupli : 0 décision absurde, 2 divergences acceptées (`bloquer` → `verifier`), 3 replis, H3 non soutenue.