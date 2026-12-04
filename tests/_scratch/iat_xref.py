"""Scan a PE for indirect calls (FF 15) that target a named NMTLib import slot.

Usage: python iat_xref.py <dll> <substring-of-import-name>
Reads the real import directory (not the bound-import table), resolves the slot,
then walks every executable section for `call qword ptr [rip+disp32]`.
"""
import struct
import sys

path = sys.argv[1]
needle = sys.argv[2]

d = open(path, 'rb').read()
pe = struct.unpack_from('<I', d, 0x3c)[0]
nsec = struct.unpack_from('<H', d, pe + 6)[0]
optsz = struct.unpack_from('<H', d, pe + 20)[0]
opt = pe + 24
imgbase = struct.unpack_from('<Q', d, opt + 24)[0]
secoff = opt + optsz

secs = []
for i in range(nsec):
    o = secoff + i * 40
    vsz, va, rsz, ptr = struct.unpack_from('<IIII', d, o + 8)
    ch = struct.unpack_from('<I', d, o + 36)[0]
    secs.append((va, vsz, ptr, rsz, ch))


def r2o(rva):
    if rva is None or rva == 0:
        return None
    for va, vsz, ptr, rsz, ch in secs:
        if va <= rva < va + max(vsz, rsz):
            return ptr + (rva - va)
    return None


imp_rva, imp_sz = struct.unpack_from('<II', d, opt + 112 + 8)
o = r2o(imp_rva)
IAT0 = None
slot = None
for _ in range(64):
    ilt, ts, fc, name_rva, ft = struct.unpack_from('<IIIII', d, o)
    if name_rva == 0:
        break
    dll = d[r2o(name_rva):].split(b'\0')[0].decode('latin1')
    if dll == 'NMTLib.dll':
        IAT0 = imgbase + ft
        i = 0
        for src in (ilt, ft):
            k = r2o(src)
            if k is None:
                continue
            if struct.unpack_from('<Q', d, k)[0] == 0:
                continue
            i = 0
            while i < 4000:
                v = struct.unpack_from('<Q', d, k + i * 8)[0]
                if v == 0:
                    break
                no = r2o(v + 2)
                if no is not None:
                    nm = d[no:].split(b'\0')[0].decode('latin1')
                    if needle in nm:
                        slot = IAT0 + i * 8
                        print('idx', i, 'slot', hex(slot))
                        print('name', nm[:90])
                i += 1
            break
        print('NMTLib IAT0', hex(IAT0), 'entries', i)
    o += 20

if slot is None:
    print('import not found')
    sys.exit(1)

lo, hi = IAT0, IAT0 + 912 * 8
cnt = {}
callers = []
for va, vsz, ptr, rsz, ch in secs:
    if not (ch & 0x20000000):
        continue
    blob = d[ptr:ptr + rsz]
    pos = 0
    while True:
        pos = blob.find(b'\xff\x15', pos)
        if pos < 0 or pos + 6 > len(blob):
            break
        disp = struct.unpack_from('<i', blob, pos + 2)[0]
        t = imgbase + va + pos + 6 + disp
        if lo <= t < hi:
            cnt[t] = cnt.get(t, 0) + 1
        pos += 1

print('control: distinct slots referenced', len(cnt), 'total refs', sum(cnt.values()))
print('target hits', cnt.get(slot, 0))
for va, vsz, ptr, rsz, ch in secs:
    if not (ch & 0x20000000):
        continue
    blob = d[ptr:ptr + rsz]
    pos = 0
    while True:
        pos = blob.find(b'\xff\x15', pos)
        if pos < 0 or pos + 6 > len(blob):
            break
        if imgbase + va + pos + 6 + struct.unpack_from('<i', blob, pos + 2)[0] == slot:
            callers.append(imgbase + va + pos)
        pos += 1
for c in callers:
    print('caller', hex(c))
