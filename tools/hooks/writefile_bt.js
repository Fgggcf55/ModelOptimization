/*
 * Who writes the OBJ?  Walk up one frame at a time.
 *
 * Everything else is excluded by observation (see section 14 of the handoff):
 * the block branch, IwTess's phases, AddQuadBoundaries, OutputFacePolygons,
 * TessellateIntoTriangles, TessellateWithQuads, ExportBrep, and the whole of
 * NMTLib -- no function there is called once per polygon.
 *
 * Thread.backtrace cannot be used: MoI is built without frame pointers, and the
 * accurate unwinder returns buffer bytes on this target.  What is reliable is
 * `this.returnAddress`, the frame that called WriteFile.  So this logs it, and
 * the next run attaches at that address to read *its* return address -- one
 * frame per run, deterministic, no unwinder.
 *
 * Set `TARGET_RVA` (with `TARGET_MODULE`) to walk the next frame; leave both
 * empty to start at WriteFile.
 */
'use strict';

const TARGET_MODULE = 'ucrtbase.dll';   // '' = hook kernel32!WriteFile
const TARGET_RVA = 0x1C70E;       // set with TARGET_MODULE to walk one frame up

const MAX_RECORDS = 200;

let seen = 0;

function modules() {
    const list = [];
    Process.enumerateModules().forEach(function (m) {
        list.push({ name: m.name, base: m.base.toString(), size: m.size });
    });
    send({ kind: 'modules', list: list });
}

function textOf(buffer, length) {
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

function looksLikeObj(head) {
    if (!head) {
        return false;
    }
    return /^(v |vt |vn |f )/.test(head);
}

function report(where, head, length, invocation) {
    if (seen >= MAX_RECORDS) {
        return;
    }
    seen++;
    let caller = null;
    let stack = [];
    try {
        caller = invocation.returnAddress.toString();
    } catch (e) {
        caller = null;
    }
    // A short raw stack dump: if the caller is correct, the next frames are the
    // words just above it, and they can be checked against the module map.
    try {
        const sp = invocation.context.rsp;
        for (let i = 0; i < 10; i++) {
            stack.push(sp.add(i * 8).readPointer().toString());
        }
    } catch (e) {
        stack = [];
    }
    send({ kind: 'frame', n: seen, where: where, head: head, len: length,
           caller: caller, stack: stack });
}

function hookWriteFile() {
    const addr = Process.getModuleByName('kernel32.dll').getExportByName('WriteFile');
    Interceptor.attach(addr, {
        onEnter(args) {
            const head = textOf(args[1], args[2].toInt32());
            if (!looksLikeObj(head)) {
                return;
            }
            report('WriteFile', head, args[2].toInt32(), this);
        },
    });
    send({ kind: 'hooked', export: 'kernel32!WriteFile', at: addr.toString() });
    return true;
}

function hookTarget() {
    const mod = Process.findModuleByName(TARGET_MODULE);
    if (!mod) {
        send({ kind: 'error', error: TARGET_MODULE + ' not loaded' });
        return false;
    }
    const addr = mod.base.add(TARGET_RVA);
    Interceptor.attach(addr, {
        onEnter(args) {
            report(TARGET_MODULE + '+0x' + TARGET_RVA.toString(16), '', 0, this);
        },
    });
    send({ kind: 'hooked', target: TARGET_MODULE, rva: '0x' + TARGET_RVA.toString(16),
           at: addr.toString() });
    return true;
}

modules();
// The agent loads before the target is resumed, so the first map has neither
// NMTLib nor moi_lib in it; re-send once the lazy DLLs are in.
setTimeout(modules, 3000);
setTimeout(modules, 8000);
if (TARGET_MODULE) {
    // Wait for the module: hw_nmtlib_core and friends load on demand.
    let tries = 0;
    const timer = setInterval(function () {
        if (hookTarget() || ++tries > 900) {
            clearInterval(timer);
        }
    }, 100);
} else {
    hookWriteFile();
}

