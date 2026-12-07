/*
 * Two questions in one export.
 *
 * 1. Climb inside hw_nmtlib_core.dll.  The surface-vtable counts from the last
 *    round left four call sites: hw+0x206ffd and +0x207025 (both inside the
 *    function at 0x206fa0) and hw+0x22c686 / +0x22c726 (inside 0x22c5fb).  Hooking
 *    those entries and reading this.returnAddress gives the frame above them.
 *    hw loads on demand, so it is polled for, never assumed.
 *
 * 2. Resolve what WriteFile is actually writing.  The CRT's exported writers never
 *    fire, so the writer uses an internal path; but WriteFile is definitively
 *    called.  GetFinalPathNameByHandleW turns that handle into a path, which says
 *    whether the .obj is written directly or through a temp file, and one line of
 *    the buffer confirms it is OBJ text.
 */
'use strict';

const HW = 'hw_nmtlib_core.dll';
const HW_POINTS = [
    { rva: 0x206fa0, tag: 'hw_206fa0' },
    { rva: 0x22c5fb, tag: 'hw_22c5fb' },
];
const PER_TAG = 8;

const counts = {};
const edges = {};
const paths = {};
const sent = {};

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

function finalPath(handle) {
    try {
        const kernel32 = Process.getModuleByName('kernel32.dll');
        const fn = new NativeFunction(kernel32.getExportByName('GetFinalPathNameByHandleW'),
                                      'uint32', ['pointer', 'pointer', 'uint32', 'uint32']);
        const buffer = Memory.alloc(2048);
        const written = fn(handle, buffer, 1024, 0);
        if (!written || written > 1024) {
            return null;
        }
        return buffer.readUtf16String(written);
    } catch (e) {
        return null;
    }
}

function textHead(pointer, length) {
    try {
        const bytes = new Uint8Array(pointer.readByteArray(Math.min(length, 24)));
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

function hookWriteFile() {
    let addr = null;
    try {
        addr = Process.getModuleByName('kernel32.dll').getExportByName('WriteFile');
    } catch (e) {
        send({ kind: 'error', error: 'WriteFile not found' });
        return;
    }
    Interceptor.attach(addr, {
        onEnter(args) {
            const path = finalPath(args[0]);
            const key = path || '(unknown)';
            if (paths[key]) {
                return;
            }
            paths[key] = 1;
            send({ kind: 'write-path', path: key, head: textHead(args[1], args[2].toInt32()),
                   len: args[2].toInt32() });
        },
    });
    send({ kind: 'hooked', export: 'kernel32!WriteFile' });
}

function hookHw() {
    const mod = Process.findModuleByName(HW);
    if (!mod) {
        let tries = 0;
        const timer = setInterval(function () {
            const found = Process.findModuleByName(HW);
            if (found) {
                clearInterval(timer);
                hookHw();
            } else if (++tries > 1800) {
                clearInterval(timer);
                send({ kind: 'error', error: HW + ' never loaded' });
            }
        }, 100);
        return;
    }
    for (const point of HW_POINTS) {
        try {
            Interceptor.attach(mod.base.add(point.rva), {
                onEnter() {
                    counts[point.tag] = (counts[point.tag] || 0) + 1;
                    const caller = this.returnAddress;
                    if (!caller) {
                        return;
                    }
                    const at = where(caller);
                    const key = point.tag + '|' + at;
                    if (sent[key]) {
                        return;
                    }
                    sent[key] = 1;
                    const table = (edges[point.tag] = edges[point.tag] || {});
                    table[at] = 1;
                    if (Object.keys(table).length <= PER_TAG) {
                        send({ kind: 'edge', tag: point.tag, caller: at });
                    }
                },
            });
            send({ kind: 'hooked', tag: point.tag, at: mod.base.add(point.rva).toString() });
        } catch (e) {
            send({ kind: 'skip', tag: point.tag, error: String(e) });
        }
    }
    setInterval(function () { send({ kind: 'counts', counts: counts, edges: edges }); }, 2500);
}

hookWriteFile();
hookHw();
send({ kind: 'ready' });
