"""
PyUVM Sequences for Secure MAC verification.
Covers Corner Cases, Modulo-3 Residues, Constrained Random, and Pipelined Streams.
"""

import random
from pyuvm import uvm_sequence
from tb.uvm.common.seq_item import MacSeqItem


class MacBaseSeq(uvm_sequence):
    """Base sequence for MAC transactions."""

    def __init__(self, name="MacBaseSeq"):
        super().__init__(name)


class MacCornerCaseSeq(MacBaseSeq):
    """
    Exercises all arithmetic corner cases and extreme boundary values:
    - INT8_MIN (-128), INT8_MAX (127), -1, 0, 1
    - Large accumulator values C (boundary limits)
    - Modulo-3 residue combinations (0, 1, 2)
    """

    def __init__(self, name="MacCornerCaseSeq"):
        super().__init__(name)

    async def body(self):
        corner_cases = [
            # Reset / zero tests
            (0, 0, 0),
            (0, 127, 100),
            (127, 0, -100),
            (0, -128, 0),
            (-128, 0, 0),
            # Extreme operand boundaries
            (-128, -128, 0),
            (-128, 127, 0),
            (127, -128, 0),
            (127, 127, 0),
            (-128, -128, -32768),
            (127, 127, 32767),
            (-128, 127, 32767),
            (127, -128, -32768),
            # Unity operands
            (1, 1, 0),
            (-1, 1, 0),
            (1, -1, 0),
            (-1, -1, 0),
            (-1, -128, 0),
            (-1, 127, 0),
            # Modulo-3 combinations (residue 0, 1, 2)
            (3, 3, 0),    # res 0 * 0 + 0 = 0
            (3, 4, 1),    # res 0 * 1 + 1 = 1
            (3, 5, 2),    # res 0 * 2 + 2 = 2
            (4, 4, 1),    # res 1 * 1 + 1 = 2
            (4, 5, 0),    # res 1 * 2 + 0 = 2
            (5, 5, 1),    # res 2 * 2 + 1 = 2 (5 = 2 mod 3)
            (6, 6, 3),    # all 0 mod 3
            (-3, -3, -3), # signed negative mod 3
            (-4, 5, -1),
            (-5, -5, 2),
        ]

        for a, b, c in corner_cases:
            item = MacSeqItem("CornerItem", a=a, b=b, c=c)
            await self.start_item(item)
            await self.finish_item(item)


class MacRandomSeq(MacBaseSeq):
    """Constrained Random Sequence generating diverse operand permutations."""

    def __init__(self, name="MacRandomSeq", num_items: int = 50, seed: int = 42):
        super().__init__(name)
        self.num_items = num_items
        self.seed = seed
        self.rng = random.Random(seed)

    async def body(self):
        for _ in range(self.num_items):
            # Biased random distribution: 30% corner boundaries, 70% uniform random
            roll = self.rng.random()
            if roll < 0.15:
                a = self.rng.choice([-128, -1, 0, 1, 127])
                b = self.rng.randint(-128, 127)
            elif roll < 0.30:
                a = self.rng.randint(-128, 127)
                b = self.rng.choice([-128, -1, 0, 1, 127])
            else:
                a = self.rng.randint(-128, 127)
                b = self.rng.randint(-128, 127)

            c = self.rng.randint(-30000, 30000)

            item = MacSeqItem("RandomMacItem", a=a, b=b, c=c)
            await self.start_item(item)
            await self.finish_item(item)
