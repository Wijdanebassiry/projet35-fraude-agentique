# Question de recherche (phase 0)

**Question.** Dans la détection de fraude transactionnelle, un système multi-agents qui fusionne un signal comportemental et un signal de graphe, puis confie les cas incertains à un arbitre (règles, outils, LLM), réduit-il le coût total de la fraude par rapport à chaque signal pris seul, malgré la dérive temporelle des données ?

**H1.** Le signal de graphe améliore la détection quand il est combiné au signal comportemental (PR-AUC, rappel à FPR 1 %).
**H2.** Des seuils dérivés des coûts, avec un arbitre en zone grise, réduisent le coût total par rapport aux politiques « tout vérifier » et « tout bloquer ».
**H3.** Un LLM utilisé comme arbitre en zone grise améliore les décisions de règles statistiques.
**Protocole.** Jeu PaySim, découpage temporel (train, validation, test), features sans fuite temporelle, coût = 20 × fraudes autorisées à tort + 1 × légitimes bloquées + 0,5 × revues (hypothèse du projet).

## Réponses de l'étude (état au 10/12/2026)

- **H1 : confirmée, avec une nuance.** À protocole identique, la PR-AUC du test passe de 0,469 (comportement seul) à 0,610 (fusion), et le rappel à FPR 1 % de 0,374 à 0,482. Le graphe seul est faible (0,090) et le gain vient de comptages liés à l'ancienneté des comptes, pas d'un effet de réseau : le graphe de PaySim est un ensemble d'étoiles.
- **H2 : confirmée très faiblement, et fragile.** Coût global de 7 535 pour l'arbitre contre 7 585 pour « tout vérifier » (gain de 0,7 %) et 8 563 pour « tout bloquer » (revue à 0,5). À une revue à 1,0, « tout bloquer » devient la politique la moins chère. Le coût est dominé par 289 fraudes autorisées en zone claire (5 780), hors de portée de l'arbitre : les seuils, calés sur la validation, tiennent mal sous dérive. Avec une autre version du risque calibré ou un autre seuil, le résultat de l'arbitre a changé de signe (journal, section 4.9).
- **H3 : non confirmée.** Sur 100 transactions de la zone grise, un modèle de 3 milliards de paramètres (qwen2.5:3b) répond « vérifier » dans 100 % des cas, avec ou sans la décision suggérée par les règles (coût 50,0, contre 49,0 pour les règles), à environ 21 s par transaction sur CPU. Résultat exploratoire : un modèle, un prompt, un run.

*Note : formulation à aligner avec celle rédigée en phase 0, si elle existe, et à valider avec le membre A.*