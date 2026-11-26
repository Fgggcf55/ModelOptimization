"""Detect partial planar meshes near physical boundaries of repaired solids.

Connectivity is diagnostic only: quantization never rewrites vertex attributes.
Only valid source solids containing a repaired face are inspected. A boundary
alone is not evidence of missing geometry; a trimmed CAD coverage witness is
required before any face can be replaced.
"""
import numpy as np
from OCP.BRep import BRep_Tool, BRep_Builder
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.GeomAbs import GeomAbs_Plane
from OCP.TopAbs import TopAbs_SOLID, TopAbs_FACE
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from .repair import recover_face, verify_surface
from .conformity import conform_repaired_edges


def physical_boundaries(faces, indices, tolerance=1e-8):
    """Return geometric edge keys and owners without welding the actual mesh."""
    groups = {}
    for index in indices:
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(faces[index], loc)
        if tri is None or not tri.NbTriangles():
            raise ValueError('Cannot audit a solid with an unmeshed face')
        points = np.array([tri.Node(i).Transformed(loc.Transformation()).Coord()
                           for i in range(1, tri.NbNodes()+1)])
        if not np.isfinite(points).all() or np.max(np.abs(points / tolerance)) >= 9e18:
            raise ValueError('Coordinates outside safe boundary audit range')
        quantized = np.rint(points / tolerance).astype(np.int64)
        for i in range(1, tri.NbTriangles()+1):
            ids = [j-1 for j in tri.Triangle(i).Get()]
            for a, b in ((0, 1), (1, 2), (2, 0)):
                key = tuple(sorted((tuple(quantized[ids[a]]), tuple(quantized[ids[b]]))))
                groups.setdefault(key, []).append(index)
    return {key: owners[0] for key, owners in groups.items() if len(owners) == 1}


def audit_repaired_solid_coverage(shape, faces, repaired_indices, linear, angle):
    """Recover witnessed planar omissions, atomically per valid source solid.

    A successful update must pass strict per-face checks and shared CAD-edge
    conformity, reduce physical boundary edges, and introduce no new ones.
    This bounded local audit is not a global coverage or topology certificate.
    """
    report = {'method': 'boundary_guided_trimmed_plane_coverage',
              'diagnostic_quantization_mm': 1e-8, 'solids': [], 'recovered_face_indices': []}
    solids = TopExp_Explorer(shape, TopAbs_SOLID)
    solid_number = 0
    visited_solids = []
    while solids.More():
        solid = TopoDS.Solid_s(solids.Current()); solids.Next()
        solid_number += 1
        if any(solid.IsSame(old) for old in visited_solids):
            continue
        visited_solids.append(solid)
        indices = []
        aliases = set()
        explorer = TopExp_Explorer(solid, TopAbs_FACE)
        while explorer.More():
            face = explorer.Current(); explorer.Next()
            matches = [i for i, candidate in enumerate(faces) if candidate.IsSame(face)]
            aliases.update(matches)
            if matches and matches[0] not in indices:
                indices.append(matches[0])
        if not aliases.intersection(repaired_indices):
            continue
        row = {'solid_index': solid_number, 'source_valid': bool(BRepCheck_Analyzer(solid).IsValid()),
               'accepted': False, 'checks': [], 'repairs': [], 'witnessed_incomplete_face_indices': []}
        report['solids'].append(row)
        if not row['source_valid']:
            row['reason'] = 'invalid_source_solid_not_modified'; continue
        originals = [BRep_Tool.Triangulation_s(face, TopLoc_Location()) for face in faces]
        changed = []
        try:
            before = physical_boundaries(faces, indices)
            row['boundary_edges_before'] = len(before)
            if not before:
                row.update(accepted=True, boundary_edges_after=0, reason='already_closed'); continue
            for index in sorted(set(before.values())):
                face = faces[index]
                if BRepAdaptor_Surface(face).GetType() != GeomAbs_Plane:
                    continue
                detail = {}
                checked = verify_surface(face, originals[index], linear, detail)
                row['checks'].append({'face_index': index, 'max_checked_error_mm': checked, **detail})
                if checked is not None or detail.get('reason') not in ('missing_surface_coverage', 'missing_boundary_coverage'):
                    continue
                row['witnessed_incomplete_face_indices'].append(index)
                attempt = {}
                result = recover_face(face, linear, angle, attempt)
                row['repairs'].append({'face_index': index, 'result': result, 'diagnostics': attempt})
                if not result:
                    raise ValueError('Witnessed incomplete plane has no accepted recovery')
                changed.append(index)
            if changed:
                conformity = conform_repaired_edges(faces, changed, linear)
                row['edge_conformity'] = conformity
                if not conformity.get('accepted'):
                    raise ValueError('Recovered partial plane failed shared-edge conformity')
                after = physical_boundaries(faces, indices)
                if len(after) >= len(before) or not set(after).issubset(before):
                    raise ValueError('Partial-plane recovery did not reduce boundaries without new gaps')
                row.update(accepted=True, boundary_edges_after=len(after), recovered_face_indices=changed)
                report['recovered_face_indices'].extend(changed)
            else:
                row.update(accepted=True, boundary_edges_after=len(before), reason='no_witnessed_planar_omission')
        except Exception as exc:
            # Roll back this entire local transaction, including conformity's
            # neighbour refinement. Preserve a usable source mesh on rejection.
            for face, tri in zip(faces, originals):
                if tri is not None:
                    BRep_Builder().UpdateFace(face, tri, True)
            row.update(accepted=False, reason=str(exc), recovered_face_indices=[])
    return report
