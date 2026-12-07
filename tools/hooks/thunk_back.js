/*
 * The frame above the CRT write thunk, from a raw stack read.
 *
 * The known chain is MoI code -> thunk 0x1BF86 -> w_1C310 -> w_1C620 -> WriteFile, and the
 * frame above the thunk is the only one still missing.  On the thunk this.returnAddress
 * returns argument values (0, -11, -14), so this reads the raw stack instead: at a thunk's
 * entry [rsp] is the caller's return address, and the next few words are a cross-check.
 */
'use strict';

const RVA = 0x1BF86;
const MAX = 12;

let seen = 0;

function where(address) {
    try {
        const mod = Process.findModuleByAddress(address);
        return mod ? mod.name + '+0x' + address.sub(mod.base).toString(16) : address.toString();
    } catch (e) {
        return address.toString();
    }
}

function start() {
    const mod = Process.getModuleByName('ucrtbase.dll');
    Interceptor.attach(mod.base.add(RVA), {
        onEnter() {
            if (seen >= MAX) {
                return;
            }
            seen++;
            const words = [];
            try {
                const sp = this.context.rsp;
                for (let i = 0; i < 4; i++) {
                    words.push(where(sp.add(i * 8).readPointer()));
                }
            } catch (e) {
                words.push('?');
            }
            send({ kind: 'thunk', n: seen, ret: where(this.returnAddress), stack: words });
        },
    });
    send({ kind: 'armed', at: mod.base.add(RVA).toString() });
}

start();
