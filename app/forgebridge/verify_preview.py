"""Native desktop OpenGL preview evidence, using only bundled dependencies.

Run: python -m forgebridge.verify_preview model.glb --output preview-evidence
This checks rendering, not CAD surface accuracy or equivalence to the STEP.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import platform
import sys
import time
import numpy as np
from PySide6 import __version__ as pyside_version
from PySide6.QtCore import QObject, QTimer, qVersion
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from . import PRODUCT_NAME, __version__
from .preview import Preview
from .workspace_ui import apply_theme

ISO_PITCH = math.asin(1 / math.sqrt(3))
VIEWS = [
    ('z-positive', 0.0, 0.0), ('z-negative', math.pi, 0.0),
    ('x-positive', -math.pi/2, 0.0), ('x-negative', math.pi/2, 0.0),
    ('y-positive', 0.0, math.pi/2), ('y-negative', 0.0, -math.pi/2),
    ('isometric-positive', -math.pi/4, ISO_PITCH),
    ('isometric-negative', 3*math.pi/4, -ISO_PITCH),
]


def _utc():
    return datetime.now(timezone.utc).isoformat()


def _sha256(path):
    result = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024*1024), b''):
            result.update(chunk)
    return result.hexdigest()


def _pixel_check(image):
    rgba = image.convertToFormat(QImage.Format_RGBA8888)
    pixels = np.frombuffer(rgba.constBits(), dtype=np.uint8,
                           count=rgba.height()*rgba.bytesPerLine())
    pixels = pixels.reshape(rgba.height(), rgba.bytesPerLine())[:, :rgba.width()*4]
    pixels = pixels.reshape(rgba.height(), rgba.width(), 4)
    # Exact clear color from the viewport; allow dithering and framebuffer rounding.
    difference = np.abs(pixels[:, :, :3].astype(np.int16) - [17, 27, 40]).max(axis=2)
    foreground = int(np.count_nonzero((difference > 12) & (pixels[:, :, 3] > 0)))
    count = rgba.width() * rgba.height()
    background = int(np.count_nonzero(difference <= 4))
    return {'width': rgba.width(), 'height': rgba.height(),
            'foreground_pixels': foreground, 'background_pixels': background,
            'foreground_fraction': foreground / max(count, 1),
            'nonblank_pass': foreground >= max(16, count*0.00001) and background >= count*0.02}


class Verification(QObject):
    def __init__(self, app, arguments, report, output):
        super().__init__()
        self.app, self.arguments, self.report, self.output = app, arguments, report, output
        self.widget = None
        self.index = 0
        self.finished = False
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.poll)
        self.deadline = None
        self.previous_frame = 0

    def finish(self, error=None):
        if self.finished:
            return
        self.finished = True
        self.timer.stop()
        self.report['completed_utc'] = _utc()
        self.report['status'] = 'failed' if error else 'passed'
        self.report['exit_code'] = 1 if error else 0
        if error:
            self.report['error'] = str(error)
        if self.widget is not None:
            self.report['final_render_info'] = self.widget.render_info
            self.widget.close()
        try:
            path = self.output/'report.json'
            path.write_text(json.dumps(self.report, ensure_ascii=False, indent=2), encoding='utf-8')
            print(f"{PRODUCT_NAME} preview verification {self.report['status']}: {path}", flush=True)
        except Exception as exc:
            print(f'Unable to save verification report: {exc}', file=sys.stderr, flush=True)
            self.report['exit_code'] = 2
        if error:
            print(str(error), file=sys.stderr, flush=True)
        self.app.exit(self.report['exit_code'])

    def start(self):
        try:
            self.widget = Preview()
            self.widget.setWindowTitle(PRODUCT_NAME+' · 完整预览验收')
            self.widget.resize(self.arguments.width, self.arguments.height)
            self.report['geometry'] = self.widget.load(self.arguments.glb, polygon_mode=self.arguments.polygon_mode)
            self.widget.show()
            if self.widget.context_problem:
                self.finish('无法建立 OpenGL 预览上下文：' + self.widget.context_problem)
                return
            self.begin_view()
        except Exception as exc:
            self.finish(exc)

    def begin_view(self):
        if self.index >= len(VIEWS):
            self.finish()
            return
        self.name, yaw, pitch = VIEWS[self.index]
        self.previous_frame = self.widget.render_info.get('frame_index', 0)
        self.widget.set_view(yaw, pitch)
        self.widget.wire = self.arguments.wire
        self.widget.selection.clear()
        self.started = time.monotonic()
        self.deadline = self.started + self.arguments.timeout
        self.widget.update()
        self.timer.start()

    def poll(self):
        try:
            if time.monotonic() > self.deadline:
                raise RuntimeError(f'{self.name}: 等待完整帧超时（{self.arguments.timeout:g} 秒）。')
            info = self.widget.render_info
            if info.get('error') or self.widget.canvas.error:
                raise RuntimeError(info.get('error') or self.widget.canvas.error)
            if info.get('frame_index', 0) <= self.previous_frame:
                return
            if not self.widget.canvas.isValid():
                raise RuntimeError('绘制后 OpenGL 上下文无效。')
            if info.get('drawn_triangles') != self.widget.total or info.get('submitted_triangles') != self.widget.total:
                raise RuntimeError('预览提交三角形数量与完整光栅网格不一致。')
            if self.arguments.wire:
                expected_edges = sum(self.widget.geometry.geometries[i.geometry].edge_index_count // 2
                                     for i in self.widget.geometry.instances)
                if info.get('submitted_wire_segments') != expected_edges:
                    raise RuntimeError('预览提交线段数量与所选拓扑的多边形边界不一致。')
            self.timer.stop()
            image = self.widget.canvas.grabFramebuffer()
            if image.isNull():
                raise RuntimeError(f'{self.name}: framebuffer 截图为空。')
            if self.widget.render_info.get('error'):
                raise RuntimeError(self.widget.render_info['error'])
            screenshot = self.output/(self.name + '.png')
            if not image.save(str(screenshot), 'PNG'):
                raise RuntimeError('无法保存 framebuffer 截图：' + str(screenshot))
            context = self.widget.canvas.context()
            self.widget.canvas.makeCurrent()
            try:
                functions = context.functions()
                actual = context.format()
                gl_info = {'format_version': f'{actual.majorVersion()}.{actual.minorVersion()}',
                           'vendor': str(functions.glGetString(0x1F00)),
                           'renderer': str(functions.glGetString(0x1F01)),
                           'version_string': str(functions.glGetString(0x1F02)),
                           'depth_bits': int(functions.glGetIntegerv(0x0D56)),
                           'is_opengl_es': context.isOpenGLES()}
            finally:
                self.widget.canvas.doneCurrent()
            pixels = _pixel_check(image)
            record = {'name': self.name, 'yaw_radians': self.widget.nav.yaw,
                      'pitch_radians': self.widget.nav.pitch, 'projection': 'orthographic',
                      'distance': self.widget.nav.distance, 'wireframe': self.arguments.wire,
                      'center_m': self.widget.geometry.center.tolist(),
                      'radius_m': self.widget.geometry.radius,
                      'screenshot': str(screenshot), 'screenshot_sha256': _sha256(screenshot),
                      'frame_index': self.widget.render_info['frame_index'],
                      'drawn_triangles': self.widget.render_info['drawn_triangles'],
                      'submitted_triangles': self.widget.render_info['submitted_triangles'],
                      'submitted_wire_segments': self.widget.render_info['submitted_wire_segments'],
                      'elapsed_seconds': time.monotonic()-self.started,
                      'opengl': gl_info, 'pixels': pixels}
            self.report['views'].append(record)
            if gl_info['depth_bits'] <= 0:
                raise RuntimeError(f'{self.name}: framebuffer 没有深度缓冲。')
            if not pixels['nonblank_pass']:
                raise RuntimeError(f'{self.name}: 截图为空白或背景异常。平面模型的侧视图也可能触发此检查，请人工核对截图。')
            self.index += 1
            QTimer.singleShot(0, self.begin_view)
        except Exception as exc:
            self.finish(exc)


def main():
    parser = argparse.ArgumentParser(description='完整 GLB 预览的原生 OpenGL 与八视角截图验收（不是 STEP 几何精度认证）')
    parser.add_argument('glb', type=Path)
    parser.add_argument('--output', type=Path, help='新建证据目录；不会覆盖已有 report.json')
    parser.add_argument('--timeout', type=float, default=30, help='每个视角等待完整帧的秒数')
    parser.add_argument('--wire', action='store_true', help='采集带深度遮挡的完整多边形边界线框')
    from .topology import MODES
    parser.add_argument('--polygon-mode', choices=MODES, default='triangles',
                        help='从 GLB 基础网格预览 FBX 面类型，包括混合面和多边面')
    parser.add_argument('--width', type=int, default=1024)
    parser.add_argument('--height', type=int, default=800)
    args = parser.parse_args()
    if args.timeout <= 0 or not math.isfinite(args.timeout) or min(args.width, args.height) < 320:
        parser.error('timeout 必须为正数；截图窗口宽高至少 320。')
    args.glb = args.glb.resolve()
    output = (args.output or args.glb.with_name(args.glb.stem + '-preview-check-' +
              datetime.now().strftime('%Y%m%d-%H%M%S'))).resolve()
    if (output/'report.json').exists():
        parser.error('证据目录已有 report.json，请使用新的 --output 路径。')
    output.mkdir(parents=True, exist_ok=True)
    report = {'started_utc': _utc(), 'forgebridge_version': __version__,
              'platform': platform.platform(), 'system': platform.system(),
              'python': platform.python_version(), 'pyside': pyside_version, 'qt': qVersion(),
              'source_glb': str(args.glb), 'source_sha256': None,
              'polygon_mode': args.polygon_mode,
              'scope': 'Actual desktop OpenGL preview and eight fixed framebuffer views. '
                       'Polygon modes derive FBX export topology from GLB; this is not FBX consumer readback. '
                       'This is not STEP-to-GLB surface accuracy validation; submitted triangles do not prove visibility.',
              'views': [], 'status': 'running'}
    try:
        report['source_sha256'] = _sha256(args.glb)
    except OSError as exc:
        report.update(status='failed', error=str(exc), exit_code=2, completed_utc=_utc())
        (output/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(str(exc), file=sys.stderr)
        return 2
    app = QApplication.instance() or QApplication([])
    apply_theme(app)
    report['qt_platform'] = app.platformName()
    run = Verification(app, args, report, output)
    QTimer.singleShot(0, run.start)
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
