"""Include the two bounding iso-lines in each clipped cell's CAD turn estimate."""
import argparse
from pathlib import Path

from _r210_native_refinement import experiment


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    experiment(parser.parse_args().output, round_number=211, probe_boundaries=True)
