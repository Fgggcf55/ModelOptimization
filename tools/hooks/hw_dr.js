/*
 * Hardware breakpoints (DR0-DR3) for the OBJ write chain.
 *
 * Why hardware breakpoints: three software routes to the caller above the CRT write
 * chain all failed.
 *   * this.returnAddress on ucrtbase+0x1BF86 reads argument values;
 *   * the raw stack top there reads 0 (twelve identical samples);
 *   * MemoryAccessMonitor on the WriteFile buffer sees nothing, because each 4096
 *     byte chunk is a fresh allocation.
 * The disassembly explains the first two: 0x1BECD, 0x1BF60 and 0x1BF86 are *chained
 * fragments* of one stdio function (0x1BEA0: push rsi; sub rsp,0x20; ... jmp 0x1BECD;
 * ... add rsp,0x20; pop rsi; ret), so nothing is pushed at a fragment entry and [rsp]
 * belongs to the outer frame.  A debug exception is raised by the CPU at the
 * instruction boundary with the real CONTEXT, before the instruction runs, so a trap
 * on a *real* entry (one that starts with a normal prologue and is reached by `call`)
 * has the genuine return address at [rsp].
 *
 * Mechanism: AddVectoredExceptionHandler + SetThreadContext on the current thread.
 * Frida has no DR API, so the CONTEXT is built by hand:
 *   ContextFlags 0x30 (0x00100010 = CONTEXT_AMD64|CONTEXT_DEBUG_REGISTERS),
 *   Dr0 0x48, Dr1 0x50, Dr2 0x58, Dr3 0x60, Dr6 0x68, Dr7 0x70,
 *   Rsp 0x98, Rip 0xF8 (x64 CONTEXT, 1232 bytes).
 *
 * Two modes:
 *   watch - no VEH, no DR: log every WriteFile (count, length, handle, resolved path,
 *           first 16 bytes).  Used to learn which write number starts the OBJ text.
 *   dr    - install the VEH lazily at the first arming (installing it at spawn time
 *           stopped the export from happening at all) and trap on the configured
 *           slots from WriteFile #start_at onward.  A trap clears only its own slot,
 *           so the remaining slots of the same call chain are still sampled.
 */
'use strict';

const CONFIG = Object.assign({
    mode: 'watch',
    exec: [],                  // [{module, rva, tag}]
    write: [],                 // [{module, rva, len, tag}]
    start_at: 1,               // first WriteFile number that arms
    stop_after: 0,             // 0 = never stop arming
    stack_words: 18,
    max_traps: 400,
    gate_on_obj_text: false,   // safe only in watch mode; true reads the buffer in dr too
}, (typeof __HW_CONFIG__ === 'undefined' ? {} : __HW_CONFIG__));

const CONTEXT_SIZE = 1232;
const OFF = { flags: 0x30, dr0: 0x48, dr6: 0x68, dr7: 0x70, rsp: 0x98, rip: 0xF8 };
const CONTEXT_DEBUG_REGISTERS = 0x00100010;
const THREAD_GET_SET = 0x0008 | 0x0010;
const EXCEPTION_SINGLE_STEP = 0x80000004;
const MAX_PATH = 520;

const k32 = Process.findModuleByName('kernel32.dll');
const OpenThread = new NativeFunction(k32.getExportByName('OpenThread'), 'pointer', ['uint', 'int', 'uint']);
const GetThreadContext = new NativeFunction(k32.getExportByName('GetThreadContext'), 'int', ['pointer', 'pointer']);
const SetThreadContext = new NativeFunction(k32.getExportByName('SetThreadContext'), 'int', ['pointer', 'pointer']);
const GetCurrentThreadId = new NativeFunction(k32.getExportByName('GetCurrentThreadId'), 'uint', []);
const AddVEH = new NativeFunction(k32.getExportByName('AddVectoredExceptionHandler'), 'pointer', ['uint', 'pointer']);
const GetFinalPathNameByHandleW = new NativeFunction(
    k32.getExportByName('GetFinalPathNameByHandleW'), 'uint', ['pointer', 'pointer', 'uint', 'uint']);

const ctx = Memory.alloc(CONTEXT_SIZE);
ctx.writeByteArray(new Uint8Array(CONTEXT_SIZE));
const pathBuf = Memory.alloc(MAX_PATH * 2);

let slots = [];
let vehCallback = null;
let vehHandle = null;
let armCount = 0;
let trapCount = 0;
let trapByTag = {};
let writeCount = 0;
let handles = {};
let threadHandles = {};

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

function codeLike(address) {
    try {
        const module = Process.findModuleByAddress(address);
        if (!module) {
            return false;
        }
        return module.base <= address && address < module.base.add(module.size);
    } catch (e) {
        return false;
    }
}

function handleForThisThread() {
    const tid = GetCurrentThreadId();
    let handle = threadHandles[tid];
    if (!handle) {
        handle = OpenThread(THREAD_GET_SET, 0, tid);
        threadHandles[tid] = handle;
    }
    return handle;
}

function pathOf(handle) {
    const key = handle.toString();
    if (Object.prototype.hasOwnProperty.call(handles, key)) {
        return handles[key];
    }
    let name = null;
    try {
        const n = GetFinalPathNameByHandleW(handle, pathBuf, MAX_PATH, 0);
        if (n > 0 && n < MAX_PATH) {
            name = pathBuf.readUtf16String();
        }
    } catch (e) {
        name = null;
    }
    handles[key] = name;
    return name;
}

function buildDr7() {
    let dr7 = 0;
    for (let i = 0; i < slots.length && i < 4; i++) {
        const slot = slots[i];
        if (!slot.armed) {
            continue;
        }
        dr7 |= (1 << (2 * i));
        if (slot.kind === 'write') {
            const lenCode = { 1: 0, 2: 1, 4: 3, 8: 2 }[slot.len] || 2;
            dr7 |= (1 << (16 + 4 * i)) | (lenCode << (18 + 4 * i));
        }
    }
    return dr7;
}

function installVeh() {
    if (!vehHandle && vehCallback) {
        vehHandle = AddVEH(1, vehCallback);
        send({ kind: 'veh', at: vehHandle.toString() });
    }
}

function armAll(reason) {
    if (CONFIG.mode === 'dr') {
        installVeh();
    }
    const handle = handleForThisThread();
    if (!handle) {
        send({ kind: 'error', error: 'OpenThread failed' });
        return;
    }
    ctx.add(OFF.flags).writeU32(CONTEXT_DEBUG_REGISTERS);
    if (!GetThreadContext(handle, ctx)) {
        send({ kind: 'error', error: 'GetThreadContext failed' });
        return;
    }
    for (let i = 0; i < slots.length && i < 4; i++) {
        ctx.add(OFF.dr0 + i * 8).writePointer(slots[i].addr);
        slots[i].armed = true;
    }
    ctx.add(OFF.dr6).writePointer(ptr(0));
    ctx.add(OFF.dr7).writePointer(ptr(buildDr7()));
    if (!SetThreadContext(handle, ctx)) {
        send({ kind: 'error', error: 'SetThreadContext failed' });
        return;
    }
    armCount++;
    if (armCount <= 2) {
        send({ kind: 'armed', n: armCount, reason: reason, dr7: buildDr7(),
               slots: slots.map(function (s) { return s.tag + '@' + where(s.addr); }) });
    }
}

function disarmAll(context) {
    for (let i = 0; i < slots.length; i++) {
        slots[i].armed = false;
    }
    if (context) {
        context.add(OFF.dr6).writePointer(ptr(0));
        context.add(OFF.dr7).writePointer(ptr(0));
    }
}

