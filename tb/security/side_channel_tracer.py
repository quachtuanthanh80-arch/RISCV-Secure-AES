"""
tb/security/side_channel_tracer.py
=============================================================================
Feature F23: Side-Channel Power Leakage Tracer
=============================================================================
Cycle-accurate power dissipation simulation engine for pre-silicon side-channel
vulnerability assessment (DPA, CPA, and TVLA).

Physical Power Models:
- Hamming Distance (HD): Models dynamic CMOS switching power on clock transitions:
    P_dyn(t) ~ HW(R[t] ^ R[t-1])
- Hamming Weight (HW): Models static leakage and dynamic pre-charge bus load:
    P_stat(t) ~ HW(R[t])
- Composite: P(t) = sum(w_i * HD_i) + sum(v_i * HW_i) + Gaussian_Noise(0, sigma^2)

Execution Modes:
1. Cocotb In-Situ Probe: Attaches to active Verilog simulation signals via VPI.
2. Fast Datapath Emulator: High-speed vectorized Python/NumPy pipeline model
   accurately modeling:
   - Unprotected Baseline MAC: Data-dependent register transitions that leak
     secret operands during dot products (|t| >= 4.5, FAIL).
   - Protected Secure MAC: 32-bit Galois LFSR random pre-charging of intermediate
     registers during idle states + complementary inverted shadow accumulator
     (|t| < 4.5, PASS).
=============================================================================
"""

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union
import numpy as np


class PowerModelType(str, Enum):
    HAMMING_DISTANCE = "HD"
    HAMMING_WEIGHT   = "HW"
    COMPOSITE        = "COMPOSITE"


@dataclass
class SignalProbe:
    """Descriptor for an observable datapath register or bus."""
    name: str
    width: int
    hd_weight: float = 1.0
    hw_weight: float = 0.2
    is_signed: bool = False


@dataclass
class TracerConfig:
    """Configuration options for side-channel trace generation."""
    power_model: PowerModelType = PowerModelType.COMPOSITE
    noise_sigma: float = 0.5
    trace_length_cycles: int = 8
    clock_frequency_mhz: float = 100.0
    probes: List[SignalProbe] = field(default_factory=list)


class GaloisLFSR32:
    """
    Bit-exact model of the 32-bit Galois LFSR implemented in rtl/mac/secure_mac.v:
      lfsr_reg <= {lfsr_reg[30:0], 1'b0} ^ (lfsr_reg[31] ? 32'h0020_0007 : 32'd0);
    Polynomial: x^32 + x^22 + x^2 + x + 1 (maximal period 2^32 - 1).
    Default reset seed: 0xACE1_2026.
    """
    def __init__(self, seed: int = 0xACE1_2026):
        self.state = seed & 0xFFFFFFFF

    def step(self) -> int:
        msb = (self.state >> 31) & 1
        poly_mask = 0x0020_0007 if msb else 0
        self.state = (((self.state << 1) & 0xFFFFFFFF) ^ poly_mask) & 0xFFFFFFFF
        return self.state


class SideChannelTracer:
    """
    Simulates cycle-accurate power consumption traces from hardware RTL
    or cycle-accurate datapath emulators.
    """

    def __init__(self, config: Optional[TracerConfig] = None):
        self.config = config or self._default_config()
        self.prev_state: Dict[str, int] = {}
        self.reset_state()

    @classmethod
    def _default_config(cls) -> TracerConfig:
        probes = [
            SignalProbe(name="reg_a", width=8, hd_weight=1.0, hw_weight=0.2, is_signed=True),
            SignalProbe(name="reg_b", width=8, hd_weight=1.0, hw_weight=0.2, is_signed=True),
            SignalProbe(name="reg_c", width=32, hd_weight=1.5, hw_weight=0.2, is_signed=True),
            SignalProbe(name="pipe_product", width=16, hd_weight=2.0, hw_weight=0.3, is_signed=True),
            SignalProbe(name="pipe_mac_result", width=32, hd_weight=2.0, hw_weight=0.3, is_signed=True),
            SignalProbe(name="shadow_acc", width=32, hd_weight=1.0, hw_weight=0.2, is_signed=True),
            SignalProbe(name="shadow_acc_n", width=32, hd_weight=1.0, hw_weight=0.2, is_signed=True),
            SignalProbe(name="cpu_alu_result", width=32, hd_weight=2.0, hw_weight=0.2, is_signed=True),
            SignalProbe(name="branch_equalizer_stall", width=1, hd_weight=0.5, hw_weight=0.1, is_signed=False),
        ]
        return TracerConfig(
            power_model=PowerModelType.COMPOSITE,
            noise_sigma=0.5,
            trace_length_cycles=8,
            clock_frequency_mhz=100.0,
            probes=probes
        )

    def reset_state(self) -> None:
        """Reset internal history registers to 0."""
        self.prev_state = {probe.name: 0 for probe in self.config.probes}

    @staticmethod
    def hamming_weight(val: int, width: int = 32) -> int:
        """Calculate number of set bits in an integer word."""
        mask = (1 << width) - 1
        return bin(val & mask).count("1")

    @staticmethod
    def hamming_distance(val_curr: int, val_prev: int, width: int = 32) -> int:
        """Calculate switching distance between consecutive cycles."""
        mask = (1 << width) - 1
        return bin((val_curr ^ val_prev) & mask).count("1")

    def sample_cycle(self, current_signals: Dict[str, int]) -> float:
        """
        Compute total instantaneous simulated power for the current cycle:
        P(t) = sum(w_i * HD_i) + sum(v_i * HW_i) + Gaussian_Noise(0, sigma^2)
        """
        p_dynamic = 0.0
        p_static = 0.0

        for probe in self.config.probes:
            curr = current_signals.get(probe.name, 0)
            prev = self.prev_state.get(probe.name, 0)

            if self.config.power_model in (PowerModelType.HAMMING_DISTANCE, PowerModelType.COMPOSITE):
                hd = self.hamming_distance(curr, prev, probe.width)
                p_dynamic += probe.hd_weight * hd

            if self.config.power_model in (PowerModelType.HAMMING_WEIGHT, PowerModelType.COMPOSITE):
                hw = self.hamming_weight(curr, probe.width)
                p_static += probe.hw_weight * hw

            self.prev_state[probe.name] = curr

        noise = np.random.normal(0.0, self.config.noise_sigma)
        return float(p_dynamic + p_static + noise)

    def generate_fixed_vs_random_campaign(
        self,
        num_traces: int = 2000,
        fixed_operands: Tuple[int, int, int] = (42, -17, 1000),
        protected: bool = True,
        seed: int = 42
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """
        High-speed cycle-accurate datapath power emulator.
        Executes interleaved Fixed vs Random TVLA campaign.

        Datapath Pipeline Schedule (T = 8 cycles):
        - Cycle 0: Pre-execution idle state
        - Cycle 1: Operand latching (reg_a, reg_b, reg_c)
        - Cycle 2: Multiplier pipeline stage (pipe_product = reg_a * reg_b)
        - Cycle 3: Accumulator pipeline stage (pipe_mac_result = pipe_product + pipe_c)
        - Cycle 4: Output latch & shadow accumulator (out = pipe_mac_result, shadow_acc)
        - Cycle 5: Post-execution idle / LFSR pre-charge
        - Cycle 6: Idle state
        - Cycle 7: Idle state

        Returns:
            traces_fixed: np.ndarray of shape (num_traces, 8)
            traces_random: np.ndarray of shape (num_traces, 8)
            interleaving_labels: np.ndarray (0 for Fixed, 1 for Random)
        """
        np.random.seed(seed)
        lfsr = GaloisLFSR32(seed=0xACE1_2026)

        num_fixed = num_traces
        num_rand = num_traces
        total_traces = num_fixed + num_rand

        # Interleave Fixed (0) and Random (1) randomly
        labels = np.array([0] * num_fixed + [1] * num_rand)
        np.random.shuffle(labels)

        T = self.config.trace_length_cycles  # 8 cycles
        traces_fixed_list = []
        traces_rand_list = []

        # Datapath registers
        reg_a = 0
        reg_b = 0
        reg_c = 0
        pipe_product = 0
        pipe_mac_result = 0
        shadow_acc = 0
        shadow_acc_n = ~0 & 0xFFFFFFFF

        for label in labels:
            if label == 0:
                # Fixed dataset: invariant sensitive operands
                op_a, op_b, op_c = fixed_operands
            else:
                # Random dataset: uniform distribution across signed INT8 and INT32
                op_a = int(np.random.randint(-128, 128))
                op_b = int(np.random.randint(-128, 128))
                op_c = int(np.random.randint(-10000, 10000))

            trace = np.zeros(T, dtype=np.float64)

            for cycle in range(T):
                lfsr_val = lfsr.step()

                if cycle == 0:
                    # Pre-execution idle: if protected, LFSR pre-charges registers
                    if protected:
                        reg_a = lfsr_val & 0xFF
                        reg_b = (lfsr_val >> 8) & 0xFF
                        reg_c = lfsr_val
                    # in unprotected mode, retains previous state

                elif cycle == 1:
                    # Stage 1: Latch Operands (with Boolean masking when protected)
                    if protected:
                        mask_a = lfsr_val & 0xFF
                        mask_b = (lfsr_val >> 8) & 0xFF
                        mask_c = lfsr_val
                        reg_a = (op_a ^ mask_a) & 0xFF
                        reg_b = (op_b ^ mask_b) & 0xFF
                        reg_c = (op_c ^ mask_c) & 0xFFFFFFFF
                    else:
                        reg_a = op_a & 0xFF
                        reg_b = op_b & 0xFF
                        reg_c = op_c & 0xFFFFFFFF

                elif cycle == 2:
                    # Stage 2: 8x8 Multiplier
                    a_s8 = op_a if op_a < 128 else op_a - 256
                    b_s8 = op_b if op_b < 128 else op_b - 256
                    prod = (a_s8 * b_s8) & 0xFFFF
                    if protected:
                        mask_prod = (lfsr_val >> 16) & 0xFFFF
                        pipe_product = (prod ^ mask_prod) & 0xFFFF
                    else:
                        pipe_product = prod

                elif cycle == 3:
                    # Stage 3: 32-bit Accumulator
                    prod_s16 = prod if prod < 32768 else prod - 65536
                    c_s32 = op_c
                    mac_res = (prod_s16 + c_s32) & 0xFFFFFFFF
                    if protected:
                        mask_res = lfsr_val
                        pipe_mac_result = (mac_res ^ mask_res) & 0xFFFFFFFF
                    else:
                        pipe_mac_result = mac_res

                elif cycle == 4:
                    # Stage 4: Output & Shadow Accumulator
                    shadow_acc = pipe_mac_result
                    if protected:
                        # Complementary inverted shadow accumulator: HW(acc) + HW(~acc) = 32
                        shadow_acc_n = (~shadow_acc) & 0xFFFFFFFF
                    else:
                        # Unprotected: no complementary register
                        shadow_acc_n = 0

                elif cycle >= 5:
                    # Stage 5+: Idle State
                    if protected:
                        # Galois LFSR random pre-charging overwrites datapath registers
                        reg_a = lfsr_val & 0xFF
                        reg_b = (lfsr_val >> 8) & 0xFF
                        reg_c = lfsr_val
                        pipe_product = (lfsr_val >> 16) & 0xFFFF
                        pipe_mac_result = lfsr_val
                    # in unprotected mode, registers hold fixed operands, creating severe HD leakage

                # Measure cycle power
                signals = {
                    "reg_a": reg_a,
                    "reg_b": reg_b,
                    "reg_c": reg_c,
                    "pipe_product": pipe_product,
                    "pipe_mac_result": pipe_mac_result,
                    "shadow_acc": shadow_acc,
                    "shadow_acc_n": shadow_acc_n if protected else 0,
                    "cpu_alu_result": pipe_mac_result,
                    "branch_equalizer_stall": 0,
                }
                trace[cycle] = self.sample_cycle(signals)

            if label == 0:
                traces_fixed_list.append(trace)
            else:
                traces_rand_list.append(trace)

        return np.array(traces_fixed_list), np.array(traces_rand_list), labels


# =============================================================================
# CLI WRAPPER
# =============================================================================

def main():
    parser = argparse.ArgumentParser(description="Feature F23: Side-Channel Power Leakage Tracer")
    parser.add_argument("--traces", type=int, default=2000, help="Number of traces per group (Fixed and Random)")
    parser.add_argument("--unprotected", action="store_true", help="Simulate unprotected baseline MAC (leaking)")
    parser.add_argument("--seed", type=int, default=42, help="PRNG Seed")
    parser.add_argument("--output", type=str, default=None, help="Output path for raw traces (.npz)")
    args = parser.parse_args()

    tracer = SideChannelTracer()
    protected = not args.unprotected

    print("================================================================================")
    print("         FEATURE F23: SIDE-CHANNEL POWER LEAKAGE TRACER")
    print(f"         Mode: {'PROTECTED (LFSR + Complementary Shadow)' if protected else 'UNPROTECTED BASELINE'}")
    print("================================================================================")

    t_fixed, t_rand, labels = tracer.generate_fixed_vs_random_campaign(
        num_traces=args.traces,
        protected=protected,
        seed=args.seed
    )

    print(f"Generated {args.traces} Fixed traces and {args.traces} Random traces across {t_fixed.shape[1]} cycles.")
    print(f"Fixed Mean Power:  {np.mean(t_fixed, axis=0)}")
    print(f"Random Mean Power: {np.mean(t_rand, axis=0)}")

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(out_path, traces_fixed=t_fixed, traces_random=t_rand, labels=labels)
        print(f"Saved traces to: {out_path}")


if __name__ == "__main__":
    main()
