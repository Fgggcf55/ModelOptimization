"""Find the function that contains an RVA, without symbols.

    python tools/pe_func.py <pe> <rva> [--window 0x400]

MSVC release builds align every function to a 16-byte boundary and pad the gap
with `int3` (0xCC), so the end of the padding run before an address is that
function's entry.  That is enough to attach at the *entry* of an internal CRT
function, where [rsp] holds the return address reliably -- mid-function stack
reads came back as zeros.

Prints the entry RVA, the bytes at the entry, and the file offset, so the next
hook can name ucrtbase+<entry>.
"""
import argparse
import struct
import sys


def sections(data):
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    nsec = struct.unpack_from("<H", data, pe + 6)[0]
    optsz = struct.unpack_from("<H", data, pe + 20)[0]
    opt = pe + 24
    base = struct.unpack_from("<Q", data, opt + 24)[0]
    secoff = opt + optsz
    out = []
    for i in range(nsec):
        o = secoff + i * 40
        name = data[o:o + 8].rstrip(b"\x00").decode("ascii", "replace")
        vsz, va, rsz, ptr = struct.unpack_from("<IIII", data, o + 8)
        out.append((name, va, max(vsz, rsz), ptr, rsz))
    return base, out


def rva_to_offset(secs, rva):
    for _name, va, vsz, ptr, rsz in secs:
        if va <= rva < va + vsz:
            return ptr + (rva - va)
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pe")
    ap.add_argument("rva", help="target RVA, hex with 0x or decimal")
    ap.add_argument("--window", type=lambda s: int(s, 0), default=0x400)
    ns = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    rva = int(ns.rva, 16) if str(ns.rva).lower().startswith("0x") else int(ns.rva)

    data = open(ns.pe, "rb").read()
    base, secs = sections(data)
    print("%s image base 0x%x, %d sections" % (ns.pe, base, len(secs)))
    target = rva_to_offset(secs, rva)
    if target is None:
        print("!! rva 0x%x is not inside any section" % rva)
        return 1

    start = max(0, target - ns.window)
    patch = data[start:target]
    entry = None
    # Walk backwards over the padding run: the last 0xCC before the target is the
    # end of the previous function, so entry = the byte after it.
    i = len(patch) - 1
    while i > 0 and patch[i] != 0xCC:
        i -= 1
    if i > 0:
        while i + 1 < len(patch) and patch[i + 1] == 0xCC:
            i += 1
        entry_offset = start + i + 1
        entry = rva - (target - entry_offset)
    print("target rva 0x%x at file offset 0x%x" % (rva, target))
    if entry is None:
        print("no 0xCC padding found within 0x%x bytes -- function start unknown" % ns.window)
        return 1
    head = data[entry_offset:entry_offset + 16]
    print("entry rva 0x%x, file offset 0x%x" % (entry, entry_offset))
    print("entry bytes: " + " ".join("%02x" % b for b in head))
    print("offset inside function: 0x%x" % (rva - entry))
    return 0


if __name__ == "__main__":
    sys.exit(main())
