"""Try all cyclic starts of the over-limit cap polygon using the FBX display guard."""
import argparse
from pathlib import Path

from _r263_cap_peak_loops import experiment


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    experiment(args.prior,args.output,round_number=278,key=70,faces=(26,23))
