"""Tests du module plan_agents (chapitre 5) : plan validé, contrôle métier, chaînage, ancrage, relance, arrêt, validation humaine.

Aucun appel réseau, aucune donnée : les clients LLM sont simulés. Usage : python scripts/test_plan_agents.py
"""
import json

import plan_agents as pa

SEUILS = {"seuil_bas": 0.025, "seuil_haut": 0.5, "c_FN": 20, "c_FP": 1, "c_rev": 0.5}
NB = 0


def test(f):
    global NB
    f()
    NB += 1


def plan_json(*agents):
    return json.dumps({"steps": [{"step": i, "description": f"étape {a}", "agent": a,
                                  "args": {"consigne": f"consigne {a}"}} for i, a in enumerate(agents, 1)]})


class Scripte:
    """Client qui rejoue des réponses prédéfinies et mémorise les messages reçus."""
    nom = "scripte"

    def __init__(self, reponses):
        self.reponses, self.vus = list(reponses), []

    def chat(self, messages, tools=None, format=None):
        self.vus.append([dict(m) for m in messages])
        r = self.reponses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r, {"prompt": 100, "sortie": 10}


def msg(contenu="", appel=None):
    m = {"role": "assistant", "content": contenu}
    if appel:
        m["tool_calls"] = [{"function": {"name": appel, "arguments": {}}}]
    return m


def avis(a, j):
    return msg(json.dumps({"avis": a, "justification": j}))


# ---------------------------------------------------------------- 1. contrat du plan (Pydantic)
def t_plan_valide():
    p = pa.PlanAgents.model_validate_json(plan_json("comportement", "graphe"))
    assert p.agents() == ["comportement", "graphe"]


def t_plan_rejets_structure():
    for brut in [plan_json("pirate"),                                     # agent inconnu
                 plan_json("graphe", "graphe"),                           # étape en double
                 json.dumps({"steps": []}),                               # plan vide
                 json.dumps({"steps": [{"step": 2, "description": "x", "agent": "graphe",
                                        "args": {"consigne": "c"}}]}),    # numérotation
                 json.dumps({"steps": [{"step": 1, "description": "x", "agent": "graphe",
                                        "args": {"consigne": "c", "transaction_id": 5}}]}),   # argument interdit
                 json.dumps({"steps": [{"step": 1, "description": "x", "agent": "graphe",
                                        "args": {"consigne": "  "}}]}),   # consigne vide
                 "pas du json"]:
        try:
            pa.PlanAgents.model_validate_json(brut)
        except Exception:
            continue
        raise AssertionError(f"plan accepté à tort : {brut[:80]}")


# ---------------------------------------------------------------- 2. contrôle métier
def t_controle_metier():
    def plan(*a):
        return pa.PlanAgents.model_validate_json(plan_json(*a))
    assert pa.controler_metier(plan("comportement", "graphe"), "complet") == []
    assert pa.controler_metier(plan("graphe"), "destinataire") == []
    assert any("non autorisé" in e for e in pa.controler_metier(plan("graphe", "comportement"), "destinataire"))
    assert any("obligatoire absent" in e for e in pa.controler_metier(plan("comportement"), "complet"))
    assert pa.controler_metier(plan("evaluateur"), "explication") == []
    assert pa.controler_metier(plan("graphe"), "explication")                       # evaluateur manquant
    assert pa.controler_metier(plan("graphe"), "inconnue")
    assert len(pa.LISTE_DEMANDES) == 10 and len(pa.PHRASE_VERS_CLE) == 20


# ---------------------------------------------------------------- 3. génération du plan : un plan par demande
def t_plans_differents_selon_la_demande():
    client = pa.FauxClient()
    vus = {}
    for cle, phrase in pa.LISTE_DEMANDES:
        r = pa.generer_plan(client, cle, pa.prompt_plan(phrase, 7, 0.1, "x (+1.0)", SEUILS))
        assert r["plan_valide"] and r["plan_conforme"] and r["plan_tentatives"] == 1, (cle, r["plan_erreur"])
        vus.setdefault(cle, set()).add(r["plan_agents"])
    assert vus["destinataire"] == {"graphe"} and vus["emetteur"] == {"comportement"}
    assert len({tuple(v) for v in vus.values()}) == 5        # 5 demandes -> 5 plans différents


def t_relance_plan_non_conforme():
    # 1er plan interdit par la demande « destinataire », 2e conforme : UNE relance avec le message métier
    client = Scripte([msg(plan_json("graphe", "comportement")), msg(plan_json("graphe"))])
    r = pa.generer_plan(client, "destinataire", "prompt")
    assert r["plan_valide"] and r["plan_tentatives"] == 2 and r["plan_agents"] == "graphe"
    assert "non autorisé" in client.vus[1][-1]["content"]      # le message d'erreur métier est renvoyé au LLM


def t_plan_refuse_apres_relance():
    client = Scripte([msg("n'importe quoi"), msg(plan_json("pirate"))])
    r = pa.generer_plan(client, "complet", "prompt")
    assert not r["plan_valide"] and r["plan_tentatives"] == 2 and r["plan"] is None
    r = pa.generer_plan(Scripte([RuntimeError("Ollama arrêté")]), "complet", "prompt")
    assert not r["plan_valide"] and "impossible" in r["plan_erreur"]


# ---------------------------------------------------------------- 4. contrôle d'ancrage
def t_fait_cite_present():
    res = {"dest_in_count_past": 3.0, "dest_gap_last_in": 112.0, "hour": 8, "zone": "zone_grise"}
    assert pa.fait_cite_present("Le destinataire a 3 réceptions passées.", res)[0]
    assert pa.fait_cite_present("Le dest_gap_last_in est long.", res)[0]
    assert pa.fait_cite_present("Zone_grise confirmée.", res)[0]
    assert not pa.fait_cite_present("Le profil paraît suspect.", res)[0]
    assert not pa.fait_cite_present("Il y a 42 réceptions.", res)[0]            # chiffre absent des faits
    assert not pa.fait_cite_present("dest_gap_last_in = 5", None)[0]            # pas de résultat d'outil
    assert not pa.fait_cite_present("", res)[0]
    assert pa.fait_cite_present("valeur 0,0584 observée", {"risque": 0.0584})[0]  # virgule décimale
    assert not pa.fait_cite_present("valeur 0.5 observée", {"x": float("nan")})[0]


# ---------------------------------------------------------------- 5. exécution : chaînage, relance, arrêt, budget
OUTILS = {"historique_emetteur": lambda: {"hour": 8, "log_amount": 12.9},
          "voisinage_destinataire": lambda: {"dest_in_count_past": 3.0, "dest_gap_last_in": 112.0},
          "risque_calibre": lambda: {"risque": 0.12, "zone": "zone_grise"}}


def plan(*a):
    return pa.PlanAgents.model_validate_json(plan_json(*a))


def t_chainage_k_vers_k_plus_1():
    client = Scripte([msg(appel="historique_emetteur"), avis("legitime", "hour = 8, rien d'anormal"),
                      msg(appel="voisinage_destinataire"), avis("fraude", "dest_gap_last_in = 112 élevé")])
    res, arret, jetons = pa.executer_plan(client, plan("comportement", "graphe"), OUTILS, [])
    assert arret == "" and [e["agent"] for e in res] == ["comportement", "graphe"]
    assert all(e["ancre"] and e["valide"] for e in res) and jetons == 440      # 4 appels x 110 jetons
    premier_prompt_etape2 = client.vus[2][1]["content"]
    assert "Résultats des étapes précédentes" in premier_prompt_etape2
    assert "hour = 8, rien d'anormal" in premier_prompt_etape2           # la sortie de l'étape 1 est transmise
    assert "Résultats des étapes précédentes" not in client.vus[0][1]["content"]   # rien avant l'étape 1


def t_relance_agent_non_ancre():
    client = Scripte([msg(appel="historique_emetteur"), avis("legitime", "profil normal"),          # pas de fait cité
                      msg(appel="historique_emetteur"), avis("legitime", "log_amount = 12.9, normal")])
    res, arret, _ = pa.executer_plan(client, plan("comportement"), OUTILS, [])
    assert res[0]["relances"] == 1 and res[0]["ancre"] and arret == ""
    assert "ne citait aucun fait" in client.vus[2][1]["content"]


def t_non_ancre_apres_relance_continue_mais_signale():
    client = Scripte([msg(appel="historique_emetteur"), avis("legitime", "profil normal"),
                      msg(appel="historique_emetteur"), avis("legitime", "toujours normal")])
    res, arret, _ = pa.executer_plan(client, plan("comportement"), OUTILS, [])
    assert not res[0]["ancre"] and res[0]["valide"] and arret == ""
    assert "non ancrée" in pa.prompt_final("d", 0.1, "r", 0.1, "verifier", res, SEUILS, 0.5)


def t_arret_a_la_premiere_etape_en_echec():
    client = Scripte([msg("pas du json"), msg("toujours pas du json")])      # étape 1 : avis invalide, puis relance invalide
    res, arret, _ = pa.executer_plan(client, plan("comportement", "graphe"), OUTILS, [])
    assert len(res) == 1 and res[0]["echec"] and arret == "etape_1_en_echec"      # l'étape 2 n'est pas exécutée
    assert len(client.reponses) == 0


def t_outil_en_echec_arrete_le_plan():
    def casse():
        raise RuntimeError("serveur MCP arrêté")
    client = Scripte([msg(appel="historique_emetteur"), avis("incertain", "erreur outil"),
                      msg(appel="historique_emetteur"), avis("incertain", "erreur outil")])
    res, arret, _ = pa.executer_plan(client, plan("comportement", "graphe"), {**OUTILS, "historique_emetteur": casse}, [])
    assert res[0]["echec"] and arret == "etape_1_en_echec" and len(res) == 1


def t_budget_de_jetons():
    client = Scripte([msg(appel="historique_emetteur"), avis("legitime", "hour = 8")])
    res, arret, jetons = pa.executer_plan(client, plan("comportement", "graphe"), OUTILS, [], budget_jetons=150)
    assert len(res) == 1 and arret == "budget_jetons" and jetons == 220      # 2 appels x 110 jetons


def t_etancheite_outil_autre_agent():
    client = Scripte([msg(appel="voisinage_destinataire"), msg(appel="historique_emetteur"),
                      avis("incertain", "hour = 8")])
    r = pa.interroger_agent(client, "comportement", "c", "", OUTILS, [])
    assert r["refus"] == 1 and r["outil_resultat"] is None and r["valide"]          # l'outil d'un autre agent est refusé
    assert r["outils_appeles"] == ["voisinage_destinataire"]


# ---------------------------------------------------------------- 6. décision finale et validation humaine
def t_decision_finale_et_repli():
    client = pa.FauxClient()
    prompt = pa.prompt_final("d", 0.3, "hour (+5.0)", 0.7, "bloquer", [], SEUILS, 0.5)
    sortie = pa.decider_final(client, 1, prompt, 0.7, "bloquer", "règles", SEUILS)
    assert sortie["decision"] == "bloquer" and sortie["mode"].startswith("llm:")
    cassé = Scripte([RuntimeError("Ollama arrêté")])
    sortie = pa.decider_final(cassé, 1, prompt, 0.7, "bloquer", "règles", SEUILS)
    assert sortie["decision"] == "bloquer" and sortie["mode"].startswith("regles(repli")


def t_validation_humaine():
    assert pa.validation_requise("bloquer") and pa.validation_requise("autoriser")
    assert not pa.validation_requise("verifier")
    assert pa.appliquer_validation("verifier", "file") == ("non_requise", "verifier")
    assert pa.appliquer_validation("bloquer", "file") == ("en_attente", "verifier")      # prudent tant qu'on attend
    assert pa.appliquer_validation("bloquer", "approuver") == ("approuvee", "bloquer")
    assert pa.appliquer_validation("bloquer", "refuser") == ("rejetee", "verifier")
    assert pa.appliquer_validation("autoriser", "refuser") == ("rejetee", "verifier")


def t_faux_client_bout_en_bout():
    client = pa.FauxClient()
    p = pa.generer_plan(client, "mixte", pa.prompt_plan(pa.DEMANDES["mixte"]["phrases"][0], 5, 0.1, "r", SEUILS), 2)
    res, arret, _ = pa.executer_plan(client, pa.PlanAgents.model_validate(p["plan"]), OUTILS, [])
    assert [e["agent"] for e in res] == ["comportement", "graphe", "evaluateur"] and arret == ""
    assert all(e["ancre"] for e in res)


def t_correction_explicite():
    p = pa.PlanAgents.model_validate_json(plan_json("comportement"))
    m = pa.correction_explicite(p, "complet")
    assert "Ajoute une étape" in m and "graphe" in m and "comportement" not in m.split("Garde")[0]
    p2 = pa.PlanAgents.model_validate_json(plan_json("graphe", "comportement"))
    m2 = pa.correction_explicite(p2, "destinataire")
    assert "Retire" in m2 and "comportement" in m2
    # la relance « explicite » renvoie la consigne impérative au LLM ; « simple » renvoie le message d'erreur
    c1 = Scripte([msg(plan_json("comportement")), msg(plan_json("comportement", "graphe"))])
    assert pa.generer_plan(c1, "complet", "p", 2, correction="explicite")["plan_valide"]
    assert "Ajoute une étape" in c1.vus[1][-1]["content"]
    c2 = Scripte([msg(plan_json("comportement")), msg(plan_json("comportement", "graphe"))])
    assert pa.generer_plan(c2, "complet", "p", 2, correction="simple")["plan_valide"]
    assert "Ajoute une étape" not in c2.vus[1][-1]["content"] and "agent obligatoire absent" in c2.vus[1][-1]["content"]


def t_trois_tentatives_et_jeu_de_validation():
    c = Scripte([msg(plan_json("comportement"))] * 2 + [msg(plan_json("comportement", "graphe"))])
    r = pa.generer_plan(c, "complet", "p", max_tentatives=3)
    assert r["plan_valide"] and r["plan_tentatives"] == 3
    c = Scripte([msg(plan_json("comportement"))] * 2)
    assert not pa.generer_plan(c, "complet", "p", max_tentatives=2)["plan_valide"]
    assert len(pa.LISTE_VALIDATION) == 10
    assert not set(p for _, p in pa.LISTE_VALIDATION) & set(p for _, p in pa.LISTE_DEMANDES)   # aucune phrase commune
    f = pa.FauxClient()
    for cle, phrase in pa.LISTE_VALIDATION:                     # le faux client planifie aussi le jeu de validation
        assert pa.generer_plan(f, cle, pa.prompt_plan(phrase, 1, 0.1, "r", SEUILS))["plan_valide"]


for f in [t_plan_valide, t_plan_rejets_structure, t_controle_metier, t_plans_differents_selon_la_demande,
          t_relance_plan_non_conforme, t_plan_refuse_apres_relance, t_fait_cite_present, t_chainage_k_vers_k_plus_1,
          t_relance_agent_non_ancre, t_non_ancre_apres_relance_continue_mais_signale,
          t_arret_a_la_premiere_etape_en_echec, t_outil_en_echec_arrete_le_plan, t_budget_de_jetons,
          t_etancheite_outil_autre_agent, t_decision_finale_et_repli, t_validation_humaine,
          t_faux_client_bout_en_bout, t_correction_explicite, t_trois_tentatives_et_jeu_de_validation]:
    test(f)
print(f"OK : {NB} tests planification multi-agents")