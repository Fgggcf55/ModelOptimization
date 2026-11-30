import sys, numpy as np
sys.path.insert(0,"app"); sys.path.insert(0,"tests/_scratch")
from cut_model import reference_cells
cells = reference_cells()
print(len(cells),"cells")
for q in sorted(cells, key=lambda q:(round(q[:,1].min()),round(q[:,0].min()))):
    print("  u %7.1f..%7.1f  v %6.1f..%6.1f  n=%3d area=%8.1f"%(
        q[:,0].min(),q[:,0].max(),q[:,1].min(),q[:,1].max(),len(q),
        0.5*abs(float(np.dot(q[:,0],np.roll(q[:,1],-1))-np.dot(np.roll(q[:,0],-1),q[:,1])))))
