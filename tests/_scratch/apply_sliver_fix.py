"""Apply the "a planar boundary that bounds no area is skipped" fix to cad_cells.

Written as a script because the editor kept handing back a stale copy of the file
that still carried an unrelated, abandoned budget-search patch.  Runs from HEAD and
is idempotent.
"""
import sys
from pathlib import Path

PATH = Path(__file__).resolve().parents[2] / "app/forgebridge/cad_cells.py"

HELPER = '''def _flat_has_area(pos):
    """Is there a polygon here at all?

    A crack face -- one whose two boundary edges are the two sides of the same
    gap -- samples into a single segment: two points, both on one line, no
    interior.  ``_triangulate`` refuses it, correctly.  The refusal used to be
    raised as a part-wide failure, which dropped a 480,066-triangle definition
    onto the triangle reducer for the sake of a face that covers nothing; so ask
    first and skip it.  A ring whose samples are all collinear bounds no area
    either, whatever its point count.
    """
    if len(pos) < 3:
        return False
    from .polygon_merge import _plane_coordinates, _corners_of

    xy = _plane_coordinates(pos)
    if xy is None:
        return False
    return _corners_of(xy)[0] is not None


def _plane_mesh(plane, reverse, loops, samples):
    from .polygon_merge import _triangulate'''

OLD_HEAD = '''def _plane_mesh(plane, reverse, loops, samples):
    from .polygon_merge import _triangulate'''

OLD_TRI = '''        pos = bounds[0]
        tri = _triangulate(pos)
        if tri is None:
            raise UnsupportedSurface("planar boundary triangulation failed")'''

NEW_TRI = '''        pos = bounds[0]
        tri = _triangulate(pos)
        if tri is None:
            if not _flat_has_area(pos):
                if os.environ.get("FB_WIRE_DEBUG"):
                    print(
                        "[plane] %d samples bound no area; face skipped" % len(pos),
                        flush=True,
                    )
                return (
                    np.zeros((0, 3), dtype=float),
                    np.zeros((0, 3), dtype=np.int64),
                    np.zeros((0, 3), dtype=float),
                    [],
                )
            raise UnsupportedSurface("planar boundary triangulation failed")'''

OLD_CALL = "            p, t, n, groups = _plane_mesh(surf, reverse, loops, samples)"
NEW_CALL = OLD_CALL + '''
        if len(t) == 0:
            # A face that covers nothing -- a crack, or the lip of a zero-width fin
            # -- emits no triangles, and a run of zero length would only give the
            # merge an empty region to look at.
            continue'''


def main():
    text = PATH.read_text(encoding="utf-8")
    if "_flat_has_area" in text:
        print("already applied")
        return 0
    for old, new in ((OLD_HEAD, HELPER), (OLD_TRI, NEW_TRI), (OLD_CALL, NEW_CALL)):
        if text.count(old) != 1:
            print("anchor not unique: %r" % old[:40])
            return 1
        text = text.replace(old, new)
    PATH.write_text(text, encoding="utf-8")
    print("applied")
    return 0


sys.exit(main())
