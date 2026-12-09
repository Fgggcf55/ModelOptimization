"""Synchronize CAD edge 3 by fitting the necessary face-1 anchors to the native face-9 rail."""
import argparse
from pathlib import Path

import numpy as np
from OCP.TopoDS import TopoDS

import _r196_trim_grid as grid
from _r220_boundary_strips import boundary_incidence, edge_uses
from _r221_sync_curve import CurveSync, curve_chain
from _r230_root_strips import export_and_compare, load_prior
from _r237_sync_rail14 import trace


def ordered_fit(cost):
    """Minimum-cost increasing assignment of source rows to distinct destination columns."""
    n,m=cost.shape
    assert n<=m
    best=np.full((n+1,m+1),np.inf)
    best[0]=0.
    take=np.zeros((n+1,m+1),dtype=bool)
    for i in range(1,n+1):
        for j in range(i,m+1):
            candidate=best[i-1,j-1]+cost[i-1,j-1]
            take[i,j]=candidate<best[i,j-1]
            best[i,j]=candidate if take[i,j] else best[i,j-1]
    chosen=[]
    i,j=n,m
    while i:
        if take[i,j]:
            chosen.append(j-1)
            i-=1
        j-=1
    return np.asarray(chosen[::-1],dtype=int)


def terminal_run(row, rail):
    hits = [i in rail for i in row]
    if not any(hits):
        return None
    assert not all(hits)
    first, = [j for j,hit in enumerate(hits) if hit and not hits[j-1]]
    rotated = row[first:] + row[:first]
    stop = next(j for j,v in enumerate(rotated) if v not in rail)
    return rotated[:stop],rotated[stop:]


def run(prior, output):
    points, rows, owners = load_prior(prior)
    old = [row for row,n in zip(rows,owners,strict=True) if n==0]
    opposite = [row for row,n in zip(rows,owners,strict=True) if n==8]
    edge = TopoDS.Edge_s(grid.edges.FindKey(3))
    src,params,_ = trace(points,old,edge)
    dst,positions,*_ = curve_chain(points,opposite,edge)
    rail=set(src)
    runs=[terminal_run(row,rail) for row in old]
    anchors={v for pair in runs if pair for v in (pair[0][0],pair[0][-1])}
    select=[j for j,v in enumerate(src) if v in anchors]
    assert select[0]==0 and select[-1]==len(src)-1 and len(select)<=len(dst)
    src_t=(params-params[0])/(params[-1]-params[0])
    dst_t=np.array([positions[v] for v in dst])
    cost=(src_t[select[1:-1],None]-dst_t[None,1:-1])**2
    assign=ordered_fit(cost)
    chosen=np.r_[0,assign+1,len(dst)-1]
    assert np.all(np.diff(chosen)>0)
    mapping=dict(zip([src[j] for j in select],chosen,strict=True))
    moves=np.linalg.norm(points[np.array(src)[select]]-points[np.array(dst)[chosen]],axis=1)
    print(f"Edge 3: {len(src)} -> {len(dst)} existing points; {len(select)} anchors; "
          f"max anchor displacement {max(moves):.4f} mm, endpoints {moves[[0,-1]].round(6)}")
    new=[]
    for row,pair in zip(old,runs,strict=True):
        if pair is None:
            new.append(row)
            continue
        members,others=pair
        a,b=mapping[members[0]],mapping[members[-1]]
        span=dst[min(a,b):max(a,b)+1]
        if a>b:
            span=span[::-1]
        revised=span+others
        first=row[0]
        if first in mapping:
            first=dst[mapping[first]]
        if first not in revised:
            first=span[0]
        start=revised.index(first)
        assert len(set(revised))==len(revised)
        new.append(revised[start:]+revised[:start])
    it=iter(new)
    after=[next(it) if n==0 else row for row,n in zip(rows,owners,strict=True)]
    assert next(it,None) is None
    use=edge_uses(new)
    assert all(use[a,b]+use[b,a]==1 for a,b in zip(dst,dst[1:]))
    source,*_=curve_chain(points,new,TopoDS.Edge_s(grid.edges.FindKey(1)))
    expected={1:(CurveSync(1).faces,points[source]),3:(CurveSync(3).faces,points[dst])}
    export_and_compare(output,prior,242,points,after,owners,[points[row] for row in rows],owners,expected,
                       score_faces=(1,9,5,7,10),patch_faces=(1,9),error_face=1)
    path=output/"hull4-r242-ngons.fbx"
    for f in (5,7,10,24,25):
        assert boundary_incidence(prior,owners,f)==boundary_incidence(path,owners,f)
    for f in (1,9):
        for srcfile in (prior,path):
            inc=boundary_incidence(srcfile,owners,f)
            print(srcfile.stem,f,len(inc),"boundary segments,",sum(x==(1,0) for x in inc.values()),"oppositely paired")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output)
