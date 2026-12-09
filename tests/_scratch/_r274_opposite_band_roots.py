"""Apply the frozen-angle regular root grid to the other trimmed band."""
import argparse
from pathlib import Path

from _r269_band_stations import run
from _r270_opposite_band_stations import encodable_loops
from _r271_protect_band_sliver import rim_station_points
from _r273_band_regular_roots import regular_stations


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output,face=21,round_number=274,station_rule=regular_stations,
        prepare_export=encodable_loops,cut_rule=rim_station_points)
