"""Stack per-face UV diffs into one sheet (no dependencies beyond the PNG writer).

    python tests/_scratch/_uv_montage.py face1,face2,... [out.png]

Each row is one face: MoI (blue) | ours (red) | both.  Rows are separated by a dark
rule; the face number is drawn in the left margin with a 3x5 digit font, so a sheet
can be read without the console table next to it.
"""
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np

SOURCE = Path("tests/_scratch/_out/uvdiff")
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else SOURCE / "montage.png"
FACES = [int(x) for x in (sys.argv[1] if len(sys.argv) > 1 else "1,4,21").split(",")]
RULE = (140, 140, 140)

DIGITS = {
    "0": ["111", "101", "101", "101", "111"], "1": ["010", "110", "010", "010", "111"],
    "2": ["111", "001", "111", "100", "111"], "3": ["111", "001", "111", "001", "111"],
    "4": ["101", "101", "111", "001", "001"], "5": ["111", "100", "111", "001", "111"],
    "6": ["111", "100", "111", "101", "111"], "7": ["111", "001", "010", "010", "010"],
    "8": ["111", "101", "111", "101", "111"], "9": ["111", "101", "111", "001", "111"],
}


def read_png(path):
    data = path.read_bytes()
    position, width, height, payload = 8, 0, 0, b""
    while position < len(data):
        length = struct.unpack(">I", data[position:position + 4])[0]
        tag = data[position + 4:position + 8]
        body = data[position + 8:position + 8 + length]
        if tag == b"IHDR":
            width, height = struct.unpack(">II", body[:8])
        elif tag == b"IDAT":
            payload += body
        position += 12 + length
    raw = np.frombuffer(zlib.decompress(payload), np.uint8).reshape(height, width * 3 + 1)
    return raw[:, 1:].reshape(height, width, 3)


def draw_number(image, value, x, y):
    for offset, digit in enumerate(str(value)):
        pattern = DIGITS[digit]
        for row, bits in enumerate(pattern):
            for column, bit in enumerate(bits):
                if bit == "1":
                    image[y + row * 3:y + row * 3 + 3, x + offset * 14 + column * 3:x + offset * 14 + column * 3 + 3] = 0


rows = [read_png(SOURCE / ("face-%02d.png" % face)) for face in FACES]
width = max(row.shape[1] for row in rows)
height = sum(row.shape[0] + 8 for row in rows) + 8
image = np.full((height, width, 3), 255, np.uint8)
cursor = 0
for face, row in zip(FACES, rows):
    image[cursor:cursor + row.shape[0], :row.shape[1]] = row
    draw_number(image, face, 4, cursor + 4)
    cursor += row.shape[0]
    image[cursor:cursor + 2, :] = RULE
    cursor += 8
image[cursor - 8:cursor - 6, :] = RULE
OUT.parent.mkdir(parents=True, exist_ok=True)

raw = b"".join(b"\x00" + image[y].tobytes() for y in range(height))


def chunk(tag, body):
    return (struct.pack(">I", len(body)) + tag + body
            + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF))


OUT.write_bytes(b"\x89PNG\r\n\x1a\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
print("wrote %s (%d x %d) rows %s" % (OUT, width, height, FACES))
