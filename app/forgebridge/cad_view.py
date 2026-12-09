"""OCCT CAD viewport. Each occurrence remains a selectable B-rep until converted."""
import os
import sys
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QWidget
from OCP.AIS import AIS_InteractiveContext, AIS_ColoredShape
from OCP.Aspect import Aspect_DisplayConnection, Aspect_TOL_SOLID
from OCP.BRep import BRep_Builder
from OCP.Graphic3d import (Graphic3d_ArrayOfSegments, Graphic3d_Camera, Graphic3d_Group,
                           Graphic3d_Structure)
from OCP.OpenGl import OpenGl_GraphicDriver
from OCP.Prs3d import Prs3d_LineAspect
from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB
from OCP.TopoDS import TopoDS_Compound, TopoDS_Face
from OCP.TopLoc import TopLoc_Datum3D, TopLoc_Location
from OCP.XCAFPrs import XCAFPrs_AISObject
from OCP.V3d import V3d_Viewer
from OCP.gp import gp_Trsf, gp_Dir, gp_Pnt, gp_Vec3f

from .cad_export import local_matrix

# OCCT viewer stacks from closed windows. Releasing one after the mesh preview
# has owned the GL context dereferences a dead context inside C++, where the
# access violation cannot be caught. The process is on its way out, so these are
# kept alive for good instead.
_PARKED = []


def _keep_until_exit(*objects):
    """Take a permanent reference so a destructor never runs at shutdown."""
    import ctypes
    incref = ctypes.pythonapi.Py_IncRef
    incref.argtypes = [ctypes.c_void_p]
    incref.restype = None
    for obj in objects:
        if obj is not None:
            incref(id(obj))
from .cad_source import read_definition, styled_definition
from .navigation import (LOOK, NONE, ORBIT, PAN, PROFILE_MAYA, ZOOM, Navigator,
                         active_profile, mode_for_mouse)
from .preview_geometry import load_geometry


def color(rgb):
    return Quantity_Color(*rgb[:3], Quantity_TOC_RGB)


def trsf(matrix):
    t=gp_Trsf()
    t.SetValues(*matrix[:3].ravel())
    return t


GREEN=(.035,.88,.18)
ORANGE=(1.,.26,.025)
INK=(.027,.052,.057)
PALE=(.56,.68,.72)


class MeshPresentation:
    """One triangle-only B-rep face per material; editable polygon borders are kept separately."""
    def __init__(self, path, layout):
        from OCP.Poly import Poly_Triangulation, Poly_Triangle
        scene=load_geometry(path,polygon_mode=layout)
        self.shape=TopoDS_Compound()
        builder=BRep_Builder()
        builder.MakeCompound(self.shape)
        self.faces=[]
        self.wires=[]
        self.arrays=None
        for inst in scene.instances:
            g=scene.geometries[inst.geometry]
            m=inst.matrix
            xyz=(g.positions@m[:3,:3].T+m[:3,3])*1000.
            triangles=g.triangles[:,[0,2,1]] if inst.mirrored else g.triangles
            normals=g.normals@np.linalg.inv(m[:3,:3]) if g.normals is not None else None
            tri=Poly_Triangulation(len(xyz),len(triangles),False,normals is not None)
            for i,p in enumerate(xyz,1):
                tri.SetNode(i,gp_Pnt(*p))
            if normals is not None:
                for i,n in enumerate(normals,1):
                    tri.SetNormal(i,gp_Vec3f(*n))
            for i,t in enumerate(triangles+1,1):
                tri.SetTriangle(i,Poly_Triangle(*map(int,t)))
            face=TopoDS_Face()
            builder.MakeFace(face,tri)
            builder.Add(self.shape,face)
            self.faces.append((face, inst.color))
            self.wires.append((xyz,triangles,g.edges))

    def object(self):
        obj=AIS_ColoredShape(self.shape)
        for face,rgba in self.faces:
            obj.SetCustomColor(face,color(rgba))
            if rgba[3]<1.:
                obj.SetCustomTransparency(face,1.-rgba[3])
        return obj

    def segments(self):
        if self.arrays is None:
            arrays=[]
            for xyz,tri,edges in self.wires:
                if edges is None:
                    edges=np.unique(np.sort(np.concatenate((tri[:,[0,1]],tri[:,[1,2]],tri[:,[2,0]])),axis=1),axis=0)
                if not len(edges):
                    continue
                array=Graphic3d_ArrayOfSegments(len(xyz),int(edges.size))
                for p in xyz:
                    array.AddVertex(*p)
                for i in edges.ravel():
                    array.AddEdge(int(i)+1)
                arrays.append(array)
            self.arrays=arrays
        return self.arrays


class CadView(QWidget):
    nodePicked=Signal(object,str)

    def __init__(self,parent=None):
        super().__init__(parent)
        for attr in (Qt.WA_NativeWindow,Qt.WA_PaintOnScreen,Qt.WA_NoSystemBackground):
            self.setAttribute(attr)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(240,185)
        self.context=self.view=self.native=self.viewer=self.driver=self.connection=None
        self.project=None
        self.data=None
        self.rows={}
        self.objects={}
        self.owners={}
        self.locations={}
        self.definitions={}
        self.meshes={}
        self.visuals={}
        self.lines={}
        self.selection=set()
        self.reduced=set()
        self.hidden=set()
        self.mode='实体'
        self.pick_enabled=True
        self.view_error=None
        self.part_objects={}
        self._retired=[]
        # Presentations whose file was rewritten by a manual edit. Kept for the
        # lifetime of the view: releasing one while the viewer still holds its
        # structures crashes the next redraw.
        self._retired_meshes=[]
        self.press=None
        self.dragging=False
        # Godot-style navigation state
        self.nav=Navigator(up=(0,0,1))
        self.nav_mode=NONE
        self.press_pos=None
        self.last_pos=None
        self.nav_button=None
        self.keys=set()
        self.fly_timer=QTimer(self)
        self.fly_timer.setInterval(16)
        self.fly_timer.timeout.connect(self._fly_tick)
        self._fly_last=None
        self.look_last=None
        self.setMouseTracking(True)
        self.setToolTip('中键拖动旋转　Shift+中键平移　Ctrl+中键缩放\n'
                        '右键按住自由视角（W/S 推进拉远，A/D 平移，Q/E 上下，Shift 加速）\n'
                        '滚轮缩放　F 前视图　T 顶视图　Z 聚焦所选　Home 复位　单击选择')

    def paintEngine(self):
        return None

    def _init(self):
        if self.view:
            return
        if QApplication.platformName() in ('offscreen','minimal'):
            raise RuntimeError('当前桌面不支持原生 CAD 视口，请使用 Windows 桌面或 X11。')
        self.connection=Aspect_DisplayConnection()
        self.driver=OpenGl_GraphicDriver(self.connection)
        self.viewer=V3d_Viewer(self.driver)
        self.viewer.SetDefaultLights()
        self.viewer.SetLightOn()
        view=self.viewer.CreateView()
        view.SetImmediateUpdate(False)
        handle=int(self.winId())
        if os.name=='nt':
            from OCP.WNT import WNT_Window
            try:
                self.native=WNT_Window(handle)
            except TypeError:
                import ctypes
                capsule=ctypes.pythonapi.PyCapsule_New
                capsule.argtypes=[ctypes.c_void_p,ctypes.c_char_p,ctypes.c_void_p]
                capsule.restype=ctypes.py_object
                self.native=WNT_Window(capsule(handle,None,None))
        else:
            from OCP.Xw import Xw_Window
            self.native=Xw_Window(self.connection,handle)
        view.SetWindow(self.native)
        view.SetBackgroundColor(color((.035,.055,.064)))
        self.context=AIS_InteractiveContext(self.viewer)
        self.context.SetAutomaticHilight(False)
        drawer=self.context.DefaultDrawer()
        drawer.UIsoAspect().SetNumber(0)
        drawer.VIsoAspect().SetNumber(0)
        drawer.SetIsoOnPlane(False)
        drawer.SetFaceBoundaryAspect(Prs3d_LineAspect(color(INK),Aspect_TOL_SOLID,1.1))
        drawer.SetDeviationCoefficient(.0015)
        self.view=view

    def paintEvent(self,event):
        if self.view:
            self._redraw()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if self.view:
            self.view.MustBeResized()
            self._redraw()

    def clear_scene(self):
        if self.context:
            self.context.RemoveAll(False)
        for struct,_,_ in self.lines.values():
            struct.Remove()
        self.lines.clear()
        self.objects.clear()
        self.owners.clear()
        self.visuals.clear()
        self.meshes.clear()
        self.definitions.clear()
        self.locations.clear()
        self.rows.clear()
        self.selection.clear()
        self.reduced.clear()
        self.part_objects.clear()
        self._retired.clear()
        self.hidden=set()
        self.project=None

    def _detach(self,i):
        """Hide one occurrence without destroying objects OCC may still point at."""
        old=self.objects.pop(i,None)
        if old is not None:
            self.owners.pop(old,None)
            try:self.context.Unhilight(old,False)
            except Exception:pass
            try:self.context.Remove(old,False)
            except Exception:pass
            # Keep the wrapper alive: a released AIS object that a selection or
            # segment list still references crashes the next redraw. Restoring a
            # part used to free the mesh object here.
            self._retired.append(old)
        if i in self.lines:
            structure=self.lines.pop(i)[0]
            try:
                structure.Erase()
                structure.Remove()
            except Exception:pass
            self._retired.append(structure)

    def close_view(self):
        """Tear the OCCT viewer down when the window closes.

        ``V3d_View.Remove()`` releases GL resources through the view's own
        context. Once the mesh preview's QOpenGLWidget has been shown that
        context is no longer current, and the release crashes (access violation,
        not catchable) - closing after visiting the preview was enough to kill
        the app. Everything the window owns is saved by now, so the stack is
        leaked rather than released.
        """
        self.clear_scene()
        if self.view is not None:
            state = (self.view, self.context, self.viewer, self.driver, self.native,
                     self.connection)
            _PARKED.append(state)
            _keep_until_exit(*state)
        self.view=self.context=self.native=self.viewer=self.driver=self.connection=None

    def set_scene(self,result,choice,fmt):
        self._init()
        fresh=self.project!=result['project_id']
        if fresh:
            self.clear_scene()
        self.project=result['project_id']
        self.data=result
        if fresh:
            z_up=result.get('up','z')=='z'
            self.nav=Navigator(up=(0,0,1) if z_up else (0,1,0))
            self.nav.set_back((1.,-1.7,1.05) if z_up else (1.,1.05,1.7))
        store=Path(result['store'])
        self.rows={r['id']:r for r in result['tree']}
        if fresh:
            world={}
            for i,r in self.rows.items():
                m=local_matrix(r)
                parent=r['parent']
                world[i]=m if parent is None else world[parent]@m
                if r['definition'] is not None:
                    self.locations[i]=trsf(world[i])
        previous_reduced=self.reduced
        self.reduced={i for i,r in self.rows.items() if r['triangles']<r['source_triangles']}
        for i,r in self.rows.items():
            part=r['definition']
            if part is None:
                continue
            key=r['variant'] if choice!='原始网格' else None
            layout=result['rules'].get(str(i),{}).get('mode','triangles') if choice!='导出预览' or fmt=='FBX' else 'triangles'
            identity=(key,layout if key else '',part)
            if self.visuals.get(i)==identity:
                if (i in previous_reduced)!=(i in self.reduced):
                    self._style(i)
                continue
            if i in self.objects:
                self._detach(i)
            if key:
                mesh_key=(key,layout)
                if mesh_key not in self.meshes:
                    self.meshes[mesh_key]=MeshPresentation(store/(key+'.glb'),layout)
                obj=self.meshes[mesh_key].object()
            else:
                # One AIS object per occurrence, built once and re-displayed on
                # restore. Creating a second XCAFPrs_AISObject on the same label
                # while the first is being torn down is what made 恢复原样 exit.
                obj=self.part_objects.get(i)
                if obj is None:
                    if part not in self.definitions:
                        self.definitions[part] = read_definition(store/f'{part}.xbf')
                    label = self.definitions[part][1]
                    if r.get('color'):
                        style_key = part, tuple(r['color'])
                        if style_key not in self.definitions:
                            self.definitions[style_key] = styled_definition(label, r['color'])
                        label = self.definitions[style_key][1]
                    obj = XCAFPrs_AISObject(label)
                    obj.DispatchStyles()
                    self.part_objects[i]=obj
            obj.SetLocalTransformation(self.locations[i])
            self.objects[i]=obj
            self.owners[obj]=i
            self.visuals[i]=identity
            self._display(i,initial=True)
        active_meshes={(s[0],s[1]) for s in self.visuals.values() if s[0]}
        self.meshes={k:v for k,v in self.meshes.items() if k in active_meshes}
        if fresh:
            self.reset()
        else:
            self._redraw()

    def drop_variant(self,key):
        """Forget every presentation built from ``<key>.glb``.

        Manual mesh edits rewrite that file in place, and the identity check in
        :meth:`set_scene` would otherwise keep showing the mesh from before.
        The old presentation object is parked, not deleted: its AIS object may
        still be referenced by OCCT internals until a frame has been drawn.
        """
        if not key:return
        stale=[name for name in self.meshes if name[0]==key]
        for name in stale:
            retired=self.meshes.pop(name,None)
            if retired is not None:
                self._retired_meshes.append(retired)
        for i,state in list(self.visuals.items()):
            if state[0]!=key:continue
            self._detach(i)
            self.visuals.pop(i,None)
            line=self.lines.pop(i,None)
            if line is not None:
                try:line[0].Remove()
                except Exception:pass

    def _edge_lines(self,i):
        if i not in self.lines:
            key,layout,_=self.visuals[i]
            s=Graphic3d_Structure(self.viewer.StructureManager())
            group=s.NewGroup()
            aspect=Prs3d_LineAspect(color(PALE),Aspect_TOL_SOLID,1.15)
            group.SetGroupPrimitivesAspect(aspect.Aspect())
            for array in self.meshes[key,layout].segments():
                Graphic3d_Group.AddPrimitiveArray(group,array)
            s.SetTransformation(TopLoc_Datum3D(self.locations[i]))
            self.lines[i]=s,group,aspect
        return self.lines[i]

    def _display(self,i,initial=False):
        obj=self.objects[i]
        if i in self.hidden:
            # A hidden part must not keep a highlight presentation either: the
            # reduced/selected tint is a HilightWithColor structure, and Erase()
            # only takes the main presentation down.
            try:
                self.context.Unhilight(obj,False)
            except Exception:
                pass
            self.context.Erase(obj,False)
            if i in self.lines:
                self.lines[i][0].Erase()
            return
        mesh=bool(self.visuals[i][0])
        wire=self.mode=='网格'
        overlay=self.mode=='网格＋实体'
        boundary=bool(overlay and not mesh)
        # A presentation built with the old boundary flag keeps its edge primitive
        # through SetDisplayMode + Redisplay, so switching 网格＋实体 -> 实体 left the
        # CAD wireframe stuck on the solid; remember whether this call flips it and
        # rebuild the presentation in that case.
        boundary_changed=bool(obj.Attributes().FaceBoundaryDraw())!=boundary
        obj.Attributes().SetFaceBoundaryDraw(boundary)
        mode=0 if wire else 1
        if mesh:
            # Empty B-rep face boundaries are drawn separately from the exact FBX polygon edges.
            if wire or overlay:
                self._edge_lines(i)[0].Display()
            elif i in self.lines:
                self.lines[i][0].Erase()
        if initial or boundary_changed or not self.context.IsDisplayed(obj):
            # After Erase() only Display() brings the presentation back;
            # Redisplay() on an erased object is a no-op.  Display() also rebuilds
            # the primitive set, which is what a changed boundary flag needs.
            self.context.Display(obj,mode,0,False)
        else:
            self.context.SetDisplayMode(obj,mode,False)
            self.context.Redisplay(obj,False)
        self._style(i)

    def _style(self,i):
        obj=self.objects[i]
        tint=GREEN if i in self.selection else ORANGE if i in self.reduced else None
        if tint and not (self.visuals[i][0] and self.mode=='网格'):
            from OCP.Prs3d import Prs3d_Drawer
            style=Prs3d_Drawer()
            style.SetColor(color(tint))
            style.SetDisplayMode(0 if self.mode=='网格' else 1)
            self.context.HilightWithColor(obj,style,False)
        else:
            self.context.Unhilight(obj,False)
        if i in self.lines:
            _,group,aspect=self.lines[i]
            aspect.SetColor(color((tint or PALE) if self.mode=='网格' else INK))
            group.SetGroupPrimitivesAspect(aspect.Aspect())

    def display_mode(self,mode):
        if mode==self.mode:
            return
        self.mode=mode
        for i in self.objects:
            self._display(i)
        if self.view:
            self._redraw()

    def set_hidden(self,ids):
        """Hide the given occurrences (isolate / hide converted)."""
        hidden=set(ids)&self.objects.keys()
        if hidden==self.hidden:
            return
        became_visible=self.hidden-hidden
        self.hidden=hidden
        for i in self.objects:
            # Display() is the only call that brings an Erase()d presentation
            # back, so force it for everything that just reappeared.
            self._display(i,initial=i in became_visible)
        if self.view:
            self._redraw()

    def select_nodes(self,ids):
        chosen=set(ids)&self.objects.keys()
        diff=self.selection^chosen
        self.selection=chosen
        for i in diff:
            self._style(i)
        if diff and self.view:
            self._redraw()

    def _bounds(self):
        from OCP.Bnd import Bnd_Box
        from OCP.BRepBndLib import BRepBndLib
        box=Bnd_Box()
        for i in self.selection:
            shape=self.objects[i].Shape().Moved(TopLoc_Location(self.locations[i]))
            BRepBndLib.Add_s(shape,box)
        return box

    def _all_bounds(self):
        from OCP.Bnd import Bnd_Box
        from OCP.BRepBndLib import BRepBndLib
        box=Bnd_Box()
        for i,obj in self.objects.items():
            shape=obj.Shape().Moved(TopLoc_Location(self.locations[i]))
            BRepBndLib.Add_s(shape,box)
        return box

    # -- Godot-style camera -------------------------------------------------
    def _apply_camera(self, redraw=True):
        """Push the navigator state into the OCCT camera."""
        if not self.view:
            return
        _, up, _ = self.nav.basis()
        eye = self.nav.eye()
        cam = self.view.Camera()
        cam.SetProjectionType(Graphic3d_Camera.Projection_Orthographic)
        cam.SetEye(gp_Pnt(float(eye[0]), float(eye[1]), float(eye[2])))
        cam.SetCenter(gp_Pnt(*(float(v) for v in self.nav.pivot)))
        cam.SetUp(gp_Dir(*(float(v) for v in up)))
        cam.SetScale(float(self.nav.world_height()))
        self.view.Invalidate()
        if redraw:
            self._redraw()

    def _redraw(self):
        """Repaint the OCCT view; a rendering failure must never kill the app."""
        if not self.view:
            return
        try:
            self.view.Redraw()
            self.view_error = None
            # One completed frame is enough for the viewer to drop its own
            # references; only then may the retired wrappers be released.
            if self._retired:
                self._retired.clear()
        except Exception as exc:  # noqa: BLE001 - OCCT raises std::exception types
            self.view_error = str(exc)

    def _begin_look(self, position=None):
        self.setCursor(Qt.BlankCursor)
        self.keys.clear()
        # No cursor warping anywhere in a look: moving the pointer ourselves and
        # then measuring its motion makes the OS, the event queue and the
        # physical mouse fight each other, which is what produced the shake.
        # Qt's implicit mouse grab (press -> release) already routes moves to
        # this widget after the pointer leaves it, so the deltas stay honest.
        self.look_last = position if position is not None else self.rect().center()
        self._fly_last = time.monotonic()
        self.fly_timer.start()

    def _end_look(self):
        self.fly_timer.stop()
        self.keys.clear()
        self._fly_last = None
        self.look_last = None
        if self.view and self._look_dirty:
            self._look_dirty = False
            self._apply_camera()
        self.unsetCursor()

    def _stop_navigation(self):
        if self.nav_mode == LOOK:
            self._end_look()
        self.nav_mode = NONE
        self.nav_button = None
        self.press_pos = None
        self.last_pos = None
        self.dragging = False

    def _fly_tick(self):
        if self.nav_mode != LOOK or not self.view:
            self.fly_timer.stop()
            return
        now = time.monotonic()
        dt = min(0.1, max(0.0, now - (self._fly_last or now)))
        self._fly_last = now
        if self.keys:
            mods = QApplication.keyboardModifiers()
            self.nav.fly(self.keys, dt, self.height(),
                         fast=bool(mods & Qt.ShiftModifier),
                         slow=bool(mods & Qt.AltModifier))
        # One camera commit and one redraw per tick: mouse deltas and WASD are
        # both folded into the navigator state, so a burst of mouse events can
        # never paint twice with two different poses.
        if self.keys or self._look_dirty:
            self._look_dirty = False
            self._apply_camera()

    def reset(self, *, redraw=True):
        if not self.view:
            return
        z_up = bool(self.data and self.data.get('up', 'z') == 'z')
        self.nav.set_back((1., -1.7, 1.05) if z_up else (1., 1.05, 1.7))
        box = self._all_bounds()
        if box.IsVoid():
            self.nav.frame((0, 0, 0), 1.0)
        else:
            vals = box.Get()
            self.nav.frame_all(vals[:3], vals[3:], margin=1.15)
        self._apply_camera(redraw=redraw)
        if redraw:
            self.view.ZFitAll()
            self._redraw()

    def frame_all(self):
        """Fit the whole assembly without changing the viewing angle (Maya's A)."""
        if not self.view:
            return
        box = self._all_bounds()
        if box.IsVoid():
            return
        vals = box.Get()
        self.nav.frame_all(vals[:3], vals[3:], margin=1.15)
        self._apply_camera()
        self.view.ZFitAll()
        self._redraw()

    def _retarget_orbit(self):
        """Orbit around the selection, like Max; with none, around the assembly.

        Nothing moves here: the navigator only remembers the scene point the camera
        should turn about.  Re-aiming at press is what made the view flash and jump
        the model to the centre, which is not what Max does.
        """
        box = self._bounds() if self.selection else self._all_bounds()
        if box.IsVoid():
            box = self._all_bounds()
        if box.IsVoid():
            self.nav.set_orbit_center(None)
            return
        vals = box.Get()
        center = np.array([(vals[0] + vals[3]) * 0.5,
                           (vals[1] + vals[4]) * 0.5,
                           (vals[2] + vals[5]) * 0.5], float)
        self.nav.set_orbit_center(center)

    def focus_selection(self):
        if not self.view or not self.selection:
            return
        box = self._bounds()
        if not box.IsVoid():
            vals = box.Get()
            self.nav.frame_all(vals[:3], vals[3:], margin=1.2)
            self._apply_camera()
            self.view.ZFitAll()
            self._redraw()

    def _xy(self,event):
        p=event.position()
        d=self.devicePixelRatioF()
        return (round(p.x()*d),round(p.y()*d))

    def set_axis_view(self,kind):
        # T = top view, F = front view (Z-up CAD world).
        self.nav.set_back((0.,0.,1.) if kind=='top' else (0.,-1.,0.))
        self._apply_camera()

    def _pick(self,event):
        if not self.view or not self.pick_enabled:
            return
        self.context.MoveTo(*self._xy(event),self.view,False)
        obj=self.context.DetectedInteractive() if self.context.HasDetected() else None
        modifiers=event.modifiers()
        mode=('toggle' if modifiers&Qt.ControlModifier else
              'add' if modifiers&Qt.ShiftModifier else 'replace')
        self.nodePicked.emit(self.owners.get(obj),mode)

    def mousePressEvent(self,event):
        self.setFocus()
        self.press_pos=event.position()
        self.last_pos=event.position()
        self.press=event.position().toPoint()
        self.dragging=False
        mods=event.modifiers()
        mode=mode_for_mouse(event.button(),shift=bool(mods&Qt.ShiftModifier),
                            ctrl=bool(mods&Qt.ControlModifier),
                            alt=bool(mods&Qt.AltModifier),
                            left=Qt.LeftButton,middle=Qt.MiddleButton,right=Qt.RightButton)
        if mode!=NONE and self.view:
            self.nav_mode=mode
            self.nav_button=event.button()
            if mode==ORBIT:
                self._retarget_orbit()
            if mode==LOOK:
                self._begin_look(event.position())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        if not self.view:
            return
        pos=event.position()
        if self.nav_mode==LOOK:
            point=pos.toPoint()
            last=self.look_last or point
            dx=point.x()-last.x()
            dy=point.y()-last.y()
            # A focus change or a warped system pointer can deliver one huge
            # jump; never spin on it.
            limit=200
            dx=max(-limit,min(limit,dx))
            dy=max(-limit,min(limit,dy))
            self.look_last=point
            if dx or dy:
                self.nav.look(dx,dy)
                # The 16 ms look tick draws; writing here too would paint the
                # same frame twice and make the motion uneven.
                self._apply_camera(redraw=False)
                self._look_dirty=True
            return
        if self.nav_mode!=NONE:
            # Max lets you press Alt *during* a middle drag to turn the pan into an
            # orbit (and release it to come back).  Re-read the modifiers on every
            # move: the mode is no longer fixed at press time.
            if self.nav_mode in (PAN,ORBIT,ZOOM) and self.nav_button is not None:
                mods=event.modifiers()
                live=mode_for_mouse(self.nav_button,
                                    shift=bool(mods&Qt.ShiftModifier),
                                    ctrl=bool(mods&Qt.ControlModifier),
                                    alt=bool(mods&Qt.AltModifier),
                                    left=Qt.LeftButton,middle=Qt.MiddleButton,right=Qt.RightButton)
                if live in (PAN,ORBIT,ZOOM) and live!=self.nav_mode:
                    self.nav_mode=live
                    if live==ORBIT:
                        self._retarget_orbit()
            if self.last_pos is None:
                self.last_pos=pos
            dx=pos.x()-self.last_pos.x()
            dy=pos.y()-self.last_pos.y()
            if dx or dy:
                if self.nav_mode==ORBIT:
                    self.nav.orbit(dx,dy)
                elif self.nav_mode==PAN:
                    self.nav.pan(dx,dy,self.height())
                elif self.nav_mode==ZOOM:
                    self.nav.zoom_drag(dx,dy)
                self._apply_camera()
            self.last_pos=pos
            if self.press is not None and (pos.toPoint()-self.press).manhattanLength()>=QApplication.startDragDistance():
                self.dragging=True
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self,event):
        if self.nav_mode!=NONE:
            if event.button()==self.nav_button:
                self._stop_navigation()
                event.accept()
                return
            # a second button released while navigating must not end the mode
            super().mouseReleaseEvent(event)
            return
        if event.button()==Qt.LeftButton and self.press_pos is not None and not self.dragging:
            self._pick(event)
        self.press=None
        self.press_pos=None
        self.last_pos=None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self,event):
        if event.button()==Qt.LeftButton:
            self._pick(event)
            self.focus_selection()
            self.press=None
            self.press_pos=None

    def wheelEvent(self,event):
        if self.view:
            delta=event.angleDelta().y() or event.pixelDelta().y()
            if delta:
                self.nav.wheel(delta/120.0)
                self._apply_camera()
        event.accept()

    def keyPressEvent(self,event):
        key=event.key()
        text=event.text().lower()
        maya = active_profile() == PROFILE_MAYA
        if maya:
            # Maya habit: F frames the selection, A frames all, Z is its edit undo
            # (this viewer has no edit undo, so Z does nothing here).
            if key==Qt.Key_F and not event.modifiers():
                self.focus_selection()
                event.accept()
                return
            if key==Qt.Key_A and not event.modifiers() and self.nav_mode!=LOOK:
                self.frame_all()
                event.accept()
                return
            if key==Qt.Key_Z:
                event.accept()
                return
        else:
            # 3ds Max habit: F/T are axis views, Z frames the selection.
            if key==Qt.Key_F and not event.modifiers():
                self.set_axis_view('front')
                event.accept()
                return
            if key==Qt.Key_T and not event.modifiers():
                self.set_axis_view('top')
                event.accept()
                return
            if key==Qt.Key_Z:
                self.focus_selection()
                event.accept()
                return
        if key==Qt.Key_Home:
            self.reset()
        elif key==Qt.Key_Escape:
            self._stop_navigation()
            self.nodePicked.emit(None,'replace')
        elif text in ('w','a','s','d','q','e'):
            self.keys.add(text)
            if self.nav_mode==LOOK and not self.fly_timer.isActive():
                self._fly_last=time.monotonic()
                self.fly_timer.start()
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def keyReleaseEvent(self,event):
        text=event.text().lower()
        if text in ('w','a','s','d','q','e'):
            self.keys.discard(text)
            event.accept()
            return
        super().keyReleaseEvent(event)

    def leaveEvent(self,event):
        if self.nav_mode==LOOK:
            # The pointer is grabbed for the duration of a look, so crossing the
            # edge is normal and must not end the navigate.
            return
        if self.nav_mode!=NONE:
            self._stop_navigation()
        super().leaveEvent(event)

    def focusOutEvent(self,event):
        self._stop_navigation()
        super().focusOutEvent(event)
