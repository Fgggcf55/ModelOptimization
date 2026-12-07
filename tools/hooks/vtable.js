/*
 * Read the vtable of the polygon callback object.
 *
 * Everything pointed at a callback class inside NMTLib (IwWavefrontOBJOutput and
 * friends), and none of those methods fire.  What does fire is
 * IwPolygonOutputCallback::SetCurrentFace, exactly once, from
 * moi_lib.dll+0x126718 -- so moi_lib drives the tessellator through a concrete
 * callback class of its own, and the tessellator reaches it by virtual dispatch.
 * That is why hooking base-class addresses shows nothing.
 *
 * `this` in SetCurrentFace *is* that object, so [rcx] is its vtable and the
 * entries are the overrides.  Dump them, name each one, and the polygon-emitting
 * override is in the list.
 */
'use strict';

const SET_CURRENT_FACE = 0x18e04;   // IwPolygonOutputCallback::SetCurrentFace
const ENTRIES = 48;
const MAX_OBJECTS = 4;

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

function dump(obj) {
    const key = obj.toString();
    if (seen[key] || Object.keys(seen).length >= MAX_OBJECTS) {
        return;
    }
    seen[key] = 1;
    let vtable = null;
    try {
        vtable = obj.readPointer();
    } catch (e) {
        send({ kind: 'error', error: 'no vtable at ' + key });
        return;
    }
    const entries = [];
    for (let i = 0; i < ENTRIES; i++) {
        try {
            const entry = vtable.add(i * 8).readPointer();
            entries.push({ i: i, at: where(entry), raw: entry.toString() });
        } catch (e) {
            break;
        }
    }
    send({ kind: 'vtable', object: key, vtable: vtable.toString(), entries: entries });
}

function start() {
    const mod = Process.findModuleByName('NMTLib.dll');
    if (!mod) {
        let tries = 0;
        const timer = setInterval(function () {
            const found = Process.findModuleByName('NMTLib.dll');
            if (found) {
                clearInterval(timer);
                start(found);
            } else if (++tries > 900) {
                clearInterval(timer);
                send({ kind: 'error', error: 'NMTLib never loaded' });
            }
        }, 100);
        return;
    }
    const addr = mod.base.add(SET_CURRENT_FACE);
    Interceptor.attach(addr, {
        onEnter() {
            send({ kind: 'hit', caller: where(this.returnAddress) });
            dump(this.context.rcx);
        },
    });
    send({ kind: 'armed', at: addr.toString() });
}

start();
