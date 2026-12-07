/*
 * Width distribution of the cells that get a midpoint.
 *
 * The emitter calls the node's slot 0 with t = 0.5 exactly when it decides a cell needs a
 * midpoint, so at that call args[0] is the node and its parameter rectangle answers "how
 * wide was the cell that needed one".  Histogramming the widths shows which level of
 * bisection the export actually reaches, and whether the widths follow the uniform base
 * step or dyadic fractions of the domain.
 */
'use strict';

const MID_RVA = 0x471260;
const MAX_KEYS = 40;

const widths = {};
let mids = 0;

function where(address) {
    try {
        const module = Process.findModuleByAddress(address);
        return module ? module.name + '+0x' + address.sub(module.base).toString(16)
                      : address.toString();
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
    Interceptor.attach(module.base.add(MID_RVA), {
        onEnter(args) {
            mids++;
            try {
                const node = args[0];
                const u0 = node.add(0x18).readDouble();
                const v0 = node.add(0x20).readDouble();
                const u1 = node.add(0x28).readDouble();
                const v1 = node.add(0x30).readDouble();
                const key = (Math.abs(u1 - u0)).toFixed(6) + 'x' +
                            (Math.abs(v1 - v0)).toFixed(6);
                widths[key] = (widths[key] || 0) + 1;
            } catch (e) {
                widths['read-error'] = (widths['read-error'] || 0) + 1;
            }
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(MID_RVA)) });
    setInterval(function () {
        const keys = Object.keys(widths)
            .sort(function (a, b) { return widths[b] - widths[a]; })
            .slice(0, MAX_KEYS);
        const out = {};
        for (const key of keys) {
            out[key] = widths[key];
        }
        send({ kind: 'widths', mids: mids, top: out });
    }, 6000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });
