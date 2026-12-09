"""Refit the display loop starts of the two patches adjoining edge 1."""
import argparse
from pathlib import Path

from _r240_strip_starts import run


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output,round_number=245,layouts=((7,(1,16)),(1,(3,1))),score_faces=(1,7,9,5,10))
