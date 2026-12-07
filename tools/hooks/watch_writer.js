/*
 * Name the writer by watching its buffer, not its call chain.
 *
 * Three attempts to read the caller above the CRT write chain failed (returnAddress gives
 * argument values, the raw stack read is empty, and .pdata's 0x1BF86 is not entered by a
 * normal call).  So stop asking who called: watch the memory instead.
 *
 * On the first WriteFile whose buffer starts with OBJ text, MemoryAccessMonitor is armed on
 * that buffer.  The writer reuses it for the next chunk, and every access reports the
 * instruction that touched it -- the writer's own address, in whichever module it lives.
 */
'use strict';

const MAX = 24;

let armed = false;
let seen = 0;

function where(address) {
    try {
        const mod = Process.findModuleByAddress(address);
        return mod ? mod.name + '+0x' + address.sub(mod.base).toString(16) : address.toString();
    } catch (e) {
        return address.toString();
    }
}

function head(buffer, length) {
    try {
        const bytes = new Uint8Array(buffer.readByteArray(Math.min(length, 16)));
        let out = '';
        for (let i = 0; i < bytes.length; i++) {
            const b = bytes[i];
            out += (b >= 32 && b < 127) ? String.fromCharCode(b) : '.';
        }
        return out;
    } catch (e) {
        return null;
    }
}

function start() {
    const addr = Process.getModuleByName('kernel32.dll').getExportByName('WriteFile');
    Interceptor.attach(addr, {
        onEnter(args) {
            if (armed) {
                return;
            }
            const text = head(args[1], args[2].toInt32());
            if (!text || !/^(mtllib|v |v\t|f |o )/.test(text)) {
                return;
            }
            armed = true;
            const buffer = args[1];
            const length = args[2].toInt32();
            send({ kind: 'arming', head: text, buffer: buffer.toString(), length: length });
            try {
                MemoryAccessMonitor.enable({ base: buffer, size: length }, {
                    onAccess(details) {
                        if (details.operation !== 'write' || seen >= MAX) {
                            return;
                        }
                        seen++;
                        send({
                            kind: 'access', n: seen,
                            operation: details.operation,
                            writer: where(details.from),
                            at: details.address.toString(),
                        });
                    },
                });
            } catch (e) {
                send({ kind: 'error', error: String(e) });
            }
        },
    });
    send({ kind: 'ready' });
}

start();
