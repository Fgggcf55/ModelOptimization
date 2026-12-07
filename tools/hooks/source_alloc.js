/*
 * Who allocated the per-face tessellation arrays?
 *
 * Round 27 showed FUN_1804854B0 copies each CAD face's polygon soup out of `source`
 * (vertex count at +0x18, three 0x18-byte vertex arrays at +0x70).  Those arrays are
 * bigger than the per-face chunk it builds, and they are the tessellation's own output.
 *
 * Same trick that named the chunk allocator: log every operator-new allocation of 1 KiB
 * or more with its address, then compare with the pointers the face converter publishes.
 * The allocation whose address equals `source+0x70`'s vertex array is the one that
 * produced the polygons, and its caller is the code to read next.
 */
'use strict';

const NEW_RVA = 0x664C08;
const FACE_RVA = 0x4854B0;
const SIZE_FLOOR = 1024;
const MAX_LOGGED = 40000;

let allocs = 0;
let logged = 0;
let faces = 0;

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
            send({ kind: 'alloc', size: this.size, addr: retval.toString(),
                   caller: where(this.returnAddress) });
        },
    });

    Interceptor.attach(module.base.add(FACE_RVA), {
        onEnter(args) {
            faces++;
            const source = args[0];
            const record = { kind: 'face', n: faces, caller: where(this.returnAddress),
                             source: source.toString() };
            try {
                record.vertex_count = source.add(0x18).readU64().toString();
                const arrays = source.add(0x70).readPointer();
                record.arrays = arrays.toString();
                record.v = arrays.readPointer().toString();
                record.normal = arrays.add(8).readPointer().toString();
                record.uv = arrays.add(0x10).readPointer().toString();
            } catch (e) {
                record.error = String(e);
            }
            send(record);
        },
    });

    send({ kind: 'hooked', at: where(module.base.add(NEW_RVA)) });
    setInterval(function () {
        send({ kind: 'counts', allocs: allocs, logged: logged, faces: faces });
    }, 4000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });
