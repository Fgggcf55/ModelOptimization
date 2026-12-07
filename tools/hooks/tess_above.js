/*
 * The hop above the hw tessellation driver.
 *
 * tess_chain.js closed the chain down to hw_nmtlib_core: per part (8), per CAD face (31)
 * and per NMTLib node (10,901).  Its top frame hw+0x2012D8 is itself called from
 * hw+0x209B74, which .pdata puts inside hw+0x2099C4.  This run asks who calls THAT, and
 * dumps 40 stack words there, because the answer should be the MoI-side entry into the
 * mesher and a stack dump may reach it even if one more hop remains.
 */
'use strict';

const POINTS = [
    { module: 'hw_nmtlib_core.dll', rva: 0x2099C4, tag: 'hw_2099c4' },
    { module: 'hw_nmtlib_core.dll', rva: 0x2012D8, tag: 'hw_top' },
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
                    counts[point.tag] = (counts[point.tag] || 0) + 1;
                    const caller = where(this.returnAddress);
                    const key = point.tag + '|' + caller;
                    if (sent[key]) {
                        return;
                    }
                    sent[key] = 1;
                    const record = {
                        kind: 'hit', tag: point.tag, n: counts[point.tag], seq: ++order,
                        caller: caller, thread: Process.getCurrentThreadId(),
                        args: [args[0], args[1], args[2]].map(function (a) {
                            try { return a.toString(); } catch (e) { return '?'; }
                        }),
                    };
                    try {
                        const rsp = this.context.rsp;
                        const words = [];
                        for (let i = 0; i < 40; i++) {
                            words.push(where(rsp.add(i * Process.pointerSize).readPointer()));
                        }
                        record.stack = words;
                    } catch (e) {
                        record.stack_error = String(e);
                    }
                    send(record);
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
