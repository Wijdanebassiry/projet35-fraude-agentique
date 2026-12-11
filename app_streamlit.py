"""Tableau de bord Streamlit : détection de fraude transactionnelle multi-signaux (membre B).
Lit les résultats déjà calculés (data/ et results/). Les labels (isFraud) ne sont affichés qu'en « mode évaluation ».

Lancer depuis la racine du projet :  python -m streamlit run app_streamlit.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Détection de fraude multi-signaux", layout="wide")

ROOT = Path(__file__).resolve().parent
if not (ROOT / "data").exists():
    ROOT = Path.cwd()
D, R = ROOT / "data", ROOT / "results"
ZN = {"autoriser": "Autoriser", "zone_grise": "Zone grise", "bloquer": "Bloquer"}
CR = {"0,25": "coût (c_revue=0.25)", "0,5": "coût (c_revue=0.5)", "1,0": "coût (c_revue=1.0)"}


def fmt(n):
    return f"{int(round(n)):,}".replace(",", " ")


@st.cache_data(show_spinner="Chargement des résultats…")
def charger():
    S = json.load(open(D / "seuils.json"))
    risque = pd.read_parquet(D / "risque_calibre.parquet")
    test = risque[risque["split"] == "test"].set_index("transaction_id")
    regles = pd.read_parquet(D / "decisions_arbitre.parquet").set_index("transaction_id")
    llm = pd.read_parquet(D / "decisions_llm.parquet").set_index("transaction_id")
    ids = [int(i) for i in regles.index]
    try:
        inf = pd.read_parquet(D / "paysim_split.parquet", columns=["transaction_id", "step", "type", "amount"],
                              filters=[("transaction_id", "in", ids)]).set_index("transaction_id")
    except Exception:
        inf = pd.DataFrame(index=pd.Index(ids, name="transaction_id"), columns=["step", "type", "amount"])
    al = (regles.drop(columns=["risque", "isFraud"], errors="ignore")
          .join(test[["risque", "raisons", "isFraud"]])
          .join(inf)
          .join(llm[["decision", "justification"]].rename(columns={"decision": "llm_decision", "justification": "llm_justification"})))
    al = al.sort_values(["p_arbitre", "risque"], ascending=False)
    return (S, al, pd.read_csv(R / "zones.csv"), pd.read_csv(R / "cout_global.csv"),
            pd.read_csv(R / "ablation_meme_protocole.csv"), pd.read_csv(R / "llm_analyse.csv"))


try:
    S, al, zones, cg, abl, la = charger()
except Exception as e:
    st.error(f"Impossible de charger les résultats : {e}")
    st.info("Lance le script depuis la racine du projet, après `git lfs pull`, et vérifie que les scripts 80, 90, 95 et 100 ont tourné.")
    st.stop()

# ---------------------------------------------------------------- en-tête et indicateurs
st.title("Détection de fraude transactionnelle workflow à faible autonomie")
st.caption("Projet 35 · PaySim · système workflow à faible autonomie (membre B) · résultats sur le jeu de test")

zt = zones[zones["split"] == "test"].set_index("zone")
zv = zones[zones["split"] == "val"].set_index("zone")
n_test = int(zt["n"].sum())
rv = cg[cg["politique"].str.contains("vérifier")].iloc[0]
rb = cg[cg["politique"].str.contains("bloquer")].iloc[0]
ra = cg[cg["politique"].str.contains("arbitre")].iloc[0]
c05 = CR["0,5"]
gain = rv[c05] - ra[c05]
fa = int(rv["fraudes autorisées à tort"])

k = st.columns(5)
k[0].metric("Transactions du test", fmt(n_test))
k[1].metric("En zone grise", fmt(zt.loc["zone_grise", "n"]), f"{100 * zt.loc['zone_grise', 'n'] / n_test:.1f} % du test".replace(".", ","), delta_color="off")
k[2].metric("Coût global de l'arbitre", fmt(ra[c05]), "revue à 0,5", delta_color="off")
k[3].metric("Gain sur « tout vérifier »", f"{fmt(gain)} ({100 * gain / rv[c05]:.1f} %)".replace(".", ","))
k[4].metric("Fraudes autorisées en zone claire", fmt(fa), f"coût {fmt(S['c_FN'] * fa)}", delta_color="off")

t1, t2, t3, t4, t5 = st.tabs(["Vue d'ensemble", "Alertes et décisions", "Coûts", "Essai du LLM", "Apport du graphe"])

# ---------------------------------------------------------------- vue d'ensemble
with t1:
    st.subheader("Le système")
    st.graphviz_chart("""
    digraph G {
      rankdir=LR; node [shape=box, style="rounded"];
      T [label="Transaction"];
      A [label="Analyste comportemental\\n(membre A)"];
      B [label="Détecteur de graphe\\n(membre B)"];
      E [label="Évaluateur de risque\\n(risque calibré)"];
      Z [label="Zone claire\\n(décision par seuils)"];
      R [label="Arbitre en zone grise\\n(règles, outils, LLM)"];
      J [label="Journal des décisions"];
      T -> A; T -> B; A -> E; B -> E; E -> Z [label="hors zone grise"]; E -> R [label="zone grise"]; Z -> J; R -> J;
    }""")
    st.caption("Décisions possibles : autoriser, vérifier (revue humaine) ou bloquer. Si la réponse du LLM est invalide, l'arbitre se replie sur ses règles.")
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Zones du test")
        z = zt.reset_index()[["zone", "n", "fraudes"]].copy()
        z["zone"] = z["zone"].map(ZN)
        z["part des transactions (%)"] = (100 * z["n"] / n_test).round(1)
        z["taux de fraude (%)"] = (100 * z["fraudes"] / z["n"]).round(2)
        st.dataframe(z, hide_index=True)
        st.caption(f"Seuils : autoriser si risque < {S['seuil_bas']}, bloquer s'il est ≥ {S['seuil_haut']}. L'arbitre ne travaille que sur la zone grise.".replace(".", ","))
    with c2:
        st.subheader("La dérive : taux de fraude par zone (%)")
        dr = pd.DataFrame({"validation": 100 * zv["fraudes"] / zv["n"], "test": 100 * zt["fraudes"] / zt["n"]}).round(2)
        dr.index = [ZN[i] for i in dr.index]
        st.dataframe(dr)
        a, b = dr.loc["Autoriser"], dr.loc["Zone grise"]
        st.info(f"En zone « autoriser », la fraude passe de {a['validation']} % à {a['test']} % ; en zone grise, de {b['validation']} % à {b['test']} %. "
                "Les seuils et les règles, calés sur la validation, tiennent mal sous dérive : c'est la cause principale du coût.".replace(".", ","))

# ---------------------------------------------------------------- alertes
with t2:
    st.subheader("Alertes de la zone grise")
    f1, f2, f3, f4 = st.columns([2, 2, 2, 3])
    dec = f1.radio("Décision", ["toutes", "bloquer", "verifier"], horizontal=True)
    tri = f2.selectbox("Tri", ["probabilité de l'arbitre", "risque calibré", "montant"])
    q = f3.text_input("Identifiant contient")
    ev = f4.checkbox("Mode évaluation (afficher la vérité terrain)")
    v = al.copy()
    if dec != "toutes":
        v = v[v["decision"] == dec]
    if q.strip():
        v = v[v.index.astype(str).str.contains(q.strip(), regex=False)]
    cle = {"probabilité de l'arbitre": "p_arbitre", "risque calibré": "risque", "montant": "amount"}[tri]
    v = v.sort_values(cle, ascending=False, kind="stable")
    cols = ["type", "amount", "risque", "p_arbitre", "decision"] + (["isFraud"] if ev else [])
    aff = v[cols].head(200).rename(columns={"amount": "montant", "p_arbitre": "p arbitre", "decision": "décision", "isFraud": "fraude réelle"})
    st.caption(f"{len(aff)} lignes affichées sur {fmt(len(v))}.")
    st.dataframe(aff)

    if len(v):
        choix = st.selectbox("Détail d'une décision : choisir une transaction", list(v.index[:300]))
        t = al.loc[choix]
        st.markdown(f"#### Transaction {choix}")
        d1_, d2_ = st.columns(2)
        with d1_:
            if pd.notna(t.get("amount")):
                st.write(f"**Transaction** : {t['type']}, montant {fmt(float(t['amount']))}, step {int(t['step'])}")
            st.write(f"**Risque calibré (membre A)** : {t['risque']:.3f}".replace(".", ","))
            st.write(f"**Raisons principales** : {t['raisons']}")
        with d2_:
            st.write(f"**Arbitre à règles** : probabilité {t['p_arbitre']:.2f} → **{t['decision']}**".replace(".", ","))
            st.write(f"**Justification** : {t['justification']}")
            if pd.notna(t.get("llm_decision")):
                st.write(f"**LLM (qwen2.5:3b, essai sur 100 transactions)** : {t['llm_decision']} — {t['llm_justification']}")
        if ev:
            st.warning("Vérité terrain (jamais utilisée pour décider) : " + ("FRAUDE" if t["isFraud"] == 1 else "légitime"))
    st.caption("Les labels ne servent qu'à évaluer le système : il ne les lit jamais pour décider.")

# ---------------------------------------------------------------- coûts
with t3:
    st.subheader("Coût global sur le test, selon le coût d'une revue humaine")
    cr = st.radio("Coût d'une revue humaine", list(CR), index=1, horizontal=True, key="cout_revue_rapport")
    st.caption("Le chiffre principal du rapport (7 535) correspond à une revue à 0,5. Le sélecteur ci-dessus met à jour les coûts pour les autres hypothèses.")
    col = CR[cr]
    clair = S["c_FN"] * fa + S["c_FP"] * int(rv["légitimes bloquées"])
    lignes = [("Tout vérifier", rv), ("Tout bloquer", rb), ("Arbitre à règles", ra)]
    try:
        import matplotlib.pyplot as plt
<<<<<<< Updated upstream
        fig, ax = plt.subplots(figsize=(8, 3))
        fig.patch.set_alpha(0)
        ax.set_facecolor("none")
=======
        fond = "#171717"
        fig, ax = plt.subplots(figsize=(8, 3), facecolor=fond)
        ax.set_facecolor(fond)
>>>>>>> Stashed changes
        noms = [n for n, _ in lignes]
        tot = np.array([float(r[col]) for _, r in lignes])
        ax.barh(noms, [clair] * 3, color="#66665f", label="zones claires (seuils)")
        ax.barh(noms, tot - clair, left=[clair] * 3, color="#6488ff", label="zone grise (arbitre)")
        for i, val in enumerate(tot):
            ax.text(val + 80, i, fmt(val), va="center", color="#f2f2f2")
        ax.set_xlim(0, tot.max() * 1.16)
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=2, frameon=False,
                  labelcolor="#e5e5e5")
        ax.set_title(f"Coût global (revue à {cr})", color="#f2f2f2")
        ax.tick_params(colors="#e5e5e5")
        ax.grid(axis="x", color="#444444", linewidth=0.7, alpha=0.7)
        ax.set_axisbelow(True)
        for spine in ax.spines.values():
            spine.set_color("#555555")
        fig.tight_layout()
<<<<<<< Updated upstream
        gris = "#8a8a85"
        for t in [ax.title, ax.xaxis.label, ax.yaxis.label] + ax.get_xticklabels() + ax.get_yticklabels() + ax.texts:
            t.set_color(gris)
        for s in ax.spines.values():
            s.set_color(gris)
        ax.tick_params(colors=gris)
        for t in ax.get_legend().get_texts():
            t.set_color(gris)
        st.pyplot(fig)
=======
        st.pyplot(fig, use_container_width=True)
>>>>>>> Stashed changes
    except Exception as e:
        st.caption(f"Graphique indisponible : {e}")
    tab = pd.DataFrame([{"Politique sur la zone grise": n, "Autorisées": int(r["autorisées"]), "Vérifiées": int(r["vérifiées"]),
                         "Bloquées": int(r["bloquées"]), "Fraudes autorisées à tort": int(r["fraudes autorisées à tort"]),
                         "Légitimes bloquées": int(r["légitimes bloquées"]), "Coût global": float(r[col])} for n, r in lignes])
    st.dataframe(tab, hide_index=True)
    g = rv[col] - ra[col]
    msg = (f"Coût = {S['c_FN']} × fraudes autorisées à tort + {S['c_FP']} × légitimes bloquées + coût de revue × revues. "
           f"L'arbitre gagne {fmt(g)} ({100 * g / rv[col]:.1f} %) sur « tout vérifier » : il n'autorise rien en zone grise et bloque "
           f"directement quelques transactions très risquées. L'essentiel du coût vient des {fa} fraudes autorisées en zone claire "
           f"(coût {fmt(S['c_FN'] * fa)}), qu'aucun arbitre ne peut rattraper.").replace(".", ",")
    best = min(lignes, key=lambda x: float(x[1][col]))
    if best[0] != "Arbitre à règles":
        msg += f" Attention : avec ce coût de revue, « {best[0].lower()} » est moins cher que l'arbitre ({fmt(best[1][col])})."
    st.info(msg)

# ---------------------------------------------------------------- LLM
with t4:
    st.subheader("Le vrai LLM (qwen2.5:3b via Ollama), essai exploratoire")
    st.caption("100 transactions de la zone grise, avec puis sans la décision suggérée par les règles, un seul run par condition, calcul sur CPU.")
    noms = {"n": "Transactions", "fraudes": "Fraudes dans l'échantillon", "appels_llm": "Appels du LLM",
            "reponses_valides": "Réponses valides", "replis": "Replis sur les règles", "accord_avec_regles": "Accord avec les règles",
            "cout_workflow_LLM": "Coût du LLM", "cout_règles_seules": "Coût des règles seules",
            "cout_tout_vérifier": "Coût « tout vérifier »", "cout_tout_bloquer": "Coût « tout bloquer »"}
    m = la.set_index("nom")[[c for c in noms if c in la.columns]].T
    m.index = [noms[i] for i in m.index]
    m.columns = ["Sans la décision suggérée" if "sans" in c else "Avec la décision suggérée" for c in m.columns]
    st.dataframe(m.astype(str))
    dif = al[al["llm_decision"].notna() & (al["llm_decision"] != al["decision"])]
    st.info(f"Le LLM répond « vérifier » pour 100 % des transactions, avec ou sans la décision suggérée : il égale « tout vérifier » et ne bat pas "
            f"les règles. Il diffère des règles sur {len(dif)} transaction(s), qu'il envoie en revue au lieu de les bloquer. Latence : environ 21 s par "
            "transaction sur CPU, soit environ 21 h pour toute la zone grise. Ses justifications ne s'appuient pas sur les coûts. Un seul modèle de "
            "3 milliards de paramètres, un seul prompt : résultat exploratoire, à ne pas généraliser. Son intérêt possible est l'explication en "
            "langage naturel, pas la décision.")

# ---------------------------------------------------------------- graphe
with t5:
    st.subheader("Ablation à protocole identique : PR-AUC sur le test")
    st.dataframe(abl, hide_index=True)
<<<<<<< Updated upstream
    import altair as alt
    st.altair_chart(
        alt.Chart(abl).mark_bar().encode(
            y=alt.Y("modèle:N", sort="-x", title=None, axis=alt.Axis(labelLimit=320)),
            x=alt.X("test PR-AUC:Q", title="PR-AUC sur le test"),
            tooltip=["modèle", "test PR-AUC"],
        ),
        use_container_width=True,
    )
=======
    noms_courts = {
        "comportement seul": "Comportement seul",
        "comportement seul, sans l'heure": "Comportement sans heure",
        "graphe seul (11 colonnes)": "Graphe seul",
        "comportement + score_graphe": "Comportement + score graphe",
        "fusion : comportement + graphe": "Fusion complète",
        "fusion sans colonnes dest_known_fraud_*": "Fusion sans fraude connue",
        "fusion sans l'heure": "Fusion sans heure",
    }
    valeurs = abl["test PR-AUC"].to_numpy(dtype=float)
    ordre = np.argsort(valeurs)[::-1]
    etiquettes = [noms_courts.get(abl.iloc[i]["modèle"], abl.iloc[i]["modèle"]) for i in ordre]
    valeurs = valeurs[ordre]
    fond = "#171717"
    fig, ax = plt.subplots(figsize=(9, 4), facecolor=fond)
    ax.set_facecolor(fond)
    ax.barh(etiquettes, valeurs, color="#80c4ff")
    ax.invert_yaxis()
    ax.set_xlim(0, max(valeurs) * 1.18)
    for i, valeur in enumerate(valeurs):
        ax.text(valeur + 0.008, i, f"{valeur:.3f}".replace(".", ","),
                va="center", color="#f2f2f2")
    ax.set_xlabel("PR-AUC sur le test", color="#e5e5e5")
    ax.tick_params(colors="#e5e5e5")
    ax.grid(axis="x", color="#444444", linewidth=0.7, alpha=0.7)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_color("#555555")
    fig.tight_layout()
    st.pyplot(fig, use_container_width=True)
>>>>>>> Stashed changes
    st.info("Pris seul, le graphe est faible ; combiné au comportement il améliore la détection, mais ce gain vient de comptages liés à "
            "l'ancienneté des comptes, pas d'un effet de réseau : le graphe de PaySim est un ensemble d'étoiles (PageRank équivaut au degré "
            "entrant, Louvain redonne les composantes connexes).")

st.caption("PaySim est un jeu simulé : l'heure du jour et les soldes rendent la fraude plus facile à détecter · le coût d'une revue humaine (0,5) est une hypothèse du projet.")
