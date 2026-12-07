/*
 * Catch the instruction that fills a face's polygon array -- without debug registers.
 *
 * The debug-register arm at FUN_180472070's leave point stalled the script (only two
 * heartbeats arrived), so this uses Frida's own MemoryAccessMonitor instead: the resize
 * has just allocated and zeroed the polygon array, the fill writes it immediately after,
 * and the monitor reports the first access together with the accessing instruction.
 * Round 25's failure with this API was a buffer that was never reused; here the reuse is
 * immediate and guaranteed, which is exactly the condition the monitor needs.
 */
'use strict';

const RESIZE_RVA = 0x472070;
const PAGE = 0x1000;
// Page guards cost tens of milliseconds per page touch; arming every resize stretched the
// export past the driver's 300 s budget.  The first few resizes show the writer, and the
// export then finishes inside the budget, so the capture can still be reference-checked.
const MAX_ARMS = 3;

let pending = null;
let armedCount = 0;
let accessCount = 0;
let monitorOn = false;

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

function arm(array, bytes, polys) {
    if (armedCount >= MAX_ARMS) {
        return;
    }
    if (monitorOn) {
        try {
            MemoryAccessMonitor.disable();
        } catch (e) { /* already off */ }
        monitorOn = false;
    }
    let size = bytes;
    if (size > PAGE) {
        size = PAGE;
    }
    try {
        MemoryAccessMonitor.enable({ base: array, size: size }, {
            onAccess(details) {
                accessCount++;
                if (details.operation === 'write') {
                    send({ kind: 'access', n: accessCount,
                           writer: where(details.from),
                           at: details.address.toString(),
                           polys: polys });
                }
                try {
                    MemoryAccessMonitor.disable();
                } catch (e) { /* already off */ }
                monitorOn = false;
            },
        });
        monitorOn = true;
        armedCount++;
        if (armedCount <= 5) {
            send({ kind: 'armed', n: armedCount, array: array.toString(),
                   size: size, polys: polys });
        }
    } catch (e) {
        if (armedCount <= 5) {
            send({ kind: 'arm-error', array: array.toString(), error: String(e) });
        }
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
    Interceptor.attach(module.base.add(RESIZE_RVA), {
        onEnter(args) {
            pending = { container: args[0], polys: args[2].toInt32() };
        },
        onLeave() {
            const state = pending;
            pending = null;
            if (!state || state.polys <= 0) {
                return;
            }
            let array = null;
            try {
                array = state.container.add(0x28).readPointer();
            } catch (e) {
                return;
            }
            if (array.isNull()) {
                return;
            }
            arm(array, state.polys * 0x10, state.polys);
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(RESIZE_RVA)) });
    setInterval(function () {
        send({ kind: 'counts', armed: armedCount, access: accessCount });
    }, 4000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });

