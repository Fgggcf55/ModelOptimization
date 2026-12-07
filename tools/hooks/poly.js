/*
 * The OBJ export is inside NMTLib after all: IwWavefrontOBJOutput.
 *
 * hw_nmtlib_core's import list was the lead -- IwPolyLoop::AddEdge,
 * FinishEdgeLoop, IwPolygonOutputCallback::OutputMesh, IwPolyBrep::OutputBrepMesh
 * -- and a name search turned up the writer class itself:
 *
 *   IwWavefrontOBJOutput::{CompletedPolygonOutput, OutputMesh, OutputObjectName,
 *                          OutputUseMtl, WriteMaterialLib, AddMltLib}
 *   IwPolygonOutputCallback::{OutputPolygon, OutputMesh, OutputFaceWireframe,
 *                             SetCurrentFace, GetPolygonsOutputCount, ...}
 *
 * Earlier rounds hooked IwTess and never these, which is why no per-polygon
 * function showed up.  This records, for each of them, the call count and the
 * distinct callers -- a count near 481 on OutputPolygon means the polygon stream
 * is found, and its caller is the producer the whole investigation is after.
 */
'use strict';

const POINTS = [
    { rva: 0x7b6f0, tag: 'PolyLoopCtor' },
    { rva: 0x38463c, tag: 'FinishEdgeLoop' },
    { rva: 0x39bebc, tag: 'PolyBrepOutputBrepMesh' },
    { rva: 0x2d4cb8, tag: 'BaseOutputMesh' },
    { rva: 0x2d5730, tag: 'OutputPolygon' },
    { rva: 0x38463c, tag: 'FinishEdgeLoop2' },
];

const PER_TAG = 20;

const counts = {};
const edges = {};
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

function hook(mod, rva, tag) {
    const addr = mod.base.add(rva);
    Interceptor.attach(addr, {
        onEnter() {
            counts[tag] = (counts[tag] || 0) + 1;
            const caller = this.returnAddress;
            if (!caller) {
                return;
            }
            const at = where(caller);
            const key = tag + '|' + at;
            if (sent[key]) {
                return;
            }
            sent[key] = 1;
            const table = (edges[tag] = edges[tag] || {});
            table[at] = (table[at] || 0) + 1;
            if (Object.keys(table).length <= PER_TAG) {
                send({ kind: 'edge', tag: tag, caller: at, at: caller.toString() });
            }
        },
    });
    send({ kind: 'hooked', tag: tag, rva: '0x' + rva.toString(16), at: addr.toString() });
}

function start() {
    const mod = Process.findModuleByName('NMTLib.dll');
    if (!mod) {
        let tries = 0;
        const timer = setInterval(function () {
            const found = Process.findModuleByName('NMTLib.dll');
            if (found) {
                clearInterval(timer);
                start(found);
            } else if (++tries > 900) {
                clearInterval(timer);
                send({ kind: 'error', error: 'NMTLib never loaded' });
            }
        }, 100);
        return;
    }
    for (const point of POINTS) {
        hook(mod, point.rva, point.tag);
    }
    setInterval(function () { send({ kind: 'counts', counts: counts, edges: edges }); }, 2500);
    send({ kind: 'ready' });
}

start();

