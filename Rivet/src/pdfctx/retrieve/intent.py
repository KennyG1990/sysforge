from __future__ import annotations


def intent_flags(query: str) -> dict[str, bool]:
    """Cheap, deterministic intent detection.

    This is used to steer both hit ranking and window/snippet ranking.
    """

    q = (query or "").lower()
    return {
        "limits": any(
            k in q
            for k in [
                "allowable",
                "limits",
                "limit",
                "damage",
                "maximum",
                "minimum",
                "min ",
                "max ",
                "must not",
                "not exceed",
                "acceptable",
                "unacceptable",
                "reduced by more than",
            ]
        ),
        "how_many": any(
            k in q
            for k in [
                "how many",
                "number of",
                "how much",
                "how much ",
                "stages are there",
            ]
        ),
        "tooling": any(
            k in q
            for k in [
                "tooling",
                "tools",
                "tool ",
                "fixture",
                "equipment",
                "special tool",
                "special tools",
            ]
        ),
        "repairs": any(
            k in q
            for k in [
                "repair",
                "repairs",
                "repairable",
                "rework",
                "blend out",
                "blend",
                "field repair",
                "field repairs",
                "on-wing",
            ]
        ),
        "definition": any(k in q for k in ["what is", "what's", "define"])
        or (" for" in q and "?" in q),
        "wash": "wash" in q,
        "stages": "stage" in q or "stages" in q,
    }
