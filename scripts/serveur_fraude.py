"""Serveur MCP du système de détection de fraude (membre B, chapitre 4).

Transport stdio : la sortie standard est réservée au protocole, donc aucun `print` ici
(sauf messages de diagnostic sur stderr).

Expose :
- 4 Tools en lecture seule : `historique_emetteur`, `voisinage_destinataire`,
  `fraudes_connues_destinataire` (passé, labels retardés de 24 steps), `risque_calibre` ;
- 1 Resource directe : `fraude://seuils.json` ;
- 1 Resource à modèle : `fraude://transaction/{transaction_id}/risque` ;
- 1 Prompt : `expliquer`.

Les données sont chargées à la demande, par transaction : le serveur démarre et répond
à `tools/list` même sans données, et ne lit jamais tout le jeu fusionné.
"""
import json
import math
import sys
import time
from pathlib import Path

from mcp.server.fastmcp import FastMCP

# Importés au démarrage : un import fait pendant un appel d'outil se bloquait sous Windows.
import pyarrow.compute as pc
import pyarrow.parquet as pq

RACINE = Path(__file__).resolve().parent.parent
DATA = RACINE / "data"
PAYSIM = ["transaction_id", "step", "type", "amount", "nameOrig"]
DEST = ["dest_in_count_past", "dest_in_distinct_senders_past", "dest_in_amount_past",
        "dest_in_count_24", "dest_age_steps", "dest_gap_last_in", "dest_out_count_past"]
FRAUDES_DEST = ["dest_known_fraud_count", "dest_known_fraud_share"]

mcp = FastMCP("fraude-paysim")
_PAYSIM = None


def _log(msg):
    print(f"[serveur] {msg}", file=sys.stderr, flush=True)


def _seuils() -> dict:
    return json.loads((DATA / "seuils.json").read_text(encoding="utf-8"))


def _paysim():
    """Colonnes utiles de paysim_split.parquet (sans `isFraud`), chargées une seule fois.
    Utilise pyarrow seulement (pas pandas : son import bloquait dans le sous-processus MCP sous Windows)."""
    global _PAYSIM
    if _PAYSIM is None:
        t0 = time.time()
        _PAYSIM = pq.read_table(DATA / "paysim_split.parquet", columns=PAYSIM)
        _log(f"paysim prêt ({_PAYSIM.num_rows} lignes, {time.time() - t0:.1f} s)")
    return _PAYSIM


def _valeur(v):
    """NaN ou None -> None : le JSON du protocole MCP n'accepte pas NaN."""
    if v is None:
        return None
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, float) and math.isnan(v):
        return None
    return v


def _ligne_paysim(transaction_id: int):
    ps = _paysim()
    m = ps.filter(pc.equal(ps["transaction_id"], int(transaction_id)))
    if m.num_rows == 0:
        return None
    return {c: m.column(c)[0].as_py() for c in PAYSIM}


def _zone(risque: float, s: dict) -> str:
    if risque < s["seuil_bas"]:
        return "autoriser"
    if risque >= s["seuil_haut"]:
        return "bloquer"
    return "zone_grise"


def _ligne_fichier(fichier: str, colonnes, transaction_id: int):
    """Lit une seule ligne d'un parquet via un filtre pyarrow (pas de chargement complet)."""
    table = pq.read_table(DATA / fichier, columns=colonnes,
                          filters=[("transaction_id", "=", int(transaction_id))])
    if table.num_rows == 0:
        return None
    return {c: table.column(c)[0].as_py() for c in colonnes}


@mcp.tool()
async def historique_emetteur(transaction_id: int) -> dict:
    """Historique PASSÉ de l'émetteur de la transaction : type TRANSFER (1) ou CASH_OUT (0),
    log du montant, heure du jour, nombre de transactions passées de l'émetteur et heures
    depuis sa dernière transaction (-1 = première). Ne renvoie jamais la fraude réelle."""
    return _historique_emetteur(transaction_id)


def _historique_emetteur(transaction_id: int) -> dict:
    r = _ligne_paysim(transaction_id)
    if r is None:
        return {"erreur": f"transaction inconnue : {transaction_id}"}
    t0 = time.time()
    ps = _paysim()
    etape = r["step"]
    meme_emetteur = ps.filter(pc.equal(ps["nameOrig"], r["nameOrig"]))
    steps = meme_emetteur["step"].to_pylist()
    tids = meme_emetteur["transaction_id"].to_pylist()
    passees = [s for s, t in zip(steps, tids) if s < etape or (s == etape and t < transaction_id)]
    heures = float(etape - max(passees)) if passees else -1.0
    _log(f"historique_emetteur({transaction_id}) en {time.time() - t0:.1f} s")
    return {"transaction_id": int(transaction_id),
            "is_transfer": int(r["type"] == "TRANSFER"),
            "log_amount": float(math.log1p(r["amount"])),
            "hour": int(etape % 24),
            "orig_prev_tx": int(len(passees)),
            "orig_hours_since_last": _valeur(heures)}


@mcp.tool()
async def voisinage_destinataire(transaction_id: int) -> dict:
    """Activité PASSÉE du destinataire de la transaction : nombre de réceptions, émetteurs
    distincts, montant déjà reçu, réceptions sur 24 steps, ancienneté, steps depuis la dernière
    réception, envois passés. Ne renvoie jamais la fraude réelle."""
    return _voisinage_destinataire(transaction_id)


def _voisinage_destinataire(transaction_id: int) -> dict:
    ligne = _ligne_fichier("graph_features.parquet", ["transaction_id"] + DEST, transaction_id)
    if ligne is None:
        return {"erreur": f"transaction inconnue : {transaction_id}"}
    return {"transaction_id": int(transaction_id),
            **{c: _valeur(ligne[c]) for c in DEST}}


@mcp.tool()
async def fraudes_connues_destinataire(transaction_id: int) -> dict:
    """Fraudes déjà connues du destinataire : nombre et part des transactions reçues par le
    destinataire qui sont des fraudes confirmées, avec un retard de 24 steps. Passé uniquement."""
    return _fraudes_connues_destinataire(transaction_id)


def _fraudes_connues_destinataire(transaction_id: int) -> dict:
    ligne = _ligne_fichier("graph_features.parquet", ["transaction_id"] + FRAUDES_DEST, transaction_id)
    if ligne is None:
        return {"erreur": f"transaction inconnue : {transaction_id}"}
    return {"transaction_id": int(transaction_id),
            **{c: _valeur(ligne[c]) for c in FRAUDES_DEST}}


def _parse_raisons(raisons) -> list:
    """Décompose la colonne `raisons` ('hour (+8.00), dest_in_amount_past (+0.82), ...')
    en liste [{"variable": ..., "contribution": ...}]. Liste vide si la valeur est absente."""
    if raisons is None or (isinstance(raisons, float) and math.isnan(raisons)):
        return []
    out = []
    for morceau in str(raisons).split(","):
        morceau = morceau.strip()
        if not morceau:
            continue
        nom, sep, valeur = morceau.partition("(")
        try:
            contribution = float(valeur.rstrip(")").strip()) if sep else None
        except ValueError:
            contribution = None
        out.append({"variable": nom.strip(), "contribution": contribution})
    return out


@mcp.tool()
async def risque_calibre(transaction_id: int) -> dict:
    """Risque calibré (entre 0 et 1), zone de décision (autoriser / zone_grise / bloquer)
    et raisons principales (3 variables qui augmentent le plus le risque, avec leur
    contribution) de la transaction. Ne renvoie jamais la fraude réelle."""
    return _risque_calibre(transaction_id)


def _risque_calibre(transaction_id: int) -> dict:
    ligne = _ligne_fichier("risque_calibre.parquet", ["transaction_id", "risque", "raisons"], transaction_id)
    if ligne is None:
        return {"erreur": f"transaction inconnue : {transaction_id}"}
    risque = float(ligne["risque"])
    return {"transaction_id": int(transaction_id), "risque": risque,
            "zone": _zone(risque, _seuils()), "raisons": _parse_raisons(ligne["raisons"])}


@mcp.resource("fraude://seuils.json", name="seuils", mime_type="application/json",
              description="Coûts (c_FP, c_FN, c_rev) et seuils (seuil_bas, seuil_haut) validés par A.")
def resource_seuils() -> str:
    return json.dumps(_seuils(), ensure_ascii=False)


@mcp.resource("fraude://transaction/{transaction_id}/risque", name="risque_transaction",
              mime_type="application/json",
              description="Risque calibré et zone (autoriser / zone_grise / bloquer) d'une transaction.")
def resource_risque(transaction_id: str) -> str:
    try:
        tid = int(transaction_id)
    except ValueError:
        return json.dumps({"erreur": f"identifiant invalide : {transaction_id}"})
    ligne = _ligne_fichier("risque_calibre.parquet", ["transaction_id", "risque"], tid)
    if ligne is None:
        return json.dumps({"erreur": f"transaction inconnue : {tid}"})
    risque = float(ligne["risque"])
    return json.dumps({"transaction_id": tid, "risque": risque,
                       "zone": _zone(risque, _seuils())}, ensure_ascii=False)


@mcp.prompt(name="expliquer")
def prompt_expliquer(transaction_id: int) -> str:
    """Prompt /expliquer : demande une justification courte à partir du risque et des faits des outils."""
    s = _seuils()
    return (f"Explique la décision de risque pour la transaction {transaction_id} en une phrase "
            f"courte (moins de 40 mots). Cite le risque calibré et un fait obtenu par un outil "
            f"(historique_emetteur ou voisinage_destinataire). Zone grise entre {s['seuil_bas']:.3f} "
            f"et {s['seuil_haut']:.2f}. Ne mentionne jamais la fraude réelle.")


if __name__ == "__main__":
    mcp.run()
