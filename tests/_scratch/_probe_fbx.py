import struct

raw = open(r"D:\三库\开发库\Moi控制\_fb_verify\assembly-final.fbx", "rb").read()
print("size", len(raw), "magic ok", raw[:23] == b"Kaydara FBX Binary  \x00\x1a\x00")
print("version", struct.unpack_from("<I", raw, 23)[0])

pos = 27
for i in range(12):
    end, nprops, plen = struct.unpack_from("<III", raw, pos)
    nlen = raw[pos + 12]
    name = raw[pos + 13:pos + 13 + nlen]
    print(f"{i:2d} off={pos:6d} end={end:6d} nprops={nprops:3d} plen={plen:5d} name={name!r}")
    if end == 0:
        break
    pos = end

print("--- raw around 5340..5380 ---")
print(raw[5340:5390])
