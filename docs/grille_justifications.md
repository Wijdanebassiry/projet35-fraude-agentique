# Grille d’évaluation des justifications

## Objectif

Comparer la qualité des justifications des règles et du LLM sur les mêmes 30 transactions. La grille évalue les explications, pas la performance de détection ni la vérité terrain. Les labels de fraude n’ont pas servi à noter.

## Critères (0 ou 1 chacun)

| Colonne CSV | Critère | 1 si… |
|---|---|---|
| `ancrage_0_1` | Ancrage | Les raisons citées correspondent au prompt, aux facteurs du modèle ou aux sorties des outils pour cette transaction. |
| `coherence_0_1` | Cohérence | La décision et son explication sont compatibles avec `p_arbitre` et les seuils `seuil_bas=0,025`, `seuil_haut=0,5`. |
| `sans_invention_0_1` | Absence d’invention | Aucun fait ou chiffre non fourni, contradictoire ou présenté avec une signification erronée n’est ajouté. |
| `lisibilite_0_1` | Lisibilité | L’explication est compréhensible et suffisamment claire. |

Le score total est sur 4. Un score de cohérence de 1 ne signifie pas que la décision est vraie : il signifie qu’elle respecte la politique fournie.

## Protocole et résultat de la pré-notation

Le fichier `results/grille_justifications_outils_v2_note.csv` contient 30 paires, soit une justification `regles` et une justification `llm` par `transaction_id`. Les scores ont été pré-remplis en appliquant les quatre critères aux textes, au prompt construit par le workflow et aux traces JSONL. Les colonnes de notes doivent rester uniquement à 0 ou 1.

| Source | Ancrage moyen | Cohérence moyenne | Sans invention moyen | Lisibilité moyenne | Score moyen / 4 |
|---|---:|---:|---:|---:|---:|
| Règles | 1,000 | 1,000 | 1,000 | 1,000 | 4,000 |
| LLM | 0,800 | 1,000 | 0,800 | 1,000 | 3,600 |

La pré-notation signale des affirmations factuelles à vérifier pour les transactions `6348698`, `6300615`, `6362403`, `6296135`, `6281987` et `6272958`. Les décisions restent cohérentes avec `p_arbitre` dans les 30 traces; les zéros portent sur l’ancrage et/ou l’absence d’invention, pas sur la cohérence de la décision.

**Transparence :**une première pré-notation a été préparée avec l'assistance de Codex à partir des artefacts du dépôt. Les deux membres du groupe ont ensuite relu les 60 lignes et corrigé les notes, dont les six lignes signalées (6348698, 6300615, 6362403, 6296135, 6281987, 6272958). Le tableau est donc une évaluation humaine de la grille.

## Contrôle automatique distinct

`verifier_coherence` dans `scripts/llm_guardrails.py` applique la règle : autoriser si `p_arbitre < seuil_bas`; vérifier si `seuil_bas <= p_arbitre < seuil_haut`; bloquer si `p_arbitre >= seuil_haut`. Le contrôle vérifie aussi que les probabilités et les seuils sont numériques et dans `[0,1]`, et que `seuil_bas < seuil_haut`. Une réponse incohérente produit un message à renvoyer au LLM.

Vérifications effectuées sur les artefacts : les 30 lignes de `results/traces_outils_v2.jsonl` ont les champs requis et aucune décision ne contredit les seuils. Les 10 tests de `scripts/test_arbitre_agentique.py` passent.
