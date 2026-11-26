"""Rebuild the pinned, bundled index-only simplifier. No network is used.

Linux: python build.py linux
Windows cross build: python build.py windows --zig /path/to/zig
If --zig is omitted, `python -m ziglang c++` is used (ziglang 0.17.1).
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('target', choices=['linux', 'windows'])
    parser.add_argument('--zig')
    args = parser.parse_args()
    output = PROJECT/'app/forgebridge/native'
    output.mkdir(parents=True, exist_ok=True)
    sources = [str(ROOT/'src'/name) for name in ('simplifier.cpp', 'allocator.cpp')]
    common = ['-O2', '-DNDEBUG', '-std=c++11', '-shared']
    if args.target == 'linux':
        destination = output/'libmeshoptimizer.so'
        command = ['g++', *common, '-fPIC', *sources, '-o', str(destination)]
    else:
        destination = output/'meshoptimizer.dll'
        compiler = [args.zig, 'c++'] if args.zig else [sys.executable, '-m', 'ziglang', 'c++']
        command = [*compiler, '-target', 'x86_64-windows-gnu', *common,
                   '-DMESHOPTIMIZER_API=__declspec(dllexport)', *sources, '-o', str(destination)]
    subprocess.run(command, check=True)
    raw = destination.read_bytes()
    expected = b'\x7fELF' if args.target == 'linux' else b'MZ'
    if not raw.startswith(expected):
        raise RuntimeError('Compiler output is not the expected dynamic library format')
    record = {'target': args.target, 'command': command,
              'binary': destination.name, 'sha256': hashlib.sha256(raw).hexdigest(),
              'sources': {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in sorted((ROOT/'src').glob('*'))},
              'source_tag': 'v1.3', 'windows_execution_verified': False}
    (ROOT/('build-'+args.target+'.json')).write_text(json.dumps(record, indent=2)+'\n')
    print(json.dumps(record, indent=2))


if __name__ == '__main__': main()
