"""Écriture de traces JSONL lisibles pour auditer les exécutions du workflow."""
import json
from datetime import datetime, timezone
from pathlib import Path


def ecrire_trace(chemin, evenement):
    ligne = {"horodatage_utc": datetime.now(timezone.utc).isoformat(), **evenement}
    cible = Path(chemin)
    cible.parent.mkdir(parents=True, exist_ok=True)
    with cible.open("a", encoding="utf-8") as f:
        f.write(json.dumps(ligne, ensure_ascii=False, allow_nan=False) + "\n")
