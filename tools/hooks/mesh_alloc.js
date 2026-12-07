/*
 * Name the mesh-array allocator by matching published pointers.
 *
 * The OBJ writer reads a per-part polygon soup at part+0x100 and publishes, for each
 * part, the vertex and face array pointers.  Those arrays were allocated earlier by
 * whoever produced the polygons, so instead of guessing where the producer lives:
 *   1. hook FUN_180664C08, which is moi_lib's operator new (malloc + _callnewh),
 *      and log every allocation of 1 KiB or more with its size, address and caller;
 *   2. hook the export accessor FUN_1802B4060 and log every part it visits with its
 *      vertex/face counts and array pointers;
 *   3. offline, the allocation whose address equals the published pointer IS the
 *      allocation site, and its caller is the producer's array fill.
 *
 * The size floor keeps the log to array-sized blocks while still covering the smallest
 * observed face array (116 faces x 16 bytes).
 */
'use strict';

const NEW_RVA = 0x664C08;
const ACCESSOR_RVA = 0x2B4060;
const SIZE_FLOOR = 1024;
const MAX_LOGGED = 40000;

let allocs = 0;
let logged = 0;
let accessors = 0;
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

    Interceptor.attach(module.base.add(NEW_RVA), {
        onEnter(args) {
            this.size = args[0].toInt32();
        },
        onLeave(retval) {
            allocs++;
            if (this.size < SIZE_FLOOR || logged >= MAX_LOGGED) {
                return;
            }
            logged++;
            const caller = where(this.returnAddress);
            perCaller[caller] = (perCaller[caller] || 0) + 1;
            send({ kind: 'alloc', size: this.size, addr: retval.toString(), caller: caller });
        },
    });

    Interceptor.attach(module.base.add(ACCESSOR_RVA), {
        onEnter(args) {
            accessors++;
            const container = args[0];
            let record = { kind: 'accessor', n: accessors, container: container.toString(),
                           caller: where(this.returnAddress), thread: Process.getCurrentThreadId() };
            try {
                record.faces = container.readU32();
                record.faces_ptr = container.add(0x08).readPointer().toString();
                record.verts = container.add(0x10).readU32();
                record.verts_ptr = container.add(0x18).readPointer().toString();
            } catch (e) {
                record.error = String(e);
            }
            send(record);
        },
    });

    send({ kind: 'hooked', at: where(module.base.add(NEW_RVA)) });
    setInterval(function () {
        send({ kind: 'counts', allocs: allocs, logged: logged, accessors: accessors,
               callers: Object.keys(perCaller).length });
    }, 4000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });
