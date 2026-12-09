"""Synchronize the native rail between the two end patches."""
import argparse
from pathlib import Path

from _r251_native_long_rail import run
from _r259_opposite_cap_stations import check_shared_cap_edge


def experiment(prior, output, *, key=70, round_number=262, faces=(23,26,27,28,24,25)):
    previous = check_shared_cap_edge(prior)
    run(prior, output, key=key, round_number=round_number, score_faces=faces, other_edges=())
    assert check_shared_cap_edge(output / f"hull4-r{round_number}-ngons.fbx") == previous


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    experiment(args.prior,args.output)
