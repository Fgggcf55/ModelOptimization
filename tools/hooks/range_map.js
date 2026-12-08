/*
 * Split a shared container's calls by their node range.
 *
 * The node iterator in FUN_180473420/FUN_1804734D0 keeps its position in the container at
 * +0x198 (the decompiled index maths multiplies it by the 0x150 node stride).  Both layers
 * receive the same container, so recording +0x198 on entry and on exit for every call turns
 * "5 calls share one container" into a partition of its node list -- which is what a face is
 * at this layer.
 */
'use strict';

const CHUNK_RVA = 0x4854B0;
const EMIT_RVA = 0x484950;
const INDEX_OFF = 0x198;

let chunks = 0;
let emits = 0;
const chunkRows = [];
const emitRows = [];

function where(address) {
    try {
        const module = Process.findModuleByAddress(address);
        return module ? module.name + '+0x' + address.sub(module.base).toString(16)
                      : address.toString();
    } catch (e) {
        return address.toString();
    }
}

function indexOf(container) {
    try {
        return container.add(INDEX_OFF).readU64().toNumber();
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
    Interceptor.attach(module.base.add(CHUNK_RVA), {
        onEnter(args) {
            chunks++;
            if (chunkRows.length >= 80) {
                return;
            }
            chunkRows.push({ n: chunks, container: args[0].toString(),
                             start: indexOf(args[0]), end: -1 });
            this.row = chunkRows.length - 1;
            this.container = args[0];
        },
        onLeave() {
            if (this.row === undefined) {
                return;
            }
            chunkRows[this.row].end = indexOf(this.container);
        },
    });
    Interceptor.attach(module.base.add(EMIT_RVA), {
        onEnter(args) {
            emits++;
            if (emitRows.length >= 120) {
                return;
            }
            emitRows.push({ n: emits, container: args[0].toString(),
                            start: indexOf(args[0]), end: -1 });
            this.row = emitRows.length - 1;
            this.container = args[0];
        },
        onLeave() {
            if (this.row === undefined) {
                return;
            }
            emitRows[this.row].end = indexOf(this.container);
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(CHUNK_RVA)) });
    setInterval(function () {
        send({ kind: 'map', chunks: chunks, emits: emits,
               chunkRows: chunkRows, emitRows: emitRows });
    }, 4000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });
