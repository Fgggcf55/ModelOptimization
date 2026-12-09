"""Keep the mirrored 15-strip patch and choose a safe display start on its neighbor."""
import argparse
from pathlib import Path

from _r263_cap_peak_loops import experiment


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    experiment(args.prior,args.output,round_number=284,key=100,faces=(27,28))
