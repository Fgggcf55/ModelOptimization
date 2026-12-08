/*
 * Pair the two passes by the identity of the source container.
 *
 * Round 45 showed the emitter fills the face container before the chunk call reads it, so
 * nesting cannot pair them.  If the container object survives between the passes, its
 * pointer can: this records, for every emitter call and every chunk call, the source
 * pointer plus one size field, so the two lists can be matched exactly.
 */
'use strict';

const EMIT_RVA = 0x484950;
const CHUNK_RVA = 0x4854B0;

let emits = 0;
let chunks = 0;
const emitRows = [];
const chunkRows = [];

function where(address) {
    try {
        const module = Process.findModuleByAddress(address);
        return module ? module.name + '+0x' + address.sub(module.base).toString(16)
                      : address.toString();
    } catch (e) {
        return address.toString();
    }
}

function u64(container, off) {
    try {
        return container.add(off).readU64().toNumber();
    } catch (e) {
        return -1;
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
        onEnter(args) {
            emits++;
            if (emitRows.length >= 90) {
                return;
            }
            emitRows.push({ n: emits, source: args[0].toString(),
                            verts: u64(args[0], 0x18) });
        },
    });
    Interceptor.attach(module.base.add(CHUNK_RVA), {
        onEnter(args) {
            chunks++;
            if (chunkRows.length >= 60) {
                return;
            }
            chunkRows.push({ n: chunks, source: args[0].toString(),
                             faces: u64(args[1], 0x00), verts: u64(args[1], 0x30) });
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(EMIT_RVA)) });
    setInterval(function () {
        send({ kind: 'rows', emits: emits, chunks: chunks,
               emitRows: emitRows, chunkRows: chunkRows });
    }, 4000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });
