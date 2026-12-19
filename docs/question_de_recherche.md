# Question de recherche

**Question.** Sur PaySim, dans quelle mesure l’ajout d’un signal de graphe au signal comportemental améliore-t-il la détection de fraude ? L’arbitrage des cas incertains réduit-il le coût par rapport aux politiques « tout vérifier » et « tout bloquer », malgré la dérive temporelle ? Enfin, le LLM fait-il mieux que les règles sur l’échantillon testé ?

**H1.** À protocole identique, l’ajout du signal de graphe au signal comportemental améliore la PR-AUC et le rappel à FPR 1 %.

**H2.** À coûts de référence fixés, l’arbitre en zone grise réduit le coût global par rapport à « tout vérifier » et « tout bloquer », mais le gain dépend de la dérive et du coût de revue.

**H3.** Sur des échantillons de la zone grise (essais exploratoires, puis protocole H3 : 100 transactions avec outils MCP et contrôle de cohérence assoupli), le LLM améliore les décisions des règles.

**Protocole.** PaySim, split temporel train/validation/test, features calculées sans fuite temporelle. Coût = `c_FN × fraudes autorisées à tort + c_FP × clients légitimes bloqués + c_revue × revues`. Coûts de référence : `c_FN = 20`, `c_FP = 1`, `c_revue = 0,5`.

## Réponses de l’étude (18/12/2026)

- **H1 : confirmée avec nuance.** Dans l’ablation à protocole identique, la PR-AUC passe de 0,469 (comportement seul) à 0,610 (fusion), et le rappel à FPR 1 % de 0,374 à 0,482. Le graphe seul est faible (0,090 / 0,007). L’apport est surtout associé aux historiques et à l’ancienneté des destinataires; PaySim a une structure de graphe très simple.
- **H2 : confirmée faiblement, avec réserve sur la dérive.** À `c_revue = 0,5`, le coût global est 7 535 avec l’arbitre à règles, 7 585 pour « tout vérifier » et 8 563 pour « tout bloquer » : gains respectifs de 0,7 % et 12,0 %. L’arbitre ne fait qu’« vérifier » ou « bloquer » dans la zone grise; il n’y autorise aucune transaction. Les 289 fraudes en zone claire coûtent 5 780. À `c_revue = 1`, « tout bloquer » devient la politique la moins chère.
- **H3 : non confirmée, y compris avec le protocole H3.** Essais exploratoires : sans outils, Qwen2.5:3b répond « vérifier » 100 fois sur 100 (coût 50 contre 49 pour les règles, accord 98 %) ; avec la boucle d’outils stricte sur 30 transactions, 30 réponses valides et accord de 100 % avec les règles (coût 14,5 contre 14,5). Protocole H3 (`docs/protocole_H3.md`, fixé avant le run) : 100 transactions de la zone grise, outils MCP, contrôle de cohérence assoupli (écart de coût espéré accepté jusqu’à 0,5). Coût LLM 50,0 contre 49,0 pour les règles, écart +1,0 ; IC 95 % par blocs de 24 steps (2 000 tirages) : [+0,0 ; +2,0], borne basse non négative. 0 décision absurde, 2 divergences acceptées (règles `bloquer` → LLM `verifier`), 97/100 réponses valides (3 replis), latence 61,8 s par transaction. H3 n’est pas soutenue ; un seul modèle, un seul prompt, un seul run, résultat non généralisable (détails : `docs/rapport_B.md`, section 6.8).

**Seuils.** Le seuil bas 0,025 est calculé par `c_revue / c_FN`; il a été adopté après avoir observé la fragilité de l’ancien seuil sous dérive, sans être optimisé sur le test.

**Limites.** Les métriques de la table d’ablation à protocole identique ne sont pas celles de toutes les configurations du notebook A. Les essais LLM ne couvrent que 100 transactions (sans outils), 30 transactions (boucle d’outils) et les 100 transactions du protocole H3 ; un seul modèle de 3 milliards de paramètres, un seul prompt, un seul run. Les soldes PaySim rendent le problème presque trivial et sont écartés du modèle principal.