/*
 * Who allocates the paving nodes?
 *
 * FUN_180473420/FUN_1804734D0 iterate a container whose elements are 0x150 bytes
 * (stride confirmed by the decompiled index arithmetic), and FUN_180484950 turns each of
 * them into up to five vertices.  The node's class lives in moi_lib (vtable
 * moi_lib+0x779420) and forwards evaluation to an embedded surface evaluator at +0x110.
 *
 * So the paving itself is whoever allocates those 0x150-byte nodes.  operator new is
 * FUN_180664C08, so filtering its sizes to 0x150 and 0x150*n names the builder directly.
 */
'use strict';

const NEW_RVA = 0x664C08;
const NODE = 0x150;
const MAX_RECORDS = 240;

let allocs = 0;
let hits = 0;
const perCaller = {};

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
    Interceptor.attach(module.base.add(NEW_RVA), {
        onEnter(args) {
            this.size = args[0].toInt32();
        },
        onLeave(retval) {
            allocs++;
            const size = this.size;
            if (size < NODE || size > NODE * 4096 || size % NODE !== 0) {
                return;
            }
            hits++;
            const caller = where(this.returnAddress);
            perCaller[caller] = (perCaller[caller] || 0) + 1;
            if (hits <= MAX_RECORDS) {
                send({ kind: 'node-alloc', n: hits, size: size, count: size / NODE,
                       addr: retval.toString(), caller: caller });
            }
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(NEW_RVA)) });
    setInterval(function () {
        send({ kind: 'counts', allocs: allocs, node_allocs: hits, callers: perCaller });
    }, 4000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });
