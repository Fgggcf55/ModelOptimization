"""Synchronize the opposite end patches along native CAD edge 100."""
import argparse
from pathlib import Path

from _r262_cap_seam import experiment


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    experiment(args.prior,args.output,key=100,round_number=264,faces=(27,28,23,26,24,25))
