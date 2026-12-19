"""Tests de la topologie superviseur avec un faux LLM (sans Ollama, sans données).

Lancer : python scripts/test_superviseur.py  (ou python -m pytest scripts/test_superviseur.py)
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import superviseur as sv
from llm_guardrails import controler_decision

S = {"seuil_bas": 0.025, "seuil_haut": 0.5, "c_FN": 20, "c_FP": 1, "c_rev": 0.5}
DEC = ("autoriser", "verifier", "bloquer")


def lire_superviseur(brut):          # même contrat que lire_reponse_llm du script 90
    try:
        o = json.loads(brut)
        d, j = str(o["decision"]).strip().lower().replace("é", "e"), str(o["justification"]).strip()
    except Exception:
        return None
    return (d, j) if d in DEC and j else None


def appel(nom, arguments=None):
    return {"role": "assistant", "content": "",
            "tool_calls": [{"function": {"name": nom, "arguments": arguments or {}}}]}


def avis(avis_, j="ok"):
    return {"role": "assistant", "content": json.dumps({"avis": avis_, "justification": j})}


def decision(dec, j="ok"):
    return {"role": "assistant", "content": json.dumps({"decision": dec, "justification": j})}


class Faux:
    nom = "faux_topologie"

    def __init__(self, *messages):
        self.messages = list(messages)
        self.offres, self.schemas_vus, self.prompts_vus = [], [], []

    def chat(self, messages, tools=None, format=None):
        self.offres.append((tools is not None, format is not None))
        self.schemas_vus.append(tools)
        self.prompts_vus.append(json.dumps(messages, ensure_ascii=False))
        return self.messages.pop(0), {"prompt": 10, "sortie": 2}


SCHEMAS = [
    {"type": "function", "function": {"name": "historique_emetteur", "description": "desc hist",
     "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "voisinage_destinataire", "description": "desc vois",
     "parameters": {"type": "object", "properties": {}}}},
]

APPELS = []


def outils(tid=7):
    APPELS.clear()
    return {"historique_emetteur": lambda: (APPELS.append(("historique_emetteur", tid)),
                                            {"orig_prev_tx": 3})[1],
            "voisinage_destinataire": lambda: (APPELS.append(("voisinage_destinataire", tid)),
                                               {"dest_age_steps": 0})[1]}


CTX = {"comportement": {"orig_prev_tx": 3}, "graphe": {"dest_age_steps": 0},
       "risque": 0.30, "raisons": "raisons du modele"}


def run(client, p=0.72, max_turns_agent=3, max_turns_superviseur=3, posters=None):
    return sv.arbitrer_topologie(client, 7, posters or CTX, outils(), SCHEMAS, p, "bloquer", "regles",
                                 S, 0.5, lire_superviseur, max_turns_agent=max_turns_agent,
                                 max_turns_superviseur=max_turns_superviseur)


def scenario(dec_superviseur="bloquer"):
    """Agents : outil puis avis ; superviseur : décision."""
    return [appel("historique_emetteur"), avis("fraude", "3 transactions passees"),
            appel("voisinage_destinataire"), avis("legitime", "destinataire ancien"),
            decision(dec_superviseur)]


def test_topologie_complete_et_trace():
    c = Faux(*scenario())
    r = run(c)
    assert r["comportement_avis"] == "fraude" and r["comportement_valide"] is True
    assert r["graphe_avis"] == "legitime" and r["graphe_valide"] is True
    assert r["comportement_outils"] == "historique_emetteur"
    assert r["graphe_outils"] == "voisinage_destinataire"
    assert r["decision"] == "bloquer" and r["mode"] == "llm:faux_topologie"
    assert r["comportement_tokens_prompt"] == 20 and r["comportement_tokens_sortie"] == 4
    assert APPELS == [("historique_emetteur", 7), ("voisinage_destinataire", 7)]


def test_etancheite_prompts_et_schemas():
    c = Faux(*scenario())
    run(c)
    # 5 appels : agent comportement (outil, avis), agent graphe (outil, avis), superviseur (décision)
    p_comportement, p_graphe, p_superviseur = c.prompts_vus[0], c.prompts_vus[2], c.prompts_vus[4]
    assert "historique_emetteur" in p_comportement and "voisinage_destinataire" not in p_comportement
    assert "destinataire" not in p_comportement.lower()
    assert "voisinage_destinataire" in p_graphe and "historique_emetteur" not in p_graphe
    assert "émetteur" not in p_graphe.lower()
    assert "agent comportemental" in p_superviseur and "agent graphe" in p_superviseur
    assert "fraude" in p_superviseur and "legitime" in p_superviseur
    # Schémas d'outils : un seul outil offert à chaque agent, jamais celui de l'autre.
    noms_0 = [s["function"]["name"] for s in c.schemas_vus[0]]
    noms_2 = [s["function"]["name"] for s in c.schemas_vus[2]]
    assert noms_0 == ["historique_emetteur"] and noms_2 == ["voisinage_destinataire"]
    assert c.schemas_vus[4] is None or c.schemas_vus[4] == []      # le superviseur n'a pas d'outil


def test_agent_voit_seulement_son_resultat_d_outil():
    c = Faux(*scenario())
    run(c)
    dernier_appel_comportement = c.prompts_vus[1]
    assert "orig_prev_tx" in dernier_appel_comportement and "dest_age_steps" not in dernier_appel_comportement
    dernier_appel_graphe = c.prompts_vus[3]
    assert "dest_age_steps" in dernier_appel_graphe and "orig_prev_tx" not in dernier_appel_graphe


def test_outils_fermes_et_format_impose_apres_consultation():
    c = Faux(*scenario())
    run(c)
    assert c.offres == [(True, False), (False, True)] * 2 + [(False, True)]


def test_agent_qui_appelle_l_outil_de_l_autre_est_refuse():
    c = Faux(appel("voisinage_destinataire"), avis("incertain"), appel("voisinage_destinataire"),
             avis("legitime"), decision("bloquer"))
    r = run(c)
    assert APPELS == [("voisinage_destinataire", 7)]              # l'outil interdit n'est jamais exécuté
    assert r["comportement_outils"] == "voisinage_destinataire"
    assert "outil non autorisé" in r["comportement_outils_json"]
    assert r["comportement_avis"] == "incertain"                  # l'agent répond quand même


def test_agent_qui_fournit_des_arguments_est_refuse_et_journalise():
    c = Faux(appel("historique_emetteur", {"transaction_id": 999}), avis("fraude", "ok"),
             appel("voisinage_destinataire"), avis("legitime", "ok"), decision("verifier"))
    r = run(c)
    assert APPELS == [("historique_emetteur", 7), ("voisinage_destinataire", 7)]
    assert "999" in r["comportement_outils_json"]
    assert r["decision"] == "verifier" and abs(r["ecart_regles"] - 0.22) < 1e-9


def test_avis_invalide_reste_non_bloquant():
    c = Faux({"role": "assistant", "content": "désolé"},
             appel("voisinage_destinataire"), avis("legitime"), decision("bloquer"))
    r = run(c)
    assert r["comportement_valide"] is False and r["comportement_avis"] is None
    assert "invalide" in r["comportement_erreur"]
    assert r["graphe_valide"] is True and r["graphe_avis"] == "legitime"
    assert r["decision"] == "bloquer"


def test_superviseur_recoit_avis_indisponible_si_agent_en_echec():
    c = Faux({"role": "assistant", "content": "pas json"},
             appel("voisinage_destinataire"), avis("legitime"), decision("bloquer"))
    run(c)
    assert "avis indisponible" in c.prompts_vus[-1]


def test_superviseur_absurde_relance_puis_repli_regles():
    c = Faux(appel("historique_emetteur"), avis("fraude"), appel("voisinage_destinataire"),
             avis("fraude"), decision("autoriser"), decision("autoriser"))
    r = run(c, p=0.9)                                             # p=0,9 : autoriser est absurde
    assert r["decision"] == "bloquer" and r["mode"] == "regles(repli_incoherent)"
    assert r["llm_absurde"] is True and r["llm_relance"] is True and r["ecart_regles"] == 0.0


def test_superviseur_absurde_relance_puis_corrige():
    c = Faux(appel("historique_emetteur"), avis("fraude"), appel("voisinage_destinataire"),
             avis("fraude"), decision("autoriser"), decision("bloquer"))
    r = run(c, p=0.9)
    assert r["decision"] == "bloquer" and r["mode"] == "llm:faux_topologie(relance)"


def test_erreur_llm_agents_invalides_et_superviseur_replie():
    class Casse:
        nom = "casse"

        def chat(self, m, t=None, f=None):
            raise TimeoutError("ollama arrêté")
    r = run(Casse())
    assert r["comportement_valide"] is False and r["graphe_valide"] is False
    assert r["mode"] == "regles(repli_erreur_llm)" and r["decision"] == "bloquer"


def test_boucle_agent_bornee():
    c = Faux(*([appel("historique_emetteur")] * 5))
    r = run(c, max_turns_agent=2)
    assert r["comportement_valide"] is False and "plafond" in r["comportement_erreur"].lower()
    assert r["comportement_tours"] == 2


def test_controle_assoupli_utilise_pour_le_superviseur():
    err, ecart, absurde = controler_decision("verifier", 0.72, S)
    assert err is None and abs(ecart - 0.22) < 1e-9 and absurde is False


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for nom, fonction in tests:
        fonction()
    print(f"OK : {len(tests)} tests topologie superviseur")
