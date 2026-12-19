"""Contrôles déterministes sur les réponses finales de l'arbitre LLM.

Deux niveaux :
- `verifier_coherence` (strict) : la décision doit être exactement celle des règles.
- `controler_decision` (assoupli, protocole H3) : une décision qui s'écarte des règles est acceptée
  si son coût espéré ne dépasse pas celui des règles de plus d'une revue (`c_rev`), et si elle ne
  contredit pas le sens des seuils ; sinon elle est « absurde » et refusée.
"""
DECISIONS = {"autoriser", "verifier", "bloquer"}
C_FN, C_FP, C_REV = 20.0, 1.0, 0.5


def verifier_coherence(decision, p_arbitre, seuils):
    """Retourne None si la décision respecte les seuils, sinon un message explicatif.

    La politique de référence de l'arbitre est déterministe : p < seuil_bas
    autorise, p >= seuil_haut bloque, et les valeurs intermédiaires sont vérifiées.
    """
    if decision not in DECISIONS:
        return f"Décision inconnue : {decision!r}."
    try:
        p = float(p_arbitre)
        bas, haut = float(seuils["seuil_bas"]), float(seuils["seuil_haut"])
    except (TypeError, ValueError, KeyError):
        return "Probabilité ou seuils absents ou non numériques."
    if not 0.0 <= p <= 1.0:
        return f"p_arbitre doit être compris entre 0 et 1 (reçu {p!r})."
    if not 0.0 <= bas < haut <= 1.0:
        return "Les seuils doivent vérifier 0 <= seuil_bas < seuil_haut <= 1."
    attendue = "autoriser" if p < bas else ("bloquer" if p >= haut else "verifier")
    if decision != attendue:
        return (f"Décision incohérente : p_arbitre={p:.3f} implique « {attendue} » "
                f"avec les seuils {bas:.3f} et {haut:.3f}, mais le LLM propose « {decision} ». "
                f"Réponds à nouveau en respectant cette politique.")
    return None


def cout_espere(decision, p, c_FN=C_FN, c_FP=C_FP, c_rev=C_REV):
    """Coût espéré d'une décision pour une probabilité de fraude p."""
    if decision == "autoriser":
        return p * c_FN
    if decision == "verifier":
        return c_rev
    if decision == "bloquer":
        return (1.0 - p) * c_FP
    raise ValueError(f"Décision inconnue : {decision!r}")


def controler_decision(decision, p_arbitre, seuils):
    """Contrôle assoupli (protocole H3). Retourne (erreur_ou_None, ecart_regles, absurde).

    ecart_regles = coût espéré(LLM) − coût espéré(règles), jamais négatif.
    Une décision est absurde si l'écart dépasse c_rev (marge d'une revue) ou si elle
    contredit le sens des seuils (autoriser avec p >= seuil_haut, bloquer avec p < seuil_bas).
    Si elle est absurde, `erreur` contient le message à renvoyer au LLM.
    """
    if decision not in DECISIONS:
        return f"Décision inconnue : {decision!r}.", 0.0, True
    try:
        p = float(p_arbitre)
        bas, haut = float(seuils["seuil_bas"]), float(seuils["seuil_haut"])
        c_FN = float(seuils.get("c_FN", C_FN))
        c_FP = float(seuils.get("c_FP", C_FP))
        c_rev = float(seuils.get("c_rev", C_REV))
    except (TypeError, ValueError, KeyError):
        return "Probabilité ou seuils absents ou non numériques.", 0.0, True
    if not 0.0 <= p <= 1.0:
        return f"p_arbitre doit être compris entre 0 et 1 (reçu {p!r}).", 0.0, True
    if not 0.0 <= bas < haut <= 1.0:
        return "Les seuils doivent vérifier 0 <= seuil_bas < seuil_haut <= 1.", 0.0, True
    attendue = "autoriser" if p < bas else ("bloquer" if p >= haut else "verifier")
    ecart = max(0.0, cout_espere(decision, p, c_FN, c_FP, c_rev)
                - cout_espere(attendue, p, c_FN, c_FP, c_rev))
    absurde = (ecart > c_rev + 1e-9
               or (decision == "autoriser" and p >= haut)
               or (decision == "bloquer" and p < bas))
    if absurde:
        return (f"Décision absurde : avec p_arbitre={p:.3f}, la politique attend « {attendue} » "
                f"(seuils {bas:.3f} et {haut:.3f}) ; « {decision} » coûte {ecart:.2f} de plus, "
                f"au-delà de la marge {c_rev:.2f}. Réponds à nouveau en respectant les coûts."), ecart, True
    return None, ecart, False
