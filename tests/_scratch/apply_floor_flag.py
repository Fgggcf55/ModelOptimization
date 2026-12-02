"""Mark a retention target the paving floor cannot reach, so the UI can say so.

Pure reporting: no geometry changes.  The count at the coarsest permitted step is
already probed by the budget search, so remember whether it cleared the target.
"""
import sys
from pathlib import Path

PATH = Path(__file__).resolve().parents[2] / "app/forgebridge/cad_cells.py"

OLD_PROBE = """        counts, estimate = _grid_counts(faces, edges, (hi, small, rough), budget, extras)
        if os.environ.get("FB_WIRE_DEBUG"):
            print("[grid] hi %.2f deg -> estimate %d" % (hi, estimate))"""
NEW_PROBE = """        counts, estimate = _grid_counts(faces, edges, (hi, small, rough), budget, extras)
        # Even the coarsest permitted step asks for more triangles than the ratio
        # allows: every surface is already down to its floor of one cell per
        # direction, and a smaller ratio cannot thin it further.
        trace["floor"] = estimate > target
        if os.environ.get("FB_WIRE_DEBUG"):
            print("[grid] hi %.2f deg -> estimate %d" % (hi, estimate))"""

OLD_PARAMS = """                "budget_adjusted": policy[0] != initial,"""
NEW_PARAMS = """                "budget_adjusted": policy[0] != initial,
                # The surfaces have a floor of one cell per direction.  A ratio
                # below it cannot be met by any step, and the caller should say
                # that rather than blame local detail.
                "target_unreachable": bool(trace.get("floor")),"""


def main():
    text = PATH.read_text(encoding="utf-8")
    if '"target_unreachable"' in text:
        print("already applied")
        return 0
    for old, new in ((OLD_PROBE, NEW_PROBE), (OLD_PARAMS, NEW_PARAMS)):
        if text.count(old) != 1:
            print("anchor not unique: %r" % old[:50])
            return 1
        text = text.replace(old, new)
    PATH.write_text(text, encoding="utf-8")
    print("applied")
    return 0


sys.exit(main())
