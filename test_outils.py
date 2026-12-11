"""Test rapide : le modèle Ollama sait-il appeler un outil (function calling) ?
Usage (depuis la racine du projet) : python test_outils.py [modele]
Ollama doit tourner. Compter 20 à 60 secondes sur CPU."""
import json
import sys
import time
import urllib.request

modele = sys.argv[1] if len(sys.argv) > 1 else "qwen2.5:3b"
corps = {
    "model": modele, "stream": False, "options": {"temperature": 0},
    "messages": [{"role": "user", "content":
                  "Une transaction est en zone grise. Avant de décider, consulte l'activité passée du destinataire."}],
    "tools": [{"type": "function", "function": {
        "name": "voisinage_destinataire",
        "description": "Renvoie l'activité passée du destinataire de la transaction en cours.",
        "parameters": {"type": "object", "properties": {}, "required": []}}}],
}
req = urllib.request.Request("http://localhost:11434/api/chat", json.dumps(corps).encode("utf-8"),
                             {"Content-Type": "application/json"})
debut = time.time()
try:
    message = json.loads(urllib.request.urlopen(req, timeout=300).read())["message"]
except Exception as e:
    sys.exit(f"ECHEC : Ollama ne répond pas ({e}). Lancez Ollama puis : ollama pull {modele}")

print(f"Durée : {time.time() - debut:.0f} s")
print("Message brut :", json.dumps(message, ensure_ascii=False, indent=2))
if message.get("tool_calls"):
    print("\nRESULTAT : OK, le modèle appelle un outil ->", message["tool_calls"][0]["function"]["name"])
else:
    print("\nRESULTAT : le modèle n'a appelé AUCUN outil. Copiez ce message : il faudra changer le prompt ou le modèle.")