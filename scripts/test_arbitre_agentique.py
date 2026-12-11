"""Tests de la boucle agentique avec un faux LLM (sans Ollama). Dossier scripts/ : python -m pytest scripts/test_arbitre_agentique.py"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import arbitre_agentique as aa
from llm_guardrails import verifier_coherence

S = {"seuil_bas": 0.025, "seuil_haut": 0.5}
DEC = ("autoriser", "verifier", "bloquer")


def lire(brut):                       # même contrat que lire_reponse_llm du script 90
    try:
        o = json.loads(brut)
        d, j = str(o["decision"]).strip().lower().replace("é", "e"), str(o["justification"]).strip()
    except Exception:
        return None
    return (d, j) if d in DEC and j else None


class Faux:
    nom = "faux_script"

    def __init__(self, *messages):
        self.messages, self.offres = list(messages), []

    def chat(self, messages, tools=None, format=None):
        self.offres.append((tools is not None, format is not None))
        return self.messages.pop(0), {"prompt": 1, "sortie": 1}


def appel(nom):
    return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": nom, "arguments": {}}}]}


def final(decision, j="ok"):
    return {"role": "assistant", "content": json.dumps({"decision": decision, "justification": j})}


OUTILS = {"historique_emetteur": lambda: {"orig_prev_tx": 3}, "voisinage_destinataire": lambda: {"dest_age_steps": 0}}


def run(client, p=0.72, max_turns=4):
    return aa.arbitrer(client, 1, "prompt", OUTILS, p, "bloquer", "regles", lire,
                       lambda d, q: verifier_coherence(d, q, S), max_turns=max_turns)


def test_outil_puis_reponse_coherente():
    r = run(Faux(appel("voisinage_destinataire"), final("bloquer")))
    assert r["decision"] == "bloquer" and r["outils_appeles"] == "voisinage_destinataire"
    assert r["llm_tours"] == 2 and not r["llm_relance"] and r["llm_coherent"] and r["mode"] == "llm:faux_script"
    assert json.loads(r["llm_outils_json"])[0]["outil"] == "voisinage_destinataire"


def test_incoherent_relance_puis_corrige():
    r = run(Faux(final("verifier"), final("bloquer")))        # p=0,72 -> « bloquer » attendu
    assert r["llm_relance"] and r["decision"] == "bloquer" and r["mode"] == "llm:faux_script(relance)"


def test_le_message_du_controle_est_renvoye_au_llm():
    vus = []

    class Espion(Faux):
        def chat(self, messages, tools=None, format=None):
            vus.append(messages[-1])
            return super().chat(messages, tools, format)
    run(Espion(final("verifier"), final("bloquer")))
    assert "incohérente" in vus[1]["content"] and vus[1]["role"] == "user"


def test_incoherent_deux_fois_repli_regles():
    r = run(Faux(final("verifier"), final("verifier")))
    assert r["mode"] == "regles(repli_incoherent)" and r["decision"] == "bloquer" and r["llm_coherent"] is False
    assert r["llm_tours"] == 2


def test_max_turns_borne_la_boucle():
    r = run(Faux(*[appel("historique_emetteur")] * 10), max_turns=3)
    assert r["mode"] == "regles(repli_max_turns)" and r["llm_tours"] == 3


def test_sortie_invalide_repli():
    r = run(Faux({"role": "assistant", "content": "désolé"}))
    assert r["mode"] == "regles(repli_invalide)" and r["llm_valide"] is False


def test_outil_inconnu_ne_plante_pas():
    assert run(Faux(appel("supprimer_tout"), final("bloquer")))["decision"] == "bloquer"


def test_erreur_reseau_repli():
    class Casse:
        nom = "casse"

        def chat(self, m, t=None, f=None):
            raise TimeoutError("ollama arrêté")
    assert run(Casse())["mode"] == "regles(repli_erreur_llm)"


def test_outils_fermes_et_format_impose_apres_la_consultation():
    c = Faux(appel("historique_emetteur"), final("bloquer"))
    run(c)
    assert c.offres == [(True, False), (False, True)]   # tour 1 : outils offerts ; tour 2 : JSON contraint, sans outils


def test_modele_qui_insiste_sur_les_outils_apres_fermeture():
    r = run(Faux(appel("historique_emetteur"), appel("historique_emetteur"), final("bloquer")))
    assert r["decision"] == "bloquer" and r["outils_appeles"] == "historique_emetteur"