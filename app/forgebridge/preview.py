"""Full-resolution, depth-buffered GLB viewport using Qt's bundled OpenGL API.

Geometry is never reduced for display. A failed context/allocation reports an
error rather than substituting sampled triangles or bounding boxes.
"""
import math
import time
from types import SimpleNamespace
import numpy as np
from shiboken6 import VoidPtr

# PySide 6.8 uses its void* converter despite the generated int annotation.
# An indexed draw takes a byte offset into the bound element buffer.
INDEX_BUFFER_OFFSET_ZERO = VoidPtr(0)
from PySide6.QtCore import Qt, QTimer, Signal, QPointF, QRectF
from PySide6.QtGui import (QGuiApplication, QMatrix4x4, QOffscreenSurface, QOpenGLContext,
                           QSurfaceFormat, QVector3D, QColor, QPainter, QPen, QPolygonF)
from PySide6.QtOpenGL import QOpenGLBuffer, QOpenGLShader, QOpenGLShaderProgram
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QWidget, QLabel, QVBoxLayout, QApplication
from .navigation import LOOK, NONE, ORBIT, PAN, ZOOM, Navigator, mode_for_mouse
from .preview_geometry import load_geometry
from .viewport_pick import pick_node

# OpenGL 2.1 constants; no PyOpenGL dependency is required.
GL_FLOAT = 0x1406
GL_UNSIGNED_INT = 0x1405
GL_TRIANGLES = 0x0004
GL_LINES = 0x0001
GL_DEPTH_TEST = 0x0B71
GL_CULL_FACE = 0x0B44
GL_BACK = 0x0405
GL_CCW = 0x0901
GL_CW = 0x0900
GL_LEQUAL = 0x0203
GL_BLEND = 0x0BE2
GL_POLYGON_OFFSET_FILL = 0x8037
GL_COLOR_BUFFER_BIT = 0x4000
GL_DEPTH_BUFFER_BIT = 0x0100

VERTEX_SHADER = '''#version 120
attribute vec3 position;
attribute vec3 normal;
uniform mat4 mvp;
uniform mat3 normal_matrix;
varying vec3 view_normal;
void main() {
    gl_Position = mvp * vec4(position, 1.0);
    view_normal = normal_matrix * normal;
}
'''
FRAGMENT_SHADER = '''#version 120
uniform vec3 base_color;
uniform bool double_sided;
uniform bool wire_mode;
varying vec3 view_normal;
void main() {
    vec3 n = normalize(view_normal);
    if (double_sided && !gl_FrontFacing) n = -n;
    float key = max(dot(n, normalize(vec3(0.35, 0.6, 0.72))), 0.0);
    float fill = max(dot(n, normalize(vec3(-0.6, 0.2, 0.55))), 0.0);
    float light = wire_mode ? 1.0 : 0.23 + 0.59 * key + 0.18 * fill;
    gl_FragColor = vec4(pow(clamp(base_color * light, 0.0, 1.0), vec3(1.0/2.2)), 1.0);
}
'''


def _qmatrix(matrix):
    # The 16-scalar constructor explicitly takes row-major arguments.
    return QMatrix4x4(*np.asarray(matrix, dtype=float).ravel().tolist())


# Default three-quarter view in the glTF Y-up frame (pivot -> eye direction).
DEFAULT_BACK_Y_UP = (0.481, 0.389, 0.785)


class _Buffers:
    def __init__(self, geometry):
        self.buffers = []
        self.edges = None
        self.geometry = geometry
        try:
            interleaved = np.column_stack((geometry.positions, geometry.normals)).astype(np.float32)
            self.vertices = self._upload(QOpenGLBuffer.VertexBuffer, interleaved)
            self.indices = self._upload(QOpenGLBuffer.IndexBuffer, geometry.triangles)
        except Exception:
            self.destroy()
            raise

    def _upload(self, kind, array):
        if array.nbytes >= 2**31:
            raise RuntimeError('单个网格缓冲超过 Qt 的 2 GiB 限制；完整预览已停止。')
        buffer = QOpenGLBuffer(kind)
        self.buffers.append(buffer)
        if not buffer.create() or not buffer.bind():
            raise RuntimeError('无法创建完整网格的 OpenGL 缓冲。')
        buffer.setUsagePattern(QOpenGLBuffer.StaticDraw)
        data = array.tobytes(order='C')
        buffer.allocate(data, len(data))
        if buffer.size() != len(data):
            raise RuntimeError('OpenGL 显存分配失败；完整预览已停止，未减少几何。')
        buffer.release()
        return buffer

    def edge_buffer(self):
        if self.edges is None:
            if self.geometry.edges is None:
                t = self.geometry.triangles
                edges = np.column_stack((t[:, 0], t[:, 1], t[:, 1], t[:, 2], t[:, 2], t[:, 0]))
            else:
                edges = self.geometry.edges
            self.edges = self._upload(QOpenGLBuffer.IndexBuffer, edges.astype(np.uint32))
        return self.edges

    def destroy(self):
        for buffer in self.buffers:
            buffer.destroy()
        self.buffers.clear()


class _Canvas(QOpenGLWidget):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setFocusPolicy(Qt.StrongFocus)
        self.press_pos = None
        self.dragging = False
        surface = QSurfaceFormat()
        surface.setRenderableType(QSurfaceFormat.OpenGL)
        surface.setVersion(2, 1)
        surface.setProfile(QSurfaceFormat.NoProfile)
        surface.setDepthBufferSize(24)
        surface.setSamples(4)
        self.setFormat(surface)
        self.program = None
        self.functions = None
        self.buffers = []
        self.uploaded = None
        self.ready = False
        self.error = None
        self.uniforms = {}
        self.connected_context = None

    def _fail(self, message):
        self.error = str(message)
        QTimer.singleShot(0, lambda: self.owner._show_error(self.error))

    def initializeGL(self):
        try:
            context = self.context()
            if context is None or not context.isValid() or context.isOpenGLES():
                raise RuntimeError('需要可用的桌面 OpenGL 2.1+ 上下文。')
            actual = context.format()
            if (actual.majorVersion(), actual.minorVersion()) < (2, 1):
                raise RuntimeError('图形驱动未提供 OpenGL 2.1。')
            if actual.depthBufferSize() <= 0:
                raise RuntimeError('图形驱动未提供深度缓冲。')
            self.functions = context.functions()
            self.functions.initializeOpenGLFunctions()
            self.program = QOpenGLShaderProgram(self)
            if not self.program.addShaderFromSourceCode(QOpenGLShader.Vertex, VERTEX_SHADER):
                raise RuntimeError(self.program.log())
            if not self.program.addShaderFromSourceCode(QOpenGLShader.Fragment, FRAGMENT_SHADER):
                raise RuntimeError(self.program.log())
            self.program.bindAttributeLocation('position', 0)
            self.program.bindAttributeLocation('normal', 1)
            if not self.program.link():
                raise RuntimeError(self.program.log())
            self.uniforms = {name: self.program.uniformLocation(name) for name in
                             ('mvp', 'normal_matrix', 'base_color', 'double_sided', 'wire_mode')}
            if any(location < 0 for location in self.uniforms.values()):
                raise RuntimeError('OpenGL 着色器接口不完整。')
            context.aboutToBeDestroyed.connect(self.cleanup)
            self.connected_context = context
            self.ready = True
            self.error = None
            actual = context.format()
            self.owner.render_info['opengl_version'] = f'{actual.majorVersion()}.{actual.minorVersion()}'
            self.owner.render_info['depth_bits'] = actual.depthBufferSize()
        except Exception as exc:
            self._fail('完整预览初始化失败：' + str(exc))

    def cleanup(self):
        if self.context() is None:
            return
        self.makeCurrent()
        if self.connected_context is not None:
            self.connected_context.aboutToBeDestroyed.disconnect(self.cleanup)
            self.connected_context = None
        for buffer in self.buffers:
            buffer.destroy()
        self.buffers = []
        if self.program is not None:
            self.program.release()
            self.program.removeAllShaders()
            self.program.deleteLater()
            self.program = None
        self.uploaded = None
        self.ready = False
        self.doneCurrent()

    def _upload(self):
        geometry = self.owner.geometry
        if geometry is self.uploaded:
            return
        for buffer in self.buffers:
            buffer.destroy()
        self.buffers = []
        self.uploaded = None
        try:
            for item in geometry.geometries:
                self.buffers.append(_Buffers(item))
        except Exception:
            for buffer in self.buffers:
                buffer.destroy()
            self.buffers = []
            raise
        self.uploaded = geometry

    def _camera(self):
        owner = self.owner
        width, height = max(1, self.width()), max(1, self.height())
        nav = owner.nav
        rotation = nav.view_rotation()
        eye = nav.eye()
        view = np.eye(4)
        view[:3, :3] = rotation
        view[:3, 3] = -rotation @ eye
        # Orthographic framing: the visible world height comes from the orbit
        # distance, so wheel/drag zoom and the CAD viewport agree.
        projection = np.eye(4)
        pixels = nav.world_per_pixel(height)
        projection[0, 0] = 2.0 / (pixels * width)
        projection[1, 1] = 2.0 / (pixels * height)
        # Positive camera Z is toward the viewer, mapping it to nearer depth.
        # Keep the whole assembly inside the depth range even when a tiny part
        # becomes the orbit pivot. XY framing and depth precision are independent.
        if owner.geometry is not None:
            center_z = (rotation @ owner.geometry.center + view[:3, 3])[2]
            extent_z = max(1.05 * owner.geometry.radius, 1e-9)
            projection[2, 2] = -1 / extent_z
            projection[2, 3] = center_z / extent_z
        else:
            projection[2, 2] = -0.5
        return view, projection

    def _draw(self, view, projection, edges=False):
        owner, f, program = self.owner, self.functions, self.program
        program.setUniformValue(self.uniforms['wire_mode'], edges)
        for instance in owner.geometry.instances:
            if instance.node in owner.hidden_nodes:
                continue
            buffer = self.buffers[instance.geometry]
            model_view = view @ instance.matrix
            qmv = _qmatrix(model_view)
            program.setUniformValue(self.uniforms['mvp'], _qmatrix(projection @ model_view))
            program.setUniformValue(self.uniforms['normal_matrix'], qmv.normalMatrix())
            color = owner.display_color(instance, edges)
            program.setUniformValue(self.uniforms['base_color'], QVector3D(*color))
            program.setUniformValue(self.uniforms['double_sided'], instance.double_sided)
            f.glFrontFace(GL_CW if instance.mirrored else GL_CCW)
            if instance.double_sided:
                f.glDisable(GL_CULL_FACE)
            else:
                f.glEnable(GL_CULL_FACE)
            if not buffer.vertices.bind():
                raise RuntimeError('顶点缓冲绑定失败。')
            program.enableAttributeArray(0)
            program.enableAttributeArray(1)
            program.setAttributeBuffer(0, GL_FLOAT, 0, 3, 24)
            program.setAttributeBuffer(1, GL_FLOAT, 12, 3, 24)
            index_buffer = buffer.edge_buffer() if edges else buffer.indices
            if not index_buffer.bind():
                raise RuntimeError('索引缓冲绑定失败。')
            count = buffer.geometry.edge_index_count if edges else buffer.geometry.triangles.size
            if count >= 2**31:
                raise RuntimeError('单个网格的绘制索引超过 OpenGL 限制。')
            f.glDrawElements(GL_LINES if edges else GL_TRIANGLES, count, GL_UNSIGNED_INT, INDEX_BUFFER_OFFSET_ZERO)
            index_buffer.release()
            buffer.vertices.release()
        program.disableAttributeArray(0)
        program.disableAttributeArray(1)

    def paintGL(self):
        # close()/show() can retain the Qt context after explicit cleanup.
        # In paintGL the context is current, so resources can be recreated.
        if not self.ready and self.error is None:
            self.initializeGL()
        if not self.ready or self.error:
            return
        f = self.functions
        f.glViewport(0, 0, round(self.width()*self.devicePixelRatioF()), round(self.height()*self.devicePixelRatioF()))
        f.glClearColor(0.106, 0.165, 0.145, 1.0)
        f.glColorMask(1, 1, 1, 1)
        f.glDepthMask(1)
        f.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        if self.owner.geometry is None:
            return
        started = time.perf_counter()
        try:
            self._upload()
            f.glEnable(GL_DEPTH_TEST)
            f.glDepthFunc(GL_LEQUAL)
            f.glDisable(GL_BLEND)
            f.glDisable(GL_POLYGON_OFFSET_FILL)
            f.glCullFace(GL_BACK)
            if not self.program.bind():
                raise RuntimeError('无法绑定 OpenGL 着色器。')
            view, projection = self._camera()
            if self.owner.wire:
                f.glEnable(GL_POLYGON_OFFSET_FILL)
                f.glPolygonOffset(1.0, 1.0)
                if not self.owner.overlay:f.glColorMask(0, 0, 0, 0)
                self._draw(view, projection)
                f.glColorMask(1, 1, 1, 1)
                f.glDisable(GL_POLYGON_OFFSET_FILL)
                self._draw(view, projection, edges=True)
            else:
                self._draw(view, projection)
            self.program.release()
            error = f.glGetError()
            if error:
                raise RuntimeError(f'OpenGL 错误 0x{error:04x}；不以缺失几何继续显示。')
            self.owner.render_info['frame_index'] = self.owner.render_info.get('frame_index', 0) + 1
            visible = [item for item in self.owner.geometry.instances
                       if item.node not in self.owner.hidden_nodes]
            drawn = sum(self.owner.geometry.geometries[item.geometry].triangles.size // 3
                        for item in visible)
            self.owner.render_info.update(drawn_triangles=drawn,
                                          submitted_triangles=drawn,
                                          submitted_wire_segments=sum(
                                              self.owner.geometry.geometries[i.geometry].edge_index_count // 2
                                              for i in visible) if self.owner.wire else 0,
                                          draw_calls=len(visible)*(2 if self.owner.wire else 1),
                                          cpu_submission_ms=(time.perf_counter()-started)*1000)
            self.owner._show_ready()
        except Exception as exc:
            f.glColorMask(1, 1, 1, 1)
            f.glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
            self._fail('完整预览失败：' + str(exc))
        finally:
            # Also restore state after an allocation/binding/draw exception.
            f.glColorMask(1, 1, 1, 1)
            f.glDepthMask(1)
            f.glDisable(GL_POLYGON_OFFSET_FILL)
            f.glDisable(GL_CULL_FACE)
            f.glFrontFace(GL_CCW)
            if self.program is not None:
                self.program.disableAttributeArray(0)
                self.program.disableAttributeArray(1)
                self.program.release()
            f.glBindBuffer(0x8892, 0)  # GL_ARRAY_BUFFER
            f.glBindBuffer(0x8893, 0)  # GL_ELEMENT_ARRAY_BUFFER

    def mousePressEvent(self, event):
        if event.button() in (Qt.LeftButton, Qt.MiddleButton, Qt.RightButton):
            self.setFocus()
            owner = self.owner
            owner.press_pos = event.position()
            owner.last_pos = event.position()
            self.press_pos = event.position()
            self.dragging = False
            if owner.edit_mode and event.button() == Qt.LeftButton:
                if owner.start_rect(self, event.position()):
                    event.accept()
                    return
            mods = event.modifiers()
            mode = mode_for_mouse(event.button(), shift=bool(mods & Qt.ShiftModifier),
                                  ctrl=bool(mods & Qt.ControlModifier),
                                  middle=Qt.MiddleButton, right=Qt.RightButton)
            if mode != NONE:
                owner.nav_mode = mode
                owner.nav_button = event.button()
                if mode == LOOK:
                    owner.begin_look(self, event.position())
            event.accept()

    def mouseMoveEvent(self, event):
        owner = self.owner
        if getattr(owner, 'rect_active', False):
            owner.update_rect(self, event.position())
            event.accept()
            return
        if owner.nav_mode == LOOK and owner.nav_button is not None:
            point = event.position().toPoint()
            last = owner.look_last or point
            dx, dy = point.x() - last.x(), point.y() - last.y()
            # Rotation uses per-event deltas, never the offset from the widget
            # centre: a lagging cursor warp would re-apply that offset on every
            # event and make the view shake.
            limit = 200
            dx = max(-limit, min(limit, dx))
            dy = max(-limit, min(limit, dy))
            owner.look_last = point
            if dx or dy:
                owner.nav.look(dx, dy)
                owner._look_dirty = True
                # the 16 ms look tick repaints; see cad_view for the same rule
            return
        if owner.nav_mode != NONE:
            if owner.last_pos is None:
                owner.last_pos = event.position()
            pos = event.position()
            dx, dy = pos.x() - owner.last_pos.x(), pos.y() - owner.last_pos.y()
            if dx or dy:
                if owner.nav_mode == ORBIT:
                    owner.nav.orbit(dx, dy)
                elif owner.nav_mode == PAN:
                    owner.nav.pan(dx, dy, self.height())
                elif owner.nav_mode == ZOOM:
                    owner.nav.zoom_drag(dx, dy)
                self.update()
            owner.last_pos = pos
            if (pos - self.press_pos).manhattanLength() >= QApplication.startDragDistance():
                self.dragging = True
            return
        if self.press_pos is not None and not self.dragging:
            if (event.position() - self.press_pos).manhattanLength() >= QApplication.startDragDistance():
                self.dragging = True
                self.setCursor(Qt.ClosedHandCursor)

    def mouseReleaseEvent(self, event):
        owner = self.owner
        if getattr(owner, 'rect_active', False):
            owner.finish_rect(self, event.position())
            self.press_pos = None
            owner.press_pos = None
            event.accept()
            return
        if owner.nav_mode != NONE:
            if event.button() == owner.nav_button:
                owner.end_navigation(self)
                event.accept()
                return
            event.accept()
            return
        if (event.button() == Qt.LeftButton and self.press_pos is not None and not self.dragging
                and (event.position() - self.press_pos).manhattanLength() < QApplication.startDragDistance()):
            self._pick(event)
        self.press_pos = None
        owner.press_pos = None
        owner.last_pos = None
        self.dragging = False
        self.unsetCursor()

    def _pick(self, event):
        if self.owner.geometry is None or not self.owner.pick_enabled:
            return None
        view, projection = self._camera()
        pos = event.position()
        node = pick_node(self.owner.geometry, projection @ view, self.width(), self.height(), pos.x(), pos.y())
        modifiers = event.modifiers()
        mode = ('toggle' if modifiers & Qt.ControlModifier else
                'add' if modifiers & Qt.ShiftModifier else 'replace')
        self.owner.nodePicked.emit(-1 if node is None else node, mode)
        return node

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.press_pos = None
            self.owner.press_pos = self.owner.last_pos = None
            if self._pick(event) is not None:
                self.owner.focus_selection()
            event.accept()

    def keyPressEvent(self, event):
        owner = self.owner
        key = event.key()
        text = event.text().lower()
        if key == Qt.Key_F and not event.modifiers():
            owner.set_axis_view('front')
            event.accept()
            return
        if key == Qt.Key_T and not event.modifiers():
            owner.set_axis_view('top')
            event.accept()
            return
        if key == Qt.Key_Z:
            owner.focus_selection()
        elif key == Qt.Key_Home:
            owner.reset()
        elif key == Qt.Key_Escape:
            owner.end_navigation(self)
            if owner.pick_enabled:
                owner.nodePicked.emit(-1, 'replace')
        elif text in ('w', 'a', 's', 'd', 'q', 'e'):
            owner.keys.add(text)
            if owner.nav_mode == LOOK and not owner.fly_timer.isActive():
                owner.fly_last = time.monotonic()
                owner.fly_timer.start()
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def keyReleaseEvent(self, event):
        text = event.text().lower()
        if text in ('w', 'a', 's', 'd', 'q', 'e'):
            self.owner.keys.discard(text)
            event.accept()
            return
        super().keyReleaseEvent(event)

    def wheelEvent(self, event):
        owner = self.owner
        tick = event.pixelDelta().y()
        steps = tick / 240. if tick else event.angleDelta().y() / 120.
        if steps:
            owner.nav.wheel(steps)
            self.update()
        event.accept()

    def leaveEvent(self, event):
        if self.owner.nav_mode == LOOK:
            # the pointer is grabbed for the duration of a look
            return
        if self.owner.nav_mode != NONE:
            self.owner.end_navigation(self)
        super().leaveEvent(event)

    def focusOutEvent(self, event):
        self.owner.end_navigation(self)
        super().focusOutEvent(event)


