/*
 * The end of the trail is a moi_lib function, and it names the tessellation entry.
 *
 * SetCurrentFace fires once, from moi_lib.dll+0x126718.  The corpus has that
 * function (all-decomp/0x1801266b0.c, 0x97 bytes) and it reads as:
 *
 *   void FUN_1801266b0(IwFace *face, longlong callback)
 *   {
 *     IwSurface *surf = IwFace::GetSurface(face);
 *     face->vt[7](face);
 *     face->vt[1](face, 3, 0);          // Notify(3)
 *     *(IwFace **)(callback + 0x28) = face;
 *     *(longlong *)(surf + 0x28) = 0;
 *     face->vt[11](face, callback);     // SetCurrentFace, vtable slot 0x58
 *     face->vt[1](face, 4, 0);          // Notify(4)
 *     (*surf->vt[0])(surf, 1);          // <- tessellate THIS surface
 *   }
 *
 * So rcx is the face and rdx is the callback object -- which is why dumping rcx
 * produced an IwFace vtable.  This reports, at entry: who called it, and what the
 * callback object really is.
 */
'use strict';

const MODULE = 'moi_lib.dll';
const RVA = 0x1266b0;      // FUN_1801266b0, calls IwPolygonOutputCallback::SetCurrentFace
const ENTRIES = 24;
const MAX_OBJECTS = 3;

const seen = {};

function where(address) {
    try {
        const mod = Process.findModuleByAddress(address);
        if (!mod) {
            return address.toString();
        }
        return mod.name + '+0x' + address.sub(mod.base).toString(16);
    } catch (e) {
        return address.toString();
    }
}

function dump(label, pointer) {
    const key = label + '|' + pointer.toString();
    if (seen[key]) {
        return;
    }
    seen[key] = 1;
    let vtable = null;
    try {
        vtable = pointer.readPointer();
    } catch (e) {
        send({ kind: 'error', error: 'no vtable for ' + key });
        return;
    }
    const entries = [];
    for (let i = 0; i < ENTRIES; i++) {
        try {
            entries.push(where(vtable.add(i * 8).readPointer()));
        } catch (e) {
            break;
        }
    }
    send({ kind: 'vtable', label: label, object: pointer.toString(), entries: entries });
}

function start() {
    const mod = Process.findModuleByName(MODULE);
    if (!mod) {
        let tries = 0;
        const timer = setInterval(function () {
            const found = Process.findModuleByName(MODULE);
            if (found) {
                clearInterval(timer);
                start(found);
            } else if (++tries > 900) {
                clearInterval(timer);
                send({ kind: 'error', error: MODULE + ' never loaded' });
            }
        }, 100);
        return;
    }
    const addr = mod.base.add(RVA);
    Interceptor.attach(addr, {
        onEnter() {
            send({ kind: 'hit', caller: where(this.returnAddress) });
            // rdx is the callback; rcx is the face (see the header).
            dump('callback', this.context.rdx);
            dump('face', this.context.rcx);
        },
    });
    send({ kind: 'armed', at: addr.toString() });
}

start();
