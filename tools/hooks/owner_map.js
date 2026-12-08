/*
 * Group emitter calls by the owner pointer stored at container+0x8.
 *
 * The node cursor resets per call and the container address is reused, so neither identifies
 * a face.  But container+0x8 holds a heap pointer that stayed the same when the same container
 * address came back with different vertex counts, which makes it the owning face/surface.
 * Grouping the calls by it is the identity this hunt has been missing.
 */
'use strict';

const EMIT_RVA = 0x484950;

let calls = 0;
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

function readQ(container, off) {
    try {
        return container.add(off).readPointer().toString();
    } catch (e) {
        return '?';
    }
}

function readU(container, off) {
    try {
        return container.add(off).readU64().toNumber();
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
            calls++;
            if (rows.length >= 80) {
                return;
            }
            const container = args[0];
            rows.push({ n: calls, container: container.toString(),
                        owner: readQ(container, 0x08),
                        verts: readU(container, 0x18),
                        count_a: readU(container, 0x20) });
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(EMIT_RVA)) });
    setInterval(function () { send({ kind: 'rows', calls: calls, rows: rows }); }, 4000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });
