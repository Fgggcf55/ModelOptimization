"""Isolate the bottom-row move from round 198 on Hull4 faces 24 and 25.

From the repo root: PYTHONPATH=app "$FB_PY" tests/_scratch/_r199_bottom_row.py
An optional output directory receives the comparison PNGs.
"""

import sys
from functools import partial
from pathlib import Path

from _r198_trim_knots import compare, knot_breaks


def bottom_rule(_face, _domain):
    # An empty list of notch tips keeps every U breakpoint at its R196 value.
    return partial(knot_breaks, tips=())


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    compare("R199: bottom row", bottom_rule, round_number=199, folder=folder)
