# Question de recherche

**Question.** Sur PaySim, dans quelle mesure l’ajout d’un signal de graphe au signal comportemental améliore-t-il la détection de fraude ? L’arbitrage des cas incertains réduit-il le coût par rapport aux politiques « tout vérifier » et « tout bloquer », malgré la dérive temporelle ? Enfin, le LLM fait-il mieux que les règles sur l’échantillon testé ?

**H1.** À protocole identique, l’ajout du signal de graphe au signal comportemental améliore la PR-AUC et le rappel à FPR 1 %.

**H2.** À coûts de référence fixés, l’arbitre en zone grise réduit le coût global par rapport à « tout vérifier » et « tout bloquer », mais le gain dépend de la dérive et du coût de revue.

**H3.** Sur des échantillons exploratoires de la zone grise (100 transactions sans outils, puis 30 avec une boucle d’outils), le LLM améliore les décisions des règles.

**Protocole.** PaySim, split temporel train/validation/test, features calculées sans fuite temporelle. Coût = `c_FN × fraudes autorisées à tort + c_FP × clients légitimes bloqués + c_revue × revues`. Coûts de référence : `c_FN = 20`, `c_FP = 1`, `c_revue = 0,5`.

## Réponses de l’étude (10/12/2026)

- **H1 : confirmée avec nuance.** Dans l’ablation à protocole identique, la PR-AUC passe de 0,469 (comportement seul) à 0,610 (fusion), et le rappel à FPR 1 % de 0,374 à 0,482. Le graphe seul est faible (0,090 / 0,007). L’apport est surtout associé aux historiques et à l’ancienneté des destinataires; PaySim a une structure de graphe très simple.
- **H2 : confirmée faiblement, avec réserve sur la dérive.** À `c_revue = 0,5`, le coût global est 7 535 avec l’arbitre à règles, 7 585 pour « tout vérifier » et 8 563 pour « tout bloquer » : gains respectifs de 0,7 % et 12,0 %. L’arbitre ne fait qu’« vérifier » ou « bloquer » dans la zone grise; il n’y autorise aucune transaction. Les 289 fraudes en zone claire coûtent 5 780. À `c_revue = 1`, « tout bloquer » devient la politique la moins chère.
- **H3 : non confirmée dans cet essai exploratoire.** Qwen2.5:3b répond « vérifier » dans 100 cas sur 100, avec ou sans suggestion des règles. Coût sur l’échantillon : 50 contre 49 pour les règles; accord avec les règles : 98 %. Latence : environ 21 s par transaction sur CPU. Un modèle, un prompt, un run; résultat non généralisable. Avec la boucle d’outils (30 transactions, 5 fraudes) : 30 réponses valides sur 30, accord de 100 % avec les règles (contrôle de cohérence strict), coût de 14,5 contre 14,5 pour les règles. H3 reste non confirmée (détails : `docs/rapport_B.md`, section 6).

**Seuils.** Le seuil bas 0,025 est calculé par `c_revue / c_FN`; il a été adopté après avoir observé la fragilité de l’ancien seuil sous dérive, sans être optimisé sur le test.

**Limites.** Les métriques de la table d’ablation à protocole identique ne sont pas celles de toutes les configurations du notebook A. Les essais LLM ne couvrent que 100 transactions (sans outils) et 30 transactions (avec outils). Les soldes PaySim rendent le problème presque trivial et sont écartés du modèle principal.
