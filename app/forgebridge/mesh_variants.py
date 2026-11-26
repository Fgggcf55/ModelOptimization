"""Partition mesh instances by a user choice while preserving the node tree."""
import copy


def split_instances(scene, choices, default):
    """Mutate only this scene's in-memory JSON. Equal choices share a mesh.

    Reuse the original mesh slot for untouched occurrences, including nodes
    outside the active scene. Each new slot initially references the original
    accessors. The returned mapping records (original mesh, choice) by slot.
    """
    meshes = scene.data.get('meshes', [])
    original_count = len(meshes)
    users = {}
    for node_id, node in enumerate(scene.nodes):
        if 'mesh' in node:
            users.setdefault(node['mesh'], {}).setdefault(choices.get(node_id, default), []).append(node_id)
    variants = {mi: (mi, default) for mi in range(original_count)}
    for original, groups in users.items():
        first = default if default in groups else next(iter(groups))
        for choice, ids in groups.items():
            slot = original
            if choice != first:
                slot = len(meshes)
                meshes.append(copy.deepcopy(meshes[original]))
            variants[slot] = (original, choice)
            for node_id in ids:
                scene.nodes[node_id]['mesh'] = slot
    return variants


def mesh_counts(scene):
    """Triangle/vertex counts of each mesh without reading coordinate buffers."""
    accessors = scene.data.get('accessors', [])
    result = []
    for mesh in scene.data.get('meshes', []):
        faces = vertices = 0
        for p in mesh['primitives']:
            if p.get('mode', 4) == 4:
                vertices += accessors[p['attributes']['POSITION']]['count']
                faces += accessors[p.get('indices', p['attributes']['POSITION'])]['count']//3
        result.append((faces, vertices))
    return result


def part_rows(scene):
    counts = mesh_counts(scene)
    rows = []
    for node_id, parent, _ in scene.walk():
        node = scene.nodes[node_id]
        mesh = node.get('mesh')
        tris, vertices = counts[mesh] if mesh is not None else (0, 0)
        primitives = scene.data['meshes'][mesh]['primitives'] if mesh is not None else []
        info = next((p['extras']['forgebridgeCadParameters'] for p in primitives if 'forgebridgeCadParameters' in p.get('extras',{})), None)
        reason = next((p['extras']['forgebridgeCadFallback'] for p in primitives if 'forgebridgeCadFallback' in p.get('extras',{})), None)
        rows.append(dict(surface_parameters=info, cad_fallback=reason, id=node_id, parent=parent, name=node.get('name') or f'部件 {node_id+1}',
                         mesh=mesh, triangles=tris, vertices=vertices))
    return rows


class LayoutScene:
    """Give the FBX writer distinct definitions for instance-specific face layouts."""

    def __init__(self, scene, modes, default):
        self.source = scene
        self.nodes = [dict(n) for n in scene.nodes]
        self.data = dict(scene.data, nodes=self.nodes, meshes=list(scene.data.get('meshes', [])))
        self.roots = scene.roots
        self.path = getattr(scene, 'path', None)
        self.variants = split_instances(self, modes, default)

    def walk(self):
        return self.source.walk()

    def matrix(self, node):
        return self.source.matrix(node)

    def primitives(self, node):
        return self.source.primitives(node)
