"""Transfer the CAD-guarded row merge to the adjacent, noncollapsed face 23."""
import argparse
from pathlib import Path

from _r256_guarded_cap import run


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.prior, args.output, face=23, round_number=260)
