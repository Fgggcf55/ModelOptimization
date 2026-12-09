"""Apply the angular arc root and clipped-net rule to the opposite pole patch."""
import argparse
from pathlib import Path

from _r251_native_long_rail import monotone_rail
from _r267_exact_cap_stations import run
from _r288_arc_roots_tip import regular_arc_stations


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output,face=28,rails=(98,100),round_number=289,station_rule=regular_arc_stations,trace=monotone_rail)
