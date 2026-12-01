"""ILLUSTRATIVE self-reliance index — NOT AN AGREED MEASURE.

=====================================================================
  THIS FORMULA IS A PLACEHOLDER INVENTED FOR THE DEMO.
  It has no standing with OPM, UNHCR, NDP IV or NIMES. Its only job is
  to move Mary Poni's household from 31 to 54 across two rounds in a
  way that is transparent and arithmetically checkable on screen.
  The real formula, its owner, and its relationship to the 18 NIMES
  indicators are OPEN QUESTIONS for the client.
=====================================================================

Every score is stamped with `index_formula_version` so that rounds computed
under different formulas are never silently compared, and so that every
historical round can be recomputed when the real formula arrives.
"""

from openg2p_fastapi_common.service import BaseService

FORMULA_VERSION = "placeholder-v0"

# Weights are round numbers on purpose: a demo audience must be able to add
# them up in their head and see that nothing is hidden.
WEIGHTS = {
    "food_source": {
        "ASSISTANCE_ONLY": 0,
        "OWN_PRODUCTION_PLUS_ASSISTANCE": 20,
        "MARKET_INCOME": 30,
    },
    "has_income_source": 25,
    "children_in_school_each": 5,   # capped at 4 children = 20
    "savings_group_member": 15,
    "base": 6,
}
MAX_SCHOOL_CHILDREN = 4


class SelfRelianceScoreService(BaseService):
    """Computes the placeholder index. Range 0-100."""

    formula_version: str = FORMULA_VERSION

    def compute(
        self,
        main_food_source: str | None,
        has_income_source: bool | None,
        children_in_school: int | None,
        savings_group_member: bool | None,
    ) -> int:
        score = WEIGHTS["base"]
        score += WEIGHTS["food_source"].get(main_food_source or "", 0)
        if has_income_source:
            score += WEIGHTS["has_income_source"]
        score += min(children_in_school or 0, MAX_SCHOOL_CHILDREN) * WEIGHTS[
            "children_in_school_each"
        ]
        if savings_group_member:
            score += WEIGHTS["savings_group_member"]
        return max(0, min(100, score))

    def explain(self, **kwargs) -> dict:
        """Returns the working, so the demo can show HOW the number was reached
        rather than asserting it."""
        return {
            "formula_version": self.formula_version,
            "disclaimer": "ILLUSTRATIVE PLACEHOLDER — not an agreed OPM measure.",
            "weights": WEIGHTS,
            "score": self.compute(**kwargs),
        }
