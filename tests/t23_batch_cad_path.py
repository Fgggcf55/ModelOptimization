"""T23 - `batch_convert.py` must actually reach the CAD path.

The batch CLI accepted `--ratio` and stored it in `conversion_options`, but the child
command never carried it, so `simplification.py` saw no reduction, skipped
`tessellate`, and every command-line conversion stayed on the plain mesh path
(rounds 130-133).  Two checks pin the fix:

1. without `--ratio` the output is the untouched source mesh (`unchanged`);
2. with `--ratio` the report says the CAD iso-cell path ran, the child command really
   carried `--retain-ratio`, and the triangle count moved.

The sidecar is also read back as UTF-8: the batch tool used to rewrite it with the
locale code page, which made every Chinese path an undecodable file.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fblib as fb


def batch(out, *args):
    result = fb.run_py([fb.APP / "batch_convert.py", out, fb.fixture("quarter_cyl.step"), *args],
                       cwd=fb.APP)
    report = out / "quarter_cyl.json"
    data = None
    error = None
    if report.is_file():
        try:
            data = json.loads(report.read_text(encoding="utf-8"))
        except ValueError as exc:
            error = str(exc)
    return {"ok": result["returncode"] == 0, "returncode": result["returncode"],
            "stdout": result["stdout"], "stderr": result["stderr"],
            "report": data, "decode_error": error}


def main():
    root, _home = fb.fresh_run("t23-batch-cad")
    S = fb.Suite("t23", "batch_convert 的减面比例真的走 CAD 路径")

    plain = batch(root / "plain", "--angle", "12")
    S.check("plain.ok", plain["ok"], plain["stdout"][-400:] + plain["stderr"][-400:])
    S.check("plain.report_utf8", plain["decode_error"] is None, plain["decode_error"])
    if plain["report"]:
        S.eq("plain.stays_on_mesh_path",
             plain["report"]["simplification"]["method"], "unchanged")
        plain_triangles = plain["report"]["mesh_output"]["triangles"]
    else:
        plain_triangles = 0

    reduced = batch(root / "reduced", "--angle", "12", "--ratio", "0.9",
                    "--surface-angle", "12")
    S.check("reduced.ok", reduced["ok"], reduced["stdout"][-400:] + reduced["stderr"][-400:])
    S.check("reduced.report_utf8", reduced["decode_error"] is None, reduced["decode_error"])
    if reduced["report"]:
        data = reduced["report"]
        command = json.loads((root / "reduced/batch-status.json").read_text(encoding="utf-8")
                            )["records"][0]["command"]
        S.check("reduced.child_gets_retain_ratio", "--retain-ratio" in command, command)
        S.eq("reduced.surface_angle_forwarded", data["mesh_output"]["angle_degrees"], 12.0)
        S.eq("reduced.method", data["simplification"]["method"],
             "cad_iso_cells_with_triangle_fallback")
        S.check("reduced.triangles_moved",
                data["mesh_output"]["triangles"] < plain_triangles,
                (plain_triangles, data["mesh_output"]["triangles"]))
        parameters = data["simplification"]["primitives"][0].get("cad_parameters") or {}
        S.eq("reduced.fixed_step", parameters.get("angle_deg"), 12.0)
        S.note("reduced", {"triangles": data["mesh_output"]["triangles"],
                           "vertices": data["mesh_output"]["export_vertices"],
                           "plain_triangles": plain_triangles})
    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)
