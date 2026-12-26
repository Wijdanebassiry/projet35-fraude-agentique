"""Diagnostic : affiche les réponses BRUTES du planificateur pour une demande, tentative par tentative.

Sert à comprendre pourquoi un plan est refusé (agent oublié ? plan identique à la tentative précédente ?).
Utilise exactement le même prompt, le même schéma et le même message de relance que `plan_agents.generer_plan`,
avec une tentative de plus (3) pour voir si le modèle sait se corriger.

Usage : python scripts/diag_plan.py
        python scripts/diag_plan.py --cle mixte --phrase "Compare l'émetteur et le destinataire, puis explique le risque."
        python scripts/diag_plan.py --llm faux        (plomberie)
"""
import argparse

import numpy as np
import pydantic

import arbitre_agentique as agent
import arbitre_lib as lib
import plan_agents as pa

ap = argparse.ArgumentParser()
ap.add_argument("--cle", default="complet", choices=list(pa.DEMANDES))
ap.add_argument("--phrase", default="Analyse complètement cette transaction en zone grise, puis conclus.")
ap.add_argument("--llm", choices=["ollama", "faux"], default="ollama")
ap.add_argument("--modele", default="qwen2.5:3b")
ap.add_argument("--tentatives", type=int, default=3)
args = ap.parse_args()

d, LABELS, S = lib.charger()
IDX = d.set_index("transaction_id")
grise = d[(d["split"] == "test") & (d["zone"] == "zone_grise")]
tid = int(np.random.default_rng(1).choice(grise["transaction_id"].to_numpy(), size=1)[0])
r = IDX.loc[tid]
client = pa.FauxClient() if args.llm == "faux" else agent.OllamaChat(args.modele)
regle = pa.DEMANDES[args.cle]
print(f"Demande : « {args.phrase} »  (type {args.cle})")
print(f"Règle métier (inconnue du LLM) : obligatoires {sorted(regle['obligatoires'])} ; autorisés {sorted(regle['autorises'])}\n")
messages = [{"role": "system", "content": pa.SYSTEME_PLAN},
            {"role": "user", "content": pa.prompt_plan(args.phrase, tid, float(r["risque"]), str(r["raisons"]), S)}]
for t in range(1, args.tentatives + 1):
    msg, meta = client.chat(messages, None, pa.PLAN_SCHEMA)
    contenu = msg.get("content", "")
    print(f"--- tentative {t} : réponse brute du LLM ---\n{contenu}")
    try:
        plan = pa.PlanAgents.model_validate_json(contenu)
    except (pydantic.ValidationError, ValueError) as e:
        texte = f"plan invalide : {str(e)[:300]}"
        print(f"=> {texte}\n")
    else:
        violations = pa.controler_metier(plan, args.cle)
        print(f"=> agents du plan : {plan.agents()} ; violations métier : {violations or 'aucune'}\n")
        if not violations:
            break
        texte = "plan non conforme à la demande : " + " ; ".join(violations)
    messages.append({"role": "assistant", "content": contenu})
    messages.append({"role": "user", "content": f"{texte}. Corrige le plan et renvoie uniquement le JSON demandé."})
