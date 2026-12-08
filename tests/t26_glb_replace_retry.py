"""T26 - a GLB publish survives a transient lock on the destination.

Windows answers PermissionError when an antivirus or the indexer is holding the
file `os.replace` is about to overwrite.  That made t08 fail inside the full suite
while it passed on its own (round 172), so `glb._replace` retries.  This pins the
retry without needing a real lock: `os.replace` is patched to fail twice first.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "app"))

import fblib as fb                          # noqa: E402

sys.path.insert(0, str(HERE.parent / "app"))
import forgebridge.glb as glb               # noqa: E402

S = fb.Suite("t26", "GLB 发布遇到占用时会重试")

calls = []
real = glb.os.replace


def flaky(source, target):
    calls.append(1)
    if len(calls) <= 2:
        raise PermissionError(13, "held by another process")
    return real(source, target)


def always(source, target):
    calls.append(1)
    raise PermissionError(13, "held by another process")


work, _home = fb.fresh_run("t26-replace")
temp = work / "part.glb.tmp"
target = work / "part.glb"
temp.write_bytes(b"first")

glb.os.replace = flaky
try:
    glb._replace(temp, target)
finally:
    glb.os.replace = real
S.check("retries_then_writes", target.read_bytes() == b"first" and len(calls) == 3, len(calls))

temp.write_bytes(b"second")
calls.clear()
glb.os.replace = always
raised = False
try:
    glb._replace(temp, target, attempts=3)
except PermissionError:
    raised = True
finally:
    glb.os.replace = real
S.check("gives_up_loudly", raised and len(calls) == 3, len(calls))
S.check("keeps_the_old_file", target.read_bytes() == b"first", target.read_bytes())

sys.exit(S.finish())
