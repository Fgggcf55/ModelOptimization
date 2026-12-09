"""Clip on the CAD face's native UV side at a pole, then weld its physical vertex."""
import argparse
from pathlib import Path

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve2d
from OCP.TopoDS import TopoDS
from shapely.geometry import Polygon

import _r196_trim_grid as grid
from _r201_seams import TARGET, run
from _r206_local_turn import local_turn
from _r208_pole_spacing import pole_weights


class PoleTrim:
    def __init__(self, face):
        self.surface, self.bounds, _, loops, _ = grid.faces[face - 1]
        self.poles = []
        for loop in loops:
            for key, _ in loop:
                edge = TopoDS.Edge_s(grid.edges.FindKey(key))
                if BRep_Tool.Degenerated_s(edge):
                    uv = self.ends(key)
                    point = np.array(self.surface.Value(*uv[0]).Coord())
                    assert np.linalg.norm(point - self.surface.Value(*uv[1]).Coord()) < 1e-6
                    self.poles.append(point)
        assert self.poles
        rings = []
        for loop in loops:
            ring = []
            for key, reverse in loop:
                xyz = grid.C._edge_samples(grid.edges.FindKey(key), grid.counts[key], grid.extra.get(key))
                uv = self.edge_uv(key, xyz)
                if reverse:
                    uv = uv[::-1]
                if ring:
                    np.testing.assert_allclose(ring[-1], uv[0], atol=1e-7, rtol=0)
                ring.extend(uv[bool(ring):])
            np.testing.assert_allclose(ring[0], ring[-1], atol=1e-7, rtol=0)
            rings.append(ring)
        self.domain = Polygon(rings[0], rings[1:])
        assert self.domain.is_valid

    def ends(self, key):
        edge = TopoDS.Edge_s(grid.edges.FindKey(key))
        curve = BRepAdaptor_Curve2d(edge, self.surface.Face())
        return [curve.Value(t).Coord() for t in (curve.FirstParameter(), curve.LastParameter())]

    def edge_uv(self, key, xyz):
        uv, = grid.C._surface_uv(self.surface, self.bounds, [xyz])
        uv = np.asarray(uv)
        ends = self.ends(key)
        for i in (0, -1):
            if any(np.linalg.norm(xyz[i] - pole) < 1e-6 for pole in self.poles):
                uv[i] = ends[i]
        return uv

    def weld(self, rings, owners, expected, face):
        for pole in self.poles:
            anchors = [point for sides, chain in expected.values() if face in sides
                       for point in (chain[0], chain[-1]) if np.linalg.norm(point - pole) < 1e-3]
            anchor, = np.unique(anchors, axis=0)
            for index in np.flatnonzero(owners == face - 1):
                ring = rings[index]
                on_pole = np.linalg.norm(ring - pole, axis=1) < 1e-3
                if on_pole.any():
                    ring[on_pole] = anchor
                    ring = ring[~(on_pole & np.roll(on_pole, 1))]
                    assert len(ring) >= 3 and (ring == anchor).all(axis=1).sum() == 1, (face, index, on_pole, ring, anchor)
                    rings[index] = ring


def experiment(folder):
    trims = {face: PoleTrim(face) for face in TARGET}

    def build(face):
        return local_turn(face, center_budget=True, direction_weights=pole_weights,
                          reclip_domain=trims[face].domain)

    run(folder, round_number=209, cell_builder=build, pole_trims=trims)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    experiment(parser.parse_args().output)
