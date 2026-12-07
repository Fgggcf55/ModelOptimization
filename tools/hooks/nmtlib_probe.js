/*
 * Log the arguments of NMTLib's tessellation tree while MoI exports.
 *
 * The static route ran out on the one number the port needs -- the base column
 * count n -- so this observes it instead of inferring it.  Two facts from the
 * first capture (2026-12-07, hull4.stp at 12 deg, 481 polygons / 1,530 tris,
 * bit-for-bit the reference mesh) shape the table below:
 *
 *   1. IwSurfaceCache::SubdivideToTolerances is reached 7,523 times, while
 *      BuildTree, SubdivideByBlock and FindTessellationSplits are never called.
 *      So this export does not take the block branch at all -- the branch the 06
 *      spec has been reasoning about since section 129.
 *   2. The node is the *third* argument (r8), not rcx.  The first capture read
 *      rcx and got zeros, which is why `sel` is per-point here.
 *
 * Addresses are RVAs into NMTLib.dll, resolved against the module base at run
 * time.  Nothing is written to the target; every read is range-checked first.
 *
 * Phase boundaries are included so a later read can tell which pass a call
 * belongs to (section 139: Phase1 = faces, then iso edges, then edges).
 */
'use strict';

const MODULE = 'NMTLib.dll';

// sel: 0 = rcx, 1 = rdx, 2 = r8, 3 = r9 -- the argument holding the object.
const POINTS = [
    { rva: 0x4976ec, tag: 'SrfCacheBuildTree', sel: 1 },
    { rva: 0x4977dc, tag: 'SrfCacheBuildTreeBase', sel: 1 },
    { rva: 0x497d90, tag: 'SrfCacheBuildTreeTop', sel: 1 },
    { rva: 0x49d140, tag: 'SubdivideToTolerances', sel: 2 },
    { rva: 0x523f10, tag: 'FindIsoLineSplits', sel: 1 },
    { rva: 0x525d80, tag: 'SrfCacheImplantUVSegment', sel: 1 },
    { rva: 0x52bfd0, tag: 'SrfCacheMarkFaceContainment', sel: 1 },
    { rva: 0x58bb60, tag: 'TrimCacheImplantEdgeuse', sel: 1 },
    { rva: 0x58cd70, tag: 'TrimCacheImplantVertexuse', sel: 1 },
    { rva: 0x58d1e0, tag: 'TrimCacheMarkFaceContainment', sel: 1 },
    { rva: 0x58fe50, tag: 'TrimCachePropigateClassifications', sel: 1 },
];
// The uv extent is not on the tree node: the node carries a 3D box at +0x20 and a
// gw_surface at +0x58, and it is the gw_surface's +0x28..+0x40 that SubdivideNode
// writes the split into (IwSurfaceCache.cpp:0x584-0x5xx).  So the extent is one
// pointer away.
const CHASE = 0x58;

const REGS = ['rcx', 'rdx', 'r8', 'r9'];
const DOUBLES = [0x20, 0x28, 0x30, 0x38, 0x40, 0x48];
const INTS = [0x08, 0x10, 0x1c, 0x20, 0x24];

let calls = 0;
let capped = false;
const LIMIT = 400000;  // a runaway hook must not fill the disk

// The first capture guessed the node was rcx; the second read r8 and found a 3D
// bounding box there (six doubles, model units), so the uv extent is elsewhere in
// the record and the node is not always the same register.  Rather than guess a
// third time, the first few calls of every point dump 128 raw bytes from all four
// argument pointers and the layout is read off that.
const DUMP_CALLS = 3;
const DUMP_SIZE = 0x200;
const dumped = {};

function readable(ptr, size) {
    try {
        const range = Process.findRangeByAddress(ptr);
        if (!range || range.protection.indexOf('r') !== 0) {
            return false;
        }
        return ptr.add(size) <= range.base.add(range.size);
    } catch (e) {
        return false;
    }
}

function hexOf(ptr) {
    try {
        if (!readable(ptr, DUMP_SIZE)) {
            return null;
        }
        const bytes = new Uint8Array(ptr.readByteArray(DUMP_SIZE));
        let out = '';
        for (let i = 0; i < bytes.length; i++) {
            out += ('0' + bytes[i].toString(16)).slice(-2);
        }
        return out;
    } catch (e) {
        return null;
    }
}

function hook(mod) {
    for (const point of POINTS) {
        const addr = mod.base.add(point.rva);
        try {
            Interceptor.attach(addr, {
                onEnter(args) {
                    if (capped) {
                        return;
                    }
                    if (++calls > LIMIT) {
                        capped = true;
                        send({ kind: 'capped', at: calls });
                        return;
                    }
                    const rec = {
                        kind: 'call', tag: point.tag, n: calls, regs: {}, f: {}, i: {},
                    };
                    for (const name of REGS) {
                        try { rec.regs[name] = this.context[name].toString(); }
                        catch (e) { rec.regs[name] = '?'; }
                    }
                    const obj = this.context[REGS[point.sel]];
                    for (const off of DOUBLES) {
                        rec.f[off] = readable(obj.add(off), 8) ? obj.add(off).readDouble() : null;
                    }
                    for (const off of INTS) {
                        rec.i[off] = readable(obj.add(off), 4) ? obj.add(off).readInt() : null;
                    }
                    // The uv extent is not on the tree node: the node carries a 3D
                    // box at +0x20 and a gw_surface at +0x58, and it is the
                    // gw_surface's +0x28..+0x40 that SubdivideNode writes the split
                    // into.  So the extent is one pointer away.
                    rec.uv = null;
                    try {
                        if (readable(obj.add(0x58), 8)) {
                            const holder = obj.add(0x58).readPointer();
                            if (holder && readable(holder.add(0x28), 0x20)) {
                                rec.uv = [holder.add(0x28).readDouble(), holder.add(0x30).readDouble(),
                                          holder.add(0x38).readDouble(), holder.add(0x40).readDouble()];
                            }
                        }
                    } catch (e) { rec.uv = null; }
                    send(rec);
                    const seen = (dumped[point.tag] = (dumped[point.tag] || 0) + 1);
                    if (seen <= DUMP_CALLS) {
                        const dump = { kind: 'dump', tag: point.tag, n: calls };
                        for (const name of REGS) {
                            dump[name] = hexOf(this.context[name]);
                        }
                        send(dump);
                    }
                },
            });
            send({ kind: 'hooked', tag: point.tag, rva: '0x' + point.rva.toString(16), at: addr.toString() });
        } catch (e) {
            send({ kind: 'error', tag: point.tag, rva: '0x' + point.rva.toString(16), error: String(e) });
        }
    }
    send({ kind: 'ready' });
}

function start() {
    const mod = Process.findModuleByName(MODULE);
    if (mod) {
        send({ kind: 'module', name: MODULE, base: mod.base.toString(), size: mod.size });
        hook(mod);
        return;
    }
    let tries = 0;
    const timer = setInterval(function () {
        const found = Process.findModuleByName(MODULE);
        if (found) {
            clearInterval(timer);
            send({ kind: 'module', name: MODULE, base: found.base.toString(), size: found.size });
            hook(found);
        } else if (++tries > 900) {
            clearInterval(timer);
            send({ kind: 'error', error: MODULE + ' never loaded' });
        }
    }, 100);
}

start();




