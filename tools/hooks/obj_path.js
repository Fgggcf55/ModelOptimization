/*
 * The OBJ writer, from the inside: who calls it, and what mesh it reads.
 *
 * The write chain landed on moi_lib+0x2B54A0, the Wavefront OBJ writer itself
 * (24 fprintf calls, including "mtllib %s" and the f-lines; it opens the destination
 * with _wfopen).  It copies the mesh out of the part object with
 *     FUN_1802B4880(part + 0x100, &vertices, &faces)
 * whose container layout is {u32 faceCount@0x00, ptr faces@0x08,
 * u32 vertexCount@0x10, ptr vertices@0x18}, each face 0x10 bytes {count, ?, vt, vn}
 * and each face's vertex-index run packed contiguously.
 *
 * This probe therefore answers three questions in one export:
 *   1. who calls the writer (return address of a real, prologue-bearing entry);
 *   2. the container address and its counts, to prove the mesh is the exported one;
 *   3. the call order of the writer's helpers, so the mesh-build step (if the writer
 *      triggers it) shows up before the accessor.
 */
'use strict';

const POINTS = [
    { rva: 0x2B54A0, tag: 'obj_export' },
    { rva: 0x2B4880, tag: 'mesh_copy' },
    { rva: 0x2B4060, tag: 'mesh_copy_alt' },
    { rva: 0x2B5020, tag: 'object_list' },
    { rva: 0x2B4A50, tag: 'face_index' },
    { rva: 0x2B4C20, tag: 'face_begin' },
    { rva: 0x2B4E70, tag: 'face_next' },
];

// NMTLib is polled for separately: it belongs to the tessellation side, and whether it
// runs before or after the writer is the question this run answers.
const NMT = { module: 'NMTLib.dll', rva: 0x49d140, tag: 'subdivide' };
let subdivide = 0;
let subdivideFirstAt = null;

const PER_TAG = 6;
const counts = {};
const sent = {};
let order = 0;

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

function report(tag, extra) {
    counts[tag] = (counts[tag] || 0) + 1;
    extra.kind = 'hit';
    extra.tag = tag;
    extra.n = counts[tag];
    extra.seq = ++order;
    const key = tag + '|' + (extra.caller || '');
    if (sent[key]) {
        return;
    }
    sent[key] = 1;
    if (counts[tag] <= PER_TAG) {
        send(extra);
    }
}

function start() {
    attachAll();
    setInterval(function () { send({ kind: 'counts', counts: counts }); }, 4000);
}

function attachAll() {
    // At spawn time no DLL is mapped yet, so moi_lib is polled for instead of assumed.
    const module = Process.findModuleByName('moi_lib.dll');
    if (!module) {
        let tries = 0;
        const timer = setInterval(function () {
            if (Process.findModuleByName('moi_lib.dll')) {
                clearInterval(timer);
                attachAll();
            } else if (++tries > 900) {
                clearInterval(timer);
                send({ kind: 'error', error: 'moi_lib.dll never loaded' });
            }
        }, 100);
        return;
    }
    for (const point of POINTS) {
        try {
            Interceptor.attach(module.base.add(point.rva), {
                onEnter(args) {
                    const record = {
                        caller: where(this.returnAddress),
                        subdivide_seen: subdivide,
                        thread: Process.getCurrentThreadId(),
                        args: [args[0], args[1], args[2], args[3]].map(function (a) {
                            try { return a.toString(); } catch (e) { return '?'; }
                        }),
                    };
                    if (point.tag === 'mesh_copy' || point.tag === 'mesh_copy_alt') {
                        const container = args[0];
                        try {
                            record.container = container.toString();
                            record.face_count = container.readU32();
                            record.vertex_count = container.add(0x10).readU32();
                            record.faces_ptr = container.add(0x08).readPointer().toString();
                            record.verts_ptr = container.add(0x18).readPointer().toString();
                        } catch (e) {
                            record.read_error = String(e);
                        }
                        // The container sits at part+0x100, so the owning object -- and its
                        // vtable -- can be recovered from the same pointer.  One dump is
                        // enough: the class is a static property of the object.
                        if (point.tag === 'mesh_copy_alt') {
                            try {
                                const part = container.sub(0x100);
                                const vtable = part.readPointer();
                                const entries = [];
                                for (let i = 0; i < 32; i++) {
                                    entries.push(where(vtable.add(i * 8).readPointer()));
                                }
                                record.part = part.toString();
                                record.vtable = vtable.toString();
                                record.vtable_entries = entries;
                            } catch (e2) {
                                record.vtable_error = String(e2);
                            }
                        }
                    }
                    report(point.tag, record);
                },
            });
            send({ kind: 'hooked', tag: point.tag, at: where(module.base.add(point.rva)) });
        } catch (e) {
            send({ kind: 'skip', tag: point.tag, error: String(e) });
        }
    }
    attachNmt();
    send({ kind: 'ready', points: POINTS.length, module_base: where(module.base) });
    setInterval(function () { send({ kind: 'counts', counts: counts, subdivide: subdivide }); }, 4000);
}

function attachNmt() {
    const found = Process.findModuleByName(NMT.module);
    if (!found) {
        let tries = 0;
        const timer = setInterval(function () {
            if (Process.findModuleByName(NMT.module)) {
                clearInterval(timer);
                attachNmt();
            } else if (++tries > 900) {
                clearInterval(timer);
                send({ kind: 'error', error: NMT.module + ' never loaded' });
            }
        }, 100);
        return;
    }
    Interceptor.attach(found.base.add(NMT.rva), {
        onEnter() {
            subdivide++;
            if (subdivideFirstAt === null) {
                subdivideFirstAt = order;
                send({ kind: 'first-subdivide', after_records: order });
            }
        },
    });
    send({ kind: 'hooked', tag: NMT.tag, at: where(found.base.add(NMT.rva)) });
}

start();




