/*
 * How often does the export actually bisect inside a cell?
 *
 * FUN_180484950 evaluates every kept corner through vtable slot 0x10 (moi_lib+0x471270)
 * and, when a node's +0xe8/+0xf0 gate allows it, one midpoint through slot 0
 * (moi_lib+0x471260) at t = 0.5.  Counting both while the emitter runs says whether the
 * 12 degree export really uses the midpoint branch, and how much of each face it keeps.
 */
'use strict';

const EMIT_RVA = 0x484950;
const CORNER_RVA = 0x471270;
const MID_RVA = 0x471260;

let depth = 0;
let faces = 0;
let corners = 0;
let mids = 0;
const perFace = [];
let current = null;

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
        onEnter() {
            depth++;
            faces++;
            current = { face: faces, corners: 0, mids: 0 };
            if (perFace.length < 40) {
                perFace.push(current);
            }
        },
        onLeave() { depth--; },
    });
    Interceptor.attach(module.base.add(CORNER_RVA), {
        onEnter() {
            corners++;
            if (current) { current.corners++; }
        },
    });
    Interceptor.attach(module.base.add(MID_RVA), {
        onEnter() {
            mids++;
            if (current) { current.mids++; }
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(EMIT_RVA)) });
    setInterval(function () {
        send({ kind: 'counts', faces: faces, corners: corners, mids: mids, per_face: perFace });
    }, 5000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });
