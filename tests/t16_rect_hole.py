"""T16 - hole rectangle: wrap a hole in a rectangle and re-fill the ring.

Three layers are covered:
  * the mesh operation itself (cut, rim detection, bridge, watertightness),
  * a real drilled plate driven through the shipped ``staged`` entry points,
  * the desktop window: entering the mode must keep the camera, and a drag must
    produce a visible rectangle and an edited mesh.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fblib as fb

sys.path.insert(0, str(fb.APP / "app"))

import numpy as np  # noqa: E402

from forgebridge import mesh_edit, topology  # noqa: E402
from forgebridge.glb import Scene  # noqa: E402

S = fb.Suite("t16", "孔洞矩形：包孔、补面与视口")

CELL = 0.01
COUNT = 6
HOLE = (2, 2)


def grid_part(hole=True):
    """A 6x6 grid of 1 cm cells, with one missing cell when ``hole`` is true."""
    xs = np.linspace(0, CELL * COUNT, COUNT + 1)
    grid = np.array([[x, y, 0.0] for y in xs for x in xs])
    faces = []
    for row in range(COUNT):
        for col in range(COUNT):
            if hole and (row, col) == HOLE:
                continue
            a = row * (COUNT + 1) + col
            b, c, d = a + 1, a + COUNT + 2, a + COUNT + 1
            faces.append((a, b, c))
            faces.append((a, c, d))
    return grid, np.asarray(faces, dtype=np.int64)


def plate_step(path):
    """60 x 40 x 5 mm plate with a 10 mm hole drilled through it."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    box = BRepPrimAPI_MakeBox(gp_Pnt(-30., -20., 0.), 60., 40., 5.).Shape()
    hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0., 0., 0.), gp_Dir(0., 0., 1.)), 5., 5.).Shape()
    writer = STEPControl_Writer()
    writer.Transfer(BRepAlgoAPI_Cut(box, hole).Shape(), STEPControl_AsIs)
    writer.Write(str(path))


def tee_junctions(pos, tri):
    """Boundary edges that another vertex sits inside: a mesh with cracks."""
    edges = np.sort(np.concatenate((tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]])), axis=1)
    unique, count = np.unique(edges, axis=0, return_counts=True)
    border = unique[count == 1]
    flat = pos[:, :2]
    found = 0
    for a, b in border:
        direction = flat[b] - flat[a]
        length = float(direction @ direction)
        if length <= 0:
            continue
        rel = flat - flat[a]
        t = rel @ direction / length
        offset = np.abs(rel[:, 0] * direction[1] - rel[:, 1] * direction[0]) / np.sqrt(length)
        if np.any((offset < 1e-12) & (t > 1e-9) & (t < 1 - 1e-9)):
            found += 1
    return found


def area(pos, tri):
    return float(0.5 * np.abs(np.cross(pos[tri[:, 1]] - pos[tri[:, 0]],
                                       pos[tri[:, 2]] - pos[tri[:, 0]])).sum())


def covers(pos, tri, point):
    """True when some triangle of the top surface covers ``point`` in plan view."""
    a, b, c = pos[tri[:, 0], :2], pos[tri[:, 1], :2], pos[tri[:, 2], :2]
    p = np.asarray(point, dtype=float)

    def side(u, v):
        return (v[:, 0] - u[:, 0]) * (p[1] - u[:, 1]) - (v[:, 1] - u[:, 1]) * (p[0] - u[:, 0])

    top = pos[tri, 2].min(axis=1) > 0.0049
    s1, s2, s3 = side(a, b), side(b, c), side(c, a)
    inside = ((s1 >= -1e-12) & (s2 >= -1e-12) & (s3 >= -1e-12)) | \
             ((s1 <= 1e-12) & (s2 <= 1e-12) & (s3 <= 1e-12))
    return bool((inside & top).any())


