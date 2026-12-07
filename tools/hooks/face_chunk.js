/*
 * The per-face converter: what it is handed, and who hands it over.
 *
 * FUN_1804854B0 is called once per CAD face (31 times in the 12 degree export) and turns
 * one face's tessellation into a 0x50-byte chunk: it collects one uint per polygon
 * (node+0x48 -> its vertex count), allocates the chunk with FUN_1802C8DB0, writes the
 * per-face vertex counts and running index bases, then memcpys the vertex/normal/uv
 * arrays from param_1+0x70 (stride 0x18, count at param_1+0x18).
 *
 * This probe records the caller (who drives the per-face conversion) and the shape of
 * the structure it is handed, so the next round can go after whichever code fills
 * param_1's polygon list instead of guessing.
 */
'use strict';

const RVA = 0x4854B0;
let calls = 0;
let sentShape = false;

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
            const record = { kind: 'face', n: calls, caller: where(this.returnAddress),
                             source: args[0].toString(), chunk: args[1].toString(),
                             thread: Process.getCurrentThreadId() };
            if (!sentShape) {
                sentShape = true;
                try {
                    const source = args[0];
                    record.vertex_count = source.add(0x18).readU64().toString();
                    const arrays = source.add(0x70).readPointer();
                    record.arrays = arrays.toString();
                    record.array_v = arrays.readPointer().toString();
                    record.array_n = arrays.add(8).readPointer().toString();
                    record.array_uv = arrays.add(0x10).readPointer().toString();
                    const flags = [];
                    for (const off of ([]))
                        flags.push(off);
                    record.flat = [
                        source.add(0x10).readU32(), source.add(0x14).readU32(),
                        source.add(0x18).readU32(), source.add(0x1c).readU32(),
                        source.add(0x20).readU32(),
                        source.add(0x160).readU8(), source.add(0x161).readU8(),
                        source.add(0x163).readU8(),
                    ];
                } catch (e) {
                    record.shape_error = String(e);
                }
            }
            if (calls <= 8) {
                send(record);
            }
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(RVA)) });
    setInterval(function () { send({ kind: 'counts', calls: calls }); }, 4000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });
