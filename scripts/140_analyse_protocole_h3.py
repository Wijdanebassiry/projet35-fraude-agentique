"""Analyse du protocole H3 : coût LLM vs règles, bootstrap par blocs de 24 steps.

Usage : python scripts/140_analyse_protocole_h3.py
Prérequis : data/decisions_protocole_H3_llm.parquet, data/paysim_split.parquet,
            data/seuils.json ; data/decisions_protocole_H3_regles.parquet si disponible.
Sorties : results/protocole_H3_resume.csv, results/protocole_H3_resume.json
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

LLM = Path("data/decisions_protocole_H3_llm.parquet")
REGLES = Path("data/decisions_protocole_H3_regles.parquet")
SPLIT = Path("data/paysim_split.parquet")
SEUILS = Path("data/seuils.json")

S = json.loads(SEUILS.read_text(encoding="utf-8"))
C_FN, C_FP, C_REV = S["c_FN"], S["c_FP"], S["c_rev"]
B = 2000
BLOC = 24


def cout_reel(decision, y):
    d = np.asarray(decision)
    y = np.asarray(y)
    return np.where(d == "verifier", C_REV,
                    np.where((d == "autoriser") & (y == 1), C_FN,
                             np.where((d == "bloquer") & (y == 0), C_FP, 0.0)))


llm = pd.read_parquet(LLM)
sp = pd.read_parquet(SPLIT, columns=["transaction_id", "step", "isFraud", "split"])
df = llm.merge(sp, on="transaction_id", how="left", validate="one_to_one")
assert df["step"].notna().all(), "transaction sans step dans paysim_split"
assert (df["split"] == "test").all(), "échantillon hors test"
assert df["transaction_id"].is_unique
if REGLES.exists():
    r = pd.read_parquet(REGLES).set_index("transaction_id")
    assert set(r.index) == set(df["transaction_id"]), "échantillon règles différent du LLM"
    same = (r.loc[df["transaction_id"], "decision"].to_numpy() == df["decision_regles"].to_numpy())
    print(f"Cohérence règles seules vs décision_regles du run LLM : {int(same.sum())}/{len(same)}")
    assert same.all(), "les règles seules ne reproduisent pas decision_regles"
else:
    print("Note : fichier règles seules absent ; decision_regles du journal LLM utilisé.")

df["cout_llm"] = cout_reel(df["decision"], df["isFraud"])
df["cout_regles"] = cout_reel(df["decision_regles"], df["isFraud"])
df["diff"] = df["cout_llm"] - df["cout_regles"]
df["absurde"] = df["llm_absurde"].astype(bool)
df["divergente_acceptee"] = (df["decision"] != df["decision_regles"]) & df["llm_coherent"].eq(True)
df["bloc"] = (df["step"].astype(int) // BLOC).astype(int)
df = df.sort_values(["step", "transaction_id"], kind="stable").reset_index(drop=True)

n = len(df)
cout_llm = float(df["cout_llm"].sum())
cout_regles = float(df["cout_regles"].sum())
diff = cout_llm - cout_regles

# ---------------------------------------------------------------- bootstrap par blocs
blocs = df.groupby("bloc")
bloc_idx = {b: np.flatnonzero(df["bloc"].to_numpy() == b) for b in sorted(df["bloc"].unique())}
cles = list(bloc_idx.keys())
rng = np.random.default_rng(0)
nbloc = len(cles)
diff_boot = np.empty(B)
absurde_boot = np.empty(B)
for i in range(B):
    tirage = rng.choice(nbloc, size=nbloc, replace=True)
    idx = np.concatenate([bloc_idx[cles[j]] for j in tirage])
    diff_boot[i] = df["diff"].to_numpy()[idx].sum()
    absurde_boot[i] = df["absurde"].to_numpy()[idx].mean()

ic_diff = (float(np.quantile(diff_boot, 0.025)), float(np.quantile(diff_boot, 0.975)))
ic_abs = (float(np.quantile(absurde_boot, 0.025)), float(np.quantile(absurde_boot, 0.975)))
taux_abs = float(df["absurde"].mean())

replis = int(df["mode"].astype(str).str.startswith("regles(repli").sum())
valides = int(df["llm_valide"].eq(True).sum())
div_ok = int(df["divergente_acceptee"].sum())
accord = float((df["decision"] == df["decision_regles"]).mean())
latence = float(df["llm_latence_s"].mean())
tours = float(df["llm_tours"].mean())
tokens_in = float(df["llm_tokens_prompt"].mean())
tokens_out = float(df["llm_tokens_sortie"].mean())
file_revue = int((df["decision"] == "verifier").sum())
file_revue_regles = int((df["decision_regles"] == "verifier").sum())
file_revue_llm = int(((df["decision"] == "verifier") & (df["decision_regles"] != "verifier")).sum())
hors_revue = ((df["decision"] == "autoriser") & (df["decision_regles"] != "autoriser")).sum() + \
             ((df["decision"] == "bloquer") & (df["decision_regles"] != "bloquer")).sum()
h3_soutenue = bool(ic_diff[1] < 0)

print(f"\nProtocole H3 — n = {n} transactions en zone grise (test)")
print(f"Coût LLM : {cout_llm:.1f} | coût règles : {cout_regles:.1f} | écart : {diff:+.1f}")
print(f"IC 95 % (blocs de {BLOC} steps, {nbloc} blocs, {B} tirages) sur coût(LLM)−coût(règles) : "
      f"[{ic_diff[0]:+.1f} ; {ic_diff[1]:+.1f}]")
print(f"H3 soutenue (borne haute < 0) : {'oui' if h3_soutenue else 'non'}")
print(f"Décisions absurdes : {int(df['absurde'].sum())}/{n} ({taux_abs:.1%}) | IC 95 % : "
      f"[{ic_abs[0]:.1%} ; {ic_abs[1]:.1%}]")
print(f"Divergences acceptées : {div_ok} | accord avec les règles : {accord:.1%}")
print(f"Réponses LLM valides : {valides}/{n} | replis : {replis} | tours moyens : {tours:.2f}")
print(f"Latence moyenne : {latence:.1f} s/tx | jetons moyens : {tokens_in:.0f} entrée / {tokens_out:.0f} sortie")
print(f"File de revue : {file_revue} entrées (règles : {file_revue_regles} ; ajoutées par le LLM : {file_revue_llm})"
      f" | coût revue : {file_revue * C_REV:.1f}")
print("\nTable croisée règles → LLM :\n" +
      pd.crosstab(df["decision_regles"].rename("règles"), df["decision"].rename("LLM")).to_string())

resume = {
    "n": n, "n_blocs": nbloc, "bloc_steps": BLOC, "tirages": B,
    "cout_llm": cout_llm, "cout_regles": cout_regles, "ecart_cout": diff,
    "ic95_ecart_cout": list(ic_diff), "h3_soutenue": h3_soutenue,
    "absurdes": int(df["absurde"].sum()), "taux_absurde": taux_abs,
    "ic95_taux_absurde": list(ic_abs),
    "divergences_acceptees": div_ok, "accord_regles": accord,
    "reponses_valides": valides, "replis": replis, "tours_moyens": tours,
    "latence_moyenne_s": latence, "jetons_entree_moyens": tokens_in, "jetons_sortie_moyens": tokens_out,
    "file_revue": file_revue, "file_revue_regles": file_revue_regles,
    "file_revue_ajoutees_llm": file_revue_llm, "cout_revue": file_revue * C_REV,
    "cout_llm_hors_revue": cout_llm - file_revue * C_REV,
    "cout_regles_hors_revue": cout_regles - file_revue_regles * C_REV,
}
Path("results").mkdir(exist_ok=True)
pd.DataFrame([resume]).to_csv("results/protocole_H3_resume.csv", index=False)
Path("results/protocole_H3_resume.json").write_text(json.dumps(resume, ensure_ascii=False, indent=2), encoding="utf-8")
print("\nécrit : results/protocole_H3_resume.csv et results/protocole_H3_resume.json")