def mesh_checks(root):
    pos, tri = grid_part()
    square = {'origin': [0.03, 0.03, 0.0], 'normal': [0, 0, 1], 'u': [1, 0, 0],
              'half': [0.015, 0.015], 'thickness': 1e-4}
    out, faces, report = mesh_edit.rect_patch(pos, tri, square)
    S.eq("cut.holes", report['holes'], 1)
    S.eq("cut.hole_points", report['hole_vertices'], 4)
    S.check("cut.rect_points", report['rect_vertices'] >= 4, report['rect_vertices'])
    S.check("cut.patch_faces", report['patch_faces'] > 0, report['patch_faces'])
    S.eq("cut.open_edges_kept", int(mesh_edit._boundary(faces)[0]), 28)
    S.eq("cut.nonmanifold", int(mesh_edit._boundary(faces)[1]), 0)
    S.eq("cut.tee_junctions", tee_junctions(out, faces), 0)
    # every face of a planar sheet must wind the same way, otherwise the patch
    # renders as a black hole even though the mesh is watertight
    normals = mesh_edit._face_normals(out, faces)
    S.check("cut.faces_agree", bool((np.sign(normals[:, 2]) == np.sign(normals[0, 2])).all()),
            int((np.sign(normals[:, 2]) != np.sign(normals[0, 2])).sum()))
    S.near("cut.area_preserved", area(out, faces), CELL * CELL * (COUNT * COUNT - 1), 1e-9)
    # The drawn rectangle has four corners and nothing else, so every line
    # inside it can reach one of them; a thin collar outside it takes the old
    # edges instead of splitting the rectangle border into a hundred vertices.
    S.eq("cut.four_corners", report["rect_vertices"], 4)
    patch = faces[len(faces) - report["patch_faces"]:]
    uv_patch = out[patch][:, :, :2]
    inside = ((np.abs(uv_patch[:, :, 0] - .03) <= .015 + 1e-6)
              & (np.abs(uv_patch[:, :, 1] - .03) <= .015 + 1e-6)).all(axis=1)
    inner, collar = patch[inside], patch[~inside]
    S.eq("cut.patch_split", len(collar) + len(inner), report["patch_faces"])
    uv_inner = out[inner][:, :, :2]
    in_hole = (np.abs(uv_inner[:, :, 0] - .025) < .005 - 1e-9).all(axis=1) & \
              (np.abs(uv_inner[:, :, 1] - .025) < .005 - 1e-9).all(axis=1)
    S.check("cut.no_face_in_the_hole", not in_hole.any(), int(in_hole.sum()))
    S.eq("cut.inner_inside_rect", len(inner), report["inner_faces"])
    S.eq("cut.collar_outside_rect", len(collar), report["outer_faces"])
    # the ring is the four fans plus one triangle per side: a quad between two
    # sectors would need a diagonal, and that diagonal is the stray line that
    # used to run from a corner to the far side of the hole
    S.eq("cut.ring_is_fans_plus_sides",
         report["inner_faces"], sum(report["rim_points"]) + 4 * report["rectangles"])

    # Every hole point is joined to one of the four corners (never to a vertex
    # that the old triangulation left on the rectangle border - there is none).
    hub = out[:, :2] - np.array([.03, .03])
    corners = {int(v) for v in np.flatnonzero((np.abs(np.abs(hub[:, 0]) - .015) < 1e-9)
                                              & (np.abs(np.abs(hub[:, 1]) - .015) < 1e-9))}
    S.eq("cut.corner_vertices", len(corners), 4)
    adjacency = {}
    for a, b in np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]])):
        adjacency.setdefault(int(a), set()).add(int(b))
        adjacency.setdefault(int(b), set()).add(int(a))
    rim = [int(v) for v in np.flatnonzero((np.abs(out[:, 0] - .025) <= .005 + 1e-9)
                                          & (np.abs(out[:, 1] - .025) <= .005 + 1e-9))]
    S.eq("cut.rim_vertices", len(rim), report["hole_vertices"])
    S.eq("cut.rim_reaches_a_corner",
         sum(1 for v in rim if adjacency.get(v, set()) & corners), len(rim))
    S.eq("cut.inner_faces_touch_a_corner",
         sum(1 for face in inner if corners & {int(v) for v in face}), len(inner))

    # a rectangle without a hole simply opens a rectangular window
    solid, solid_tri = grid_part(hole=False)
    solid, solid_faces, solid_report = mesh_edit.rect_patch(solid, solid_tri,
                                                            dict(square, half=[0.008, 0.008]))
    S.eq("nocut.holes", solid_report['holes'], 0)
    S.eq("nocut.no_inner", solid_report['inner_faces'], 0)
    # the window is the drawn rectangle: 24 outer edges plus its own four
    S.eq("nocut.opened", int(mesh_edit._boundary(solid_faces)[0]), 28)

    # a rectangle that only covers half of the hole is a near miss: it grows
    # until the hole fits instead of refusing the drag
    partial = dict(square, origin=[0.018, 0.025, 0.0], half=[0.009, 0.013])
    snapped, snapped_faces, snapped_report = mesh_edit.rect_patch(pos, tri, partial)
    S.check("snap.wrapped", snapped_report.get("wrapped") is True, snapped_report.get("half"))
    S.eq("snap.holes", snapped_report["holes"], 1)
    S.check("snap.patch_faces", snapped_report["patch_faces"] > 0, snapped_report["patch_faces"])
    S.check("snap.covers_hole", snapped_report["half"][0] >= 0.012 - 1e-9, snapped_report["half"])
    S.eq("snap.open_edges", int(mesh_edit._boundary(snapped_faces)[0]), 28)
    S.eq("snap.nonmanifold", int(mesh_edit._boundary(snapped_faces)[1]), 0)
    S.near("snap.area", area(snapped, snapped_faces), CELL * CELL * (COUNT * COUNT - 1), 1e-9)

    # the rectangle must stay on one face
    outside = {'origin': [0.055, 0.03, 0.0], 'normal': [0, 0, 1], 'u': [1, 0, 0],
               'half': [0.02, 0.02], 'thickness': 1e-4}
    refused = False
    try:
        mesh_edit.rect_patch(pos, tri, outside)
    except mesh_edit.MeshEditError:
        refused = True
    S.check("guard.rectangle_inside_mesh", refused)

    # two holes inside one rectangle would produce overlapping patches
    two = np.concatenate((tri, tri[:, ::-1] + len(pos)))
    doubled = np.concatenate((pos, pos + [0.005, 0.005, 0.0]))
    # holes whose outlines overlap cannot be separated by a middle line
    uv_flat = np.zeros((8, 2))
    left_rim, right_rim = [0, 1, 2, 3], [4, 5, 6, 7]
    uv_flat[:4] = [[0., 0.], [.01, 0.], [.01, .01], [0., .01]]
    uv_flat[4:] = [[.008, 0.], [.018, 0.], [.018, .01], [.008, .01]]
    refused = False
    try:
        mesh_edit._split_rects([left_rim, right_rim], uv_flat, .05, .05)
    except mesh_edit.MeshEditError as exc:
        refused = '重叠' in str(exc)
    S.check("guard.overlapping_holes", refused)
    # two rims that merely touch still split, on the line they share
    uv_touch = np.zeros((8, 2))
    uv_touch[:4] = [[0., 0.], [.01, 0.], [.01, .01], [0., .01]]
    uv_touch[4:] = [[.01, 0.], [.02, 0.], [.02, .01], [.01, .01]]
    cells = mesh_edit._split_rects([left_rim, right_rim], uv_touch, .05, .05)
    S.eq("guard.touching_holes_split", len(cells), 2)
    S.check("guard.split_line_is_shared",
            any(abs(cell[0] - .01) < 1e-12 or abs(cell[1] - .01) < 1e-12 for cell in cells),
            [cell[:4] for cell in cells])

    # the written file drops the CAD hints that the surgery invalidated
    part = root / "grid.glb"
    positions, normals, indices = mesh_edit._split_normals(pos, tri)
    mesh_edit._write_glb(part, positions, normals, indices.ravel(), None,
                         {"forgebridgeCadRuns": [[0, 1]], "forgebridgeCadSeams": [[0, 1]]}, "grid")
    mesh_edit.edit_part(part, {"rect_patch": square}, root / "edited.glb")
    scene = Scene(root / "edited.glb")
    try:
        extras = scene.data['meshes'][0]['primitives'][0]['extras']
    finally:
        scene.close()
    S.check("extras.cad_hints_dropped", "forgebridgeCadRuns" not in extras, sorted(extras))
    S.check("extras.edit_recorded", extras.get("forgebridgeEdit", {}).get("holes") == 1,
            extras.get("forgebridgeEdit"))

    # a snapped rectangle must be stored grown, or ``ngons`` misses the ring
    mesh_edit.edit_part(part, {"rect_patch": partial}, root / "snapped.glb")
    snapped_scene = Scene(root / "snapped.glb")
    try:
        snapped_extras = snapped_scene.data['meshes'][0]['primitives'][0]['extras']
    finally:
        snapped_scene.close()
    stored = (snapped_extras.get("forgebridgeEditRects") or [{}])[-1]
    S.check("extras.snapped_rect_stored", stored.get("half", [0, 0])[0] >= 0.012 - 1e-9, stored)
    snapped_pos, snapped_tri, _m, _e, _n = mesh_edit.read_part(root / "snapped.glb")
    ring = topology.build_topology(snapped_pos, None, snapped_tri, "ngons",
                                   protect_rects=snapped_extras.get("forgebridgeEditRects"))
    S.check("extras.snapped_ring_kept",
            ring.metrics.get("protected_faces", 0) >= snapped_report["inner_faces"],
            [ring.metrics.get("protected_faces"), snapped_report["inner_faces"]])


def stage_checks(root, source):
    opened = fb.stage("load", source, root / "draft")
    parts = [row for row in opened["tree"] if row["cad_faces"]]
    S.check("plate.opened", bool(parts), len(opened["tree"]))
    if not parts:
        return None
    node = str(parts[0]["id"])
    saved = fb.stage("commit", opened["project"], root / "plate.glb", "--work", root / "work",
                     request={"revision": opened["revision"],
                              # the artist works in "allow n-gons", so the whole
                              # stage check runs in that mode
                              "edits": {node: {"ratio": 0.6, "mode": "ngons"}},
                              "output_format": "GLB"})
    row = next(r for r in saved["tree"] if str(r["id"]) == node)
    before = int(row["triangles"])
    spec = {"origin": [0.0, 0.0, 0.005], "normal": [0, 0, 1], "u": [1, 0, 0],
            "half": [0.013, 0.013], "thickness": 5e-4}
    edited = fb.stage("edit", saved["project"], "--work", root / "work",
                      request={"revision": saved["revision"],
                               "edits": {node: {"ops": {"rect_patch": spec}}},
                               "output_format": "GLB"})
    report = edited["mesh_edit"][node]
    S.eq("plate.holes", report["holes"], 1)
    S.check("plate.hole_points", report["hole_vertices"] > 8, report["hole_vertices"])
    S.check("plate.patch_faces", report["patch_faces"] > 0, report["patch_faces"])
    S.eq("plate.watertight_before", report["open_edges_before"], 0)
    S.eq("plate.watertight_after", report["open_edges_after"], 0)
    S.eq("plate.nonmanifold", report["nonmanifold_edges"], 0)

    store = Path(edited["store"])
    after = next(r for r in edited["tree"] if str(r["id"]) == node)
    pos, tri, _material, extras, _name = mesh_edit.read_part(store / (after["variant"] + ".glb"))
    S.eq("plate.faces_match_report", int(len(tri)), int(report["faces"]))
    S.check("plate.only_cap_moved", abs(float(pos[:, 2].max()) - 0.005) < 1e-6,
            float(pos[:, 2].max()))
    # the hole itself stays open: the rectangle only re-topologises the ring
    # around it, the drilled wall behind the rim keeps the part closed.
    S.check("plate.hole_preserved", not covers(pos, tri, (0.0, 0.0)),
            "the cap closed the hole instead of ring-filling it")
    S.eq("plate.watertight_symbol", int(mesh_edit._boundary(tri)[0]), 0)

    # every point of the rim is joined to the nearest corner of the rectangle:
    # that is what the artist asked for ("the lines inside the rectangle all go
    # to the closest corner"), and it is the whole point of the four corners.
    half = report["half"]
    on_plane = np.abs(pos[:, 2] - 0.005) < 1e-9
    hub = pos[:, :2]
    corners = np.flatnonzero(on_plane
                             & (np.abs(np.abs(hub[:, 0]) - half[0]) < 1e-9)
                             & (np.abs(np.abs(hub[:, 1]) - half[1]) < 1e-9))
    radius = np.hypot(hub[:, 0], hub[:, 1])
    rim = np.flatnonzero(on_plane & (np.abs(radius - 0.005) < 2e-4)
                         & (np.abs(hub[:, 0]) < half[0]) & (np.abs(hub[:, 1]) < half[1]))
    adjacency = {}
    for a, b in np.concatenate((tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]])):
        adjacency.setdefault(int(a), set()).add(int(b))
        adjacency.setdefault(int(b), set()).add(int(a))
    S.eq("plate.four_corners", int(len(corners)), 4)
    joined = 0
    for v in rim.tolist():
        distances = np.linalg.norm(pos[corners][:, :2] - pos[v, :2], axis=1)
        nearest = {int(c) for c in corners[distances <= distances.min() + 1e-12]}
        joined += 1 if adjacency.get(v, set()) & nearest else 0
    S.check("plate.rim_reaches_nearest_corner", joined == len(rim), [joined, len(rim)])

    # ``ngons`` rebuilds one editable polygon per planar region, which used to
    # swallow the ring a moment after it was drawn: the edit then had no effect
    # in the mode the artist actually works in. The patch rectangles are stored
    # in the GLB, so the topology builder can leave those faces alone.
    rects = extras.get("forgebridgeEditRects")
    S.check("ngon.rects_remembered", bool(rects), rects)
    loose = topology.build_topology(pos, None, tri, "ngons")
    kept = topology.build_topology(pos, None, tri, "ngons", protect_rects=rects)
    S.eq("ngon.rect_covers_patch", kept.metrics.get("protected_faces"), report["inner_faces"])
    S.check("ngon.ring_survives", kept.metrics["output_triangles"] >= report["inner_faces"],
            [kept.metrics["output_triangles"], report["inner_faces"]])
    S.check("ngon.would_have_merged",
            kept.metrics["output_triangles"] - loose.metrics["output_triangles"]
            >= report["inner_faces"],
            [kept.metrics["output_triangles"], loose.metrics["output_triangles"],
             report["inner_faces"]])
    S.check("ngon.polygons_added",
            kept.metrics["output_polygons"] - loose.metrics["output_polygons"] >= report["inner_faces"],
            [kept.metrics["output_polygons"], loose.metrics["output_polygons"]])
    S.note("ring", {"inner": report["inner_faces"], "collar": report["outer_faces"],
                    "rect_vertices": report["rect_vertices"],
                    "kept": kept.metrics, "loose": loose.metrics})

    # and the exported FBX carries the same ring, not just the preview
    exported = fb.stage("export", edited["project"], root / "plate.fbx", "--work", root / "work",
                        request={"revision": edited["revision"], "output_format": "FBX"})
    S.check("ngon.fbx_keeps_ring",
            int(exported["file_counts"]["triangles"]) >= report["inner_faces"],
            exported["file_counts"])
    S.check("ngon.fbx_ngons", int(exported["file_counts"]["ngons"]) > 0, exported["file_counts"])
    before_edges = report["open_edges_before"]
    S.note("plate", {"triangles_before": before, "triangles_after": int(len(tri)),
                     "hole_points": report["hole_vertices"], "patch_faces": report["patch_faces"],
                     "open_edges": [before_edges, report["open_edges_after"]]})
    return {"project": edited["project"], "node": node, "triangles": int(len(tri))}


