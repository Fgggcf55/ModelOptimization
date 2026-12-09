"""Rank local splits on the native trim using one-sided normals at the collapsed side."""
import argparse
from pathlib import Path

import numpy as np

from _r201_seams import TARGET, run
from _r206_local_turn import local_turn
from _r208_pole_spacing import pole_weights
from _r209_pole_trim import PoleTrim


class NativeTrim(PoleTrim):
    def limit_normals(self, points, axis):
        # A pole has no unique surface normal. Probe the limit along this very
        # iso-line, inside the cell, without shifting a mesh vertex or divider.
        for end, neighbor in ((0, 1), (-1, -2)):
            point = self.surface.Value(*points[end]).Coord()
            if any(np.linalg.norm(point - pole) < 1e-6 for pole in self.poles):
                points[end, axis] += (points[neighbor, axis] - points[end, axis]) * 1e-4


def experiment(folder, *, round_number=210, probe_boundaries=False):
    trims = {face: NativeTrim(face) for face in TARGET}

    def build(face):
        return local_turn(face, center_budget=True, direction_weights=pole_weights,
                          native_trim=trims[face], probe_boundaries=probe_boundaries)

    run(folder, round_number=round_number, cell_builder=build, pole_trims=trims)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    experiment(parser.parse_args().output)
