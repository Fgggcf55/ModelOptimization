"""Pinned meshoptimizer v1.3 index-only simplification, via bundled native ABI.

Positions and normals are never modified or reconstructed. The return values
index the supplied arrays; the caller retains component and material identity.
The reported relative error is meshoptimizer's metric, not a CAD certificate.
"""
import ctypes
import functools
import math
import os
from pathlib import Path

import numpy as np


@functools.lru_cache(maxsize=1)
def _library():
    name = 'meshoptimizer.dll' if os.name == 'nt' else 'libmeshoptimizer.so'
    lib = ctypes.CDLL(str(Path(__file__).with_name('native') / name))
    uintp = ctypes.POINTER(ctypes.c_uint)
    floatp = ctypes.POINTER(ctypes.c_float)
    function = lib.meshopt_simplifyWithAttributes
    function.argtypes = [uintp, uintp, ctypes.c_size_t, floatp, ctypes.c_size_t,
                         ctypes.c_size_t, floatp, ctypes.c_size_t, floatp,
                         ctypes.c_size_t, ctypes.POINTER(ctypes.c_ubyte),
                         ctypes.c_size_t, ctypes.c_float, ctypes.c_uint, floatp]
    function.restype = ctypes.c_size_t
    return lib


def simplify_indices(positions, triangles, normals, target_count,
                     max_error=.001, lock_border=True, *, permissive=False,
                     normal_weight=.5, vertex_locks=None):
    """Return (uint32 triangles referencing input vertices, relative error).

    ``target_count`` counts triangles, not indices. A conservative normal
    weight of 0.5 retains shading shape; normal discontinuities are preserved
    by meshoptimizer's non-permissive topology rules. Open borders are locked
    by default. The engine may stop before the target due to error/topology.
    """
    positions = np.ascontiguousarray(positions, dtype=np.float32)
    raw = np.asarray(triangles)
    if positions.ndim != 2 or positions.shape[1] != 3 or not np.isfinite(positions).all():
        raise ValueError('positions must be a finite (N,3) array')
    if raw.ndim != 2 or raw.shape[1] != 3 or not np.issubdtype(raw.dtype, np.integer):
        raise ValueError('triangles must be an integer (M,3) array')
    if len(raw) and (raw.min() < 0 or raw.max() >= len(positions)):
        raise ValueError('triangle index is outside the supplied vertex array')
    if isinstance(target_count, bool) or int(target_count) != target_count or not 0 <= target_count <= len(raw):
        raise ValueError('target_count must be an integer in [0, triangle count]')
    if not math.isfinite(max_error) or not 0 <= max_error <= 1:
        raise ValueError('max_error must be finite and in [0,1]')
    if len(positions) >= 2**32:
        raise ValueError('uint32 vertex limit exceeded')
    tri = np.ascontiguousarray(raw, dtype=np.uint32)
    if target_count == len(tri) or len(tri) == 0:
        return tri.copy(), 0.
    floatp = ctypes.POINTER(ctypes.c_float)
    uintp = ctypes.POINTER(ctypes.c_uint)
    norm_ptr = None; weights_ptr = None; count = 0; stride = 0
    if normals is not None:
        normals = np.ascontiguousarray(normals, dtype=np.float32)
        if normals.shape != positions.shape or not np.isfinite(normals).all():
            raise ValueError('normals must match positions and be finite')
        weights = np.full(3, normal_weight, dtype=np.float32)
        norm_ptr = normals.ctypes.data_as(floatp)
        weights_ptr = weights.ctypes.data_as(floatp)
        count = 3; stride = 12
    lock_ptr = None
    if vertex_locks is not None:
        locks = np.ascontiguousarray(vertex_locks, dtype=np.uint8)
        if locks.shape != (len(positions),):
            raise ValueError('vertex lock count must match positions')
        lock_ptr = locks.ctypes.data_as(ctypes.POINTER(ctypes.c_ubyte))
    # meshoptimizer v1.3 public enum flags.
    flags = (1 if lock_border else 0) | (32 if permissive else 0)
    output = np.empty(tri.size, dtype=np.uint32)
    error = ctypes.c_float()
    size = _library().meshopt_simplifyWithAttributes(
        output.ctypes.data_as(uintp), tri.ctypes.data_as(uintp), tri.size,
        positions.ctypes.data_as(floatp), len(positions), 12,
        norm_ptr, stride, weights_ptr, count, lock_ptr, int(target_count)*3,
        float(max_error), flags, ctypes.byref(error))
    if size > tri.size or size % 3:
        raise RuntimeError('meshoptimizer returned an invalid index count')
    return output[:size].reshape(-1, 3).copy(), float(error.value)
