from pathlib import Path

p = Path(
    r"D:\三库\开发库\Moi工具\ForgeBridge_0.10.0_Windows_x64_Runtime_Source"
    r"\ForgeBridge_0.10.0\app\forgebridge\simplification.py"
)
raw = p.read_bytes()
print("bytes:", len(raw))
try:
    text = raw.decode("utf-8")
    print("utf-8 decode: OK")
except UnicodeDecodeError as exc:
    print("utf-8 decode FAILED:", exc)
    text = raw.decode("gbk", "replace")

for i, line in enumerate(text.splitlines(), 1):
    if "ValueError" in line or "raise" in line:
        if any(ord(c) > 127 for c in line):
            print(i, repr(line))
