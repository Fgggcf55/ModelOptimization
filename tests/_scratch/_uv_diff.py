"""Draw our paving and MoI's in each face's own (u, v) space.

The two exports live in different 3-D frames, so an overlay in space needs a fitted
rotation and hides exactly the wiring differences we are chasing.  Projecting both onto
the same face's surface removes the frame entirely: the two layouts land on one grid,
line for line, and a row we place differently shows up as a shifted line.

Panels per face: MoI (blue), ours (red), both.  Rendering is a plain PNG writer plus a
sampled line raster, so it needs nothing beyond numpy and zlib.

Triangles are filed to faces by replaying `cad_runs`: the triangle order is the face
order, a strip face contributes one run per row, every other face one run.  Filing by
"nearest face" instead mis-files triangles that sit on a shared seam, and a misfiled
triangle is drawn into the wrong panel.

    FB_STRIP_TRIM=0|1 FB_SKIP_CONNECTIVITY=1 \
        python tests/_scratch/_uv_diff.py [def] [angle] [face,face,...]
"""
import json
import os
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.TopAbs import TopAbs_FACE
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

from forgebridge import cad_cells as C, cad_source

DEF = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
ONLY = [int(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3 else None
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
def _ref(name):
    """Reference export wherever this checkout keeps it: repo copy first."""
    for base in ("tests/_oracle", "D:/moi_capture/_oracle", "tests/_scratch/_out"):
        path = Path(base) / name
        if path.exists():
            return str(path)
    return str(Path("tests/_oracle") / name)


OBJ = Path(_ref("hull4_moi.obj"))
OWNER = Path(_ref("moi_owner.json"))
COUNTS = Path(_ref("moi_face_counts.json"))
OUTDIR = Path("tests/_scratch/_out/uvdiff")
CELL = 400
GAP = 10
MOI_COLOUR = (25, 85, 195)
OUR_COLOUR = (205, 55, 25)
# MoI's OBJ is Z-up with y/z swapped relative to our frame (see deviation.py).
MOI_AXES = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])


def load_moi():
    verts, polys = [], []
    for line in OBJ.open(encoding="utf-8", errors="ignore"):
        if line.startswith("v "):
            verts.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("f "):
            polys.append([int(token.split("/")[0]) - 1 for token in line.split()[1:]])
    vertices = np.asarray(verts, float) @ MOI_AXES.T
    owner = json.loads(OWNER.read_text(encoding="utf-8"))["owner"]
    return vertices, polys, owner


def our_mesh():
    _, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    classes_of = {}
    faces, edges = C._faces(shape, tolerant=True, classes=classes_of)
    BRepMesh_IncrementalMesh(shape, 0.2, False, 0.5, True)
    points, tris = [], []
    from OCP.BRep import BRep_Tool
    for raw in C._children(shape, TopAbs_FACE, TopoDS.Face_s):
        loc = TopLoc_Location()
        mesh = BRep_Tool.Triangulation_s(raw, loc)
        if mesh is None:
            continue
        base = len(points)
        trsf = loc.Transformation()
        points.extend(mesh.Node(i).Transformed(trsf).Coord() for i in range(1, mesh.NbNodes() + 1))
        for i in range(1, mesh.NbTriangles() + 1):
            a, b, c = mesh.Triangle(i).Get()
            tris.append([base + a - 1, base + b - 1, base + c - 1])
    source = np.asarray(points, float)
    triangles = np.asarray(tris, np.int64)
    import base64
    import io
    from OCP.BinTools import BinTools, BinTools_FormatVersion_CURRENT
    stream = io.BytesIO()
    BinTools.Write_s(shape, stream, False, False, BinTools_FormatVersion_CURRENT)
    encoded = base64.b64encode(zlib.compress(stream.getvalue())).decode("ascii")
    result = C.tessellate(encoded, source, triangles, 1.0, (ANGLE, 0.0, 35.0))
    pos = np.asarray(result[0], float) * 1000.0
    tri = np.asarray(result[1], np.int64)
    runs = result[3].get("cad_runs", [])
    meta = result[3]
    return faces, classes_of, pos, tri, runs, len(triangles), meta.get("face_triangles")


