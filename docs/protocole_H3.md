# Protocole H3 — LLM agentique en zone grise

**Statut :** protocole fixé le 18/12/2026, avant tout run. Aucune modification après avoir vu les résultats.
**But :** tester H3 (« le LLM améliore les décisions des règles ») avec la boucle d'outils MCP, sans tricher, et connaître la précision du résultat.

## 1. Question et critère de succès

- **H0 :** le LLM (avec outils) ne fait pas mieux que les règles seules sur la même zone grise.
- **Critère principal :** différence de coût `coût(LLM) − coût(règles)` sur le même échantillon. H3 est soutenue si la borne basse de l'intervalle de confiance à 95 % est strictement négative (le LLM coûte moins cher).
- Un coût plus élevé, ou un intervalle qui contient 0, ne confirme pas H3.

## 2. Échantillon

- Zone grise du test uniquement (`seuil_bas = 0,025`, `seuil_haut = 0,5`), 3 580 transactions, 812 fraudes.
- Tirage aléatoire `default_rng(0)` **avant** de regarder les labels, taille `n = 100`.
- Les mêmes 100 transactions sont utilisées pour les règles et pour le LLM (comparaison appariée).
- Aucune transaction n'est retirée après le tirage. Les labels ne servent qu'au calcul du coût final.

## 3. Conditions comparées (une seule fois chacune)

| Condition | Commande | Rôle |
|---|---|---|
| Règles seules | `--llm aucun --n 100` | référence |
| LLM + outils MCP | `--llm ollama_outils --n 100 --sans-suggestion` | condition testée |
| Tout vérifier / tout bloquer | calcul sur le même échantillon | bornes basses |

- Modèle : `qwen2.5:3b` via Ollama, `temperature = 0`, CPU seul.
- Prompt sans décision suggérée (`--sans-suggestion`), pour éviter l'ancrage.
- Un seul run par condition. Un run interrompu par un problème technique (Ollama arrêté, serveur MCP en échec) est refait en entier ; le motif est noté.

## 4. Définition d'une décision « absurde »

Pour une transaction de probabilité `p = p_arbitre`, le coût espéré d'une décision est :

- `autoriser` : `p × c_FN` (= 20 p)
- `verifier` : `c_rev` (= 0,5)
- `bloquer` : `(1 − p) × c_FP` (= 1 − p)

Soit `C_regles` le coût espéré minimal (la décision des règles). Une décision du LLM est **absurde** si :

1. son coût espéré dépasse `C_regles + c_rev` (marge d'une revue, soit 0,5) ; ou
2. elle contredit le sens des seuils : `autoriser` avec `p ≥ seuil_haut`, ou `bloquer` avec `p < seuil_bas`.

Sinon, la décision est **acceptable** : on note l'écart `ecart_regles = coût espéré(LLM) − C_regles` (0 si le LLM choisit comme les règles).

Règle de cohérence retenue pour le contrôle : accepter la décision du LLM si elle est acceptable au sens ci-dessus, refuser si elle est absurde (relance une fois, puis repli sur les règles). L'ancien contrôle n'acceptait que la décision exacte des règles.

## 5. Mesures et bootstrap par blocs

- **Mesures par transaction :** décision du LLM, décision des règles, `p_arbitre`, coût des deux décisions, indicateur `absurde`, `ecart_regles`, outils appelés, tours, latence, mode (LLM ou repli).
- **Coût global de l'échantillon :** somme des coûts réels avec les labels (`c_FN = 20`, `c_FP = 1`, `c_rev = 0,5`).
- **Incertitude :** les transactions sont ordonnées par `step` (la dérive temporelle interdit un bootstrap i.i.d.). Bootstrap par blocs : blocs de 24 steps consécutifs (une journée PaySim), 2 000 tirages, intervalle à 95 % sur `coût(LLM) − coût(règles)` et sur le taux de décisions absurdes. Les blocs sans transaction de l'échantillon sont ignorés.
- **Résultats secondaires :** taux d'accord avec les règles, nombre de décisions divergentes acceptables, nombre d'absurdes, taux de repli, latence moyenne par transaction.

## 6. File de revue humaine

- Toute décision `verifier` entre dans une file de revue ; le coût `c_rev = 0,5` est payé pour chaque entrée.
- Hypothèse : le relecteur est correct. La file est donc un poste de coût, pas un oracle de labels.
- Pour le suivi, on mesure : taille de la file, dont décisions venant du LLM et venant des règles, taux de `bloquer`/`autoriser` en zone grise, et coût total `recherche + revue`.
- Une décision du LLM `verifier` qui remplace un `bloquer` des règles ajoute une entrée dans la file : c'est compté dans l'écart de coût.

## 7. Calendrier LLM (18 → 24/12)

| Date | Étape | Durée prévue |
|---|---|---|
| 18/12 | Protocole fixé : définition « absurde », marge de 0,5, `--sans-suggestion` | fait |
| 19/12 | Ajout du champ `ecart_regles` et du contrôle assoupli dans le workflow ; tests unitaires | 1–2 h |
| 20/12 | Run règles seules sur `n = 100` (quelques secondes) | 5 min |
| 20/12 | Run LLM + MCP sur `n = 100` | 1 h 30 à 2 h 30 (CPU, ~53–90 s/tx) |
| 21/12 | Analyse, bootstrap, note dans le journal et le rapport | 2 h |
| 22/12 | Mise à jour de `docs/question_de_recherche.md` et des tableaux | 1 h |
| 23/12 | Gel des chiffres ; répétition de la démonstration | 1 h |
| 24/12 | Répétition générale, vérification du direct (MCP + Ollama qui tournent) | 1 h |

- **Règle d'arrêt :** un seul run par condition. Pas de modification du prompt, du modèle ou de l'échantillon après avoir vu les résultats. Si le run dépasse 3 h ou si le serveur MCP échoue, on l'arrête et on note l'incident.
- **Limite de temps :** si le run LLM ne finit pas avant le 21/12, on le coupe à `n = 50` et on le signale comme exploratoire.
- **Sauvegarde :** journaux `data/decisions_protocole_H3_regles.parquet` (règles seules) et `data/decisions_protocole_H3_llm.parquet` (LLM + outils MCP), traces `results/traces_protocole_H3_regles.jsonl` et `results/traces_protocole_H3_llm.jsonl`.

## 8. Ce que ce protocole ne permet pas de dire

- Un modèle, un prompt, un run, 100 transactions : pas de généralisation à d'autres modèles.
- L'hypothèse « relecteur correct » n'est pas testée.
- La décision du LLM reste comparée à `p_arbitre`, qui vient d'un autre modèle ; une erreur de `p_arbitre` n'est pas vue par ce protocole.