/*
 * A unique per-face invariant: the surface area of the chunk the call builds.
 *
 * The chunk (second argument of FUN_1804854B0) is a 0x50-byte mesh record:
 *   +0x00 nFaces  +0x08 face array (16 B: {count, indexBase, ...})
 *   +0x10 nIdx    +0x18 index array (u32)
 *   +0x30 nVerts  +0x38 vertex array (0x18 B: x, y, z)
 * so summing the fan areas of every polygon gives the face's area.  The 30 degree run has
 * moi_face_stats_hull4_moi30.json with {n, area} per face, which makes this testable: if the
 * areas are distinct, they name the faces and the group-to-face permutation is solved.
 */
'use strict';

const CHUNK_RVA = 0x4854B0;

let calls = 0;
let stack = [];

function where(address) {
    try {
        const module = Process.findModuleByAddress(address);
        return module ? module.name + '+0x' + address.sub(module.base).toString(16)
                      : address.toString();
    } catch (e) {
        return address.toString();
    }
}

function vertexAt(vPtr, index) {
    const base = vPtr.add(index * 0x18);
    return [base.readDouble(), base.add(8).readDouble(), base.add(0x10).readDouble()];
}

function chunkArea(chunk) {
    const nFaces = chunk.readU32();
    const faces = chunk.add(0x08).readPointer();
    const nVerts = chunk.add(0x30).readU32();
    const verts = chunk.add(0x38).readPointer();
    const idx = chunk.add(0x18).readPointer();
    let total = 0;
    let polys = 0;
    for (let i = 0; i < nFaces; i++) {
        const rec = faces.add(i * 0x10);
        const count = rec.readU32();
        const base = rec.add(0x04).readU32();
        if (count < 3) {
            continue;
        }
        polys++;
        let p0 = null;
        let p1 = null;
        for (let k = 0; k < count; k++) {
            const vi = idx.add((base + k) * 4).readU32();
            const p = vertexAt(verts, vi);
            if (k === 0) {
                p0 = p;
                continue;
            }
            if (k === 1) {
                p1 = p;
                continue;
            }
            const ax = p1[0] - p0[0], ay = p1[1] - p0[1], az = p1[2] - p0[2];
            const bx = p[0] - p0[0], by = p[1] - p0[1], bz = p[2] - p0[2];
            const cx = ay * bz - az * by;
            const cy = az * bx - ax * bz;
            const cz = ax * by - ay * bx;
            total += Math.sqrt(cx * cx + cy * cy + cz * cz) * 0.5;
            p1 = p;
        }
    }
    return { area: total, polys: polys, nFaces: nFaces, nVerts: nVerts };
}

function attachModule(moduleName) {
    const module = Process.findModuleByName(moduleName);
    if (!module) {
        let tries = 0;
        const timer = setInterval(function () {
            if (Process.findModuleByName(moduleName)) {
                clearInterval(timer);
                attachModule(moduleName);
            } else if (++tries > 900) {
                clearInterval(timer);
                send({ kind: 'error', error: moduleName + ' never loaded' });
            }
        }, 100);
        return;
    }
    Interceptor.attach(module.base.add(CHUNK_RVA), {
        onEnter(args) {
            calls++;
            // FUN_1804854B0 can nest, so the chunk pointer goes on a stack; a single slot
            // silently dropped 12 of the 31 calls.
            stack.push(args[1]);
        },
        onLeave() {
            const chunk = stack.pop();
            if (chunk === undefined || chunk === null) {
                return;
            }
            const record = { kind: 'chunk', n: calls, chunk: chunk.toString() };
            try {
                const stat = chunkArea(chunk);
                record.area = Math.round(stat.area * 1000) / 1000;
                record.polys = stat.polys;
                record.n_faces = stat.nFaces;
                record.n_verts = stat.nVerts;
            } catch (e) {
                record.error = String(e);
            }
            send(record);
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(CHUNK_RVA)) });
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });

