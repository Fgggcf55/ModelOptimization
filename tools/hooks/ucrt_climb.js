/*
 * Who writes the OBJ?  Hook the ucrtbase function that calls WriteFile, at its entry.
 *
 * The RVA that WriteFile returns into is ucrtbase+0x1C725, and the .pdata
 * exception table puts that inside the function at ucrtbase+0x1C620 (size 0x31A,
 * prologue 40 55 53 56 57 41 54 ...).  Hooking *there* -- a real entry, unlike the
 * 0xCC-padding guess -- makes this.returnAddress the caller, which is the writer.
 *
 * It also climbs two frames in hw_nmtlib_core.dll that the per-face call sites
 * pointed at: hw+0x1FB25C (the function that calls the once-per-face
 * IwSurface::CalculateContinuities) and hw+0x22C528.  hw loads on demand, so it is
 * polled for.
 */
'use strict';

const POINTS = [
    { module: 'ucrtbase.dll', rva: 0x1C620, tag: 'w_1C620', poll: false },
    { module: 'ucrtbase.dll', rva: 0x1C310, tag: 'w_1C310', poll: false },
    { module: 'ucrtbase.dll', rva: 0x1BF86, tag: 'w_1BF86', poll: false },
    { module: 'ucrtbase.dll', rva: 0x1C220, tag: 'w_1C220', poll: false },
];

const PER_TAG = 10;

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

function attach(mod, point) {
    try {
        Interceptor.attach(mod.base.add(point.rva), {
            onEnter() {
                counts[point.tag] = (counts[point.tag] || 0) + 1;
                const caller = this.returnAddress;
                if (!caller) {
                    return;
                }
                const at = where(caller);
                const key = point.tag + '|' + at;
                if (sent[key]) {
                    return;
                }
                sent[key] = 1;
                const table = (edges[point.tag] = edges[point.tag] || {});
                table[at] = 1;
                if (Object.keys(table).length <= PER_TAG) {
                    send({ kind: 'edge', tag: point.tag, caller: at });
                }
            },
        });
        send({ kind: 'hooked', tag: point.tag, at: mod.base.add(point.rva).toString() });
    } catch (e) {
        send({ kind: 'skip', tag: point.tag, error: String(e) });
    }
}

function poll(moduleName, pending) {
    let tries = 0;
    const timer = setInterval(function () {
        const found = Process.findModuleByName(moduleName);
        if (found) {
            clearInterval(timer);
            for (const point of pending) {
                attach(found, point);
            }
        } else if (++tries > 1800) {
            clearInterval(timer);
            send({ kind: 'error', error: moduleName + ' never loaded' });
        }
    }, 100);
}

const byModule = {};
for (const point of POINTS) {
    (byModule[point.module] = byModule[point.module] || []).push(point);
}
for (const moduleName in byModule) {
    const found = Process.findModuleByName(moduleName);
    if (found) {
        for (const point of byModule[moduleName]) {
            attach(found, point);
        }
    } else {
        poll(moduleName, byModule[moduleName]);
    }
}
setInterval(function () { send({ kind: 'counts', counts: counts, edges: edges }); }, 2500);
send({ kind: 'ready' });


