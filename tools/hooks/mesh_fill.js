/*
 * Does the mesher driver itself fill the polygon soup, and by which branch?
 *
 * The OBJ writer reads part+0x100 as {u32 faceCount@0x00, ptr faces@0x08,
 * u32 vertexCount@0x10, ptr vertices@0x18} (vertices are 12-byte float3 runs, one run
 * per face, so the container is a polygon soup), and part+0x130/+0x138/+0x148 look like
 * UV count/array and vertex array.  FUN_180289360 is the object-to-mesh driver that
 * dispatches by object type to 0x2897D0 / 0x289A60 / 0x28A250 / 0x28A6E0.
 *
 * So: snapshot those fields on entry and on leave of FUN_180289360.  If the counts go
 * from 0 to non-zero inside one call, that call is where the part's soup is produced and
 * the branch that ran meanwhile is the producer; if the counts are already non-zero on
 * entry, the soup was built even earlier and this driver only converts it.
 */
'use strict';

const POINTS = [
    { rva: 0x289360, tag: 'driver' },
    { rva: 0x288C90, tag: 'bridge' },
    { rva: 0x2897D0, tag: 'case_point' },
    { rva: 0x289A60, tag: 'case_multi' },
    { rva: 0x28A250, tag: 'case_brep' },
    { rva: 0x28A6E0, tag: 'case_polybrep' },
];

const OFFSETS = { faces: 0x00, faces_ptr: 0x08, verts: 0x10, verts_ptr: 0x18,
                  uv_count: 0x130, uv_ptr: 0x138, vert_count: 0x140, vert_ptr: 0x148 };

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

function snapshot(part) {
    const out = {};
    try {
        out.faces = part.add(OFFSETS.faces).readU32();
        out.faces_ptr = part.add(OFFSETS.faces_ptr).readPointer().toString();
        out.verts = part.add(OFFSETS.verts).readU32();
        out.verts_ptr = part.add(OFFSETS.verts_ptr).readPointer().toString();
        out.uv_count = part.add(OFFSETS.uv_count).readU32();
        out.uv_ptr = part.add(OFFSETS.uv_ptr).readPointer().toString();
        out.vert_count = part.add(OFFSETS.vert_count).readU32();
        out.vert_ptr = part.add(OFFSETS.vert_ptr).readPointer().toString();
    } catch (e) {
        out.error = String(e);
    }
    return out;
}

function attachModule(moduleName, points) {
    const module = Process.findModuleByName(moduleName);
    if (!module) {
        let tries = 0;
        const timer = setInterval(function () {
            if (Process.findModuleByName(moduleName)) {
                clearInterval(timer);
                attachModule(moduleName, points);
            } else if (++tries > 900) {
                clearInterval(timer);
                send({ kind: 'error', error: moduleName + ' never loaded' });
            }
        }, 100);
        return;
    }
    for (const point of points) {
        try {
            const state = { saved: null };
            Interceptor.attach(module.base.add(point.rva), {
                onEnter(args) {
                    counts[point.tag] = (counts[point.tag] || 0) + 1;
                    if (point.tag !== 'driver') {
                        return;
                    }
                    state.saved = {
                        part: args[0],
                        caller: where(this.returnAddress),
                        at: order + 1,
                        before: snapshot(args[0]),
                    };
                    if (counts[point.tag] <= 12) {
                        send({ kind: 'enter', n: counts[point.tag], seq: ++order,
                               caller: state.saved.caller, part: args[0].toString(),
                               before: state.saved.before });
                    }
                },
                onLeave() {
                    if (point.tag !== 'driver' || state.saved === null) {
                        return;
                    }
                    const after = snapshot(state.saved.part);
                    const key = JSON.stringify([state.saved.before.faces, after.faces,
                                                state.saved.before.verts, after.verts]);
                    if (!sent[key]) {
                        sent[key] = 1;
                        send({ kind: 'leave', n: counts[point.tag], seq: ++order,
                               part: state.saved.part.toString(),
                               before: state.saved.before, after: after,
                               changed: state.saved.before.faces !== after.faces ||
                                        state.saved.before.verts !== after.verts });
                    }
                    state.saved = null;
                },
            });
            send({ kind: 'hooked', tag: point.tag, at: where(module.base.add(point.rva)) });
        } catch (e) {
            send({ kind: 'skip', tag: point.tag, error: String(e) });
        }
    }
}

const byModule = {};
for (const point of POINTS) {
    (byModule['moi_lib.dll'] = byModule['moi_lib.dll'] || []).push(point);
}
for (const name in byModule) {
    attachModule(name, byModule[name]);
}
send({ kind: 'ready' });
setInterval(function () { send({ kind: 'counts', counts: counts }); }, 4000);
