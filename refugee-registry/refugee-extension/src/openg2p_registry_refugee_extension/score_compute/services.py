"""Score implementations loaded by the Gen 2 Registry worker."""

import math

from openg2p_registry_core.interfaces.g2p_score_compute_interface import G2PScoreComputeInterface


class G2PScoreComputeServicePmtPocV1(G2PScoreComputeInterface):
    """Apply Registry lookup points and weights to one survey snapshot."""

    async def compute_score(
        self,
        link_internal_record_id: str,
        contributing_attribute_config: list[dict],
        contributing_attribute_values: dict,
    ) -> float:
        if not contributing_attribute_config:
            raise ValueError("PMT score has no configured contributing attributes")

        contributions = []
        for attribute in contributing_attribute_config:
            name = attribute["attribute_name"]
            value = contributing_attribute_values.get(name)
            if value is None or value == "":
                raise ValueError(f"Missing PMT answer: {name}")
            if attribute["attribute_computation_required"]:
                key = str(value).lower() if isinstance(value, bool) else str(value)
                lookup = attribute["attribute_computation_value"]
                if key not in lookup:
                    raise ValueError(f"Unmapped PMT answer for {name}: {key}")
                value = lookup[key]
            contribution = float(value) * float(attribute["attribute_weightage"])
            if not math.isfinite(contribution):
                raise ValueError(f"Invalid PMT contribution for {name}")
            contributions.append(contribution)
        return round(math.fsum(contributions), 4)