def row_cells(index, surf, bounds, classes, budget, sides=None):
    """How many runs this face contributes when its rows are polygons of their own."""
    if sides:
        # A grid face with one exactly straight direction is paved as a band when the
        # cell sag allows it (round 177): one run per column, otherwise a single run.
        if C._STRAIGHT_BAND:
            straight_u = C._is_straight_row(surf, bounds, 0, ANGLE)
            straight_v = C._is_straight_row(surf, bounds, 1, ANGLE)
            if straight_u != straight_v:
                axis = 0 if straight_v else 1
                cells = int(sides.get(2 if axis == 0 else 0, {}).get("cells", 0) or 0)
                if cells > 1:
                    try:
                        sag = C._band_cell_sag(surf, bounds, axis, cells)
                    except Exception:
                        sag = float("inf")
                    if sag <= C._BAND_SAG_MM:
                        return cells
        return 1
    if classes is None:
        return 1
    if C._STRIP_TRIM:
        rows = C._STRIP_ROWS_MAP.get(index + 1, C._STRIP_ROWS)
        if (rows > 0 and C._strip_end(classes) is not None
                and C._strip_fits(surf, bounds, classes, ANGLE)):
            return int(rows)
    if C._TRIM_BAND and any(side is not None for side in classes.values()):
        try:
            across_u = C._axis_count(surf, bounds, 0, (ANGLE, 0.0, 35.0), budget)
            across_v = C._axis_count(surf, bounds, 1, (ANGLE, 0.0, 35.0), budget)
        except Exception:
            return 1
        if min(across_u, across_v) == 1 and max(across_u, across_v) > 1:
            return int(max(across_u, across_v))
    return 1


def file_to_faces(faces, classes_of, runs, total, budget, face_triangles=None):
    """Triangle ranges per face.  The tessellation records them now (round 179), which
    is exact; the run replay below is only the fallback for records that lack them."""
    if (face_triangles and len(face_triangles) == len(faces)
            and sum(face_triangles) == total):
        per_face, start = {}, 0
        for index, count in enumerate(face_triangles):
            per_face[index] = np.arange(start, start + count, dtype=np.int64)
            start += count
        return per_face, [(index + 1, ["recorded"], count)
                          for index, count in enumerate(face_triangles)]
    per_face, cursor, start = {}, 0, 0
    audit = []
    for index, (surf, bounds, _r, _l, sides) in enumerate(faces):
        take = row_cells(index, surf, bounds, classes_of.get(index), budget, sides)
        take = min(take, max(0, len(runs) - cursor))
        count = sum(run[1] for run in runs[cursor:cursor + take])
        per_face[index] = np.arange(start, start + count, dtype=np.int64)
        audit.append((index + 1, [run[0] for run in runs[cursor:cursor + take]], count))
        start += count
        cursor += take
    if cursor != len(runs) or start != total:
        print("WARNING: runs %d/%d triangles %d/%d -- attribution is off"
              % (cursor, len(runs), start, total))
    return per_face, audit


def distance_to(surf, points):
    out = np.empty(len(points))
    for i, p in enumerate(points):
        if isinstance(surf, BRepAdaptor_Surface):
            projection = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
            out[i] = projection.LowerDistance() if projection.NbPoints() else 1e9
        else:
            out[i] = abs(surf.Distance(gp_Pnt(*p)))
    return out


def uv_of(surf, points, bounds=None):
    uv = np.full((len(points), 2), np.nan)
    if isinstance(surf, BRepAdaptor_Surface):
        # Project inside the face's own parameter box: on a cylinder the unconstrained
        # projection may pick the other side of the seam and draw a line across the panel.
        box = None
        if bounds is not None:
            box = tuple(float(x) for x in np.reshape(bounds, (2, 2))[0]) + \
                  tuple(float(x) for x in np.reshape(bounds, (2, 2))[1])
        for i, p in enumerate(points):
            if box is not None:
                projection = GeomAPI_ProjectPointOnSurf(
                    gp_Pnt(*p), surf.Surface().Surface(), *box)
            else:
                projection = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
            if projection.NbPoints():
                uv[i] = projection.LowerDistanceParameters()
        return uv
    origin = np.array(surf.Location().Coord(), float)
    xs = np.array(surf.XAxis().Direction().Coord(), float)
    ys = np.array(surf.YAxis().Direction().Coord(), float)
    offset = np.asarray(points, float) - origin
    uv[:, 0] = offset @ xs
    uv[:, 1] = offset @ ys
    return uv


def write_png(path, rgb):
    height, width, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(height))

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def draw_lines(image, segments, colour):
    height, width, _ = image.shape
    for a, b in segments:
        length = float(np.hypot(*(b - a)))
        steps = max(2, int(length) + 2)
        for t in np.linspace(0.0, 1.0, steps):
            point = a + (b - a) * t
            x, y = int(round(point[0])), int(round(point[1]))
            if 0 <= x < width and 0 <= y < height:
                image[y, x] = colour


def box(points):
    lo, hi = points.min(axis=0), points.max(axis=0)
    span = np.maximum(hi - lo, 1e-12)
    scale = 0.94 * min(CELL / span[0], CELL / span[1])
    return scale, (lo + hi) * 0.5


def place(uv, scale, centre, dx=0):
    px = CELL * 0.5 + (uv[:, 0] - centre[0]) * scale + dx
    py = CELL * 0.5 - (uv[:, 1] - centre[1]) * scale
    return np.stack([px, py], axis=1)


def segments_of(uv, cells):
    segments = []
    for cell in cells:
        for k in range(len(cell)):
            a, b = uv[cell[k]], uv[cell[(k + 1) % len(cell)]]
            if np.isfinite(a).all() and np.isfinite(b).all():
                segments.append((a, b))
    return segments


def main():
    vertices, polys, owner = load_moi()
    counts = {int(k): v for k, v in json.loads(COUNTS.read_text(encoding="utf-8")).items()}
    faces, classes_of, pos, tri, runs, budget, face_triangles = our_mesh()
    per_face, audit = file_to_faces(faces, classes_of, runs, len(tri), budget,
                                   face_triangles)
    if os.environ.get("FB_UV_DEBUG"):
        for face, types, count in audit:
            block = per_face.get(face - 1, np.zeros(0, np.int64))
            worst = 0.0
            if len(block):
                centroids = pos[tri[block]].mean(axis=1)
                worst = float(distance_to(faces[face - 1][0], centroids).max())
            print("  face %2d runs %-14s tris %4d  max centroid distance %9.3f mm"
                  % (face, ",".join(types) if len(types) < 4 else types[0] + "x%d" % len(types),
                     count, worst))

    moi_by_face = {}
    for index, poly in enumerate(polys):
        face = owner[index] if index < len(owner) else -1
        if face >= 0:
            moi_by_face.setdefault(face, []).append(poly)

    rows = []
    for face in sorted(moi_by_face):
        their = moi_by_face[face]
        ours = len(per_face.get(face, []))
        rows.append((face + 1, ours, sum(len(p) - 2 for p in their),
                     len(their), counts.get(face + 1, -1)))
    print("%4s %6s %8s %6s %8s" % ("face", "ours", "MoI tri", "delta", "MoI poly"))
    for face, ours, theirs, polygons, recorded in rows:
        print("%4d %6d %8d %+6d %8d%s"
              % (face, ours, theirs, ours - theirs, recorded,
                 "" if ours == theirs else "  <=="))

    selected = list(ONLY) if ONLY else [r[0] for r in rows if r[1] != r[2]]
    print("drawing faces: %s" % selected)
    OUTDIR.mkdir(parents=True, exist_ok=True)
    for face in selected:
        index = face - 1
        surf = faces[index][0]
        their = moi_by_face.get(index)
        if not their:
            print("face %d: no MoI polygons" % face)
            continue
        mine = [tri[i] for i in per_face.get(index, [])]
        their_used = np.unique(np.concatenate(their))
        our_used = np.unique(np.concatenate(mine)) if mine else np.zeros(0, np.int64)
        their_uv = uv_of(surf, vertices[their_used], faces[index][1])
        our_uv = uv_of(surf, pos[our_used], faces[index][1])
        both = np.concatenate([p for p in (their_uv, our_uv) if len(p)])
        both = both[np.isfinite(both).all(axis=1)]
        if not len(both):
            print("face %d: nothing projected" % face)
            continue
        scale, centre = box(both)
        their_index = {p: i for i, p in enumerate(their_used)}
        our_index = {p: i for i, p in enumerate(our_used)}
        their_cells = [[their_index[p] for p in poly if p in their_index] for poly in their]
        our_cells = [[our_index[v] for v in triangle] for triangle in mine]
        left = place(their_uv, scale, centre)
        right = place(our_uv, scale, centre)
        their_segments = segments_of(left, their_cells)
        our_segments = segments_of(right, our_cells)

        image = np.full((CELL, CELL * 3 + 2 * GAP, 3), 255, np.uint8)
        draw_lines(image[:, :CELL], their_segments, MOI_COLOUR)
        draw_lines(image[:, CELL + GAP:2 * CELL + GAP], our_segments, OUR_COLOUR)
        overlay = image[:, 2 * (CELL + GAP):]
        draw_lines(overlay, their_segments, MOI_COLOUR)
        draw_lines(overlay, our_segments, OUR_COLOUR)
        write_png(OUTDIR / ("face-%02d.png" % face), image)
        print("face %2d: ours %3d / MoI %3d tri -> face-%02d.png"
              % (face, len(mine), sum(len(p) - 2 for p in their), face))


main()
