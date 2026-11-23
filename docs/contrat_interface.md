# Contrat d'interface entre le membre A et le membre B

Source : messages du membre A. Ce contrat est figé : ne pas le modifier sans accord des deux.

## Données fournies par A
- `data/paysim_split.parquet` : transactions TRANSFER et CASH_OUT uniquement (2 770 409 lignes), triées par (`step`, `transaction_id`).
- `data/behavior_scores.parquet` : `transaction_id`, `split`, `isFraud`, `score_comportement`.

## Règles
1. **Clé** : `transaction_id` = position de la ligne dans le CSV PaySim d'origine (0 à 6 362 619). Ne jamais la recréer.
2. **Split figé** : train = `step` <= 500 ; val = 501 à 600 ; test = `step` > 600.
3. **Anti-fuite** : pour une transaction t, n'utiliser que les transactions strictement avant t dans l'ordre (`step`, `transaction_id`).
4. **Labels** : `isFraud` ne peut servir qu'avec un retard (24 steps) : une fraude n'est « connue » que 24 steps après sa transaction.
5. **score_graphe** : sur le train, il doit être out-of-fold (jamais prédit par un modèle qui a vu la ligne).
6. NetworkX ou igraph sont acceptés à la place de Neo4j.

## Livrable de B : `data/graph_features.parquet`
Une ligne par `transaction_id` (toutes les lignes de `paysim_split.parquet`).

| Colonne | Contenu |
|---|---|
| `transaction_id` | Identifiant commun |
| `score_graphe` | Probabilité (0 à 1), out-of-fold sur le train |
| `dest_in_count_past` | Transactions déjà reçues par le destinataire |
| `dest_in_distinct_senders_past` | Émetteurs distincts déjà vus |
| `dest_in_amount_past` | Montant déjà reçu |
| `dest_in_count_24`, `dest_in_amount_24` | Réceptions sur les 24 derniers steps |
| `dest_age_steps` | Steps écoulés depuis la 1re réception |
| `dest_gap_last_in` | Steps depuis la dernière réception (vide si aucune) |
| `dest_out_count_past` | Fois où le compte a déjà agi comme émetteur |
| `dest_known_fraud_count`, `dest_known_fraud_share` | Fraudes connues avec 24 steps de retard |

## Hors périmètre de B (fait par A)
Features de la transaction (type, montant, soldes, heure) et du compte émetteur.
Point à trancher ensemble : les **soldes du destinataire** (`oldbalanceDest`, `newbalanceDest`).
