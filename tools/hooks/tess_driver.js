/*
 * Who starts the tessellation?
 *
 * The OBJ writer runs after the mesh is already finished: at its first mesh accessor,
 * IwSurfaceCache::SubdivideToTolerances has already been called 7,523 times (the same
 * count the 00 handoff records for a 12 degree export).  So the polygons are produced
 * on the import/display side, and the producer has to be found there.
 *
 * This hook stops at the *first* SubdivideToTolerances of the run and records the
 * whole call stack, both as Frida frames and as raw stack words, because the 00 handoff
 * showed that a virtual dispatch can hide the external frames from a single-frame read.
 */
'use strict';

const MODULE = 'NMTLib.dll';
const RVA = 0x49D140;
const FRAMES = 28;
const WORDS = 28;

let first = null;
let count = 0;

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

function attach() {
    const module = Process.findModuleByName(MODULE);
    if (!module) {
        let tries = 0;
        const timer = setInterval(function () {
            if (Process.findModuleByName(MODULE)) {
                clearInterval(timer);
                attach();
            } else if (++tries > 900) {
                clearInterval(timer);
                send({ kind: 'error', error: MODULE + ' never loaded' });
            }
        }, 100);
        return;
    }
    Interceptor.attach(module.base.add(RVA), {
        onEnter() {
            count++;
            if (first !== null) {
                return;
            }
            const record = { kind: 'first', n: count, at: where(module.base.add(RVA)) };
            try {
                record.frames = Thread.backtrace(this.context).map(where);
            } catch (e) {
                record.frames_error = String(e);
            }
            try {
                const rsp = this.context.rsp;
                const words = [];
                for (let i = 0; i < WORDS; i++) {
                    const value = rsp.add(i * Process.pointerSize).readPointer();
                    words.push({ i: i, at: where(value) });
                }
                record.rsp = rsp.toString();
                record.stack = words;
            } catch (e) {
                record.stack_error = String(e);
            }
            first = record;
            send(record);
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(RVA)) });
    setInterval(function () { send({ kind: 'counts', subdivide: count }); }, 4000);
}

attach();

