/*
 * Map emitter calls to CAD faces by their polygon counts.
 *
 * FUN_180484950's container keeps a running record counter at +0x28 (FUN_180484B80 bumps it
 * once per emitted polygon record), so the delta across one call is how many polygons that
 * call wrote.  The paving notes have a per-face polygon table (9, 9, 10, 13, 13, 10, ...),
 * so the sequence of deltas either matches it -- and the emitter order is the face order --
 * or it does not.  Either way the mapping stops being a guess.
 */
'use strict';

const EMIT_RVA = 0x484950;
const NEXT_RVA = 0x4734D0;

let depth = 0;
let face = 0;
let pending = null;
const stats = [];

function where(address) {
    try {
        const module = Process.findModuleByAddress(address);
        return module ? module.name + '+0x' + address.sub(module.base).toString(16)
                      : address.toString();
    } catch (e) {
        return address.toString();
    }
}

function counter(container) {
    try {
        return container.add(0x28).readU64().toNumber();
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
            depth++;
            face++;
            pending = { face: face, container: args[0], before: counter(args[0]), nodes: 0 };
        },
        onLeave() {
            depth--;
            const state = pending;
            pending = null;
            if (!state || state.before < 0) {
                return;
            }
            const after = counter(state.container);
            if (stats.length < 80) {
                stats.push({ face: state.face, nodes: state.nodes,
                             before: state.before, after: after,
                             polys: after >= 0 ? after - state.before : -1 });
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
    setInterval(function () { send({ kind: 'stats', faces: face, stats: stats }); }, 3000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });
