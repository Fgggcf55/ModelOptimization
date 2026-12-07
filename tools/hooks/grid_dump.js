/*
 * Dump the actual paving grid of a face.
 *
 * FUN_180484950 iterates the node list of one face (param_1+0xa8, via FUN_180473420 and
 * FUN_1804734D0) and turns every node into up to five vertices.  Each node carries a
 * parameter rectangle in the doubles at +0x18/+0x20/+0x28/+0x30 and five vertex indices
 * at +0xb8/+0xc0/+0xc8/+0xd0 (corners) and +0xd8 (midpoint).
 *
 * Recording those rectangles while the emitter runs shows the grid the exporter ultimately
 * writes: whether the u/v values are dyadic, where the base columns sit, and how many
 * nodes a face gets.  That is the data the 06 spec's "base columns + midpoint bisection"
 * has to be checked against.
 */
'use strict';

const EMIT_RVA = 0x484950;
const NEXT_RVA = 0x4734D0;
const MAX_NODES = 400;

let depth = 0;
let nodes = 0;
let emitted = 0;
let faceIdx = 0;

function where(address) {
    try {
        const module = Process.findModuleByAddress(address);
        if (!module) {
            return address.toString();
        }
        return module.name + '+0x' + address.sub(module.base).toString(16);
    } catch (e) {
        return address.toString();
    }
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

    Interceptor.attach(module.base.add(EMIT_RVA), {
        onEnter() { depth++; faceIdx++; },
        onLeave() { depth--; },
    });
    send({ kind: 'hooked', tag: 'emitter', at: where(module.base.add(EMIT_RVA)) });

    Interceptor.attach(module.base.add(NEXT_RVA), {
        onLeave(retval) {
            if (depth <= 0 || retval.isNull() || retval.toUInt32() === 0xffffffff) {
                return;
            }
            nodes++;
            if (emitted >= MAX_NODES) {
                return;
            }
            emitted++;
            try {
                send({ kind: 'node', face: faceIdx, n: nodes, at: retval.toString(),
                       u: [retval.add(0x18).readDouble(), retval.add(0x28).readDouble()],
                       v: [retval.add(0x20).readDouble(), retval.add(0x30).readDouble()],
                       idx: [retval.add(0xB8).readU32(), retval.add(0xC0).readU32(),
                             retval.add(0xC8).readU32(), retval.add(0xD0).readU32(),
                             retval.add(0xD8).readU32()] });
            } catch (e) {
                send({ kind: 'error', error: String(e) });
            }
        },
    });
    send({ kind: 'hooked', tag: 'next', at: where(module.base.add(NEXT_RVA)) });
    setInterval(function () { send({ kind: 'counts', nodes: nodes, emitted: emitted }); }, 4000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });

