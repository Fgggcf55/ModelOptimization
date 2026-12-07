/*
 * Which MoI function writes the OBJ?
 *
 * Every tessellation-side candidate is excluded by observation (handoff section
 * 14): the block branch, IwTess's phases, AddQuadBoundaries, OutputFacePolygons,
 * TessellateIntoTriangles, TessellateWithQuads, ExportBrep, and all of NMTLib.
 * Three Stalker censuses died on overhead, so this asks the file API instead.
 *
 * WriteFile's own caller is inside ucrtbase (return address ucrtbase+0x1C725), so
 * there is a C stdio layer between MoI and the handle.  At a function's *entry*
 * [rsp] holds the return address reliably -- unlike mid-function, where the walk
 * produced zeros -- so the CRT write functions are hooked by export name and the
 * caller is translated to "module+rva" in the agent.
 */
'use strict';

const MAX_RECORDS = 300;

// ucrtbase is the CRT MoI actually links; msvcrt is there for older plugins.
const TARGETS = [
    ['ucrtbase.dll', 'fwrite'],
    ['ucrtbase.dll', 'fputs'],
    ['ucrtbase.dll', 'fputc'],
    ['ucrtbase.dll', 'fprintf'],
    ['ucrtbase.dll', '_write'],
    ['msvcrt.dll', 'fwrite'],
];

let seen = 0;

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

function headOf(pointer, length) {
    try {
        const bytes = new Uint8Array(pointer.readByteArray(Math.min(length, 12)));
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

function hook(moduleName, exportName, argPlan) {
    let addr = null;
    try {
        addr = Process.getModuleByName(moduleName).getExportByName(exportName);
    } catch (e) {
        return;
    }
    Interceptor.attach(addr, {
        onEnter(args) {
            if (seen >= MAX_RECORDS) {
                return;
            }
            const caller = this.returnAddress;
            if (!caller) {
                return;
            }
            seen++;
            send({
                kind: 'write',
                n: seen,
                export: moduleName + '!' + exportName,
                caller: caller.toString(),
                at: where(caller),
                head: argPlan === 'buffer' ? headOf(args[0], args[2].toInt32() * args[1].toInt32()) : null,
            });
        },
    });
    send({ kind: 'hooked', export: moduleName + '!' + exportName, at: addr.toString() });
}

for (const [moduleName, exportName] of TARGETS) {
    // fwrite(const void*, size_t, size_t, FILE*) -- args[0] is the text.
    hook(moduleName, exportName, exportName === 'fwrite' ? 'buffer' : null);
}
send({ kind: 'ready' });
