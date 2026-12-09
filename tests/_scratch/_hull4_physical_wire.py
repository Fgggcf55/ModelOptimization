"""Score the two editable inner-edge graphs in CAD millimetres on real FBX readback."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from _r200_hull4_compare import ORACLE
from _r230_root_strips import load_prior
from wire_diff import read


def segments(xyz, rows, owners, face):
    uses=Counter()
    for row,label in zip(rows,owners,strict=True):
        if label+1!=face:
            continue
        ring=list(map(tuple,xyz[row]))
        for a,b in zip(ring,ring[1:]+ring[:1]):
            if a!=b:
                uses[tuple(sorted((a,b)))]+=1
    return np.asarray([edge for edge,n in uses.items() if n==2],float).reshape(-1,2,3)


def sample(source,target,thresholds):
    if not len(source):
        return np.zeros(len(thresholds)),0.
    source_vectors=source[:,1]-source[:,0]
    lengths=np.linalg.norm(source_vectors,axis=1)
    hits=np.zeros(len(thresholds))
    if not len(target):
        return hits,lengths.sum()
    vectors=target[:,1]-target[:,0]
    target_lengths=np.linalg.norm(vectors,axis=1)
    direction=vectors/target_lengths[:,None]
    fractions=(np.arange(100)+.5)/100
    for (p,_),delta,length in zip(source,source_vectors,lengths,strict=True):
        mask=abs(direction@(delta/length))>=np.cos(np.deg2rad(5))
        if not mask.any():
            continue
        offset=p+fractions[:,None]*delta
        local=offset[:,None,:]-target[mask,0]
        along=np.clip((local*direction[mask]).sum(2),0,target_lengths[mask])
        dist=np.linalg.norm(local-along[:,:,None]*direction[mask],axis=2).min(1)
        hits+=length*np.mean(dist[:,None]<=thresholds,axis=0)
    return hits,lengths.sum()


def run(path,thresholds):
    xyz,rows,owners=load_prior(path)
    points,polys=read(ORACLE/'hull4_moi.obj')
    points=points[:,[0,2,1]]*[1,-1,1]
    labels=json.loads((ORACLE/'moi_owner.json').read_text())['owner']
    totals=np.zeros((2,len(thresholds)))
    lengths=np.zeros(2)
    for face in range(1,32):
        ref=segments(points,polys,labels,face)
        fbx=segments(xyz,rows,owners,face)
        scores=[]
        for k,(a,b) in enumerate(((ref,fbx),(fbx,ref))):
            matched,length=sample(a,b,thresholds)
            totals[k]+=matched
            lengths[k]+=length
            scores.append(matched/length if length else np.full(len(thresholds),np.nan))
        print('Face',face,'source segments',len(ref),len(fbx),'percent',
              np.asarray(scores).round(6).T.flatten()*100)
    print('Whole millimetre thresholds',thresholds,'MoI -> FBX / FBX -> MoI percent',
          np.round(100*(totals/lengths[:,None]).T,4))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fbx',type=Path)
    args=parser.parse_args()
    run(args.fbx,np.array([1.,5.]))
