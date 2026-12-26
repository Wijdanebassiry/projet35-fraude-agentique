"""Workflow planifié multi-agents (chapitre 5) : planifier -> exécuter étape par étape -> conclure -> faire valider.

Graphe LangGraph (voir docs/workflow_planifie.mmd) :
    contexte -> planifier -> [plan valide ?] -> executer_etape (boucle) -> decision_finale -> confirmation_humaine -> journal
                                  \\-> repli_plan ------------------------------------------^
- `planifier`        : le superviseur (LLM) produit un plan JSON {step, description, agent, args}, validé par Pydantic et
                       par le contrôle métier (agent obligatoire absent / non autorisé / en double), une relance au plus.
- `executer_etape`   : UN nœud exécuté en boucle ; chaque étape délègue à UN agent spécialisé (un seul outil MCP) ; la sortie
                       de l'étape k est transmise à l'étape k+1 ; contrôle d'ancrage (le fait cité figure dans l'outil) avec
                       une relance au plus ; arrêt à la première étape en échec ; budget de jetons.
- `decision_finale`  : le superviseur conclut ; garde-fou assoupli ; repli sur les règles si le LLM échoue ou si le plan s'arrête.
- `confirmation_humaine` : bloquer ou autoriser est irréversible ; l'agent PROPOSE, la décision effective reste « verifier »
                       tant qu'un humain n'a pas validé (--validation file | approuver | refuser | interactive).
Aucun nœud ne lit `isFraud` : les labels ne servent qu'à l'évaluation finale.

Usage : python scripts/190_workflow_planifie.py --llm faux --n 20          (plomberie, sans Ollama)
        python scripts/190_workflow_planifie.py --n 30                     (Ollama, qwen2.5:3b, 30 à 60 min)
        python scripts/190_workflow_planifie.py --n 3 --validation interactive   (démo : validation humaine au clavier)
Prérequis : données réelles, graph_features.parquet, serveur MCP (lancé automatiquement).
"""
import argparse
import json
import time
from pathlib import Path
from typing import Any, TypedDict

import numpy as np
import pandas as pd
from langgraph.graph import END, StateGraph

import arbitre_agentique as agent
import arbitre_lib as lib
import plan_agents as pa
from client_mcp import OutilsMCP
from trace_jsonl import ecrire_trace

ap = argparse.ArgumentParser()
ap.add_argument("--n", type=int, default=30, help="taille de l'échantillon (30 conseillé)")
ap.add_argument("--llm", choices=["ollama", "faux"], default="ollama")
ap.add_argument("--modele", default="qwen2.5:3b")
ap.add_argument("--demande", default="tournante", choices=["tournante", *pa.DEMANDES],
                help="catalogue de demandes : tournante = les 10 phrases à tour de rôle")
ap.add_argument("--sortie", default="data/decisions_workflow_planifie.parquet")
ap.add_argument("--trace-jsonl", default="results/traces_workflow_planifie.jsonl")
ap.add_argument("--max-tentatives", type=int, default=2, help="1 appel + 1 relance sur plan invalide ou non conforme")
ap.add_argument("--correction", choices=["simple", "explicite"], default="explicite", help="message de relance du plan (explicite retenu)")
ap.add_argument("--max-turns-agent", type=int, default=3)
ap.add_argument("--max-turns-superviseur", type=int, default=3)
ap.add_argument("--budget-jetons", type=int, default=8000, help="plafond de jetons par transaction")
ap.add_argument("--no-relance-agent", action="store_true", help="ablation : désactive la relance d'un agent non ancré")
ap.add_argument("--validation", choices=["file", "approuver", "refuser", "interactive"], default="file")
ap.add_argument("--sans-suggestion", action="store_true", help="le superviseur ne voit pas la décision des règles")
ap.add_argument("--mmd", default="docs/workflow_planifie.mmd", help="export Mermaid du graphe ('' pour désactiver)")
args = ap.parse_args()

d, LABELS, S = lib.charger()
ARBRE = lib.apprendre_arbre(d, LABELS)
IDX = d.set_index("transaction_id")
test = d[d["split"] == "test"]
grise = test[test["zone"] == "zone_grise"]
ids = grise["transaction_id"].to_numpy()
ids = np.random.default_rng(0).choice(ids, size=min(args.n, len(ids)), replace=False)
DEMANDE_DE = {}                                           # transaction_id -> (clé, phrase), tour à tour
for k, tid in enumerate(ids):
    if args.demande == "tournante":
        DEMANDE_DE[int(tid)] = pa.LISTE_DEMANDES[k % len(pa.LISTE_DEMANDES)]
    else:
        phrases = pa.DEMANDES[args.demande]["phrases"]
        DEMANDE_DE[int(tid)] = (args.demande, phrases[k % len(phrases)])

client = pa.FauxClient() if args.llm == "faux" else agent.OllamaChat(args.modele)
MCP = None                                                # connexion MCP ouverte dans le bloc `with` ci-dessous
SCHEMAS = []


class Etat(TypedDict, total=False):
    transaction_id: int
    demande_cle: str
    demande_phrase: str
    risque: float
    raisons: str
    p_arbitre: float
    decision_regles: str
    justification_regles: str
    plan_valide: bool
    plan_conforme: bool
    plan: Any
    plan_agents: str
    plan_tentatives: int
    plan_erreurs: str
    plan_erreur: str
    plan_tokens_prompt: int
    plan_tokens_sortie: int
    plan_latence_s: float
    resultats: list
    arret: str
    jetons: int
    decision: str
    justification: str
    mode: str
    final: dict
    statut_validation: str
    decision_effective: str


def _appel_mcp(nom, tid):
    r = dict(MCP.appeler(nom, tid))
    if "erreur" in r:
        raise RuntimeError(r["erreur"])
    r.pop("transaction_id", None)
    return r


def n_contexte(st):
    tid = int(st["transaction_id"])
    r = IDX.loc[tid]
    X = pd.DataFrame([{**r[lib.FEATURES]}])[lib.FEATURES]
    p = float(ARBRE.predict_proba(X)[0, 1])
    dec_r = lib.decision_depuis_p(p, S)
    return {"risque": float(r["risque"]), "raisons": str(r["raisons"]), "p_arbitre": p, "decision_regles": dec_r,
            "justification_regles": lib.justification_regles(ARBRE, X, p, dec_r), "resultats": [], "arret": "",
            "jetons": 0}


def n_planifier(st):
    prompt = pa.prompt_plan(st["demande_phrase"], st["transaction_id"], st["risque"], st["raisons"], S)
    res = pa.generer_plan(client, st["demande_cle"], prompt, max_tentatives=args.max_tentatives,
                          correction=args.correction)
    return {**{k: v for k, v in res.items() if k.startswith("plan_") or k == "plan"},
            "jetons": res["plan_tokens_prompt"] + res["plan_tokens_sortie"]}


def r_apres_plan(st):
    return "executer" if st["plan_valide"] else "repli_plan"


def n_executer_etape(st):
    tid = int(st["transaction_id"])
    plan = pa.PlanAgents.model_validate(st["plan"])
    resultats = list(st["resultats"])
    if st["jetons"] >= args.budget_jetons:
        return {"arret": "budget_jetons"}
    etape = plan.steps[len(resultats)]
    outils = {nom: (lambda n=nom: _appel_mcp(n, tid)) for nom in (a["outil"] for a in pa.AGENTS.values())}
    e = pa.executer_une_etape(client, etape, outils, SCHEMAS, pa.resume_transmis(resultats),
                              args.max_turns_agent, relance=not args.no_relance_agent)
    maj = {"resultats": resultats + [e], "jetons": st["jetons"] + e["tokens"]}
    if e["echec"]:
        maj["arret"] = f"etape_{e['step']}_en_echec"
    return maj


def r_apres_etape(st):
    plan = pa.PlanAgents.model_validate(st["plan"])
    return "decision" if st["arret"] or len(st["resultats"]) >= len(plan.steps) else "etape"


def n_repli_plan(st):
    return {"decision": st["decision_regles"], "justification": st["justification_regles"],
            "mode": "regles(repli_plan_invalide)", "final": {}}


def n_decision_finale(st):
    if st["arret"]:                                      # étape en échec ou budget : on ne propage pas de donnée douteuse
        return {"decision": st["decision_regles"], "justification": st["justification_regles"],
                "mode": f"regles(repli_{st['arret']})", "final": {}}
    prompt = pa.prompt_final(st["demande_phrase"], st["risque"], st["raisons"], st["p_arbitre"], st["decision_regles"],
                             st["resultats"], S, lib.C_REVUE, args.sans_suggestion)
    f = pa.decider_final(client, int(st["transaction_id"]), prompt, st["p_arbitre"], st["decision_regles"],
                         st["justification_regles"], S, args.max_turns_superviseur)
    return {"decision": f["decision"], "justification": f["justification"], "mode": f["mode"], "final": f,
            "jetons": st["jetons"] + f["llm_tokens_prompt"] + f["llm_tokens_sortie"]}


def n_confirmation(st):
    mode = args.validation
    if pa.validation_requise(st["decision"]) and mode == "interactive":
        print(f"\n  >>> VALIDATION HUMAINE requise — transaction {st['transaction_id']} : "
              f"l'agent propose « {st['decision']} » (risque {st['risque']:.3f}).\n      Demande : {st['demande_phrase']}\n"
              f"      Justification : {st['justification']}")
        mode = "approuver" if input("      Approuver ? [o/N] ").strip().lower().startswith("o") else "refuser"
    statut, effective = pa.appliquer_validation(st["decision"], mode)
    return {"statut_validation": statut, "decision_effective": effective}


JOURNAL = []


def n_journal(st):
    res = st["resultats"]
    f = st.get("final") or {}
    ligne = {"transaction_id": int(st["transaction_id"]), "demande_cle": st["demande_cle"],
             "demande_phrase": st["demande_phrase"], "plan_valide": st["plan_valide"],
             "plan_conforme": st["plan_conforme"], "plan_agents": st["plan_agents"],
             "plan_tentatives": st["plan_tentatives"], "plan_erreurs": st["plan_erreurs"],
             "plan_json": json.dumps(st["plan"], ensure_ascii=False) if st["plan"] else "",
             "etapes_executees": len(res), "agents_executes": ",".join(e["agent"] for e in res),
             "relances_agents": sum(e["relances"] for e in res),
             "etapes_ancrees": sum(bool(e["ancre"]) for e in res), "etapes_valides": sum(bool(e["valide"]) for e in res),
             "arret": st["arret"], "resultats_json": json.dumps(res, ensure_ascii=False),
             "decision": st["decision"], "decision_effective": st["decision_effective"],
             "statut_validation": st["statut_validation"], "decision_regles": st["decision_regles"],
             "p_arbitre": round(st["p_arbitre"], 6), "justification": st["justification"], "mode": st["mode"],
             "ecart_regles": f.get("ecart_regles", 0.0), "llm_absurde": bool(f.get("llm_absurde", False)),
             "jetons_total": int(st["jetons"]),
             "latence_s": round(st["plan_latence_s"] + sum(e["latence_s"] for e in res) + f.get("llm_latence_s", 0.0), 3)}
    JOURNAL.append(ligne)
    if args.trace_jsonl:
        ecrire_trace(args.trace_jsonl, ligne)
    return {}


g = StateGraph(Etat)
for nom, fn in [("contexte", n_contexte), ("planifier", n_planifier), ("executer_etape", n_executer_etape),
                ("repli_plan", n_repli_plan), ("decision_finale", n_decision_finale),
                ("confirmation_humaine", n_confirmation), ("journal", n_journal)]:
    g.add_node(nom, fn)
g.set_entry_point("contexte")
g.add_edge("contexte", "planifier")
g.add_conditional_edges("planifier", r_apres_plan, {"executer": "executer_etape", "repli_plan": "repli_plan"})
g.add_conditional_edges("executer_etape", r_apres_etape, {"etape": "executer_etape", "decision": "decision_finale"})
g.add_edge("repli_plan", "confirmation_humaine")
g.add_edge("decision_finale", "confirmation_humaine")
g.add_edge("confirmation_humaine", "journal")
g.add_edge("journal", END)
APP = g.compile()

