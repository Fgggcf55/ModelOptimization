"""Carry the paving-floor flag across a refine retry.

The retry resets ``trace`` for the next attempt, so the flag raised on the rejected
step was lost and a part that is already at its floor reported nothing.
"""
import sys
from pathlib import Path

PATH = Path(__file__).resolve().parents[2] / "app/forgebridge/cad_cells.py"

OLD = """    attempt = settings
    refined = None
    trace = {}"""
NEW = """    attempt = settings
    refined = None
    floor = False
    trace = {}"""

OLD2 = """        except UnsupportedSurface as exc:
            last = exc"""
NEW2 = """        except UnsupportedSurface as exc:
            last = exc
            floor = floor or bool(trace.get("floor"))"""

OLD3 = """            if refined is None:
                refined = used"""
NEW3 = """            if refined is None:
                refined = used"""

OLD4 = """        if refined is not None:
            parameters = result[3]["cad_parameters"]"""
NEW4 = """        if floor:
            result[3]["cad_parameters"]["target_unreachable"] = True
        if refined is not None:
            parameters = result[3]["cad_parameters"]"""


def main():
    text = PATH.read_text(encoding="utf-8")
    if "floor = floor or bool" in text:
        print("already applied")
        return 0
    for old, new in ((OLD, NEW), (OLD2, NEW2), (OLD4, NEW4)):
        if text.count(old) != 1:
            print("anchor not unique: %r" % old[:60])
            return 1
        text = text.replace(old, new)
    PATH.write_text(text, encoding="utf-8")
    print("applied")
    return 0


sys.exit(main())
