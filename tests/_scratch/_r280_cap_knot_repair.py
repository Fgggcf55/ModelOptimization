"""Move only secondary cuts of an over-limit display interval to an interior native knot."""
import argparse
from pathlib import Path

import numpy as np

import _r196_trim_grid as grid
from _hull4_peak_faces import locate_peaks
from _r220_strip_score import tessellation
from _r228_peak_loops import LIMIT
from _r230_root_strips import load_prior
from _r267_exact_cap_stations import run
from _r277_arc_kernel_cap import arc_kernel_stations


def repair_rule(diagnostic,face):
    xyz,rows,owners=load_prior(diagnostic)
    rings=[xyz[row] for row in rows]
    peaks=locate_peaks(diagnostic,rings,owners,LIMIT)
    triangles,_=tessellation(diagnostic,rings)
    surface,bounds,*_=grid.faces[face-1]
    ranges=[]
    for _,owner,_,tri,probe in peaks:
        if owner!=face:
            continue
        assert probe>0
        ends=triangles[tri][[(probe-1)%3,probe%3]]
        uv,=grid.C._surface_uv(surface,bounds,[ends])
        ranges.append(np.sort(np.asarray(uv)[:,0]))
    assert ranges, "Expected an over-limit display edge on the selected patch"

    def stations(surface,bounds,count):
        original=arc_kernel_stations(surface,bounds,count)
        curve,a,b=grid.C._iso(surface,bounds,0,.5)
        roots=grid.C._parameters(curve,grid.C._axis_count(surface,bounds,0,grid.policy,128),a,b)
        knots=np.asarray(list(surface.Surface().Surface().UKnots()))
        changes={}
        for lo,hi in ranges:
            secondary=[i for i,u in enumerate(original) if min(abs(u-lo),abs(u-hi))<1e-6
                       and min(abs(roots-u))>1e-6]
            index,=secondary
            inside=knots[(knots>lo+1e-7)&(knots<hi-1e-7)]
            assert len(inside), (lo,hi)
            new=float(inside[np.argmin(abs(inside-original[index]))])
            assert changes.setdefault(index,new)==new
        stops=original.copy()
        for i,new in changes.items():
            print(f"Over-limit secondary U {original[i]:.7f} -> nearest interior B-spline knot {new:.7f}")
            stops[i]=new
        assert np.all(np.diff(stops)>0)
        return stops
    return stations


def experiment(prior,diagnostic,output,*,face=23,rails=(72,70),round_number=280):
    run(prior,output,face=face,rails=rails,round_number=round_number,station_rule=repair_rule(diagnostic,face))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    parser.add_argument("diagnostic",type=Path)
    args=parser.parse_args()
    experiment(args.prior,args.diagnostic,args.output)