def _probe_context():
    """Fail before creating an unrenderable QOpenGLWidget/top-level compositor."""
    if QGuiApplication.platformName() in ('offscreen', 'minimal'):
        return '当前 Qt 平台不支持 QOpenGLWidget。'
    requested = QSurfaceFormat()
    requested.setRenderableType(QSurfaceFormat.OpenGL)
    requested.setVersion(2, 1)
    requested.setDepthBufferSize(24)
    context = QOpenGLContext()
    context.setFormat(requested)
    if not context.create() or context.isOpenGLES():
        return '图形驱动无法创建桌面 OpenGL 上下文。'
    surface = QOffscreenSurface()
    surface.setFormat(context.format())
    surface.create()
    if not surface.isValid() or not context.makeCurrent(surface):
        return '图形驱动无法激活 OpenGL 上下文。'
    try:
        actual = context.format()
        if (actual.majorVersion(), actual.minorVersion()) < (2, 1):
            return '图形驱动未提供 OpenGL 2.1。'
    finally:
        context.doneCurrent()
    return None


class _UnavailableCanvas(QWidget):
    # Qt's offscreen/minimal plugins do not support QOpenGLWidget. Creating one
    # anyway can break top-level compositing before our error label is painted.
    ready = False
    error = None

    def isValid(self):
        return False

    def cleanup(self):
        pass


class _RectBox(QWidget):
    """Transparent QPainter overlay: shows the rectangle being dragged."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.a = None
        self.b = None
        self.hide()

    def set_corners(self, a, b):
        a, b = QPointF(a), QPointF(b)
        self.set_polygon([a, QPointF(b.x(), a.y()), b, QPointF(a.x(), b.y())])

    def set_polygon(self, points):
        self.points = [QPointF(*p) if not isinstance(p, QPointF) else p for p in points]
        parent = self.parentWidget()
        if parent is not None:
            self.setGeometry(0, 0, parent.width(), parent.height())
        self.show()
        self.raise_()
        self.update()

    def clear(self):
        self.a = self.b = None
        self.points = None
        self.hide()

    def paintEvent(self, event):
        points = getattr(self, 'points', None)
        if not points or len(points) < 3:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor('#3ddc8a'), 2, Qt.DashLine))
        painter.setBrush(QColor(61, 220, 138, 48))
        painter.drawPolygon(QPolygonF(points))
        painter.end()


class Preview(QWidget):
    """Stable GUI facade, with an error label that does not require OpenGL."""
    nodePicked = Signal(int, str)
    rectPicked = Signal(int, object)

    def set_axis_view(self, kind):
        """T = top view, F = front view, in whatever up axis is loaded."""
        if float(self.nav.up_axis[2]) > 0.5:      # Z-up: CAD part meshes
            back = (0., 0., 1.) if kind == 'top' else (0., -1., 0.)
        else:                                     # Y-up: exported glTF scenes
            back = (0., 1., 0.) if kind == 'top' else (0., 0., 1.)
        self.nav.set_back(back)
        self.update()

    def set_up(self, up):
        """Switch the world up axis without moving the camera.

        Part meshes are stored Z up (millimetre structure at metre scale) while
        exported scenes are Y up, so the navigator frame has to follow whatever
        is loaded. Pivot, distance and view direction are carried across, which
        is what keeps the switch invisible.
        """
        axis = (0., 0., 1.) if up == 'z' else (0., 1., 0.)
        if np.allclose(np.asarray(self.nav.up_axis, dtype=float), axis):
            return
        _right, _up, back = self.nav.basis()
        nav = Navigator(up=axis, pivot=self.nav.pivot.copy(),
                        distance=self.nav.distance, **self.nav.options)
        nav.set_back(back)
        self.nav = nav
        self.update()

    def start_rect(self, canvas, position):
        """Begin a rectangle drag on the surface under the cursor."""
        from .viewport_pick import pick_surface, _ray
        view, projection = canvas._camera()
        matrix = projection @ view
        hit = pick_surface(self.geometry, matrix, canvas.width(), canvas.height(),
                           position.x(), position.y())
        if hit is None:
            self.rect_active = False
            self.hud.setText('没有拾取到表面：把鼠标放到孔洞附近的实体面上再拖')
            return False
        self.rect_node, self.rect_anchor, self.rect_normal = hit
        self.rect_active = True
        self.rect_current = self.rect_anchor
        self.rect_press = position
        self.rect_box.set_corners(position, position)
        self.hud.setText('把孔洞整个框进矩形：松开后孔洞四周重新接到矩形上')
        return True

    def _screen_safe(self, point, canvas):
        """A projected corner must stay finite and near the viewport to be drawn."""
        x, y = point.x(), point.y()
        width, height = max(1, canvas.width()), max(1, canvas.height())
        return (math.isfinite(x) and math.isfinite(y)
                and -2 * width <= x <= 3 * width and -2 * height <= y <= 3 * height)

    def update_rect(self, canvas, position):
        if not getattr(self, 'rect_active', False) or self.rect_anchor is None:
            return
        view, projection = canvas._camera()
        matrix = projection @ view
        anchor = np.asarray(self.rect_anchor, dtype=float)
        normal = np.asarray(self.rect_normal, dtype=float)
        normal = normal / max(float(np.linalg.norm(normal)), 1e-30)
        x0, y0 = self.rect_press.x(), self.rect_press.y()
        x1, y1 = position.x(), position.y()
        # Draw the rectangle as it will land on the surface: four ray/plane hits
        # are cheap, unlike the triangle picking that used to stall the frame.
        screen = []
        for cx, cy in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            point = self._plane_point(canvas, matrix, cx, cy, anchor, normal)
            if point is None:
                screen = []
                break
            clip = matrix @ np.array([point[0], point[1], point[2], 1.0])
            if abs(clip[3]) < 1e-12:
                screen = []
                break
            ndc = clip[:3] / clip[3]
            screen.append(QPointF((ndc[0] * .5 + .5) * canvas.width(),
                                  (1 - (ndc[1] * .5 + .5)) * canvas.height()))
        if len(screen) == 4 and all(self._screen_safe(p, canvas) for p in screen):
            self.rect_box.set_polygon(screen)
            width = float(np.hypot(screen[1].x() - screen[0].x(), screen[1].y() - screen[0].y()))
            height = float(np.hypot(screen[3].x() - screen[0].x(), screen[3].y() - screen[0].y()))
            self.hud.setText(f'矩形 {width:.0f} × {height:.0f} px · 松开后孔洞四周接到矩形上')
        else:
            self.rect_box.set_corners(self.rect_press, position)
            self.hud.setText('矩形超出视野：松开前请把四角留在模型上')

    def _plane_point(self, canvas, matrix, x, y, anchor, normal):
        """Where the cursor ray meets the picked surface's plane."""
        from .viewport_pick import _ray
        start, direction = _ray(self.geometry, matrix, canvas.width(), canvas.height(), x, y)
        denominator = float(np.dot(direction, normal))
        if abs(denominator) < 1e-12:
            return None
        distance = float(np.dot(anchor - start, normal)) / denominator
        if distance <= 0:
            return None
        return start + direction * distance

    def finish_rect(self, canvas, position=None):
        """Turn the drag into a real 3D rectangle on the picked surface.

        The four corners are ray/plane hits, so the rectangle lies in the plane of
        the face under the cursor; the mesh side then only has to clip a flat
        region, which is what makes the patch stay planar.
        """
        if not getattr(self, 'rect_active', False):
            return None
        self.rect_active = False
        self.rect_box.clear()
        if self.rect_press is None or position is None:
            self.hud.setText('矩形太小，已忽略')
            return None
        x0, y0 = self.rect_press.x(), self.rect_press.y()
        x1, y1 = position.x(), position.y()
        if abs(x1 - x0) < 6 or abs(y1 - y0) < 6:
            self.hud.setText('矩形太小，已忽略')
            return None
        view, projection = canvas._camera()
        matrix = projection @ view
        anchor = np.asarray(self.rect_anchor, dtype=float)
        normal = np.asarray(self.rect_normal, dtype=float)
        normal = normal / max(float(np.linalg.norm(normal)), 1e-30)
        corners = []
        for cx, cy in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            corners.append(self._plane_point(canvas, matrix, cx, cy, anchor, normal))
        if any(corner is None for corner in corners):
            self.hud.setText('矩形超出了视野，请重新框选')
            return None
        centre = sum(corners) / 4.0
        across = corners[1] - corners[0]
        down = corners[3] - corners[0]
        half_u = float(np.linalg.norm(across)) / 2
        half_v = float(np.linalg.norm(down)) / 2
        if half_u <= 1e-9 or half_v <= 1e-9:
            self.hud.setText('矩形太小，已忽略')
            return None
        u_axis = across / (2 * half_u)
        v_axis = down / (2 * half_v)
        radius = float(getattr(self.geometry, 'radius', 0.05) or 0.05)
        spec = {'origin': centre.tolist(),
                'normal': np.cross(u_axis, v_axis).tolist(),
                'u': u_axis.tolist(),
                'half': [half_u, half_v],
                # Flat band: everything this close to the plane is the surface
                # being cut. The wall of a drilled hole stays outside the band
                # and survives, so the part keeps its watertightness. The band
                # only has to absorb rounding: the plane passes through the
                # picked triangle, so a tight band is the safest one.
                'thickness': max(5e-5, radius * 0.005)}
        self.hud.setText(f'矩形 {half_u * 2000:.1f} × {half_v * 2000:.1f} mm · 正在把孔洞接到矩形上…')
        self.rectPicked.emit(self.rect_node, spec)
        return spec

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(380, 320)
        self.geometry = None
        self.scene = None
        self.nav = Navigator(up=(0, 1, 0))
        self.nav_mode = NONE
        self.nav_button = None
        self.press_pos = None
        self.last_pos = None
        self.keys = set()
        self.fly_last = None
        self.look_last = None
        self._look_dirty = False
        self.fly_timer = QTimer(self)
        self.fly_timer.setInterval(16)
        self.fly_timer.timeout.connect(self._fly_tick)
        self.selection = set()
        self.reduced_nodes = set()
        self.hidden_nodes = set()
        self.pick_enabled = True
        self.edit_mode = False
        self.rect_active = False
        self.rect_node = None
        self.rect_anchor = None
        self.rect_normal = None
        self.rect_current = None
        self.compact_hud = False
        self.wire = False
        self.overlay = False
        self.total = 0
        self.render_info = {'preview_mode': 'full_mesh', 'drawn_triangles': 0}
        self.context_problem = _probe_context()
        self.canvas = _UnavailableCanvas(self) if self.context_problem else _Canvas(self)
        self.rect_box = _RectBox(self.canvas)
        self.message = QLabel('导入 STEP / STP\n转换完成后显示完整三维网格', self)
        self.message.setAlignment(Qt.AlignCenter)
        self.message.setWordWrap(True)
        self.message.setStyleSheet('color:#dce7f3;background:#111b28;padding:20px;')
        self.message.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.hud = QLabel(self)
        self.hud.setWordWrap(True)
        self.hud.setObjectName('viewportNote')
        self.hud.setStyleSheet('color:#c7d6ca;background:#1b2a25;padding:5px 9px;font-size:11px;')
        self.hud.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setToolTip('中键拖动旋转　Shift+中键平移　Ctrl+中键/滚轮缩放\n'
                        '按住右键自由视角（W/S 推进拉远，A/D 平移，Q/E 上下，Shift 加速、Alt 减速）\n'
                        '单击选择　F 前视图　T 顶视图　Z 聚焦　Home 复位')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.canvas, 1)
        layout.addWidget(self.hud)
        self.reset()

    def _show_error(self, message):
        self.render_info['error'] = str(message)
        self.render_info['drawn_triangles'] = 0
        self.message.setText(str(message) + '\n导出文件不受预览失败影响。')
        self.message.setGeometry(self.canvas.geometry())
        self.message.show()
        self.message.raise_()
        self.hud.setText('完整网格预览不可用；未显示简化替代几何。')

    def _show_ready(self):
        self.render_info.pop('error', None)
        self.message.hide()
        text = f'{self.total:,} 三角面（含实例）'
        if self.geometry.summary.get('polygon_mode', 'triangles') != 'triangles':
            counts = self.geometry.summary['instance_polygon_counts']
            text = f'FBX 导出前网格  ·  {counts["quads"]:,} 四边面 + {counts["triangles"]:,} 三角面（含实例）'
            if 'ngons' in counts:
                text = f'文件面数（含实例） {counts["polygons"]:,}　·　三边 {counts["triangles"]:,}　四边 {counts["quads"]:,}　五边及以上 {counts["ngons"]:,}'
        if self.geometry.warnings:
            text += '\n' + '；'.join(self.geometry.warnings)
        controls = '单击选择　中拖旋转　Shift+中拖平移　Ctrl+中拖/滚轮缩放　右键自由视角'
        if self.compact_hud:
            self.hud.setToolTip(text + '\n中键拖动旋转，Shift+中键平移，Ctrl+中键或滚轮缩放；'
                                '按住右键后用 W/S 推进拉远、A/D 平移、Q/E 上下（Shift 加速、Alt 减速），'
                                'F 前视图、T 顶视图、Z 聚焦所选，Home 复位，Ctrl 点选增减部件。')
            self.hud.setText(controls)
        else:
            self.hud.setText(text + '     |     ' + controls)

    def _check_context(self):
        if self.isVisible() and not self.canvas.isValid():
            self._show_error('无法建立 OpenGL 预览上下文。' + (self.context_problem or '请检查图形驱动或远程桌面 OpenGL 支持。'))

    def _resume_canvas(self):
        canvas = self.canvas
        if not self.isVisible() or not isinstance(canvas, _Canvas) or not canvas.isValid():
            return
        # A top-level close()/show() can reuse a valid Qt context without a
        # resize or a paint event. Rebuild GL resources released on close.
        if not canvas.ready and canvas.error is None:
            canvas.makeCurrent()
            try:
                if QOpenGLContext.currentContext() == canvas.context():
                    canvas.initializeGL()
            finally:
                canvas.doneCurrent()
        canvas.update()

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._resume_canvas)
        QTimer.singleShot(100, self._check_context)

    def unload(self):
        self.canvas.cleanup()
        self.geometry = self.scene = None
        self.total = 0
        self.selection.clear()
        self.reduced_nodes.clear()
        self.hidden_nodes.clear()
        self.hud.clear()
        self.render_info = {'preview_mode': 'full_mesh', 'drawn_triangles': 0}

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.message.setGeometry(self.canvas.geometry())
        self.message.raise_()

    def reset(self):
        self.nav = Navigator(up=(0, 1, 0))
        self.nav.set_back(DEFAULT_BACK_Y_UP)
        if self.geometry is not None:
            self._frame(*np.asarray(self.geometry.summary['bounds_m']))
        else:
            self.nav.frame((0, 0, 0), 1.0)
        self.update()

    def _frame(self, low, high, *, margin=1.15):
        self.nav.frame_all(low, high, margin=margin)

    def selection_bounds(self):
        if self.geometry is None or not self.selection:
            return None
        bounds = self.geometry.instance_bounds[[i.node in self.selection for i in self.geometry.instances]]
        if len(bounds):
            return bounds[:, 0].min(axis=0), bounds[:, 1].max(axis=0)
        return None

    def focus_selection(self):
        bounds = self.selection_bounds()
        if bounds is not None:
            low, high = bounds
            self._frame(low, high, margin=1.2)
            self.update()

    # -- Godot-style navigation helpers ------------------------------------
    def begin_look(self, widget, position=None):
        widget.setCursor(Qt.BlankCursor)
        self.keys.clear()
        # No cursor warping in a look: moving the pointer ourselves while
        # measuring its motion makes the OS, the event queue and the physical
        # mouse fight, which shakes the camera. Qt's implicit grab keeps the
        # move events coming after the pointer leaves the widget.
        self.look_last = position if position is not None else widget.rect().center()
        self.fly_last = time.monotonic()
        self.fly_timer.start()

    def end_navigation(self, widget=None):
        self.fly_timer.stop()
        self.keys.clear()
        self.fly_last = None
        self.look_last = None
        if self._look_dirty:
            self._look_dirty = False
            self.canvas.update()
        self.nav_mode = NONE
        self.nav_button = None
        self.press_pos = None
        self.last_pos = None
        if widget is not None:
            widget.unsetCursor()
            widget.dragging = False

    def _fly_tick(self):
        if self.nav_mode != LOOK:
            self.fly_timer.stop()
            return
        now = time.monotonic()
        dt = min(0.1, max(0.0, now - (self.fly_last or now)))
        self.fly_last = now
        if self.keys:
            mods = QApplication.keyboardModifiers()
            height = max(self.canvas.height(), 1)
            self.nav.fly(self.keys, dt, height,
                         fast=bool(mods & Qt.ShiftModifier),
                         slow=bool(mods & Qt.AltModifier))
        # One repaint per tick; mouse deltas and WASD share the same state.
        if self.keys or self._look_dirty:
            self._look_dirty = False
            self.canvas.update()

    def set_view(self, legacy_yaw, legacy_pitch):
        """Legacy verify_preview angles: Rx(pitch)*Ry(yaw) world->view rotation."""
        cy, sy = math.cos(legacy_yaw), math.sin(legacy_yaw)
        cp, sp = math.cos(legacy_pitch), math.sin(legacy_pitch)
        back = np.array([-cp * sy, sp, cp * cy])
        self.nav.set_back(back)
        if self.geometry is not None:
            self._frame(*np.asarray(self.geometry.summary['bounds_m']))
        self.update()

    def display_color(self, instance, edges):
        if edges and self.overlay:
            return (0.045, 0.075, 0.085)
        if instance.node in self.selection:
            return (0.035, 0.88, 0.18)
        if instance.node in self.reduced_nodes:
            return (1.0, 0.26, 0.025)
        return (0.53, 0.65, 0.7) if edges else instance.color[:3]

    def load(self, path, *, polygon_mode='triangles', keep_camera=False, node_modes=None):
        self.reduced_nodes.clear()
        self.hidden_nodes.clear()
        had_scene = self.geometry is not None
        try:
            geometry = load_geometry(path, polygon_mode=polygon_mode, node_modes=node_modes)
        except Exception as exc:
            self.geometry = None
            self.scene = None
            self.total = 0
            self.selection.clear()
            self._show_error(str(exc))
            raise
        self.geometry = geometry
        self.scene = SimpleNamespace(nodes=geometry.nodes)
        self.total = geometry.summary['triangles']
        self.selection.clear()
        if not keep_camera or not had_scene:
            self.reset()
        # A subsequent default-mode load must not retain a previous polygon
        # preview's counts or scope. Context facts are independent of geometry.
        context_info = {key: self.render_info[key] for key in ('opengl_version', 'depth_bits')
                        if key in self.render_info}
        self.render_info = dict(geometry.summary, **context_info, drawn_triangles=0,
                                submitted_wire_segments=0)
        if self.canvas.ready:
            self.canvas.error = None
        self.message.setText(f'准备完整网格：{self.total:,} 三角形')
        if polygon_mode != 'triangles' or node_modes:
            self.message.setText('准备导出拓扑预览（基于源网格；不是 FBX 回读结果）')
        self.message.show()
        if self.isVisible():
            QTimer.singleShot(100, self._check_context)
        return geometry.summary

    def set_hidden(self, indices):
        """Hide occurrences in the mesh preview (isolate / hide converted)."""
        hidden = set(indices)
        if hidden == self.hidden_nodes:
            return
        self.hidden_nodes = hidden
        self.update()

    def select_nodes(self, indices):
        self.selection = {i for i in indices if self.geometry is not None and 0 <= i < len(self.geometry.nodes)}
        self.update()

    def select(self, index):
        self.selection.clear()
        if self.scene is not None and index is not None:
            pending = [index]
            while pending:
                current = pending.pop()
                if current not in self.selection:
                    self.selection.add(current)
                    pending.extend(self.scene.nodes[current].get('children', []))
        self.update()

    def update(self, *args):
        super().update(*args)
        if hasattr(self, 'canvas'):
            self.canvas.update()

    def closeEvent(self, event):
        self.canvas.cleanup()
        super().closeEvent(event)
