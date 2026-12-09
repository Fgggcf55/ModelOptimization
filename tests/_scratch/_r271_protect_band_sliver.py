"""Keep a disconnected rim sliver intact when a new band station would subdivide its long edge."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _r220_boundary_strips import edge_uses
from _r249_native_strip_spacing import cut_stations
from _r269_band_stations import run
from _r270_opposite_band_stations import encodable_loops


def rim_station_points(xyz,group,surface,bounds,stops,isolated):
    points,inserts,chords=cut_stations(xyz,group,surface,bounds,stops)
    changed={}
    edges=edge_uses(isolated)
    for a,b in edges:
        added=inserts.get((a,b),())
        if not added:
            continue
        uv,=grid.C._surface_uv(surface,bounds,[points[[a,b,*added]]])
        for v,(u,_) in zip(added,uv[2:],strict=True):
            end=(a,b)[int(abs(uv[1][0]-u)<abs(uv[0][0]-u))]
            changed[v]=end
            print(f"Retained rim endpoint {end} for inserted control {v}, native U offset {abs(u-uv[int(end==b)][0]):.7f}")
    if not changed:
        return points,inserts,chords
    keep=np.ones(len(points),dtype=bool)
    keep[list(changed)]=False
    remap=np.cumsum(keep)-1
    chords=[tuple(int(remap[changed.get(v,v)]) for v in pair) for pair in chords]
    assert len({v for pair in chords for v in pair})==2*len(chords)
    inserts={edge:[int(remap[v]) for v in nodes if keep[v]] for edge,nodes in inserts.items()}
    return points[keep],inserts,chords


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path,help="R269 input, as used for the R270 comparison")
    args=parser.parse_args()
    run(args.prior,args.output,face=29,round_number=271,prepare_export=encodable_loops,cut_rule=rim_station_points)
