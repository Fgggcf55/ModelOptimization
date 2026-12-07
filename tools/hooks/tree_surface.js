/*
 * Bind each tree to the cache object that owns it.
 *
 * Round 17 showed a tree cannot be matched to a face by uv extent, because most faces
 * normalise their domain to [0,1].  The binding has to come from an object pointer, and
 * IwSurfaceCache::TestAgainstTolerances gives both halves at once:
 *
 *   long IwSurfaceCache::TestAgainstTolerances(IwSurfaceCache *this, IwTree *tree,
 *                                              IwTreeNode *node, int *, IwSurfParamType *)
 *
 * so rcx is the cache (one per face) and rdx is the tree -- the same rdx that groups
 * round 1's node records.  Logging the pair once per tree is enough to bind them, and
 * the order they appear in is the order MoI processes the faces.
 */
'use strict';

const RVA = 0x49d62c;   // IwSurfaceCache::TestAgainstTolerances
const MAX = 48;

const seen = {};
let count = 0;

function where(address) {
    try {
        const mod = Process.findModuleByAddress(address);
        return mod ? mod.name + '+0x' + address.sub(mod.base).toString(16) : address.toString();
    } catch (e) {
        return address.toString();
    }
}

function start() {
    const mod = Process.findModuleByName('NMTLib.dll');
    if (!mod) {
        let tries = 0;
        const timer = setInterval(function () {
            const found = Process.findModuleByName('NMTLib.dll');
            if (found) {
                clearInterval(timer);
                start(found);
            } else if (++tries > 900) {
                clearInterval(timer);
                send({ kind: 'error', error: 'NMTLib never loaded' });
            }
        }, 100);
        return;
    }
    Interceptor.attach(mod.base.add(RVA), {
        onEnter() {
            const tree = this.context.rdx.toString();
            if (seen[tree] || count >= MAX) {
                return;
            }
            seen[tree] = 1;
            count++;
            send({
                kind: 'pair', n: count,
                tree: tree,
                cache: this.context.rcx.toString(),
                caller: where(this.returnAddress),
            });
        },
    });
    send({ kind: 'armed', at: mod.base.add(RVA).toString() });
}

start();
