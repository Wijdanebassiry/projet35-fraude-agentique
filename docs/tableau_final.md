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

## Incertitude du gain de l'arbitre (bootstrap, 2 000 tirages, test)

| `c_revue` | Référence | Gain de l'arbitre | IC 95 % |
|---:|---|---:|---|
| 0,25 | tout vérifier | 7 | [−4,0 ; 17,2] |
| 0,50 | tout vérifier | 50 | [37,0 ; 63,0] |
| 0,50 | tout bloquer | 1 028 | [972,0 ; 1 079,5] |
| 1,00 | tout vérifier | 136 | [114,0 ; 160,0] |
| 1,00 | tout bloquer | −676 | [−728,0 ; −628,0] |

Rééchantillonnage i.i.d. des transactions : il ne tient pas compte de la dérive temporelle (`results/bootstrap_cout.csv`).

## Juge LLM sur les 60 justifications de la grille humaine

| Version | Critère | Défauts relevés par les humains | Retrouvés par le juge | Fausses alertes | Kappa (60 lignes) |
|---|---|---:|---:|---:|---:|
| v1 (référence) | ancrage | 6 | 6 | 21 | 0,24 |
| v1 (référence) | absence d'invention | 6 | 0 | 0 | 0,00 |
| v2 (contexte enrichi) | ancrage | 6 | 4 | 25 | 0,08 |
| v2 (contexte enrichi) | absence d'invention | 6 | 0 | 1 | −0,03 |

Cohérence et lisibilité : aucun défaut relevé par les humains ; le juge n'en signale aucun en v1 et une justification (aux quatre critères) en v2. Comparaison par paires dans les deux ordres : choix de la deuxième position dans les deux ordres pour 24 paires sur 30 (`results/juge_llm_accord*.csv`, `results/biais_position.csv`). La v2 a été réglée après lecture des désaccords de la v1, sur les mêmes lignes.



## Planification multi-agents : conformité du plan à la demande (30 plans par ligne, qwen2.5:3b)

| Jeu de demandes | Message de relance | ≤ 1 essai | ≤ 2 essais | ≤ 3 essais |
|---|---|---:|---:|---:|
| Mise au point (10 phrases) | erreur seule | 63 % | 80 % | — |
| Validation (10 nouvelles phrases) | erreur seule | 50 % | 73 % | 90 % |
| Validation (10 nouvelles phrases) | consigne explicite | 50 % | 97 % | 97 % |

Plan « conforme » : valide au sens du schéma Pydantic et respectant les agents obligatoires et autorisés de la demande. Aucun plan invalide au sens du schéma sur les 90 plans. Un cas régresse avec le message explicite (transaction 6296361, demande « Seul le destinataire m'intéresse ici… ») (`results/eval_demandes*.csv`).