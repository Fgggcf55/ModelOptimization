"""Measure how many triangles one component of the big assembly really needs.

The reported failure -- "polygon layout exceeds configured face/vertex limit
(14406905 faces 7654998 source vertices)" -- is a guard in build_topology, so the
first question is whether the mesh really is that dense and which part makes it.
This reads the assembly once, meshes the named component with the same settings
the app uses (0.1 mm / 12 deg), counts triangles, and leaves a .brep behind so
later experiments skip the 111 s STEP read.

    python tests/_scratch/big_probe.py NAUO1
"""
import math
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402
from OCP.BRep import BRep_Tool  # noqa: E402
from OCP.BRepMesh import BRepMesh_IncrementalMesh  # noqa: E402
from OCP.BRepTools import BRepTools  # noqa: E402
from OCP.IFSelect import IFSelect_RetDone  # noqa: E402
from OCP.Interface import Interface_Static  # noqa: E402
from OCP.STEPCAFControl import STEPCAFControl_Reader  # noqa: E402
from OCP.TCollection import TCollection_ExtendedString  # noqa: E402
from OCP.TDF import TDF_LabelSequence  # noqa: E402
from OCP.TDocStd import TDocStd_Document  # noqa: E402
from OCP.TopAbs import TopAbs_FACE  # noqa: E402
from OCP.TopExp import TopExp_Explorer  # noqa: E402
from OCP.TopLoc import TopLoc_Location  # noqa: E402
from OCP.TopoDS import TopoDS  # noqa: E402
from OCP.XCAFDoc import XCAFDoc_DocumentTool  # noqa: E402
from OCP.XCAFPrs import XCAFPrs_DocumentExplorer  # noqa: E402

from big_extract import SRC, label_name  # noqa: E402


def peak_mb():
    import ctypes
    from ctypes import wintypes

    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    pmc = PMC()
    pmc.cb = ctypes.sizeof(PMC)
    ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
    return pmc.WorkingSetSize / 2**20, pmc.PeakWorkingSetSize / 2**20


def main():
    want = sys.argv[1] if len(sys.argv) > 1 else "NAUO1"
    linear = float(os.environ.get("LIN", "0.1"))
    angle = float(os.environ.get("ANG", "12"))
    brep = Path("D:/moi_capture/_big/%s.brep" % want.lower())

    Interface_Static.SetCVal_s("xstep.cascade.unit", "MM")
    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    t0 = time.perf_counter()
    if reader.ReadFile(SRC) != IFSelect_RetDone:
        raise SystemExit("read failed")
    doc = TDocStd_Document(TCollection_ExtendedString("BinXCAF"))
    if not reader.Transfer(doc):
        raise SystemExit("transfer failed")
    print("read+transfer %.1f s" % (time.perf_counter() - t0), flush=True)

    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    shapes = []
    explorer = XCAFPrs_DocumentExplorer(doc, 0)
    while explorer.More():
        n = explorer.Current()
        if not n.IsAssembly and want in (label_name(n.Label), label_name(n.RefLabel)):
            shapes.append(tool.GetShape_s(n.RefLabel))
        explorer.Next()
    if not shapes:
        raise SystemExit("no component named %r" % want)
    shape = shapes[0]
    print("%s: %d instances; using the first" % (want, len(shapes)), flush=True)

    faces = []
    it = TopExp_Explorer(shape, TopAbs_FACE)
    while it.More():
        faces.append(TopoDS.Face_s(it.Current()))
        it.Next()
    print("CAD faces %d" % len(faces), flush=True)

    t1 = time.perf_counter()
    BRepMesh_IncrementalMesh(shape, linear, False, math.radians(angle), False)
    print("BRepMesh %.1f s  (linear %s mm, angle %s deg)" % (time.perf_counter() - t1, linear, angle),
          flush=True)

    tri_total = 0
    node_total = 0
    per_face = []
    for index, face in enumerate(faces):
        tri = BRep_Tool.Triangulation_s(face, TopLoc_Location())
        t = 0 if tri is None else tri.NbTriangles()
        v = 0 if tri is None else tri.NbNodes()
        tri_total += t
        node_total += v
        per_face.append((t, v, index))
    per_face.sort(reverse=True)
    print("triangles %d  vertices %d  ratio %.2f" % (tri_total, node_total, tri_total / max(node_total, 1)),
          flush=True)
    print("heaviest faces (tris, verts, index): %s" % per_face[:8], flush=True)
    print("faces over 1000 tris: %d;  over 10000: %d"
          % (sum(1 for t, _, _ in per_face if t > 1000), sum(1 for t, _, _ in per_face if t > 10000)),
          flush=True)
    ws, peak = peak_mb()
    print("working set %.0f MB, peak %.0f MB" % (ws, peak), flush=True)

    t2 = time.perf_counter()
    BRepTools.Write_s(shape, str(brep))
    print("wrote %s (%.1f MB) in %.0f s" % (brep, brep.stat().st_size / 1e6, time.perf_counter() - t2),
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
