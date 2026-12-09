"""Apply clipped-net arc stations up to the pole of the adjoining CAD patch."""
import argparse
from pathlib import Path

from _r251_native_long_rail import monotone_rail
from _r267_exact_cap_stations import run
from _r281_clipped_control_cap import control_stations


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output,face=26,rails=(98,70),round_number=285,station_rule=control_stations,trace=monotone_rail)
