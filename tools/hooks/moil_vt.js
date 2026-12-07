/*
 * Hook the polygon callback that lives in moi_lib.
 *
 * moi_lib.dll+0x1266b0 (all-decomp/0x1801266b0.c) sets the current face on a
 * callback object and then calls (*surf->vt[0])(surf, 1) -- "tessellate this
 * surface".  Dumping that object's vtable showed every entry inside moi_lib
 * (0x51fc6f ... 0x5203fb), which is why no NMTLib callback method ever fired:
 * the polygon sink is a moi_lib class overriding IwPolygonOutputCallback.
 *
 * Hooking all of its overrides and counting tells which one receives the
 * polygons (a count near 481) or the mesh (near 1,530), and -- through
 * this.returnAddress -- which NMTLib function feeds it.
 */
'use strict';

const MODULE = 'moi_lib.dll';

// The vtable read at run time, in order.  Slot 0 is the destructor-shaped entry.
const SLOTS = [
    0x28ef00, 0x51fc6f, 0x520389, 0x520383, 0x5200bf, 0x51fc7b,
    0x5200c5, 0x51fc87, 0x51fc8d, 0x51fc93, 0x5200cb, 0x5203fb,
    0x5203f5, 0x5200d1, 0x51fca5, 0x5200d7, 0x51fcab, 0x5200dd,
    0x51fcb7, 0x51fcbd, 0x51fcc3, 0x5200e3, 0x51fccf, 0x5200e9,
];

const PER_SLOT = 6;

const counts = {};
const edges = {};
const sent = {};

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
    SLOTS.forEach(function (rva, index) {
        const addr = mod.base.add(rva);
        try {
            Interceptor.attach(addr, {
                onEnter() {
                    const tag = 'slot' + index;
                    counts[tag] = (counts[tag] || 0) + 1;
                    const caller = this.returnAddress;
                    if (!caller) {
                        return;
                    }
                    const at = where(caller);
                    const key = tag + '|' + at;
                    if (sent[key]) {
                        return;
                    }
                    sent[key] = 1;
                    const table = (edges[tag] = edges[tag] || {});
                    table[at] = 1;
                    if (Object.keys(table).length <= PER_SLOT) {
                        send({ kind: 'edge', tag: tag, rva: '0x' + rva.toString(16), caller: at });
                    }
                },
            });
            send({ kind: 'hooked', slot: index, rva: '0x' + rva.toString(16) });
        } catch (e) {
            send({ kind: 'skip', slot: index, rva: '0x' + rva.toString(16), error: String(e) });
        }
    });
    setInterval(function () { send({ kind: 'counts', counts: counts, edges: edges }); }, 2500);
    send({ kind: 'ready', slots: SLOTS.length });
}

start();