if args.mmd:
    try:
        Path(args.mmd).parent.mkdir(parents=True, exist_ok=True)
        Path(args.mmd).write_text(APP.get_graph().draw_mermaid(), encoding="utf-8")
    except Exception as e:                                # l'export du schéma ne doit jamais bloquer une exécution
        print(f"(export Mermaid ignoré : {str(e)[:100]})")

debut = time.time()
with OutilsMCP() as mcp:
    MCP = mcp
    SCHEMAS = agent.schemas_outils_llm(mcp.outils)              # schémas masqués (sans transaction_id)
    print(f"{len(ids)} transactions ; LLM : {client.nom} ; demandes : {args.demande} ; validation : {args.validation}")
    print("outils MCP :", ", ".join(o["name"] for o in mcp.outils))
    for k, tid in enumerate(ids, 1):
        tid = int(tid)
        cle, phrase = DEMANDE_DE[tid]
        APP.invoke({"transaction_id": tid, "demande_cle": cle, "demande_phrase": phrase})
        j = JOURNAL[-1]
        print(f"  {k}/{len(ids)} tx {tid} [{cle}] plan={j['plan_agents'] or 'REFUSÉ'} -> étapes {j['etapes_executees']}"
              f"{' (arrêt : ' + j['arret'] + ')' if j['arret'] else ''} -> {j['decision']} "
              f"[{j['statut_validation']}] ({j['mode']}, {j['latence_s']:.0f} s)", flush=True)

res = pd.DataFrame(JOURNAL)
Path(args.sortie).parent.mkdir(parents=True, exist_ok=True)
res.to_parquet(args.sortie, index=False)
n = len(res)
valides = res[res["plan_valide"]]
print(f"\n{n} transactions ; durée totale {time.time() - debut:.0f} s")
print(f"Plans valides ET conformes à la demande : {len(valides)}/{n} ; acceptés du 1er coup : "
      f"{int((valides['plan_tentatives'] == 1).sum())} ; après relance : {int((valides['plan_tentatives'] > 1).sum())} ; "
      f"refusés (repli sur les règles) : {n - len(valides)}")
print("Plan choisi selon la demande (nombre de transactions) :")
print(pd.crosstab(valides["demande_cle"], valides["plan_agents"]).to_string())
print(f"Plans distincts : {valides['plan_agents'].nunique()} séquences d'agents pour {valides['demande_cle'].nunique()} types de demande")
etapes, ancrees = int(res["etapes_executees"].sum()), int(res["etapes_ancrees"].sum())
print(f"Exécution : {etapes} étapes ; avis valides {int(res['etapes_valides'].sum())} ; "
      f"ancrés dans les faits de l'outil {ancrees} ; relances d'agent {int(res['relances_agents'].sum())} ; "
      f"arrêts : {res['arret'].replace('', 'aucun').value_counts().to_dict()}")
print(f"Décisions proposées : {res['decision'].value_counts().to_dict()} ; modes : {res['mode'].value_counts().to_dict()}")
print(f"Confirmation humaine : {res['statut_validation'].value_counts().to_dict()}")
print(f"Latence moyenne {res['latence_s'].mean():.1f} s/tx ; jetons moyens {res['jetons_total'].mean():.0f}/tx ; "
      f"écart moyen aux règles {res['ecart_regles'].mean():.3f} ; décisions absurdes {int(res['llm_absurde'].sum())}")
print(f"journal écrit : {args.sortie}")
if args.trace_jsonl:
    print(f"trace JSONL écrite : {args.trace_jsonl}")

# Évaluation (labels utilisés ici seulement)
y = LABELS.loc[res["transaction_id"]].to_numpy()


def cout(dec):
    dec = np.asarray(dec)
    return round(float(lib.C_REVUE * (dec == "verifier").sum() + S["c_FN"] * ((dec == "autoriser") & (y == 1)).sum()
                       + S["c_FP"] * ((dec == "bloquer") & (y == 0)).sum()), 1)


print(f"Coût sur l'échantillon (c_revue={lib.C_REVUE}) : décisions proposées {cout(res['decision'])} | "
      f"décisions effectives {cout(res['decision_effective'])} | règles seules {cout(res['decision_regles'])} | "
      f"tout vérifier {cout(['verifier'] * n)}")
print("Lecture : « effectives » = ce qui s'exécute sans humain (bloquer/autoriser en attente restent « verifier »).")