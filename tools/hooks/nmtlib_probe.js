/*
 * Log the arguments of a handful of NMTLib functions while MoI tessellates.
 *
 * The static route has run out on the one number the port needs -- the base
 * column count n.  Sections 126-179 proved it is not in the mesh request and that
 * every tree branch can only emit parameter 2^-m, so the remaining question is
 * which argument of the block subdivision carries it.  That is an observation,
 * not an inference: attach here, export once, read the log.
 *
 * Addresses are RVAs into NMTLib.dll; the base is resolved at run time, so the
 * same script works after an ASLR reboot.  Nothing is written to the target.
 *
 * NMTLib.dll is loaded by the time MoI's window appears but not necessarily when
 * a spawn-and-attach script loads, so the module is polled for rather than
 * assumed.  Verified here: base 0x7ff9bb010000, size 0x72e000, 2026-12-07.
 *
 * Attach points, in the order the tessellator reaches them:
 *   0x051d820  IwTessSrfCache::BuildTree        (once per face, root extent)
 *   0x049d140  IwSurfaceCache::SubdivideToTolerances
 *   0x049b67c  IwSurfaceCache::SubdivideByBlock (the n candidate)
 *   0x046f11c  IwSurface::FindTessellationSplits (u and v, twice per block)
 */
'use strict';

const MODULE = 'NMTLib.dll';
const POINTS = [
    { rva: 0x051d820, tag: 'BuildTree' },
    { rva: 0x049d140, tag: 'SubdivideToTolerances' },
    { rva: 0x049b67c, tag: 'SubdivideByBlock' },
    { rva: 0x046f11c, tag: 'FindTessellationSplits' },
];

const REGS = ['rcx', 'rdx', 'r8', 'r9'];
const PEEK_OFFSETS = [0x20, 0x28, 0x30, 0x38, 0x40, 0x48];

function hook(mod) {
    for (const point of POINTS) {
        const addr = mod.base.add(point.rva);
        try {
            Interceptor.attach(addr, {
                onEnter(args) {
                    const rec = { kind: 'call', tag: point.tag, at: addr.toString(), regs: {}, peek: {} };
                    for (const name of REGS) {
                        try { rec.regs[name] = this.context[name].toString(); }
                        catch (e) { rec.regs[name] = '?'; }
                    }
                    // The object in rcx is the one whose extent records live at
                    // +0x28..+0x40 (sections 134, 153); reading it is harmless if
                    // the guess is wrong because the read is guarded.
                    const obj = this.context.rcx;
                    for (const off of PEEK_OFFSETS) {
                        try { rec.peek[off] = obj.add(off).readDouble(); }
                        catch (e) { rec.peek[off] = null; }
                    }
                    send(rec);
                },
            });
            send({ kind: 'hooked', tag: point.tag, rva: '0x' + point.rva.toString(16), at: addr.toString() });
        } catch (e) {
            send({ kind: 'error', tag: point.tag, rva: '0x' + point.rva.toString(16), error: String(e) });
        }
    }
    send({ kind: 'ready' });
}

function start() {
    const mod = Process.findModuleByName(MODULE);
    if (mod) {
        send({ kind: 'module', name: MODULE, base: mod.base.toString(), size: mod.size });
        hook(mod);
        return;
    }
    let tries = 0;
    const timer = setInterval(function () {
        const found = Process.findModuleByName(MODULE);
        if (found) {
            clearInterval(timer);
            send({ kind: 'module', name: MODULE, base: found.base.toString(), size: found.size });
            hook(found);
        } else if (++tries > 900) {
            clearInterval(timer);
            send({ kind: 'error', error: MODULE + ' never loaded' });
        }
    }, 100);
}

start();
