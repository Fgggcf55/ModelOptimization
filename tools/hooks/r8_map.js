/*
 * What does the third argument select?
 *
 * FUN_1804854B0 is called with rcx = face container, rdx = chunk (rcx - 0x80) and a third
 * argument r8 that takes small integers (2, 4) or heap pointers.  This records r8 together
 * with the chunk's polygon count, area and the distinct chunk pointer, so the classes can be
 * matched against the face kinds the owner table already knows.
 */
'use strict';

const CHUNK_RVA = 0x4854B0;

let calls = 0;
let stack = [];
const rows = [];

function where(address) {
    try {
        const module = Process.findModuleByAddress(address);
        return module ? module.name + '+0x' + address.sub(module.base).toString(16)
                      : address.toString();
    } catch (e) {
        return address.toString();
    }
}

function hex(value) {
    try {
        return value.toString(16);
    } catch (e) {
        return '?';
    }
}

function vertexAt(vPtr, index) {
    const base = vPtr.add(index * 0x18);
    return [base.readDouble(), base.add(8).readDouble(), base.add(0x10).readDouble()];
}

function chunkArea(chunk) {
    const nFaces = chunk.readU32();
    const faces = chunk.add(0x08).readPointer();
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
            if (k === 0) { p0 = p; continue; }
            if (k === 1) { p1 = p; continue; }
            const ax = p1[0] - p0[0], ay = p1[1] - p0[1], az = p1[2] - p0[2];
            const bx = p[0] - p0[0], by = p[1] - p0[1], bz = p[2] - p0[2];
            const cx = ay * bz - az * by, cy = az * bx - ax * bz, cz = ax * by - ay * bx;
            total += Math.sqrt(cx * cx + cy * cy + cz * cz) * 0.5;
            p1 = p;
        }
    }
    return { area: total, polys: polys, nFaces: nFaces };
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
            stack.push({ n: calls, chunk: args[1],
                         r8: hex(this.context.r8),
                         r8_kind: (this.context.r8.compare(ptr(0x10000)) < 0) ? 'small' : 'ptr' });
        },
        onLeave() {
            const state = stack.pop();
            if (!state || rows.length >= 60) {
                return;
            }
            const row = { kind: 'chunk', n: state.n, chunk: state.chunk.toString(),
                          r8: state.r8, r8_kind: state.r8_kind };
            try {
                const stat = chunkArea(state.chunk);
                row.polys = stat.polys;
                row.area = Math.round(stat.area);
            } catch (e) {
                row.error = String(e);
            }
            rows.push(row);
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(CHUNK_RVA)) });
    setInterval(function () { send({ kind: 'rows', calls: calls, rows: rows }); }, 4000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });
