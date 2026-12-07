/*
 * The paving grid node: what class implements it, and what its two methods are.
 *
 * FUN_180484950 walks the list at param_1+0xa8 (FUN_180473420 / FUN_1804734D0) and, for
 * each node, emits up to four corner vertices (indices at +0xb8/+0xc0/+0xc8/+0xd0) plus
 * one optional midpoint (index at +0xd8, gated by +0xe8/+0xf0).  The corner positions come
 * from the node's virtual method in vtable slot 0x10; the midpoint is
 *     (*node)(0.5, 0, V + idx*0x18, N + idx*0x18)
 * i.e. vtable slot 0 evaluated at t = 0.5, with UV taken as the average of the node's
 * parameter rectangle [u0,u1]x[v0,v1] held in the doubles at +0x18/+0x28 and +0x20/+0x30.
 *
 * That is the doc's "base columns + intra-cell parameter midpoint bisection" as an actual
 * object, so this probe dumps the vtable and the node fields to name the implementation
 * module and the two evaluator functions.
 */
'use strict';

const RESET_RVA = 0x473420;
const NEXT_RVA = 0x4734D0;
const VTABLE_WORDS = 20;
const MAX_NODES = 8;

let nodes = 0;
let dumped = 0;
const seenVtables = {};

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

function dumpNode(node) {
    const record = { kind: 'node', n: nodes, at: node.toString() };
    try {
        record.vtable = where(node.readPointer());
        const vtable = node.readPointer();
        const entries = [];
        for (let i = 0; i < VTABLE_WORDS; i++) {
            entries.push(where(vtable.add(i * 8).readPointer()));
        }
        record.vtable_entries = entries;
    } catch (e) {
        record.vtable_error = String(e);
    }
    try {
        record.corner_idx = [node.add(0xB8).readU32(), node.add(0xC0).readU32(),
                             node.add(0xC8).readU32(), node.add(0xD0).readU32()];
        record.mid_idx = node.add(0xD8).readU32();
        record.params = [node.add(0x18).readDouble(), node.add(0x20).readDouble(),
                         node.add(0x28).readDouble(), node.add(0x30).readDouble()];
        record.tail = [node.add(0xE8).readU64().toString(), node.add(0xF0).readU8()];
    } catch (e) {
        record.field_error = String(e);
    }
    send(record);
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

    for (const point of [{ rva: RESET_RVA, tag: 'first' }, { rva: NEXT_RVA, tag: 'next' }]) {
        try {
            Interceptor.attach(module.base.add(point.rva), {
                onLeave(retval) {
                    if (retval.isNull() || retval.toUInt32() === 0xffffffff) {
                        return;
                    }
                    nodes++;
                    if (dumped >= MAX_NODES) {
                        return;
                    }
                    // Only the first distinct class is interesting; the class is static.
                    let key = null;
                    try {
                        key = retval.readPointer().toString();
                    } catch (e) {
                        return;
                    }
                    if (seenVtables[key]) {
                        return;
                    }
                    seenVtables[key] = 1;
                    dumped++;
                    dumpNode(retval);
                },
            });
            send({ kind: 'hooked', tag: point.tag, at: where(module.base.add(point.rva)) });
        } catch (e) {
            send({ kind: 'skip', tag: point.tag, error: String(e) });
        }
    }
    setInterval(function () { send({ kind: 'counts', nodes: nodes, dumped: dumped }); }, 4000);
}

attachModule('moi_lib.dll');
send({ kind: 'ready' });
