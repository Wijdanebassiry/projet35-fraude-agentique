"""Tests de la boucle agentique avec un faux LLM (sans Ollama). Dossier scripts/ : python -m pytest scripts/test_arbitre_agentique.py"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import arbitre_agentique as aa
from llm_guardrails import controler_decision, verifier_coherence

S = {"seuil_bas": 0.025, "seuil_haut": 0.5}
S_COUTS = {"seuil_bas": 0.025, "seuil_haut": 0.5, "c_FN": 20, "c_FP": 1, "c_rev": 0.5}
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
        self.messages, self.offres, self.schemas_vus = list(messages), [], []

    def chat(self, messages, tools=None, format=None):
        self.offres.append((tools is not None, format is not None))
        self.schemas_vus.append(tools)
        return self.messages.pop(0), {"prompt": 1, "sortie": 1}


def appel(nom, arguments=None):
    return {"role": "assistant", "content": "",
            "tool_calls": [{"function": {"name": nom, "arguments": arguments or {}}}]}


def final(decision, j="ok"):
    return {"role": "assistant", "content": json.dumps({"decision": decision, "justification": j})}


class FauxMCP:
    """Faux serveur MCP : schémas de `list_tools()` (avec transaction_id) et appels enregistrés."""
    def __init__(self):
        schema = lambda: {"type": "object", "properties": {"transaction_id": {"type": "integer"}},
                          "required": ["transaction_id"]}
        self.outils = [
            {"name": "historique_emetteur", "description": "desc historique", "inputSchema": schema()},
            {"name": "voisinage_destinataire", "description": "desc voisinage", "inputSchema": schema()}] 
        self.appels = []

    def appeler(self, nom, tid):
        self.appels.append((nom, tid))
        return {"orig_prev_tx": 3} if nom == "historique_emetteur" else {"dest_age_steps": 0}


def run(client, p=0.72, max_turns=4, mcp=None, tid=1):
    mcp = mcp or FauxMCP()
    outils = {o["name"]: (lambda n=o["name"]: mcp.appeler(n, tid)) for o in mcp.outils}
    return aa.arbitrer(client, tid, "prompt", outils, p, "bloquer", "regles", lire,
                       lambda d, q: controler_decision(d, q, S_COUTS),
                       aa.schemas_outils_llm(mcp.outils), max_turns=max_turns)


def test_outil_puis_reponse_coherente():
    r = run(Faux(appel("voisinage_destinataire"), final("bloquer")))
    assert r["decision"] == "bloquer" and r["outils_appeles"] == "voisinage_destinataire"
    assert r["llm_tours"] == 2 and not r["llm_relance"] and r["llm_coherent"] and r["mode"] == "llm:faux_script"
    assert json.loads(r["llm_outils_json"])[0]["outil"] == "voisinage_destinataire"


def test_absurde_relance_puis_corrige():
    r = run(Faux(final("autoriser"), final("bloquer")), p=0.9)   # p=0,9 : autoriser est absurde
    assert r["llm_relance"] and r["decision"] == "bloquer" and r["mode"] == "llm:faux_script(relance)"


def test_le_message_du_controle_est_renvoye_au_llm():
    vus = []

    class Espion(Faux):
        def chat(self, messages, tools=None, format=None):
            vus.append(messages[-1])
            return super().chat(messages, tools, format)
    run(Espion(final("autoriser"), final("bloquer")), p=0.9)
    assert "absurde" in vus[1]["content"] and vus[1]["role"] == "user"


def test_absurde_deux_fois_repli_regles():
    r = run(Faux(final("autoriser"), final("autoriser")), p=0.9)
    assert r["mode"] == "regles(repli_incoherent)" and r["decision"] == "bloquer" and r["llm_coherent"] is False
    assert r["llm_tours"] == 2 and r["llm_absurde"] is True and r["ecart_regles"] == 0.0


def test_ecart_acceptable_accepte_et_chiffre():
    # p=0,72 : règles « bloquer » (0,28) ; LLM « verifier » (0,5) -> écart 0,22 <= 0,5
    r = run(Faux(final("verifier", "revue humaine")), p=0.72)
    assert r["decision"] == "verifier" and r["mode"] == "llm:faux_script"
    assert r["llm_coherent"] is True and r["llm_absurde"] is False
    assert abs(r["ecart_regles"] - 0.22) < 1e-9 and not r["llm_relance"]


def test_controle_assoupli_absurde_et_seuils():
    err, ecart, absurde = controler_decision("verifier", 0.72, S_COUTS)
    assert err is None and abs(ecart - 0.22) < 1e-9 and absurde is False
    err, ecart, absurde = controler_decision("autoriser", 0.9, S_COUTS)
    assert err is not None and absurde is True and ecart > 0.5
    err, ecart, absurde = controler_decision("bloquer", 0.01, S_COUTS)   # p < seuil_bas
    assert err is not None and absurde is True
    err, ecart, absurde = controler_decision("verifier", 0.02, S_COUTS)  # écart 0,1 : accepté
    assert err is None and abs(ecart - 0.1) < 1e-9 and absurde is False
    assert verifier_coherence("verifier", 0.72, S_COUTS) is not None      # l'ancien contrôle strict reste strict


def test_jetons_enregistres_par_tour():
    r = run(Faux(appel("voisinage_destinataire"), final("bloquer")))
    tokens = json.loads(r["llm_tokens_json"])
    assert [t["tour"] for t in tokens] == [1, 2]
    assert all(t["prompt"] == 1 and t["sortie"] == 1 for t in tokens)
    assert r["llm_tokens_prompt"] == 2 and r["llm_tokens_sortie"] == 2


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


def test_schemas_viennent_de_mcp_et_masquent_transaction_id():
    schemas = aa.schemas_outils_llm(FauxMCP().outils)
    assert [s["function"]["name"] for s in schemas] == ["historique_emetteur", "voisinage_destinataire"]
    for s in schemas:
        assert s["function"]["parameters"] == {"type": "object", "properties": {}, "required": []}
        assert s["function"]["description"].startswith("desc ")
    assert "transaction_id" not in json.dumps(schemas)


def test_llm_ne_voit_jamais_transaction_id_dans_les_outils():
    c = Faux(appel("historique_emetteur"), final("bloquer"))
    run(c)
    assert "transaction_id" not in json.dumps(c.schemas_vus[0])


def test_llm_fournit_un_identifiant_refuse_journalise_et_hote_impose_le_sien():
    m = FauxMCP()
    r = run(Faux(appel("historique_emetteur", {"transaction_id": 999}), final("bloquer")), mcp=m, tid=1)
    assert m.appels == [("historique_emetteur", 1)]          # jamais 999 : l'hôte impose la transaction
    assert r["outils_refuses"] == 1 and r["decision"] == "bloquer"
    entree = json.loads(r["llm_outils_json"])[0]
    assert entree["arguments_refuses"] == {"transaction_id": 999}
    assert entree["resultat"] == {"orig_prev_tx": 3}


def test_llm_fournit_un_argument_invalide_refuse_et_journalise():
    m = FauxMCP()
    r = run(Faux(appel("voisinage_destinataire", {"transaction_id": "2"}), final("bloquer")), mcp=m, tid=1)
    assert m.appels == [("voisinage_destinataire", 1)]
    assert r["outils_refuses"] == 1
    assert json.loads(r["llm_outils_json"])[0]["arguments_refuses"] == {"transaction_id": "2"}


def test_outil_mcp_en_echec_ne_plante_pas():
    class MCPCasse(FauxMCP):
        def appeler(self, nom, tid):
            raise TimeoutError("serveur MCP arrêté")
    r = run(Faux(appel("historique_emetteur"), final("bloquer")), mcp=MCPCasse())
    assert r["decision"] == "bloquer"
    assert "outil en échec" in json.loads(r["llm_outils_json"])[0]["resultat"]["erreur"]


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for nom, fonction in tests:
        fonction()
    print(f"OK : {len(tests)} tests arbitre agentique")