function onException(info) {
    let context = null;
    try {
        const record = info.readPointer();
        const code = record.readU32();
        if (code !== EXCEPTION_SINGLE_STEP) {
            return 0;                          // EXCEPTION_CONTINUE_SEARCH
        }
        context = info.add(Process.pointerSize).readPointer();
        const rip = context.add(OFF.rip).readPointer();
        const rsp = context.add(OFF.rsp).readPointer();
        const dr6 = context.add(OFF.dr6).readPointer().toUInt32();

        let fired = -1;
        for (let i = 0; i < slots.length && i < 4; i++) {
            if (slots[i].armed && slots[i].addr.equals(rip)) {
                fired = i;                     // exec breakpoint: RIP == the address
                break;
            }
        }
        if (fired < 0) {
            for (let i = 0; i < 4; i++) {
                if (dr6 & (1 << i)) {
                    fired = i;
                    break;
                }
            }
        }
        trapCount++;
        const tag = (fired >= 0 && slots[fired]) ? slots[fired].tag : null;
        if (tag) {
            trapByTag[tag] = (trapByTag[tag] || 0) + 1;
        }
        const words = [];
        for (let i = 0; i < CONFIG.stack_words; i++) {
            try {
                const value = rsp.add(i * Process.pointerSize).readPointer();
                words.push({ i: i, at: where(value), code: codeLike(value) });
            } catch (e) {
                break;
            }
        }
        if (trapCount <= CONFIG.max_traps) {
            send({ kind: 'trap', n: trapCount, slot: fired, tag: tag,
                   rip: where(rip), rsp: rsp.toString(),
                   caller: words.length ? words[0].at : null, stack: words });
        }
        if (fired < 0 || fired >= slots.length) {
            // Not one of ours: leave nothing armed so the process cannot loop on it.
            disarmAll(context);
            return -1;
        }
        // Clear only this slot: the rest of the same call chain is still sampled.
        slots[fired].armed = false;
        context.add(OFF.dr6).writePointer(ptr(0));
        context.add(OFF.dr7).writePointer(ptr(buildDr7()));
        return -1;                             // EXCEPTION_CONTINUE_EXECUTION
    } catch (e) {
        try {
            disarmAll(context);
        } catch (e2) { /* the context may be unreadable */ }
        send({ kind: 'veh-error', error: String(e) });
        return -1;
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
    // The handler is not installed here on purpose: installing it at spawn time made
    // the export never happen (two runs, zero writes).  armAll() installs it, which
    // narrows the exposure window to the OBJ write burst.
    vehCallback = new NativeCallback(onException, 'int', ['pointer']);
    for (const point of CONFIG.exec) {
        const module = Process.findModuleByName(point.module);
        if (!module) {
            send({ kind: 'skip', tag: point.tag, error: point.module + ' not loaded' });
            continue;
        }
        slots.push({ addr: module.base.add(point.rva), kind: 'exec', len: 1,
                     tag: point.tag, armed: false });
    }
    for (const point of CONFIG.write) {
        const module = Process.findModuleByName(point.module);
        if (!module) {
            continue;
        }
        slots.push({ addr: module.base.add(point.rva), kind: 'write',
                     len: point.len || 8, tag: point.tag, armed: false });
    }

    const writeFile = k32.getExportByName('WriteFile');
    Interceptor.attach(writeFile, {
        onEnter(args) {
            writeCount++;
            const length = args[2].toInt32();
            if (CONFIG.mode === 'watch' || CONFIG.gate_on_obj_text) {
                const text = head(args[1], length);
                if (CONFIG.mode === 'watch') {
                    if (writeCount <= 60) {
                        send({ kind: 'write', n: writeCount, length: length,
                               head: text, path: pathOf(args[0]) });
                    }
                    return;
                }
                if (!text || !/^(mtllib|v |v\t|f |o |g )/.test(text)) {
                    return;
                }
            }
            if (writeCount < CONFIG.start_at) {
                return;
            }
            if (CONFIG.stop_after && writeCount > CONFIG.stop_after) {
                return;
            }
            armAll('WriteFile#' + writeCount);
        },
    });
    send({ kind: 'ready', mode: CONFIG.mode, slots: slots.length });
}

start();
