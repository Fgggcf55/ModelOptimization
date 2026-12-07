/*
 * Census of NMTLib calls, but only on the threads that actually tessellate.
 *
 * Following every thread deadlocked the export: MoI's UI thread has to answer the
 * mesh-options dialog that `fileExport` pops, and a stalked Qt thread never got
 * there, so the run sat for ten minutes with 21 s of CPU and no .obj.
 *
 * So the census is armed, not started.  A cheap Interceptor on
 * IwSurfaceCache::SubdivideToTolerances fires on the first tree node; from that
 * point the *current* thread is followed, and only that one.  The dialog has
 * already been answered by then, and the UI thread is never touched.
 *
 * Counts are cumulative and flushed every 1.5 s, so the tail of the export (where
 * the polygons must be emitted) is still in the last record.
 */
'use strict';

const MODULE = 'NMTLib.dll';
const TRIGGER_RVA = 0x49d140;   // IwSurfaceCache::SubdivideToTolerances
const FLUSH_MS = 1500;

let base = 0;
let lo = 0;
let hi = 0;
const totals = {};
const followed = {};

function merge(summary) {
    for (const key in summary) {
        const target = parseInt(key, key.indexOf('0x') === 0 ? 16 : 10);
        if (!target || target < lo || target >= hi) {
            continue;
        }
        const rva = target - lo;
        totals[rva] = (totals[rva] || 0) + summary[key];
    }
}

function flush() {
    send({ kind: 'summary', base: '0x' + base.toString(16), totals: totals,
           followed: Object.keys(followed).length });
}

function arm(mod) {
    base = parseInt(mod.base.toString(), 16);
    lo = base;
    hi = base + mod.size;
    const trigger = mod.base.add(TRIGGER_RVA);
    Interceptor.attach(trigger, {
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
    setInterval(flush, FLUSH_MS);
    send({ kind: 'armed', base: '0x' + base.toString(16), size: mod.size });
}

function start() {
    const mod = Process.findModuleByName(MODULE);
    if (mod) {
        arm(mod);
        return;
    }
    let tries = 0;
    const timer = setInterval(function () {
        const found = Process.findModuleByName(MODULE);
        if (found) {
            clearInterval(timer);
            arm(found);
        } else if (++tries > 900) {
            clearInterval(timer);
            send({ kind: 'error', error: MODULE + ' never loaded' });
        }
    }, 100);
}

start();
