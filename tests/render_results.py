"""Render exported results offline (no OpenGL) so they can be reviewed remotely.

Shading comes from the exported GLB; the overlay wireframe comes from the
exported FBX polygon layout, so the picture shows exactly what was written.
"""
from __future__ import annotations

import math
import os
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fblib as fb
from fbx_tools import FBX
from glb_tools import GLB

from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import QApplication

BG = (14, 20, 24)
INK = (222, 236, 242)
DIM = (147, 165, 176)
WIRE = (150, 205, 220)


# ---------------------------------------------------------------- rasteriser
def camera_basis(up, yaw, pitch):
    up = np.asarray(up, float)
    if abs(up[2]) > 0.5:
        ex, ey = np.array([1.0, 0, 0]), np.array([0, 1.0, 0])
    else:
        ex, ey = np.array([1.0, 0, 0]), np.array([0, 0, -1.0])
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)
    back = cp * (cy * ex + sy * ey) + sp * up
    right = -sy * ex + cy * ey
    up_cam = np.cross(back, right)
    return right, up_cam, back


def _node_matrices(glb):
    """(node index, mesh index, 4x4 world matrix) for every mesh node."""
    nodes = glb.json.get("nodes", [])
    children = {i: n.get("children", []) for i, n in enumerate(nodes)}
    roots = set(range(len(nodes)))
    for kids in children.values():
        roots.difference_update(kids)
    out = []

    def walk(index, parent):
        matrix = parent @ np.array(glb.node_matrix(nodes[index]), float)
        if "mesh" in nodes[index]:
            out.append((index, nodes[index]["mesh"], matrix))
        for kid in children[index]:
            walk(kid, matrix)

    for root in sorted(roots):
        walk(root, np.eye(4))
    return out


def shade(glb, width, height, yaw, pitch, margin=1.12):
    """Z-buffered flat shading of every mesh instance in the GLB."""
    right, up_cam, back = camera_basis((0, 1, 0), yaw, pitch)
    tris, colours = [], []
    for _, mesh_index, matrix in _node_matrices(glb):
        for prim in glb.meshes()[mesh_index].get("primitives", []):
            pos = np.asarray(glb.positions(prim), float).reshape(-1, 3)
            pos = pos @ matrix[:3, :3].T + matrix[:3, 3]
            idx = glb.indices(prim)
            idx = np.asarray(idx if idx is not None else range(len(pos)), int).reshape(-1, 3)
            material = prim.get("material")
            colour = (0.62, 0.70, 0.74)
            if material is not None:
                mats = glb.json.get("materials", [])
                if material < len(mats):
                    factor = (mats[material].get("pbrMetallicRoughness", {})
                              .get("baseColorFactor"))
                    if factor:
                        colour = tuple(factor[:3])
            tris.append(pos[idx])
            colours.append(np.tile(np.array(colour), (len(idx), 1)))

    tri = np.concatenate(tris, axis=0)
    col = np.concatenate(colours, axis=0)
    centre = tri.reshape(-1, 3).mean(axis=0)
    rel = tri - centre
    cam = np.stack([rel @ right, rel @ up_cam, rel @ back], axis=-1)  # (n,3,3)
    radius = float(np.abs(cam[:, :, :2]).max()) or 1.0
    scale = 0.5 * min(width, height) / (radius * margin)
    sx = width / 2 + cam[:, :, 0] * scale
    sy = height / 2 - cam[:, :, 1] * scale
    depth = cam[:, :, 2]

    zbuf = np.full((height, width), -np.inf)
    image = np.zeros((height, width, 3), float)
    image[:] = np.array(BG) / 255.0
    light = np.array([0.35, 0.55, 0.76])
    light = light / np.linalg.norm(light)
    world = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    norm = np.linalg.norm(world, axis=1, keepdims=True)
    norm[norm == 0] = 1.0
    world = world / norm
    shade_value = 0.22 + 0.78 * np.abs(world @ light)
    for i in range(len(tri)):
        xs, ys, zs = sx[i], sy[i], depth[i]
        x0, x1 = int(max(0, math.floor(xs.min()))), int(min(width - 1, math.ceil(xs.max())))
        y0, y1 = int(max(0, math.floor(ys.min()))), int(min(height - 1, math.ceil(ys.max())))
        if x0 > x1 or y0 > y1:
            continue
        px, py = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        x1_, y1_ = xs[0], ys[0]
        x2_, y2_ = xs[1], ys[1]
        x3_, y3_ = xs[2], ys[2]
        den = (y2_ - y3_) * (x1_ - x3_) + (x3_ - x2_) * (y1_ - y3_)
        if abs(den) < 1e-12:
            continue
        a = ((y2_ - y3_) * (px - x3_) + (x3_ - x2_) * (py - y3_)) / den
        b = ((y3_ - y1_) * (px - x3_) + (x1_ - x3_) * (py - y3_)) / den
        c = 1.0 - a - b
        inside = (a >= -1e-6) & (b >= -1e-6) & (c >= -1e-6)
        if not inside.any():
            continue
        z = a * zs[0] + b * zs[1] + c * zs[2]
        target = zbuf[y0:y1 + 1, x0:x1 + 1]
        # +back points at the eye, so a larger z is nearer the camera
        closer = inside & (z > target)
        if not closer.any():
            continue
        target[closer] = z[closer]
        base = np.clip(col[i] * shade_value[i], 0, 1)
        lit = 0.16 + 0.84 * base ** (1 / 2.0)
        image[y0:y1 + 1, x0:x1 + 1][closer] = lit
    return ((np.clip(image, 0, 1) * 255).astype(np.uint8), centre, scale,
            back, right, up_cam, zbuf)


def fbx_edges(fbx):
    """Polygon boundary segments in world space.

    The FBX writer relocates each geometry origin and compensates with the model
    transform, so the raw vertex array is not the world frame; compose the model
    chain for every (geometry, model) placement first.
    """
    conns = fbx.connections()
    parent_of = {c[1]: c[2] for c in conns}
    geometry = {g.props[0]: g for g in fbx.geometry()}
    models = {m.props[0]: m for m in fbx.models()}
    placements = [(c[1], c[2]) for c in conns
                  if c[0] == "OO" and c[1] in geometry and c[2] in models]
    out = []
    for gid, mid in placements:
        chain, cur, seen = [], mid, set()
        while cur in models and cur not in seen:
            seen.add(cur)
            chain.append(models[cur])
            cur = parent_of.get(cur, 0)
        world = np.eye(4)
        for model in reversed(chain):
            world = world @ np.array(fbx.model_transform(model), float)
        geo = geometry[gid]
        verts = np.asarray(geo.first("Vertices").props[0], float).reshape(-1, 3)
        points = verts @ world[:3, :3].T + world[:3, 3]
        for poly in fbx.polygons(geo)[0]:
            for k in range(len(poly)):
                out.append((points[poly[k]], points[poly[(k + 1) % len(poly)]]))
    return out


# ------------------------------------------------------------------ drawing
def draw_result(glb_path, fbx_path, out_path, title, subtitle, yaw=-0.9, pitch=0.45,
                width=900, height=660, layout_only=False):
    glb = GLB(glb_path)
    image, centre, scale, back, right, up_cam, zbuf = shade(glb, width, height, yaw, pitch)
    if layout_only:
        image = np.zeros_like(image)
        image[:] = np.array(BG)
    qimage = QImage(image.data, width, height, 3 * width, QImage.Format_RGB888).copy()
    painter = QPainter(qimage)
    painter.setRenderHint(QPainter.Antialiasing)

    if fbx_path is not None and Path(fbx_path).is_file():
        fbx = FBX(fbx_path)
        pen = QPen(QColor(*WIRE))
        pen.setWidthF(1.2 if layout_only else 1.0)
        pen.setCosmetic(True)
        painter.setPen(pen)
        def cam(point):
            rel = point - centre
            return np.array([np.dot(rel, right), np.dot(rel, up_cam), np.dot(rel, back)])

        def screen(c):
            return np.array([width / 2 + c[0] * scale, height / 2 - c[1] * scale])

        for a, b in fbx_edges(fbx):
            ca, cb = cam(a), cam(b)
            steps = max(2, int(np.linalg.norm(screen(cb) - screen(ca)) / 3))
            previous = None
            for t in np.linspace(0.0, 1.0, steps + 1):
                c = ca + (cb - ca) * t
                point = screen(c)
                xi, yi = int(point[0]), int(point[1])
                if not (0 <= xi < width and 0 <= yi < height):
                    previous = None
                    continue
                nearest = zbuf[max(0, yi - 1):yi + 2, max(0, xi - 1):xi + 2].max()
                # draw only where this edge sits on the visible surface
                if c[2] >= nearest - max(1e-3, abs(nearest) * 0.06):
                    if previous is not None:
                        painter.drawLine(QPointF(*previous), QPointF(*point))
                    previous = (point[0], point[1])
                else:
                    previous = None

    painter.setPen(QColor(*INK))
    painter.setFont(QFont("Microsoft YaHei UI", 15, QFont.DemiBold))
    painter.drawText(QRect(24, 18, width - 48, 30), Qt.AlignLeft, title)
    painter.setPen(QColor(*DIM))
    painter.setFont(QFont("Microsoft YaHei UI", 10))
    painter.drawText(QRect(24, 48, width - 48, 26), Qt.AlignLeft, subtitle)
    painter.end()
    out_path = Path(out_path)
    qimage.save(str(out_path))
    return out_path


