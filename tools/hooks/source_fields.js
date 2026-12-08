/*
 * Find the field that selects one face inside a shared surface container.
 *
 * Round 46 paired all 31 chunk calls with 20 source containers, so several faces share one
 * container and something inside it (or in the registers) must say which face this call is
 * for.  Dumping 0x00..0x1B0 of the source at every chunk call shows which field varies from
 * call to call; the one that tracks the face count is the selector.
 */
'use strict';

const CHUNK_RVA = 0x4854B0;
const WORDS = 0x38;          // 0x00 .. 0x1b8

let calls = 0;
const rows = [];

function where(address) {
    try {
        const module = Process.findModuleByAddress(address);
        return module ? module.name + '+0x' + address.sub(module.base).toString(16)
                      : address.toString();
    } catch (e) {
        return address.toString();
    }
}

function hex(value) {
    try {
        return value.toString(16);
    } catch (e) {
        return '?';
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
    Interceptor.attach(module.base.add(CHUNK_RVA), {
        onEnter(args) {
            calls++;
            if (rows.length >= 40) {
                return;
            }
            const source = args[0];
            const chunk = args[1];
            const row = { n: calls, source: source.toString(), words: [] };
            try {
                row.regs = [this.context.rcx, this.context.rdx,
                            this.context.r8, this.context.r9].map(hex);
                row.chunk_faces = hex(chunk.readU32());
                row.chunk_verts = hex(chunk.add(0x30).readU32());
                for (let i = 0; i < WORDS; i++) {
                    row.words.push(hex(source.add(i * 8).readU64()));
                }
            } catch (e) {
                row.error = String(e);
            }
            rows.push(row);
        },
    });
    send({ kind: 'hooked', at: where(module.base.add(CHUNK_RVA)) });
    setInterval(function () { send({ kind: 'rows', calls: calls, rows: rows }); }, 4000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });

