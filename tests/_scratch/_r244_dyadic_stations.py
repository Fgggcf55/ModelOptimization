"""Quantize only the initial face-1 interval count to a power of two."""
import argparse
from pathlib import Path

import numpy as np

from _r220_strip_score import compare
from _r235_transfer_strips import run
from _r243_face_one import station_budget
from _r230_root_strips import root_stations, load_prior


def dyadic_stations(points, rows, owners):
    surface,bounds,lo,hi,count = station_budget(points,rows,owners)
    return root_stations(surface,bounds,lo,hi,count,axis=1,dyadic=True)[1:-1]


def experiment(source, prior, output):
    run(source,output,face=1,rails=(3,1),axis=1,stations_from=dyadic_stations,
        round_number=244,score_faces=(1,9,7,5,10))
    path=output/"hull4-r244-ngons.fbx"
    before, after = load_prior(prior),load_prior(path)
    _,_,source_owners = load_prior(source)
    for points,rows,owners in (before,after):
        assert np.sum(owners==0)==9
        np.testing.assert_array_equal(np.bincount(owners)[1:],np.bincount(source_owners)[1:])
    layouts=[[points[r] for r in rows] for points,rows,_ in (before,after)]
    compare((prior,path),layouts,(before[2],after[2]),output/"hull4-r244-seam.png",
            faces=(1,9,7,5,10),show_vertices=True)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("source",type=Path,help="R242, before either station layout")
    parser.add_argument("prior",type=Path,help="R243 measured comparison")
    args=parser.parse_args()
    experiment(args.source,args.prior,args.output)
