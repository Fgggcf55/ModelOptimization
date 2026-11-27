"""Scratch: render one part at 100% retention with a wiring mode."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'app'))

import fblib as fb
from render_results import draw_result
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFont

source = Path(sys.argv[1])
mode = sys.argv[2] if len(sys.argv) > 2 else 'ngons'
ratio = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
out = Path(sys.argv[4]) if len(sys.argv) > 4 else HERE / 'shots' / 'ab.png'

root, home = fb.fresh_run(f'ab-{source.stem}-{mode}')
loaded = fb.stage('load', source, root / 'draft', home=home)
leaves = [str(r['id']) for r in loaded['tree'] if r['cad_faces'] > 0]
saved = fb.stage('commit', loaded['project'], root / 'work.glb', '--work', root / 'cache',
                 request={'revision': loaded['revision'],
                          'edits': {leaf: {'ratio': ratio, 'mode': mode} for leaf in leaves},
                          'output_format': 'FBX'},
                 request_path=root / 'req.json', home=home)
paths = {}
for fmt, name in (('GLB', 'out.glb'), ('FBX', 'out.fbx')):
    result = fb.stage('export', saved['project'], root / name, '--work', root / 'cache',
                      request={'revision': saved['revision'], 'output_format': fmt},
                      request_path=root / 'req.json', home=home)
    paths[fmt] = root / name
    if fmt == 'FBX':
        counts = result['file_counts']

app = QApplication.instance() or QApplication([])
app.setFont(QFont('Microsoft YaHei UI', 10))
subtitle = (f"引擎三角面 {counts['engine_triangles']:,} · 可编辑面 {counts['polygons']:,}"
            f"（四边 {counts['quads']:,} / 三边 {counts['triangles']:,} / 多边 {counts['ngons']:,}）")
draw_result(paths['GLB'], paths['FBX'], out,
            f"{source.stem} · {mode} · 保留 {ratio:.0%}", subtitle, yaw=-0.75, pitch=0.95)
print('rendered', out, '|', subtitle)
