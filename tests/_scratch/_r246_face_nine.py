"""Continue the face 5 cuts across face 9 using its native U parameter."""
import argparse
from functools import partial
from pathlib import Path

from _r235_transfer_strips import run
from _r239_inherit_strips import inherited_stations


def experiment(prior, output):
    stations = partial(inherited_stations, source_face=5, key=14, target_face=9, axis=0)
    run(prior, output, face=9, rails=(14,3), axis=0, stations_from=stations,
        round_number=246, score_faces=(9,1,5,7,10))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("prior", type=Path)
    args = parser.parse_args()
    experiment(args.prior, args.output)
