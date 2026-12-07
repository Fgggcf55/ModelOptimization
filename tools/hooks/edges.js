/*
 * Record the distinct caller of each function on the export path.
 *
 * `this.returnAddress` works at a real function entry, which is how the chain
 * below was established by hand over four runs:
 *
 *   IwCacheMgrSrf::CacheMakeOrValidate 0x1641d8
 *     -> IwSurfaceCache::BuildTree 0x4976ec -> BuildTreeTop/Base
 *     -> IwTrimSrfCache::BuildTree 0x58b1b0 -> ImplantEdgeuse/Vertexuse
 *          -> IwSurfaceCache::FindUVNodes 0x499a28
 *     -> IwSurfaceCache::SubdivideToTolerances 0x49d140 -> SubdivideNode
 *
 * Taking "the first N calls" stops at a recursive function (CacheMakeOrValidate
 * calls itself), so this keeps the set of *distinct* callers instead.  One run
 * then yields an edge list, and the edge whose caller is outside NMTLib is the
 * driver this whole investigation is looking for.
 */
'use strict';

const POINTS = [
    { rva: 0x1641d8, tag: 'CacheMakeOrValidate' },
    { rva: 0x4976ec, tag: 'SrfCacheBuildTree' },
    { rva: 0x4977dc, tag: 'SrfCacheBuildTreeBase' },
    { rva: 0x497d90, tag: 'SrfCacheBuildTreeTop' },
    { rva: 0x58b1b0, tag: 'TrimCacheBuildTree' },
    { rva: 0x58bb60, tag: 'ImplantEdgeuse' },
    { rva: 0x58cd70, tag: 'ImplantVertexuse' },
    { rva: 0x499a28, tag: 'FindUVNodes' },
    { rva: 0x524970, tag: 'FindUVNodesOfClass' },
    { rva: 0x49d140, tag: 'SubdivideToTolerances' },
    { rva: 0x49c508, tag: 'SubdivideNode' },
    { rva: 0x49d62c, tag: 'CacheTestAgainst' },
    { rva: 0x176f0, tag: 'PointTest' },
    { rva: 0x4932c4, tag: 'FUN_1804932c4' },
    { rva: 0x493994, tag: 'FUN_180493994' },
    { rva: 0x2d924c, tag: 'GlobalSolverFindBest' },
    { rva: 0x2d9c70, tag: 'GlobalSolverSubdivide' },
];

const PER_TAG = 24;

const edges = {};        // tag -> { callerAddress: count }
const sent = {};         // "tag|caller" -> 1

function where(address) {
    try {
        const mod = Process.findModuleByAddress(address);
        if (!mod) {
            return address.toString();
        }
        return mod.name + '+0x' + address.sub(mod.base).toString(16);
    } catch (e) {
        return address.toString();
    }
}

function hook(mod, rva, tag) {
    const addr = mod.base.add(rva);
    Interceptor.attach(addr, {
        onEnter() {
            const caller = this.returnAddress;
            if (!caller) {
                return;
            }
            const key = tag + '|' + caller.toString();
            if (sent[key]) {
                return;
            }
            sent[key] = 1;
            const table = (edges[tag] = edges[tag] || {});
            table[where(caller)] = (table[where(caller)] || 0) + 1;
            const count = Object.keys(table).length;
            if (count <= PER_TAG) {
                send({ kind: 'edge', tag: tag, caller: where(caller), at: caller.toString() });
            }
        },
    });
    send({ kind: 'hooked', tag: tag, rva: '0x' + rva.toString(16), at: addr.toString() });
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
    for (const point of POINTS) {
        hook(mod, point.rva, point.tag);
    }
    setInterval(function () { send({ kind: 'graph', edges: edges }); }, 3000);
    send({ kind: 'ready' });
}

start();
