"""Apply the 12-degree native band station rule to the opposite trimmed face."""
import argparse
import re
from pathlib import Path

from tempfile import TemporaryDirectory
import numpy as np
from _r256_guarded_cap import write_mesh
from _r269_band_stations import run


def encodable_loops(prior,points,rows,owners,face):
    offsets=np.cumsum([len(row)-2 for row in rows])
    attempts={}
    with TemporaryDirectory() as folder:
        while True:
            try:
                write_mesh(Path(folder)/"candidate.fbx",prior.parent/"hull4-def9.glb",points,rows)
                return
            except ValueError as exc:
                match=re.search(r"FBX float32 精度检查失败.*fan_triangle (\d+)",str(exc))
                if not match:
                    raise
                index=int(np.searchsorted(offsets,int(match[1]),side="right"))
                if owners[index]+1!=face or attempts.get(index,0)>=len(rows[index])-1:
                    raise
                rows[index]=np.roll(rows[index],-1)
                attempts[index]=attempts.get(index,0)+1
                print(f"FBX float32 guard: cyclic shift {attempts[index]} on polygon {index}")



if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("prior",type=Path)
    args=parser.parse_args()
    run(args.prior,args.output,face=29,round_number=270,prepare_export=encodable_loops)