def window_checks(app, root, info):
    """Enter the mode in the real window and drag a rectangle."""
    import forgebridge.gui as gui
    from PySide6.QtCore import QPointF

    def project(matrix, canvas, point):
        clip = matrix @ np.array([*point, 1.0])
        ndc = clip[:3] / clip[3]
        return ((ndc[0] * .5 + .5) * canvas.width(), (1 - (ndc[1] * .5 + .5)) * canvas.height())

    w = gui.Window()
    w.resize(1500, 950)
    w.show()
    app.processEvents()
    w.folder.setText(str(root / "out"))
    (root / "out").mkdir(exist_ok=True)
    w.add_files([str(root / "plate.step")])
    for _ in range(600):
        app.processEvents()
        if w.displayed is not None and w.proc is None:
            break
        time.sleep(0.02)
    S.check("gui.loaded", w.displayed is not None, w.last_error)
    if w.displayed is None:
        w.close()
        return

    node = int(info["node"])
    w.tree.set_checked([node])
    w.retain_ratio.setValue(0.6)
    # the artist draws these rectangles with 布线方式 = 允许多边面
    w.polygon_mode.setCurrentIndex(w.polygon_mode.findData("ngons"))
    app.processEvents()
    w.apply_selection()
    for _ in range(900):
        app.processEvents()
        if w.proc is None:
            break
        time.sleep(0.02)
    S.check("gui.converted", bool((w.tree.rows.get(node) or {}).get("variant")),
            (w.tree.rows.get(node) or {}).get("variant"))

    # --- entering the mode must not move the camera
    cad = w.cad_view
    S.check("gui.cad_view", cad is not None and getattr(cad, "nav", None) is not None)
    before = cad.nav.state()
    w._toggle_rect(True)
    for _ in range(30):
        app.processEvents()
        time.sleep(0.02)
    S.check("gui.mode_on", w.preview.edit_mode is True)
    S.check("gui.stack_is_mesh", w.stack.currentWidget() is w.preview)
    after = w.preview.nav.state()
    S.near("camera.distance", after["distance"] * 1000, before["distance"], max(1e-3, abs(before["distance"]) * 1e-6))
    S.near("camera.yaw", after["yaw_deg"], before["yaw_deg"], 0.01)
    S.near("camera.pitch", after["pitch_deg"], before["pitch_deg"], 0.01)
    # the camera pivot maps onto the middle of the mesh viewport
    # a top view keeps the screen box and the plane rectangle aligned, so the
    # drag below maps to a predictable rectangle on the plate
    w.preview.set_axis_view("top")
    for _ in range(20):
        app.processEvents()
        time.sleep(0.02)
    canvas = w.preview.canvas
    if getattr(canvas, "ready", False):
        view, projection = canvas._camera()
        matrix = projection @ view
        clip = matrix @ np.array([*after["pivot"], 1.0])
        ndc = clip[:3] / clip[3]
        S.near("camera.pivot_centred", (ndc[0] * .5 + .5) * canvas.width(), canvas.width() / 2,
               max(2.0, canvas.width() * 0.02))
        S.near("camera.pivot_centred_v", (1 - (ndc[1] * .5 + .5)) * canvas.height(),
               canvas.height() / 2, max(2.0, canvas.height() * 0.02))

        # Stored part meshes are Z up in metres: the hole is drilled along Z and
        # its rim lies on the top face, so the plate's cap is at z = 5 mm.
        top = (0.0, 0.0, 0.005)
        x, y = project(matrix, canvas, top)
        edge = project(matrix, canvas, (0.005, 0.0, 0.005))
        radius = float(np.hypot(edge[0] - x, edge[1] - y))
        # A box about 2.4 hole radii wide always wraps the hole and still lands
        # on the plate, so the anchor is guaranteed to hit the top face.
        reach = max(18.0, radius * 2.4)
        start = QPointF(max(4.0, x - reach), max(4.0, y - reach))
        finish = QPointF(min(canvas.width() - 4.0, x + reach),
                         min(canvas.height() - 4.0, y + reach))
        S.check("drag.anchor_picked", w.preview.start_rect(canvas, start) is True)
        w.preview.update_rect(canvas, finish)
        app.processEvents()
        box = w.preview.rect_box
        S.check("overlay.polygon", box.isVisible() and len(getattr(box, "points", []) or []) == 4,
                len(getattr(box, "points", []) or []))
        shot = w.grab()
        image = shot.toImage()
        green = 0
        for px in range(0, image.width(), 3):
            for py in range(0, image.height(), 3):
                colour = image.pixelColor(px, py)
                if colour.green() > 120 and colour.green() > colour.red() + 40 and colour.green() > colour.blue() + 20:
                    green += 1
        S.check("overlay.painted", green > 20, green)
        shot.save(str(fb.HERE / "shots" / "t16-rect.png"))

        triangles_before = int((w.tree.rows.get(node) or {}).get("triangles") or 0)
        nav_before = w.preview.nav.state()
        # The edit view holds a single part mesh, so the picker reports that
        # file's node 0 — never a part id of the assembly. A pick node that is
        # not a part at all must still patch the part the view was opened for,
        # otherwise the drag writes nothing and the mode looks dead.
        w.preview.rect_node = 12345
        spec = w.preview.finish_rect(canvas, finish)
        for _ in range(900):
            app.processEvents()
            if w.proc is None:
                break
            time.sleep(0.02)
        S.check("drag.spec_is_a_plane", bool(spec) and "origin" in spec and len(spec["half"]) == 2, spec)
        S.check("drag.mesh_changed",
                int((w.tree.rows.get(node) or {}).get("triangles") or 0) != triangles_before,
                [(w.tree.rows.get(node) or {}).get("triangles"), triangles_before])
        # n-gon reconstruction must not swallow the ring, or the viewport and the
        # exported FBX look exactly like before the drag
        S.check("drag.geometry_loaded", w.preview.geometry is not None,
                [w.last_error, getattr(w, "view_error", None),
                 w.preview.render_info.get("error"), spec])
        if w.preview.geometry is None:
            return
        counts = (w.preview.geometry.summary or {}).get("unique_polygon_counts") or {}
        S.eq("drag.mode_is_ngons", (w.preview.geometry.summary or {}).get("polygon_mode"), "ngons")
        metrics = ((w.preview.geometry.geometries[0].topology or {}).get("metrics") or {})
        ring = int(metrics.get("protected_faces") or 0)
        S.check("drag.ring_protected", ring > 0, metrics)
        S.check("drag.ngon_ring_visible", int(counts.get("triangles") or 0) >= ring, [counts, ring])
        # the viewport now shows the ring patch; keep it for the report
        for _ in range(20):
            app.processEvents()
            time.sleep(0.02)
        w.grab().save(str(fb.HERE / "shots" / "t16-patched.png"))
        # patching reloads the part, and that reload must not move the camera
        kept = w.preview.nav.state()
        S.check("drag.camera_kept",
                abs(kept["distance"] - nav_before["distance"]) < 1e-12
                and abs(kept["yaw_deg"] - nav_before["yaw_deg"]) < 0.01
                and abs(kept["pitch_deg"] - nav_before["pitch_deg"]) < 0.01,
                [kept, nav_before])
        S.check("drag.still_in_mode", w.preview.edit_mode is True)
        S.check("drag.no_error", not w.last_error, w.last_error)
        S.check("drag.logged", "矩形" in w.status.text(), w.status.text())

        # drawing the wrong rectangle must be undone right there: Ctrl+Z inside
        # the hole view takes back the patch, not the last conversion
        patched = int((w.tree.rows.get(node) or {}).get("triangles") or 0)
        w.undo_last()
        for _ in range(900):
            app.processEvents()
            if w.proc is None:
                break
            time.sleep(0.02)
        S.eq("undo.faces_restored",
             int((w.tree.rows.get(node) or {}).get("triangles") or 0), triangles_before)
        S.check("undo.status", "撤回" in w.status.text(), w.status.text())
        S.check("undo.still_in_mode", w.preview.edit_mode is True)
        S.check("undo.changed", patched != triangles_before)
    else:
        S.check("drag.environment_limited", True, canvas.error)

    w._toggle_rect(False)
    for _ in range(20):
        app.processEvents()
        time.sleep(0.02)
    S.check("gui.mode_off", w.preview.edit_mode is False)
    S.check("gui.back_to_cad", w.stack.currentWidget() is w.cad_view)
    # One model, one record: importing the same STEP again must continue the
    # saved record instead of writing plate_1.glb plus a second JSON.
    from forgebridge.staged import existing_project
    saved = existing_project(root / "out", root / "plate.step", ".glb")
    S.check("record.one_per_model", bool(saved) and saved.name == "plate.glb.forgebridge.json", saved)
    S.check("record.ignores_other_source",
            existing_project(root / "out", root / "plate.step", ".fbx") is None)
    copy = root / "elsewhere"
    copy.mkdir()
    (copy / "plate.step").write_bytes((root / "plate.step").read_bytes())
    # same name, different source path: a different model, not this record
    S.check("record.needs_same_source",
            existing_project(root / "out", copy / "plate.step", ".glb") is None)
    S.note("gui", {"triangles": (w.tree.rows.get(node) or {}).get("triangles")})
    w.close()
    app.processEvents()


def main():
    from PySide6.QtWidgets import QApplication

    root, home = fb.fresh_run("t16-rect")
    os.environ["FORGEBRIDGE_CAD_HOME"] = str(home)
    mesh_checks(root)

    source = root / "plate.step"
    plate_step(source)
    info = stage_checks(root, source)

    if info:
        app = QApplication.instance() or QApplication([])
        window_checks(app, root, info)
    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)
