/*
 * Find a stable identity inside the (freshly allocated) face container.
 *
 * The node cursor resets per call and the same address hosts different containers over time,
 * so a face cannot be identified by the container pointer.  What is needed is a pointer to
 * the owning face or surface stored inside the container.  Dumping the first 16 qwords of a
 * few containers shows which slots hold module pointers (candidates) and which hold counts.
 */
'use strict';

const EMIT_RVA = 0x484950;
const WORDS = 16;
const MAX_DUMPS = 6;

let dumps = 0;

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
    Interceptor.attach(module.base.add(EMIT_RVA), {
        onEnter(args) {
            if (dumps >= MAX_DUMPS) {
                return;
            }
            dumps++;
            const container = args[0];
            const record = { kind: 'head', n: dumps, container: container.toString(),
                             words: [], module_ptrs: [] };
            try {
                for (let i = 0; i < WORDS; i++) {
                    const value = container.add(i * 8).readPointer();
                    const text = where(value);
                    record.words.push(text);
                    if (text.indexOf('+0x') > 0) {
                        record.module_ptrs.push('+' + (i * 8).toString(16) + '=' + text);
                    }
                }
            } catch (e) {
                record.error = String(e);
            }
            send(record);
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(EMIT_RVA)) });
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });
