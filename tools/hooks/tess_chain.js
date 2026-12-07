/*
 * Finish the tessellation call chain: who calls the hw_nmtlib_core driver.
 *
 * Thread.backtrace at the first IwSurfaceCache::SubdivideToTolerances already runs
 * through NMTLib (BuildTree / IwCacheMgrSrf / IwCacheMgrBrep / IwCacheMgr) into
 * hw_nmtlib_core.dll, which contradicts the 00 handoff's "no external caller".  What
 * the 16-frame backtrace could not reach is the frame above hw+0x2012D8.  Hooking each
 * entry of the chain and reading the caller of a real prologue-bearing entry is the
 * same instrument that landed the OBJ writer earlier, with no debug-register exposure.
 *
 * Chain as seen from the backtrace (caller of the first is the caller we want):
 *   0x2012D8 -> 0x2017A8 -> 0x2019F0 -> 0x1EE770 -> 0x1EE668 -> 0x1EE92C
 *     -> 0x219630 -> NMTLib 0x1F8B08 -> NMTLib 0x1DF8FC -> NMTLib 0x48F268
 */
'use strict';

const POINTS = [
    { module: 'hw_nmtlib_core.dll', rva: 0x2012D8, tag: 'hw_top' },
    { module: 'hw_nmtlib_core.dll', rva: 0x2017A8, tag: 'hw_2017a8' },
    { module: 'hw_nmtlib_core.dll', rva: 0x2019F0, tag: 'hw_2019f0' },
    { module: 'hw_nmtlib_core.dll', rva: 0x1EE770, tag: 'hw_1ee770' },
    { module: 'hw_nmtlib_core.dll', rva: 0x1EE668, tag: 'hw_1ee668' },
    { module: 'hw_nmtlib_core.dll', rva: 0x1EE92C, tag: 'hw_1ee92c' },
    { module: 'hw_nmtlib_core.dll', rva: 0x219630, tag: 'hw_219630' },
    { module: 'NMTLib.dll', rva: 0x1F8B08, tag: 'nmt_1f8b08' },
    { module: 'NMTLib.dll', rva: 0x1DF8FC, tag: 'nmt_1df8fc' },
    { module: 'NMTLib.dll', rva: 0x48F268, tag: 'nmt_48f268' },
];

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

function report(tag, record) {
    counts[tag] = (counts[tag] || 0) + 1;
    record.kind = 'hit';
    record.tag = tag;
    record.n = counts[tag];
    record.seq = ++order;
    const key = tag + '|' + record.caller;
    if (sent[key]) {
        return;
    }
    sent[key] = 1;
    if (counts[tag] <= 4) {
        send(record);
    }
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
            Interceptor.attach(module.base.add(point.rva), {
                onEnter(args) {
                    const record = {
                        caller: where(this.returnAddress),
                        thread: Process.getCurrentThreadId(),
                        args: [args[0], args[1], args[2]].map(function (a) {
                            try { return a.toString(); } catch (e) { return '?'; }
                        }),
                    };
                    if (point.tag === 'hw_top') {
                        // One stack dump from the top of the chain, to see the frame above
                        // this function even when the hook's own caller is a thunk.
                        try {
                            const rsp = this.context.rsp;
                            const words = [];
                            for (let i = 0; i < 24; i++) {
                                words.push(where(rsp.add(i * Process.pointerSize).readPointer()));
                            }
                            record.stack = words;
                        } catch (e) {
                            record.stack_error = String(e);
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
}

const byModule = {};
for (const point of POINTS) {
    (byModule[point.module] = byModule[point.module] || []).push(point);
}
for (const name in byModule) {
    attachModule(name, byModule[name]);
}
send({ kind: 'ready' });
setInterval(function () { send({ kind: 'counts', counts: counts }); }, 4000);
