"""Allow a non-isoparametric interior chord on the last over-limit tip polygon."""
import argparse
from pathlib import Path

from _r294_guard_with_short_isoline import run


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output,round_number=295,allow_oblique=True)
