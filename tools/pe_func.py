"""Find the function that contains an RVA, exactly, from the PE exception table.

    python tools/pe_func.py <pe> <rva> [--window 0x400] [--padding]

Every x64 PE carries a RUNTIME_FUNCTION entry per function (BeginAddress,
EndAddress, UnwindInfo) in the exception directory, which is authoritative and
does not care how the compiler laid the code out.  The earlier 0xCC-padding scan
gave a false entry inside an optimised function -- `33 c0 49 8b d7 48 89 45 e0`
is a mid-function prologue, and hooking there made this.returnAddress read 0.

`--padding` keeps the old scan as a fallback for RVAs the table does not cover.
"""
import argparse
import struct
import sys


def pe_info(data):
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    nsec = struct.unpack_from("<H", data, pe + 6)[0]
    optsz = struct.unpack_from("<H", data, pe + 20)[0]
    opt = pe + 24
    base = struct.unpack_from("<Q", data, opt + 24)[0]
    secoff = opt + optsz
    secs = []
    for i in range(nsec):
        o = secoff + i * 40
        name = data[o:o + 8].rstrip(b"\x00").decode("ascii", "replace")
        vsz, va, rsz, ptr = struct.unpack_from("<IIII", data, o + 8)
        secs.append((name, va, max(vsz, rsz), ptr, rsz))
    return base, opt, secs


def rva_to_offset(secs, rva):
    for _name, va, vsz, ptr, rsz in secs:
        if va <= rva < va + vsz:
            return ptr + (rva - va)
    return None


def from_pdata(data, opt, secs, target):
    """The RUNTIME_FUNCTION covering `target`, if the table has one."""
    # Data directory 3 is (rva, size); each RUNTIME_FUNCTION is 12 bytes.
    table_rva, size = struct.unpack_from("<II", data, opt + 112 + 3 * 8)
    count = size // 12
    if not count or not table_rva:
        return None
    table = rva_to_offset(secs, table_rva)
    if table is None:
        return None
    # Some images report a size that runs past the last section; clamp it.
    count = min(count, max(0, (len(data) - table) // 12))
    best = None
    for i in range(count):
        begin, end, unwind = struct.unpack_from("<III", data, table + i * 12)
        if begin <= target < end:
            # Nested entries exist for handlers; the widest one is the function.
            size = end - begin
            if best is None or size > best[2]:
                best = (begin, end, size, unwind)
    return best


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pe")
    ap.add_argument("rva", help="target RVA, hex with 0x or decimal")
    ap.add_argument("--window", type=lambda s: int(s, 0), default=0x400)
    ap.add_argument("--padding", action="store_true")
    ns = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    rva = int(ns.rva, 16) if str(ns.rva).lower().startswith("0x") else int(ns.rva)

    data = open(ns.pe, "rb").read()
    base, opt, secs = pe_info(data)
    print("%s image base 0x%x, %d sections" % (ns.pe, base, len(secs)))
    target = rva_to_offset(secs, rva)
    if target is None:
        print("!! rva 0x%x is not inside any section" % rva)
        return 1
    print("target rva 0x%x at file offset 0x%x" % (rva, target))

    hit = from_pdata(data, opt, secs, rva)
    if hit:
        begin, end, size, _unwind = hit
        print("pdata entry rva 0x%x, size 0x%x, offset inside 0x%x"
              % (begin, size, rva - begin))
        off = rva_to_offset(secs, begin)
        head = data[off:off + 16]
        print("entry bytes: " + " ".join("%02x" % b for b in head))
        return 0

    if not ns.padding:
        print("no pdata entry covers rva 0x%x (try --padding)" % rva)
        return 1

    start = max(0, target - ns.window)
    patch = data[start:target]
    i = len(patch) - 1
    while i > 0 and patch[i] != 0xCC:
        i -= 1
    if i <= 0:
        print("no 0xCC padding found within 0x%x bytes" % ns.window)
        return 1
    while i + 1 < len(patch) and patch[i + 1] == 0xCC:
        i += 1
    entry_offset = start + i + 1
    entry = rva - (target - entry_offset)
    head = data[entry_offset:entry_offset + 16]
    print("padding entry rva 0x%x, offset inside 0x%x" % (entry, rva - entry))
    print("entry bytes: " + " ".join("%02x" % b for b in head))
    return 0


if __name__ == "__main__":
    sys.exit(main())
