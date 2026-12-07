/*
 * Count every call MoI makes into NMTLib while it exports.
 *
 * Guessing which function emits polygons has now cost three captures: the block
 * branch, IwTess's phases, TessellateIntoTriangles, TessellateWithQuads and the
 * triangulators are all provably not on the path, and what is left in the log is
 * IwSurfaceCache's tree -- which has 3,131 nodes against 481 polygons, so it is
 * not the cell layout either.  Instead of a fourth guess, follow every thread and
 * let Stalker report the call targets in aggregate; the emitter must be in the
 * list with a count near the polygon count.
 *
 * Only targets inside NMTLib are kept, which keeps the payload small enough to
 * send repeatedly, and onCallSummary costs far less than a per-call hook.
 */
'use strict';

const MODULE = 'NMTLib.dll';
const FLUSH_MS = 3000;

let base = null;
let lo = 0;
let hi = 0;
const totals = {};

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
    send({ kind: 'summary', base: base === null ? null : '0x' + base.toString(16), totals: totals });
}

function start() {
    const mod = Process.findModuleByName(MODULE);
    if (!mod) {
        // The agent is loaded before the target is resumed, so NMTLib does not
        // exist yet -- the same reason the hook script polls.
        let tries = 0;
        const timer = setInterval(function () {
            const found = Process.findModuleByName(MODULE);
            if (found) {
                clearInterval(timer);
                begin(found);
            } else if (++tries > 900) {
                clearInterval(timer);
                send({ kind: 'error', error: MODULE + ' never loaded' });
            }
        }, 100);
        return;
    }
    begin(mod);
}

function begin(mod) {
    base = parseInt(mod.base.toString(), 16);
    lo = base;
    hi = base + mod.size;
    const threads = Process.enumerateThreads();
    let followed = 0;
    for (const thread of threads) {
        try {
            Stalker.follow(thread.id, { events: { call: true }, onCallSummary: merge });
            followed++;
        } catch (e) {
            /* a thread that exits mid-follow is not an error worth aborting for */
        }
    }
    setInterval(flush, FLUSH_MS);
    send({ kind: 'following', threads: followed, base: '0x' + base.toString(16), size: mod.size });
}

start();
