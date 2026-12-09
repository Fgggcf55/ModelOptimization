"""Retest face 10 rail pairing after synchronization of the sparse shared edge."""
import argparse
from pathlib import Path

from _r220_boundary_strips import rebuild
from _r221_sync_curve import run


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    run(args.output, args.prior, round_number=222, rebuild_face=(10, rebuild))
