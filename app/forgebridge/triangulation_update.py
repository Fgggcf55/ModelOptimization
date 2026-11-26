"""Transactional OCCT triangulation updates without losing edge representations.

The caller must exclusively own the shape while an update runs. Geometry and
coverage acceptance belong to the caller: these helpers preserve representation
state and retained vertex attributes, not a certificate of valid triangulation.
All indices, including node maps, are ONE BASED (OCCT convention).
"""
from __future__ import annotations

from operator import index as integer_index

from OCP.BRep import (BRep_PolygonOnTriangulation,
                      BRep_PolygonOnClosedTriangulation)
from OCP.Poly import (Poly_ListOfTriangulation, Poly_PolygonOnTriangulation,
                      Poly_Triangle)
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS


class TriangulationUpdateError(ValueError):
    """The proposed representation update cannot be applied safely."""


class TriangulationRollbackError(RuntimeError):
    """Rollback failed: the caller must stop export of this shape."""


def _accepted_validation(validate):
    if validate is None:
        return
    result = validate()
    if result is False or (isinstance(result, dict) and result.get('accepted') is False):
        detail = result.get('reason', 'candidate rejected') if isinstance(result, dict) else 'candidate rejected'
        raise TriangulationUpdateError('validation_failed: ' + str(detail))


def replace_triangle_indices(updates, validate=None):
    """Atomically replace same-count triangle indices *in the existing handles*.

    ``updates`` contains ``(triangulation, indices)`` pairs. Each indices row is
    a one-based OCCT triangle. Coordinates, UVs, normals, every edge polygon,
    inactive triangulations and handle identity are untouched. If any handle is
    shared, all its owners see the change; callers must supply the full audit
    scope. A read-only ``validate()`` callback may return False or raise to reject.
    Returns a JSON-safe accepted/rejected result; rollback failure raises.
    """
    staged = []
    try:
        for tri, rows in updates:
            if tri is None or any(tri is old for old, _, _ in staged):
                raise TriangulationUpdateError('null_or_duplicate_triangulation')
            rows = [tuple(integer_index(i) for i in row) for row in rows]
            if len(rows) != tri.NbTriangles():
                raise TriangulationUpdateError('triangle_count_changed_in_index_only_update')
            if any(len(row) != 3 or min(row) < 1 or max(row) > tri.NbNodes() or len(set(row)) != 3 for row in rows):
                raise TriangulationUpdateError('invalid_triangle_indices')
            original = [tri.Triangle(i).Get() for i in range(1, tri.NbTriangles()+1)]
            staged.append((tri, original, rows))
    except Exception as exc:
        return dict(accepted=False, reason=str(exc), rolled_back=False, mutated=False)
    changed = 0
    try:
        for tri, original, rows in staged:
            for i, (old, new) in enumerate(zip(original, rows), 1):
                if tuple(old) != new:
                    tri.SetTriangle(i, Poly_Triangle(*new))
                    changed += 1
        _accepted_validation(validate)
        return dict(accepted=True, updated_triangulations=len(staged),
                    changed_triangles=changed, attributes_preserved=True,
                    edge_representations_unchanged=True, mutated=bool(changed))
    except Exception as exc:
        try:
            for tri, original, _ in staged:
                for i, row in enumerate(original, 1):
                    tri.SetTriangle(i, Poly_Triangle(*row))
            for tri, original, _ in staged:
                if original != [tri.Triangle(i).Get() for i in range(1, tri.NbTriangles()+1)]:
                    raise RuntimeError('triangle_indices_not_restored')
        except Exception as rollback:
            raise TriangulationRollbackError('Triangle update failed (%s); rollback failed (%s)' % (exc, rollback)) from rollback
        return dict(accepted=False, reason=str(exc), rolled_back=True, mutated=False)


def _tri_list(items):
    result = Poly_ListOfTriangulation()
    for item in items:
        result.Append(item)
    return result


def _retained_attributes(old, new, mapping):
    if old.HasUVNodes() != new.HasUVNodes() or old.HasNormals() != new.HasNormals():
        raise TriangulationUpdateError('vertex_attribute_presence_changed')
    if old.IsDoublePrecision() != new.IsDoublePrecision():
        raise TriangulationUpdateError('coordinate_precision_changed')
    if set(mapping) != set(range(1, old.NbNodes()+1)):
        raise TriangulationUpdateError('node_map_must_cover_every_original_node')
    destinations = [int(i) for i in mapping.values() if i is not None]
    if len(set(destinations)) != len(destinations):
        raise TriangulationUpdateError('node_map_merges_retained_vertices')
    for src, dst in mapping.items():
        if dst is None:
            continue
        if not 1 <= int(dst) <= new.NbNodes():
            raise TriangulationUpdateError('node_map_destination_out_of_range')
        if old.Node(src).Coord() != new.Node(dst).Coord():
            raise TriangulationUpdateError('retained_vertex_position_changed')
        if old.HasUVNodes() and old.UVNode(src).Coord() != new.UVNode(dst).Coord():
            raise TriangulationUpdateError('retained_vertex_uv_changed')
        if old.HasNormals() and old.Normal(src).Coord() != new.Normal(dst).Coord():
            raise TriangulationUpdateError('retained_vertex_normal_changed')
    for i in range(1, new.NbTriangles()+1):
        row = new.Triangle(i).Get()
        if min(row) < 1 or max(row) > new.NbNodes() or len(set(row)) != 3:
            raise TriangulationUpdateError('invalid_candidate_triangle_indices')


def _mapped_polygon(polygon, mapping):
    if polygon is None:
        raise TriangulationUpdateError('null_edge_polygon')
    old = [polygon.Node(i) for i in range(1, polygon.NbNodes()+1)]
    if not old:
        raise TriangulationUpdateError('empty_edge_polygon')
    if mapping.get(old[0]) is None or mapping.get(old[-1]) is None:
        raise TriangulationUpdateError('cad_edge_polygon_endpoint_removed')
    keep = [i for i, node in enumerate(old, 1) if mapping[node] is not None]
    ids = [int(mapping[old[i-1]]) for i in keep]
    if len(ids) < 2 or any(a == b for a, b in zip(ids[:-1], ids[1:])):
        raise TriangulationUpdateError('edge_polygon_collapsed')
    candidate = Poly_PolygonOnTriangulation(len(ids), polygon.HasParameters())
    for i, (node, src) in enumerate(zip(ids, keep), 1):
        candidate.SetNode(i, node)
        if polygon.HasParameters():
            candidate.SetParameter(i, polygon.Parameter(src))
    candidate.Deflection(polygon.Deflection())
    return candidate


def replace_triangulations(updates, node_maps=None, validate=None):
    """Replace face meshes while preserving all unrelated OCCT representations.

    Each update is ``(face, old_tri, new_tri, triangulation_location)``. Optional
    ``node_maps`` is a parallel sequence of complete ``{old1: new1_or_None}``
    maps. None explicitly removes an interior edge sample, never a polygon end.
    Mapped vertices retain exact coordinates, UVs and normals; no implicit weld
    or parameter recomputation is performed. With no map, node counts must match.

    Every face's inactive triangulations and active selection are retained;
    references to the replaced handle are substituted in place. All curve and
    polygon representations on incident edges are preserved, including both
    polygon branches of periodic seams and representations on unrelated or
    inactive triangulations. Original representation objects remain available
    for rollback. Read-only ``validate()`` can reject the whole transaction.

    The caller must establish shared-edge ownership and geometric acceptance,
    including that removing samples preserves CAD boundary coverage. This helper
    does not infer that a float32 collapse makes a CAD edge dispensable.
    """
    staged_faces = []
    staged_edges = []
    polygons = 0
    seams = 0
    try:
        updates = list(updates)
        maps = list(node_maps) if node_maps is not None else [None] * len(updates)
        if len(maps) != len(updates):
            raise TriangulationUpdateError('node_maps_length_mismatch')
        old_to_new = {}
        for (face, old, new, location), mapping in zip(updates, maps):
            tf = face.TShape()
            if any(tf is previous['shape'] for previous in staged_faces):
                raise TriangulationUpdateError('duplicate_face_tshape')
            if old is None or new is None or old is new:
                raise TriangulationUpdateError('null_or_same_triangulation')
            original = list(tf.Triangulations())
            active = tf.ActiveTriangulation()
            if old not in original:
                raise TriangulationUpdateError('original_triangulation_not_attached_to_face')
            if new in original:
                raise TriangulationUpdateError('candidate_already_attached_to_face')
            # BRep_Tool's location includes the face placement and support-surface
            # location. It is checked without mutating the supplied out parameter.
            from OCP.BRep import BRep_Tool
            from OCP.TopLoc import TopLoc_Location
            observed = TopLoc_Location()
            BRep_Tool.Triangulations_s(face, observed)
            if not observed.IsEqual(location):
                raise TriangulationUpdateError('triangulation_location_mismatch')
            if mapping is None:
                if old.NbNodes() != new.NbNodes():
                    raise TriangulationUpdateError('node_count_changed_without_explicit_map')
                mapping = {i: i for i in range(1, old.NbNodes()+1)}
            else:
                mapping = {integer_index(k): (None if v is None else integer_index(v)) for k, v in mapping.items()}
            _retained_attributes(old, new, mapping)
            if old in old_to_new and old_to_new[old] != (new, mapping):
                raise TriangulationUpdateError('shared_triangulation_has_conflicting_candidates')
            old_to_new[old] = (new, mapping)
            candidate = [new if t is old else t for t in original]
            staged_faces.append(dict(shape=tf, face=face, original=original,
                                     active=active, candidate=candidate,
                                     candidate_active=new if active is old else active,
                                     modified=tf.Modified()))
        incident = []
        for row in staged_faces:
            it = TopExp_Explorer(row['face'], TopAbs_EDGE)
            while it.More():
                edge = TopoDS.Edge_s(it.Current())
                te = edge.TShape()
                if not any(te is old for old in incident):
                    incident.append(te)
                it.Next()
        for te in incident:
            original = list(te.Curves())
            candidate = []
            changed = False
            for rep in original:
                if not rep.IsPolygonOnTriangulation() or rep.Triangulation() not in old_to_new:
                    candidate.append(rep)
                    continue
                new, mapping = old_to_new[rep.Triangulation()]
                p1 = _mapped_polygon(rep.PolygonOnTriangulation(), mapping)
                polygons += 1
                if rep.IsPolygonOnClosedTriangulation():
                    p2 = _mapped_polygon(rep.PolygonOnTriangulation2(), mapping)
                    replacement = BRep_PolygonOnClosedTriangulation(p1, p2, new, rep.Location())
                    seams += 1
                    polygons += 1
                else:
                    replacement = BRep_PolygonOnTriangulation(p1, new, rep.Location())
                candidate.append(replacement)
                changed = True
            if changed:
                staged_edges.append(dict(shape=te, original=original, candidate=candidate,
                                         modified=te.Modified()))
    except Exception as exc:
        return dict(accepted=False, reason=str(exc), rolled_back=False, mutated=False)

    def set_representations(row, which):
        curves = row['shape'].ChangeCurves()
        curves.Clear()
        for rep in row[which]:
            curves.Append(rep)

    try:
        for row in staged_edges:
            set_representations(row, 'candidate')
            row['shape'].Modified(True)
        for row in staged_faces:
            row['shape'].Triangulations(_tri_list(row['candidate']), row['candidate_active'])
            row['shape'].Modified(True)
        for row in staged_faces:
            if list(row['shape'].Triangulations()) != row['candidate'] or row['shape'].ActiveTriangulation() is not row['candidate_active']:
                raise TriangulationUpdateError('face_representation_installation_mismatch')
        for row in staged_edges:
            if list(row['shape'].Curves()) != row['candidate']:
                raise TriangulationUpdateError('edge_representation_installation_mismatch')
        _accepted_validation(validate)
        return dict(accepted=True, updated_faces=len(staged_faces), updated_edges=len(staged_edges),
                    mapped_polygons=polygons, preserved_dual_polygon_seams=seams,
                    inactive_triangulations_preserved=True, retained_attributes_preserved=True,
                    unrelated_edge_representations_preserved=True, mutated=bool(staged_faces))
    except Exception as exc:
        try:
            for row in staged_edges:
                set_representations(row, 'original')
                row['shape'].Modified(row['modified'])
            for row in staged_faces:
                row['shape'].Triangulations(_tri_list(row['original']), row['active'])
                row['shape'].Modified(row['modified'])
            for row in staged_faces:
                if list(row['shape'].Triangulations()) != row['original'] or row['shape'].ActiveTriangulation() is not row['active']:
                    raise RuntimeError('face_representation_not_restored')
            for row in staged_edges:
                if list(row['shape'].Curves()) != row['original']:
                    raise RuntimeError('edge_representation_not_restored')
        except Exception as rollback:
            raise TriangulationRollbackError('Mesh update failed (%s); rollback failed (%s)' % (exc, rollback)) from rollback
        return dict(accepted=False, reason=str(exc), rolled_back=True, mutated=False)
