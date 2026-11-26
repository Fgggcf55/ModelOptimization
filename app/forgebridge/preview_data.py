"""Compatibility entry point for full GLB preview copies.

The former topology-changing NPZ preview has been retired. The optional legacy
limit argument is ignored; complete geometry is always retained.
"""
from pathlib import Path
import shutil


def build(scene, summary, path, limit=None):
    target = Path(path)
    if target.suffix.lower() != '.glb':
        raise ValueError('减面 NPZ 预览已停用；请将完整预览保存为 .glb。')
    target.parent.mkdir(parents=True, exist_ok=True)
    if scene.path.resolve() != target.resolve():
        shutil.copyfile(scene.path, target)
    return str(target.resolve())
