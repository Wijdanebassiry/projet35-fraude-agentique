"""Contrôles déterministes sur les réponses finales de l'arbitre LLM."""

DECISIONS = {"autoriser", "verifier", "bloquer"}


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
