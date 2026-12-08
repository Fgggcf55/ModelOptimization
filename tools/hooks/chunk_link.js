/*
 * Link each emitter pass to the chunk call that contains it, and measure the chunk.
 *
 * Round 44 found one 30 degree emitter group (index 35) whose u boundaries are exactly
 * k/7, but the group index and the chunk-call index are different counters.  FUN_1804854B0
 * calls the emitter, so a simple stack in the agent records which emitter pass ran inside
 * which chunk call; together with the chunk's polygon count and fan area that ties the k/7
 * group to a CAD face, because faces 15 and 31 are the only seven-polygon faces with
 * distinct areas.
 */
'use strict';

const CHUNK_RVA = 0x4854B0;
const EMIT_RVA = 0x484950;

let chunkCalls = 0;
let emitCalls = 0;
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
            chunkCalls++;
            stack.push({ n: chunkCalls, chunk: args[1], emits: [] });
        },
        onLeave() {
            const state = stack.pop();
            if (!state) {
                return;
            }
            const record = { kind: 'chunk', n: state.n, emits: state.emits };
            try {
                const stat = chunkArea(state.chunk);
                record.area = Math.round(stat.area * 1000) / 1000;
                record.polys = stat.polys;
                record.n_faces = stat.nFaces;
            } catch (e) {
                record.error = String(e);
            }
            if (rows.length < 80) {
                rows.push(record);
            }
        },
    });
    Interceptor.attach(module.base.add(EMIT_RVA), {
        onEnter() {
            emitCalls++;
            if (stack.length) {
                stack[stack.length - 1].emits.push(emitCalls);
            }
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(CHUNK_RVA)) });
    setInterval(function () {
        send({ kind: 'rows', chunks: chunkCalls, emits: emitCalls, rows: rows });
    }, 4000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });
