"""Validate the clipped-net cap rule independently on the mirrored CAD face."""
import argparse
from pathlib import Path

from _r267_exact_cap_stations import run
from _r281_clipped_control_cap import control_stations


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output,face=27,rails=(80,100),round_number=283,station_rule=control_stations)
