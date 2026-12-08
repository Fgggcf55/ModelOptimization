/*
 * Are the repeated container pointers shared objects, or reused heap addresses?
 *
 * If a pointer group holds different node counts, the address was freed and reused by a
 * later face's container (the containers are per face).  If every call in a pointer group
 * sees the same node count, it really is one object serving several faces.
 * The node cursor at +0x198 resets per call, so the count has to come from the iterator:
 * FUN_1804734D0 is called once per node while the emitter runs.
 */
'use strict';

const EMIT_RVA = 0x484950;
const NEXT_RVA = 0x4734D0;

let depth = 0;
let call = 0;
let pending = null;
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
            depth++;
            call++;
            if (rows.length >= 80) {
                pending = null;
                return;
            }
            let count = -1;
            try {
                count = args[0].add(0x18).readU64().toNumber();
            } catch (e) { /* ignore */ }
            pending = { n: call, container: args[0].toString(), verts: count, nodes: 0 };
        },
        onLeave() {
            depth--;
            const state = pending;
            pending = null;
            if (state) {
                rows.push({ n: state.n, container: state.container,
                            verts: state.verts, nodes: state.nodes });
            }
        },
    });
    Interceptor.attach(module.base.add(NEXT_RVA), {
        onLeave() {
            if (depth > 0 && pending !== null) {
                pending.nodes++;
            }
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(EMIT_RVA)) });
    setInterval(function () { send({ kind: 'rows', calls: call, rows: rows }); }, 4000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });
