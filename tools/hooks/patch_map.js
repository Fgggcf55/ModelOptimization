/*
 * Bind the chunk layer to the emitter layer by object identity.
 *
 * FUN_1804854B0 receives the face's mesh container as its first argument, and
 * FUN_180484950 receives the same kind of container as param_1 (both expose the vertex
 * arrays at +0x70 and the node list at +0xa8).  If the pointers match, one CAD face owns
 * k emitter calls, which is the mapping every earlier fit has been missing.
 */
'use strict';

const CHUNK_RVA = 0x4854B0;
const EMIT_RVA = 0x484950;

let chunks = 0;
let emits = 0;
const chunkList = [];
const emitList = [];

function where(address) {
    try {
        const module = Process.findModuleByAddress(address);
        return module ? module.name + '+0x' + address.sub(module.base).toString(16)
                      : address.toString();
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
    Interceptor.attach(module.base.add(CHUNK_RVA), {
        onEnter(args) {
            chunks++;
            if (chunkList.length < 80) {
                chunkList.push({ n: chunks, source: args[0].toString() });
            }
        },
    });
    Interceptor.attach(module.base.add(EMIT_RVA), {
        onEnter(args) {
            emits++;
            if (emitList.length < 80) {
                emitList.push({ n: emits, source: args[0].toString() });
            }
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(CHUNK_RVA)) });
    setInterval(function () {
        send({ kind: 'map', chunks: chunks, emits: emits,
               chunkList: chunkList, emitList: emitList });
    }, 4000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });
