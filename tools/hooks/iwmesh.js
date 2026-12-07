/*
 * Who fills an IwMesh, and how finely is it chunked?
 *
 * The container allocator FUN_1802C8DB0 gave the soup its arrays, and FUN_1802C9EE0
 * turned out to be a *merge*: it walks a vector of 0x50-byte chunks, sums
 * {faces, indices, runs, vertices}, allocates one container and memcpys every chunk in,
 * rebasing indices.  0x50 is exactly IwMesh's size and the field order matches
 * (nFaces@0, faces@8, nIdx@0x10, idx@0x18, nRuns@0x20, runs@0x28, nVerts@0x30,
 * V@0x38, N@0x40, UV@0x48), so the chunks are NMTLib IwMesh objects.
 *
 * Therefore: dumping the chunk counts at the merge says how the polygons are grouped,
 * and hooking IwMesh's constructor names the code that fills them.
 */
'use strict';

const CHUNK = 0x50;
const MAX_CHUNKS = 60;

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

function attachModule(moduleName, setup) {
    const module = Process.findModuleByName(moduleName);
    if (!module) {
        let tries = 0;
        const timer = setInterval(function () {
            if (Process.findModuleByName(moduleName)) {
                clearInterval(timer);
                attachModule(moduleName, setup);
            } else if (++tries > 900) {
                clearInterval(timer);
                send({ kind: 'error', error: moduleName + ' never loaded' });
            }
        }, 100);
        return;
    }
    setup(module);
}

function hookCount(module, rva, tag, dumpThis) {
    try {
        Interceptor.attach(module.base.add(rva), {
            onEnter(args) {
                counts[tag] = (counts[tag] || 0) + 1;
                const caller = where(this.returnAddress);
                const key = tag + '|' + caller;
                if (sent[key]) {
                    return;
                }
                sent[key] = 1;
                const record = { kind: 'hit', tag: tag, n: counts[tag], seq: ++order,
                                 caller: caller, at: where(module.base.add(rva)) };
                if (dumpThis) {
                    record.self = args[0].toString();
                }
                if (counts[tag] <= 12) {
                    send(record);
                }
            },
        });
        send({ kind: 'hooked', tag: tag, at: where(module.base.add(rva)) });
    } catch (e) {
        send({ kind: 'skip', tag: tag, error: String(e) });
    }
}

function hookMerge(module) {
    try {
        Interceptor.attach(module.base.add(0x2C9EE0), {
            onEnter(args) {
                counts.merge = (counts.merge || 0) + 1;
                if (counts.merge > 6) {
                    return;
                }
                const record = { kind: 'merge', n: counts.merge, seq: ++order,
                                 caller: where(this.returnAddress),
                                 container: args[1].toString(), chunks: [] };
                try {
                    const begin = args[0].readPointer();
                    const end = args[0].add(8).readPointer();
                    const total = end.sub(begin).toInt32() / CHUNK;
                    record.chunk_count = total;
                    let p = begin;
                    for (let i = 0; i < total && i < MAX_CHUNKS; i++, p = p.add(CHUNK)) {
                        record.chunks.push({
                            faces: p.readU32(),
                            idx: p.add(0x10).readU32(),
                            runs: p.add(0x20).readU32(),
                            verts: p.add(0x30).readU32(),
                        });
                    }
                } catch (e) {
                    record.error = String(e);
                }
                send(record);
            },
        });
        send({ kind: 'hooked', tag: 'merge', at: where(module.base.add(0x2C9EE0)) });
    } catch (e) {
        send({ kind: 'skip', tag: 'merge', error: String(e) });
    }
}

attachModule('moi_lib.dll', function (module) {
    hookMerge(module);
});
attachModule('NMTLib.dll', function (module) {
    hookCount(module, 0x7AD98, 'IwMesh_ctor', true);
    hookCount(module, 0x7AEB0, 'IwMeshContainer_ctor', true);
    hookCount(module, 0x7FDC4, 'IwMesh_assign', false);
});
send({ kind: 'ready' });
setInterval(function () { send({ kind: 'counts', counts: counts }); }, 4000);