def contact_sheet(items, out_path, columns=2, cell=(820, 600)):
    rows = (len(items) + columns - 1) // columns
    width, height = cell[0] * columns, cell[1] * rows
    sheet = QImage(width, height, QImage.Format_RGB888)
    sheet.fill(QColor(*BG))
    painter = QPainter(sheet)
    for index, path in enumerate(items):
        row, column = divmod(index, columns)
        tile = QImage(str(path))
        painter.drawImage(QRect(column * cell[0], row * cell[1],
                                cell[0] - 8, cell[1] - 8),
                          tile.scaled(cell[0] - 8, cell[1] - 8, Qt.KeepAspectRatio,
                                      Qt.SmoothTransformation))
    painter.end()
    sheet.save(str(out_path))
    return out_path


# --------------------------------------------------------------- conversion
def build(fixture, mode="ngons", ratio=0.10, tag=None):
    tag = tag or f"{fixture}-{mode}"
    root, home = fb.fresh_run(f"render-{tag}")
    loaded = fb.stage("load", fb.fixture(f"{fixture}.step"), root / "draft", home=home)
    leaves = [str(r["id"]) for r in loaded["tree"] if r["cad_faces"] > 0]
    saved = fb.stage(
        "commit", loaded["project"], root / "work.glb", "--work", root / "cache",
        request={"revision": loaded["revision"],
                 "edits": {leaf: {"ratio": ratio, "mode": mode} for leaf in leaves},
                 "output_format": "FBX"},
        request_path=root / "req.json", home=home,
    )
    out = {"root": root, "saved": saved}
    for fmt, name in (("GLB", "out.glb"), ("FBX", "out.fbx")):
        result = fb.stage(
            "export", saved["project"], root / name, "--work", root / "cache",
            request={"revision": saved["revision"], "output_format": fmt},
            request_path=root / "req.json", home=home,
        )
        out[fmt] = {"path": root / name, "counts": result["file_counts"]}
    return out


def main():
    app = QApplication.instance() or QApplication([])
    app.setFont(QFont("Microsoft YaHei UI", 10))
    shots = fb.HERE / "shots"
    shots.mkdir(exist_ok=True)
    plan = [
        ("cylinder", "ngons", "圆柱 10×40 · 允许四边/多边面", -0.9, 0.45),
        ("plate_holes", "ngons", "带 4 通孔 + 1 盲孔的板 · 多边面", -0.75, 0.95),
        ("plate_holes", "triangles", "同一块板 · 全三角面（对照）", -0.75, 0.95),
        ("fillet_box", "ngons", "倒角盒 · 多边面", -0.85, 0.55),
        ("torus", "ngons", "圆环 · 多边面", -0.9, 0.55),
        ("assembly", "ngons", "嵌套装配（板 + 两个销）", -0.85, 0.45),
    ]
    rendered = []
    for fixture, mode, title, yaw, pitch in plan:
        data = build(fixture, mode)
        counts = data["FBX"]["counts"]
        subtitle = (f"引擎三角面 {counts['engine_triangles']:,} · 可编辑面 {counts['polygons']:,}"
                    f"（四边 {counts['quads']:,} / 三边 {counts['triangles']:,}"
                    f" / 多边 {counts['ngons']:,}）")
        name = f"result-{fixture}-{mode}.png"
        path = draw_result(data["GLB"]["path"], data["FBX"]["path"], shots / name,
                           title, subtitle, yaw=yaw, pitch=pitch)
        rendered.append(path)
        print("rendered", path.name, "|", subtitle)
    sheet = contact_sheet(rendered, shots / "results-sheet.png")
    print("sheet", sheet)

    # topology-only comparison: the same part in all three layout modes
    layouts = []
    for mode, caption in (("triangles", "全三角面 · 128 面"),
                          ("quads_triangles", "四边+三角 · 82 面"),
                          ("ngons", "允许多边面 · 37 面")):
        data = build("plate_holes", mode, tag=f"layout-{mode}")
        counts = data["FBX"]["counts"]
        subtitle = (f"引擎三角面 {counts['engine_triangles']:,} · 可编辑面 "
                    f"{counts['polygons']:,}（四边 {counts['quads']:,} / 三边 "
                    f"{counts['triangles']:,} / 多边 {counts['ngons']:,}）")
        path = draw_result(data["GLB"]["path"], data["FBX"]["path"],
                           shots / f"layout-{mode}.png",
                           "同一块板的三种布线 · " + caption, subtitle,
                           yaw=-0.75, pitch=0.95, width=820, height=600,
                           layout_only=True)
        layouts.append(path)
        print("rendered", path.name, "|", subtitle)
    sheet2 = contact_sheet(layouts, shots / "layout-sheet.png", columns=3,
                           cell=(600, 470))
    print("sheet", sheet2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
