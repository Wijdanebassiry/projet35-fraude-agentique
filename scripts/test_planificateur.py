"""Tests unitaires du planificateur avec un faux LLM (sans Ollama).
Dossier scripts/ : python scripts/test_planificateur.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import planificateur as pl

S = {"seuil_bas": 0.025, "seuil_haut": 0.5, "c_FN": 20, "c_FP": 1}
TID = 42


def plan_valide(*etapes):
    return json.dumps({"steps": [
        {"step": i + 1, "description": f"étape {i + 1}", "tool": outil,
         "args": {"transaction_id": tid}}
        for i, (outil, tid) in enumerate(etapes)]})


class Faux:
    """Faux client /api/chat : renvoie les réponses dans l'ordre et garde les messages vus."""
    nom = "faux_plan"

    def __init__(self, *reponses, erreur=None):
        self.reponses = list(reponses)
        self.erreur = erreur
        self.messages_vus, self.formats_vus, self.appels = [], [], 0

    def chat(self, messages, tools=None, format=None):
        self.appels += 1
        self.messages_vus.append([dict(m) for m in messages])
        self.formats_vus.append(format)
        if self.erreur is not None:
            raise self.erreur
        contenu = self.reponses.pop(0) if self.reponses else ""
        return {"role": "assistant", "content": contenu}, {"prompt": 100, "sortie": 40}


def prompt():
    return pl.prompt_plan(TID, 0.2, "raisons", 0.3, "verifier", S, 0.5)


def test_plan_valide_un_appel():
    c = Faux(plan_valide(("historique_emetteur", TID)))
    r = pl.generer_plan(c, TID, prompt())
    assert r["plan_valide"] is True and r["plan_tentatives"] == 1
    assert r["plan"]["steps"][0]["tool"] == "historique_emetteur"
    assert r["plan"]["steps"][0]["args"] == {"transaction_id": TID}
    assert c.appels == 1
    assert r["plan_tokens_prompt"] == 100 and r["plan_tokens_sortie"] == 40


def test_plan_multi_etapes_quatre_outils():
    etapes = [("historique_emetteur", TID), ("voisinage_destinataire", TID),
              ("fraudes_connues_destinataire", TID), ("risque_calibre", TID)]
    r = pl.generer_plan(Faux(plan_valide(*etapes)), TID, prompt())
    assert r["plan_valide"] and [e["tool"] for e in r["plan"]["steps"]] == [e[0] for e in etapes]
    assert [e["step"] for e in r["plan"]["steps"]] == [1, 2, 3, 4]


def test_outil_inconnu_relance_puis_succes():
    mauvais = json.dumps({"steps": [{"step": 1, "description": "x", "tool": "outil_invente",
                                     "args": {"transaction_id": TID}}]})
    c = Faux(mauvais, plan_valide(("risque_calibre", TID)))
    r = pl.generer_plan(c, TID, prompt())
    assert r["plan_valide"] is True and r["plan_tentatives"] == 2
    assert len(json.loads(r["plan_erreurs"])) == 1 and c.appels == 2
    # le message d'erreur Pydantic est renvoyé au LLM pour la relance
    assert "outil_invente" in c.messages_vus[1][-1]["content"]


def test_mauvais_transaction_id_refuse_puis_relance():
    mauvais = plan_valide(("historique_emetteur", 999))
    c = Faux(mauvais, plan_valide(("historique_emetteur", TID)))
    r = pl.generer_plan(c, TID, prompt())
    assert r["plan_valide"] is True and r["plan_tentatives"] == 2
    assert "transaction_id" in json.loads(r["plan_erreurs"])[0]
    assert r["plan"]["steps"][0]["args"]["transaction_id"] == TID


def test_deux_plans_invalides_plan_refuse():
    c = Faux("pas du json", plan_valide(("outil_invente", TID)))
    r = pl.generer_plan(c, TID, prompt())
    assert r["plan_valide"] is False and r["plan"] is None and r["plan_json"] == ""
    assert r["plan_tentatives"] == 2 and len(json.loads(r["plan_erreurs"])) == 2
    assert "relance" in r["plan_erreur"].lower()
    assert c.appels == 2


def test_une_seule_relance_maximum():
    c = Faux("bad1", "bad2", plan_valide(("risque_calibre", TID)))
    r = pl.generer_plan(c, TID, prompt())
    assert r["plan_valide"] is False and c.appels == 2   # la 3e réponse n'est jamais demandée


def test_etapes_non_sequentielle_refusee():
    mauvais = json.dumps({"steps": [
        {"step": 2, "description": "a", "tool": "risque_calibre", "args": {"transaction_id": TID}},
        {"step": 1, "description": "b", "tool": "historique_emetteur", "args": {"transaction_id": TID}}]})
    r = pl.generer_plan(Faux(mauvais, plan_valide(("risque_calibre", TID))), TID, prompt())
    assert r["plan_valide"] is True and r["plan_tentatives"] == 2


def test_argument_supplementaire_refuse():
    mauvais = json.dumps({"steps": [{"step": 1, "description": "a", "tool": "risque_calibre",
                                     "args": {"transaction_id": TID, "autre": 1}}]})
    r = pl.generer_plan(Faux(mauvais), TID, prompt())
    assert r["plan_valide"] is False and r["plan_tentatives"] == 2
    assert "non autoris" in json.loads(r["plan_erreurs"])[0]


def test_plan_vide_refuse():
    r = pl.generer_plan(Faux('{"steps": []}'), TID, prompt())
    assert r["plan_valide"] is False


def test_erreur_client_llm_sans_exception():
    c = Faux(erreur=TimeoutError("Ollama arrêté"))
    r = pl.generer_plan(c, TID, prompt())
    assert r["plan_valide"] is False and r["plan"] is None
    assert r["plan_tentatives"] == 1 and c.appels == 1
    assert "Appel LLM impossible" in r["plan_erreur"]


def test_prompt_contient_id_et_outils():
    p = prompt()
    assert str(TID) in p and "historique_emetteur" in pl.SYSTEME
    assert set(pl.NOMS_OUTILS) == {"historique_emetteur", "voisinage_destinataire",
                                   "fraudes_connues_destinataire", "risque_calibre"}


def test_schema_force_passe_au_client():
    c = Faux(plan_valide(("risque_calibre", TID)))
    pl.generer_plan(c, TID, prompt())
    assert c.formats_vus[0]["required"] == ["steps"]


def test_execution_plan_ordre_et_tid():
    r = pl.generer_plan(Faux(plan_valide(("historique_emetteur", TID), ("risque_calibre", TID))), TID, prompt())
    appels = []

    def outil(nom):
        def f():
            appels.append(nom)
            return {"vu": nom}
        return f
    outils = {"historique_emetteur": outil("historique_emetteur"), "risque_calibre": outil("risque_calibre")}
    res = pl.executer_plan(r["plan"], TID, outils)
    assert appels == ["historique_emetteur", "risque_calibre"]
    assert [e["resultat"] for e in res] == [{"vu": "historique_emetteur"}, {"vu": "risque_calibre"}]
    assert [e["step"] for e in res] == [1, 2]


def test_execution_refuse_autre_transaction():
    plan = {"steps": [{"step": 1, "description": "a", "tool": "risque_calibre",
                       "args": {"transaction_id": 999}}]}
    appele = []
    res = pl.executer_plan(plan, TID, {"risque_calibre": lambda: appele.append(1)})
    assert appele == [] and "transaction_id" in res[0]["resultat"]["erreur"]


def test_execution_outil_en_echec_sans_exception():
    plan = {"steps": [{"step": 1, "description": "a", "tool": "risque_calibre",
                       "args": {"transaction_id": TID}}]}

    def casse():
        raise RuntimeError("serveur MCP arrêté")
    res = pl.executer_plan(plan, TID, {"risque_calibre": casse})
    assert "outil en échec" in res[0]["resultat"]["erreur"]


def test_execution_outil_absent():
    plan = {"steps": [{"step": 1, "description": "a", "tool": "risque_calibre",
                       "args": {"transaction_id": TID}}]}
    res = pl.executer_plan(plan, TID, {})
    assert "outil inconnu" in res[0]["resultat"]["erreur"]


def test_execution_arrete_apres_echec():
    plan = {"steps": [
        {"step": 1, "description": "a", "tool": "risque_calibre", "args": {"transaction_id": TID}},
        {"step": 2, "description": "b", "tool": "historique_emetteur", "args": {"transaction_id": TID}}]}
    appeles = []

    def casse():
        raise RuntimeError("serveur MCP arrêté")

    def suivant():
        appeles.append("historique_emetteur")
        return {"ok": True}

    res = pl.executer_plan(plan, TID, {"risque_calibre": casse, "historique_emetteur": suivant})
    assert len(res) == 1 and "outil en échec" in res[0]["resultat"]["erreur"]
    assert appeles == []


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for nom, fonction in tests:
        fonction()
    print(f"OK : {len(tests)} tests planificateur")
