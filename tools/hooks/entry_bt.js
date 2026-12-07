/*
 * Walk the runtime call chain up from functions we know are on the export path.
 *
 * The file-API detour stalled: WriteFile's caller is inside ucrtbase, but the
 * CRT's exported writers never fire, and at the internal wrapper the frame's
 * return slot does not hold a return address, so both Thread.backtrace and
 * this.returnAddress come back useless there.
 *
 * A real function entry is different: [rsp] is the return address by definition.
 * These three are known to run (observed counts in brackets) and are true
 * entries from the corpus, so each tells us who called it:
 *
 *   0x499a28  IwSurfaceCache::FindUVNodes            (2,350)  the leaf reader
 *   0x176f0   IwSurfaceCache::PointTest              (1,016)  the classifier
 *   0x49d140  IwSurfaceCache::SubdivideToTolerances  (7,523)  the tree walker
 *
 * To go one frame further, put the reported "module+rva" in NEXT_MODULE/NEXT_RVA.
 */
'use strict';

const POINTS = [
    { rva: 0x1641d8, tag: 'CacheMakeOrValidate' },
    { rva: 0x58b1b0, tag: 'TrimCacheBuildTree' },
];

// Optional: walk one frame above a previously reported caller.
const NEXT_MODULE = '';
const NEXT_RVA = 0;

const PER_TAG = 8;
const counted = {};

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
            const n = (counted[tag] = (counted[tag] || 0) + 1);
            if (n > PER_TAG) {
                return;
            }
            let caller = null;
            try {
                caller = this.returnAddress;
            } catch (e) {
                caller = null;
            }
            send({
                kind: 'entry', tag: tag, n: n,
                caller: caller ? caller.toString() : null,
                at: caller ? where(caller) : null,
            });
        },
    });
    send({ kind: 'hooked', tag: tag, rva: '0x' + rva.toString(16), at: addr.toString() });
}

function hookNext(mod) {
    const addr = mod.base.add(NEXT_RVA);
    Interceptor.attach(addr, {
        onEnter() {
            const caller = this.returnAddress;
            send({ kind: 'entry', tag: 'NEXT', caller: caller ? caller.toString() : null,
                   at: caller ? where(caller) : null });
        },
    });
    send({ kind: 'hooked', tag: 'NEXT', at: addr.toString() });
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
    if (NEXT_MODULE) {
        const next = Process.findModuleByName(NEXT_MODULE);
        if (next) {
            hookNext(next);
        }
    }
    send({ kind: 'ready' });
}

start();


