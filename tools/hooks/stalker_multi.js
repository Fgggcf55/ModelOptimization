/*
 * Census of NMTLib calls, but only on the threads that actually tessellate, and
 * over three modules at once.
 *
 * Following every thread deadlocked the export: MoI's UI thread has to answer the
 * mesh-options dialog that `fileExport` pops, and a stalked Qt thread never got
 * there (ten minutes, 21 s of CPU, no .obj).
 *
 * So the census is armed, not started.  A cheap Interceptor on
 * IwSurfaceCache::SubdivideToTolerances picks out the tessellation thread on its
 * first tree node -- the dialog has been answered by then -- and only that thread
 * is followed.
 *
 * The first census over NMTLib alone found no polygon emitter: 7.2M calls, all
 * B-spline evaluation, classification solvers and IwSurfaceCache's tree.  So the
 * range covers hw_nmtlib_core.dll (the receptacle that drives the export) and
 * moi_lib.dll (MoI's own layer) as well, and the totals are keyed
 * "module:rva" so one run answers all three.
 */
'use strict';

const FOLLOW_MODULE = 'NMTLib.dll';       // only used to find the worker thread
const TRIGGER_RVA = 0x49d140;             // IwSurfaceCache::SubdivideToTolerances
const CENSUS = ['hw_nmtlib_core.dll'];
const FLUSH_MS = 1500;

const ranges = [];
const totals = {};
const followed = {};

function merge(summary) {
    for (const key in summary) {
        const target = parseInt(key, key.indexOf('0x') === 0 ? 16 : 10);
        if (!target) {
            continue;
        }
        for (let i = 0; i < ranges.length; i++) {
            const r = ranges[i];
            if (target >= r.lo && target < r.hi) {
                const name = r.name + ':' + (target - r.lo).toString(16);
                totals[name] = (totals[name] || 0) + summary[key];
                break;
            }
        }
    }
}

function flush() {
    send({ kind: 'summary', totals: totals, modules: ranges.length,
           followed: Object.keys(followed).length });
}

function arm(mod) {
    for (const name of CENSUS) {
        const found = Process.findModuleByName(name);
        if (!found) {
            send({ kind: 'note', note: name + ' not loaded at arm time' });
            continue;
        }
        const lo = parseInt(found.base.toString(), 16);
        ranges.push({ name: name, lo: lo, hi: lo + found.size });
        send({ kind: 'range', name: name, base: '0x' + lo.toString(16), size: found.size });
    }
    Interceptor.attach(mod.base.add(TRIGGER_RVA), {
        onEnter() {
            const tid = Process.getCurrentThreadId();
            if (followed[tid]) {
                return;
            }
            try {
                Stalker.follow(tid, { events: { call: true }, onCallSummary: merge });
                followed[tid] = 1;
                send({ kind: 'following', thread: tid, threads: Object.keys(followed).length });
            } catch (e) {
                /* a thread that exits mid-follow is not worth aborting for */
            }
        },
    });
    // hw_nmtlib_core.dll is loaded on demand, so a range taken at arm time misses
    // it entirely.  Re-check until every censused module is present.
    setInterval(function () {
        for (const name of CENSUS) {
            if (ranges.some(function (r) { return r.name === name; })) {
                continue;
            }
            const found = Process.findModuleByName(name);
            if (found) {
                const start = parseInt(found.base.toString(), 16);
                ranges.push({ name: name, lo: start, hi: start + found.size });
                send({ kind: 'range', name: name, base: '0x' + start.toString(16), size: found.size, late: true });
            }
        }
    }, 200);    setInterval(flush, FLUSH_MS);
    send({ kind: 'armed', ranges: ranges.length });
}

function start() {
    const mod = Process.findModuleByName(FOLLOW_MODULE);
    if (mod) {
        arm(mod);
        return;
    }
    let tries = 0;
    const timer = setInterval(function () {
        const found = Process.findModuleByName(FOLLOW_MODULE);
        if (found) {
            clearInterval(timer);
            arm(found);
        } else if (++tries > 900) {
            clearInterval(timer);
            send({ kind: 'error', error: FOLLOW_MODULE + ' never loaded' });
        }
    }, 100);
}

start();

