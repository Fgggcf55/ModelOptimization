/*
 * Who initialises a mesh chunk, and with what counts?
 *
 * FUN_1802C8DB0 lays out the 0x50-byte mesh record: it allocates faces (16 B each),
 * indices (4 B), runs (16 B) and three vertex arrays (0x18 B each), then stores
 * {nFaces@0, nIdx@0x10, nRuns@0x20, nVerts@0x30}.  The same layout is used both for the
 * per-CAD-face chunks (the merge walks a std::map node's payload at +8) and for the
 * merged container the OBJ writer reads.
 *
 * So the caller of this function, together with its four counts, says which code decided
 * how many polygons a chunk has: FUN_1802C9EE0 is the merge (known), and the other two
 * callers are the candidates for the per-face filler -- the producer this hunt is after.
 */
'use strict';

const RVA = 0x2C8DB0;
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
            const caller = where(this.returnAddress);
            counts[caller] = (counts[caller] || 0) + 1;
            const key = caller + '|' + args[1].toInt32() + '|' + args[2].toInt32();
            if (order > 80) {
                return;
            }
            
            send({ kind: 'init', seq: ++order, caller: caller,
                   container: args[0].toString(),
                   faces: args[1].toInt32(), idx: args[2].toInt32(),
                   runs: args[3].toInt32(), verts: args[4].toInt32() });
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(RVA)) });
    setInterval(function () { send({ kind: 'counts', counts: counts }); }, 4000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });

