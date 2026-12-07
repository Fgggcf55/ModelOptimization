/*
 * The moment a face's tessellation arrays are sized.
 *
 * FUN_180472070(container, nVerts, nPolygons) resizes the per-face tessellation:
 * V and N at 0x18 per vertex, UV at 0x10, a one-byte-per-vertex array, and a polygon
 * array at 0x10 per polygon; then it memsets all of them.  Its two counts are the
 * decision this hunt has been after, and its caller is the code that made that decision
 * right after tessellating the face.
 */
'use strict';

const RVA = 0x472070;
let calls = 0;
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
    Interceptor.attach(module.base.add(RVA), {
        onEnter(args) {
            calls++;
            const caller = where(this.returnAddress);
            perCaller[caller] = (perCaller[caller] || 0) + 1;
            if (calls <= 60) {
                send({ kind: 'resize', n: calls, caller: caller,
                       container: args[0].toString(),
                       verts: args[1].toInt32(), polys: args[2].toInt32() });
            }
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(RVA)) });
    setInterval(function () { send({ kind: 'counts', calls: calls, callers: perCaller }); }, 4000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });
