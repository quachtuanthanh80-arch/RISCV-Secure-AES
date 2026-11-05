"""
Functional Coverage Model for Secure MAC using cocotb-coverage.
Associates coverpoints with corner case bins and exports summary metrics.
"""

from typing import Any, Dict
from cocotb_coverage.coverage import CoverCross, CoverPoint, coverage_db


def _in_bin_range(val, b):
    if isinstance(b, tuple):
        return b[0] <= val <= b[1]
    return val == b


class MacCoverage:
    """Collects and reports functional coverage for MAC transactions."""

    def __init__(self):
        self.total_samples = 0

    @CoverPoint(
        "uvm_mac.operand_a",
        xf=lambda item: item.a,
        bins=[-128, (-127, -1), 0, (1, 126), 127],
        bins_labels=["INT8_MIN", "Negative", "Zero", "Positive", "INT8_MAX"],
        rel=_in_bin_range,
    )
    @CoverPoint(
        "uvm_mac.operand_b",
        xf=lambda item: item.b,
        bins=[-128, (-127, -1), 0, (1, 126), 127],
        bins_labels=["INT8_MIN", "Negative", "Zero", "Positive", "INT8_MAX"],
        rel=_in_bin_range,
    )
    @CoverPoint(
        "uvm_mac.residue_a",
        xf=lambda item: (item.a % 3 + 3) % 3,
        bins=[0, 1, 2],
        bins_labels=["Residue_0", "Residue_1", "Residue_2"],
    )
    @CoverPoint(
        "uvm_mac.residue_b",
        xf=lambda item: (item.b % 3 + 3) % 3,
        bins=[0, 1, 2],
        bins_labels=["Residue_0", "Residue_1", "Residue_2"],
    )
    @CoverPoint(
        "uvm_mac.residue_c",
        xf=lambda item: (item.c % 3 + 3) % 3,
        bins=[0, 1, 2],
        bins_labels=["Residue_0", "Residue_1", "Residue_2"],
    )
    @CoverPoint(
        "uvm_mac.fault_detected",
        xf=lambda item: int(item.fault_detected),
        bins=[0, 1],
        bins_labels=["nominal", "fault_detected"],
    )
    @CoverPoint(
        "uvm_mac.rollback",
        xf=lambda item: int(item.rollback),
        bins=[0, 1],
        bins_labels=["normal_commit", "rollback_active"],
    )
    @CoverCross(
        "uvm_mac.cross_residue_ab",
        items=["uvm_mac.residue_a", "uvm_mac.residue_b"],
    )
    def sample(self, item):
        self.total_samples += 1

    def get_summary(self) -> Dict[str, Any]:
        """Extracts coverage statistics from coverage_db."""
        summary = {
            "total_samples": self.total_samples,
            "coverpoints": {},
            "overall_coverage": 0.0
        }
        total_pct = 0.0
        count = 0
        for key, item in coverage_db.items():
            if key.startswith("uvm_mac."):
                pct = round(item.cover_percentage, 2)
                summary["coverpoints"][key] = {
                    "covered": item.coverage,
                    "size": item.size,
                    "percentage": pct
                }
                total_pct += pct
                count += 1
        if count > 0:
            summary["overall_coverage"] = round(total_pct / count, 2)
        return summary
