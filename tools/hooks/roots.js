/*
 * The root extent each time a surface cache builds its tree.
 *
 * Round 11 grouped the captured nodes and found the roots sitting at u [0, 0.5] and
 * u [0.5, 1] -- halves of a domain -- which cannot be a face's own bounds.  But those
 * came from SubdivideToTolerances calls, which run on children.  The tree's real root
 * is the node handed to IwSurfaceCache::BuildTree, so this reads it at entry.
 *
 * The uv extent is one pointer from the node: node+0x58 is a gw_surface and its
 * +0x28/+0x30/+0x38/+0x40 is (u_lo, v_lo, u_hi, v_hi), the same chain round 1 used.
 * Both argument registers are reported because the signature is
 * BuildTree(this, IwTree *, IwTreeNode *) and guessing wrong costs a run.
 */
'use strict';

const RVA = 0x4976ec;   // IwSurfaceCache::BuildTree
const MAX = 80;

let seen = 0;

function where(address) {
    try {
        const mod = Process.findModuleByAddress(address);
        return mod ? mod.name + '+0x' + address.sub(mod.base).toString(16) : address.toString();
    } catch (e) {
        return address.toString();
    }
}

function uvOf(node) {
    try {
        const holder = node.add(0x58).readPointer();
        if (!holder || !Process.findRangeByAddress(holder)) {
            return null;
        }
        const range = Process.findRangeByAddress(holder);
        if (!range || range.protection.indexOf('r') !== 0) {
            return null;
        }
        return [holder.add(0x28).readDouble(), holder.add(0x30).readDouble(),
                holder.add(0x38).readDouble(), holder.add(0x40).readDouble()];
    } catch (e) {
        return null;
    }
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
    Interceptor.attach(mod.base.add(RVA), {
        onEnter() {
            // The gw_surface does not exist yet at entry, so keep the node and
            // read it once the build has run.
            this.node_ = this.context.r8;
        },
        onLeave() {
            if (seen >= MAX) {
                return;
            }
            seen++;
            send({
                kind: 'root', n: seen,
                caller: where(this.returnAddress),
                rdx: uvOf(this.context.rdx),
                r8: uvOf(this.node_),
            });
        },
    });
    send({ kind: 'armed', at: mod.base.add(RVA).toString() });
}

start();

