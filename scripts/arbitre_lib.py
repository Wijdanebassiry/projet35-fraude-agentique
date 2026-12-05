"""Brique commune de l'arbitre : données, outils (passé uniquement) et règles apprises.
Importée par 90_workflow_langgraph.py. Le script 80 reste autonome et sert de référence :
le script 90 vérifie qu'il retrouve exactement ses décisions."""
import json
import numpy as np
import pandas as pd
from sklearn.tree import DecisionTreeClassifier

C_REVUE = 0.5   # coût d'une revue humaine (hypothèse, cohérente avec seuil_haut = 0,5 : à confirmer avec le membre A)

FEATURES = ["risque", "hour", "is_transfer", "log_amount", "orig_prev_tx", "orig_hours_since_last",
            "dest_in_count_past", "dest_in_distinct_senders_past", "dest_in_amount_past",
            "dest_in_count_24", "dest_age_steps", "dest_gap_last_in", "dest_out_count_past"]
LISIBLE = {"risque": "risque calibré", "hour": "heure du jour", "is_transfer": "type TRANSFER",
           "log_amount": "log du montant", "orig_prev_tx": "transactions passées de l'émetteur",
           "orig_hours_since_last": "heures depuis la dernière transaction de l'émetteur",
           "dest_in_count_past": "réceptions passées du destinataire",
           "dest_in_distinct_senders_past": "émetteurs distincts passés du destinataire",
           "dest_in_amount_past": "montant déjà reçu par le destinataire",
           "dest_in_count_24": "réceptions du destinataire sur 24 steps",
           "dest_age_steps": "ancienneté du destinataire (steps)",
           "dest_gap_last_in": "steps depuis la dernière réception du destinataire",
           "dest_out_count_past": "envois passés du destinataire"}


def charger(dossier="data"):
    """Retourne (d, labels, seuils). `isFraud` est mis de côté dans `labels` : jamais dans `d`."""
    r = pd.read_parquet(f"{dossier}/risque_calibre.parquet")
    s = json.load(open(f"{dossier}/seuils.json"))
    labels = r.set_index("transaction_id")["isFraud"]
    r = r.drop(columns=["isFraud"])
    ps = pd.read_parquet(f"{dossier}/paysim_split.parquet",
                         columns=["transaction_id", "step", "type", "amount", "nameOrig"])
    ps = ps.sort_values(["step", "transaction_id"], kind="stable").reset_index(drop=True)
    g = ps.groupby("nameOrig")
    outil_emetteur = pd.DataFrame({
        "transaction_id": ps["transaction_id"],
        "orig_prev_tx": g.cumcount(),
        "orig_hours_since_last": (ps["step"] - g["step"].shift(1)).fillna(-1),
    })
    outil_destinataire = pd.read_parquet(f"{dossier}/graph_features.parquet").drop(columns=["score_graphe"])
    contexte = pd.DataFrame({
        "transaction_id": ps["transaction_id"],
        "is_transfer": (ps["type"] == "TRANSFER").astype(int),
        "log_amount": np.log1p(ps["amount"]),
        "hour": ps["step"] % 24,
    })
    d = (r.merge(contexte, on="transaction_id", validate="one_to_one")
          .merge(outil_emetteur, on="transaction_id", validate="one_to_one")
          .merge(outil_destinataire, on="transaction_id", validate="one_to_one"))
    d["zone"] = pd.cut(d["risque"], [-1, s["seuil_bas"], s["seuil_haut"], 2],
                       labels=["autoriser", "zone_grise", "bloquer"], right=False).astype(str)
    return d, labels, s


def apprendre_arbre(d, labels):
    """Règles apprises sur la zone grise de la VALIDATION uniquement."""
    grise = d[d["zone"] == "zone_grise"]
    val_g = grise[grise["split"] == "val"]
    y = labels.loc[val_g["transaction_id"]].to_numpy()
    return DecisionTreeClassifier(max_depth=3, min_samples_leaf=100, random_state=0).fit(val_g[FEATURES], y)


def decision_depuis_p(p, s):
    if p >= s["seuil_haut"]:
        return "bloquer"
    if p < s["seuil_bas"]:
        return "autoriser"
    return "verifier"


def justification_regles(arbre, X, p, dec):
    """X : DataFrame d'une seule ligne contenant les colonnes FEATURES."""
    chemin = arbre.decision_path(X[FEATURES]).toarray()[0]
    tree = arbre.tree_
    conds = []
    for noeud in np.flatnonzero(chemin):
        if tree.children_left[noeud] == tree.children_right[noeud]:
            continue
        f, seuil = FEATURES[tree.feature[noeud]], tree.threshold[noeud]
        val = X.iloc[0][f]
        op = "<=" if val <= seuil else ">"
        conds.append(f"{LISIBLE[f]} {op} {seuil:.2f} (valeur {val:.2f})")
    return (f"Zone grise (risque {X.iloc[0]['risque']:.3f}). Règles : " + " ; ".join(conds)
            + f". Probabilité estimée {p:.2f} -> {dec}.")