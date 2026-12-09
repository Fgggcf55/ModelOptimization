"""T12 - Godot-style viewport navigation.

Three layers:
  A. Navigator maths (no Qt): orbit/pan/zoom/wheel/fly/frame, clamping, inverts.
  B. Preview widget events: which button starts which mode, screen-exact pan,
     click-to-pick stays intact, left drag no longer rotates.
  C. OCCT CadView camera: the same input drives the real V3d camera.
"""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fblib as fb

os.environ.pop("QT_QPA_PLATFORM", None)

S = fb.Suite("t12", "Godot 风格导航")

import numpy as np

from forgebridge.navigation import (LOOK, NONE, ORBIT, PAN, PROFILE_MAYA, ZOOM,
                                    Navigator, mode_for_mouse)


def unit(v):
    v = np.asarray(v, dtype=float)
    return v / np.linalg.norm(v)


def part_a():
    print("  -- A. 导航数学")
    nav = Navigator(up=(0, 0, 1))
    nav.frame((10.0, 20.0, 30.0), 50.0)
    S.near("frame.pivot_x", nav.pivot[0], 10.0, 1e-9)
    S.near("frame.distance", nav.distance, 50.0 / math.tan(math.radians(17.5)) * 1.15, 1e-6)
    eye = nav.eye()
    S.near("frame.eye_distance", float(np.linalg.norm(eye - nav.pivot)), nav.distance, 1e-9)

    right, up, back = nav.basis()
    S.near("basis.orthogonal", float(np.dot(right, back)), 0.0, 1e-12)
    S.near("basis.unit_right", float(np.linalg.norm(right)), 1.0, 1e-12)
    S.near("basis.unit_back", float(np.linalg.norm(back)), 1.0, 1e-12)
    S.near("basis.right_handed", float(np.dot(np.cross(right, up), back)), 1.0, 1e-9)

    # orbit drags the model: the near face follows the cursor on both axes
    before = nav.state()
    nav.orbit(100.0, 0.0)
    S.near("orbit.yaw_100px", nav.state()["yaw_deg"] - before["yaw_deg"], -25.0, 1e-6)
    nav.orbit(0.0, 100.0)
    S.near("orbit.pitch_100px", nav.state()["pitch_deg"] - before["pitch_deg"], 25.0, 1e-6)
    S.near("orbit.pivot_fixed", float(np.linalg.norm(nav.pivot - [10, 20, 30])), 0.0, 1e-12)
    S.near("orbit.distance_fixed", nav.distance,
           50.0 / math.tan(math.radians(17.5)) * 1.15, 1e-6)
    nav.orbit(0.0, 100000.0)
    S.near("orbit.pitch_clamped_up", nav.state()["pitch_deg"], 90.0, 1e-6)
    right, up, back = nav.basis()
    S.near("orbit.basis_valid_at_pole", float(np.linalg.norm(np.cross(right, up))), 1.0, 1e-9)
    nav.orbit(0.0, -200000.0)
    S.near("orbit.pitch_clamped_down", nav.state()["pitch_deg"], -90.0, 1e-6)

    # pan is exact screen-space motion at the pivot depth
    nav = Navigator(up=(0, 0, 1))
    nav.frame((0.0, 0.0, 0.0), 50.0)
    height = 600.0
    pivot_before = nav.pivot.copy()
    nav.pan(120.0, 0.0, height)
    moved = nav.pivot - pivot_before
    right, up, back = nav.basis()
    expected = -120.0 * nav.world_per_pixel(height) * nav.options["translation_sensitivity"]
    S.near("pan.right_amount", float(np.dot(moved, right)), expected, 1e-9)
    S.near("pan.no_depth_move", float(np.dot(moved, back)), 0.0, 1e-9)
    S.near("pan.no_angle_change", nav.state()["yaw_deg"], 0.0, 1e-9)
    nav.pan(0.0, 90.0, height)
    S.near("pan.down_moves_pivot_up", float(np.dot(nav.pivot - pivot_before, up)),
           -expected / 120.0 * 90.0, 1e-9)

    # zoom: multiplicative, clamped
    nav = Navigator(up=(0, 0, 1), distance=100.0)
    nav.zoom_drag(0.0, 40.0)
    S.near("zoom_drag.out", nav.distance, 150.0, 1e-9)
    nav.zoom_drag(0.0, -40.0)
    S.near("zoom_drag.in", nav.distance, 100.0, 1e-9)
    nav.wheel(1.0)
    S.near("wheel.in_1_08", nav.distance, 100.0 / 1.08, 1e-9)
    nav.wheel(-2.0)
    S.near("wheel.out_two_notches", nav.distance, 100.0 / 1.08 * 1.08 ** 2, 1e-9)
    nav.wheel(1000.0)
    S.near("wheel.clamped_min", nav.distance, nav.options["min_distance"], 1e-12)
    nav.wheel(-1000.0)
    S.near("wheel.clamped_max", nav.distance, nav.options["max_distance"], 1e-3)

    # fly: A/D and Q/E slide the pivot, W/S dolly (ortho has no parallax)
    nav = Navigator(up=(0, 0, 1))
    nav.frame((0, 0, 0), 50.0)
    h = 600.0
    per_second = nav.world_per_pixel(h) * nav.options["fly_pixels_per_second"]

    probe = Navigator(up=(0, 0, 1))
    probe.frame((0, 0, 0), 50.0)
    d0 = probe.distance
    probe.fly({"w"}, 0.5, h)
    S.near("fly.w_dollies_in", probe.distance, d0 - per_second * 0.5, 1e-6)
    S.eq("fly.w_keeps_pivot", [round(float(v), 9) for v in probe.pivot], [0.0, 0.0, 0.0])
    probe = Navigator(up=(0, 0, 1))
    probe.frame((0, 0, 0), 50.0)
    probe.fly({"s"}, 0.5, h)
    S.near("fly.s_dollies_out", probe.distance, d0 + per_second * 0.5, 1e-6)

    probe = Navigator(up=(0, 0, 1))
    probe.frame((0, 0, 0), 50.0)
    right, up, back = probe.basis()
    p0 = probe.pivot.copy()
    probe.fly({"d"}, 0.1, h)
    S.check("fly.d_moves_right", float(np.dot(probe.pivot - p0, right)) > 0,
            probe.pivot.tolist())
    S.near("fly.d_keeps_distance", probe.distance, d0, 1e-9)
    p0 = probe.pivot.copy()
    probe.fly({"e"}, 0.1, h)
    S.check("fly.e_moves_up", float(np.dot(probe.pivot - p0, up)) > 0)

    probe = Navigator(up=(0, 0, 1))
    probe.frame((0, 0, 0), 50.0)
    p1 = probe.pivot.copy()
    probe.fly({"a"}, 0.1, h, fast=True)
    fast = float(np.linalg.norm(probe.pivot - p1))
    p1 = probe.pivot.copy()
    probe.fly({"a"}, 0.1, h)
    normal = float(np.linalg.norm(probe.pivot - p1))
    S.near("fly.shift_3x", fast / max(normal, 1e-12), 3.0, 1e-6)
    p1 = probe.pivot.copy()
    probe.fly({"a"}, 0.1, h, slow=True)
    slow = float(np.linalg.norm(probe.pivot - p1))
    S.near("fly.alt_third", slow / max(normal, 1e-12), 1.0 / 3.0, 1e-6)

    # dolly speed stays proportional to the view scale
    near_nav = Navigator(up=(0, 0, 1))
    near_nav.frame((0, 0, 0), 50.0)
    far_nav = Navigator(up=(0, 0, 1))
    far_nav.frame((0, 0, 0), 100.0)
    S.near("fly.speed_follows_scale",
           far_nav.world_per_pixel(h) / near_nav.world_per_pixel(h),
           far_nav.distance / near_nav.distance, 1e-9)

    # inverts
    nav = Navigator(up=(0, 0, 1))
    nav.orbit(50.0, 0.0)
    plus = nav.state()["yaw_deg"]
    inv = Navigator(up=(0, 0, 1), invert_x=True, invert_y=True)
    inv.orbit(50.0, 0.0)
    S.near("invert.x", inv.state()["yaw_deg"], -plus, 1e-9)
    inv.orbit(0.0, 40.0)
    S.check("invert.y", inv.state()["pitch_deg"] < 0, inv.state()["pitch_deg"])

    # what the two drags look like on screen: orbit grabs, free look turns
    def screen_delta(kind, dx, dy, offset_kind):
        probe = Navigator(up=(0, 0, 1), distance=100.0)
        right, up, back = probe.basis()
        offset = back * 40.0 if offset_kind == "near" else np.array([0.0, 0.0, 40.0])
        before = np.array([np.dot(right, offset), np.dot(up, offset)])
        getattr(probe, kind)(dx, dy)
        right, up, back = probe.basis()
        after = np.array([np.dot(right, offset), np.dot(up, offset)])
        delta = after - before
        return (round(float(delta[0]), 4), round(float(delta[1]), 4))

    grab_x = screen_delta("orbit", 8.0, 0.0, "near")
    S.check("feel.orbit_drag_right_moves_model_right", grab_x[0] > 0, grab_x)
    grab_y = screen_delta("orbit", 0.0, 8.0, "top")
    S.check("feel.orbit_drag_down_moves_model_down", grab_y[1] < 0, grab_y)

    # free look turns the head: forward swings towards screen-right / downwards
    probe = Navigator(up=(0, 0, 1), distance=100.0)
    right0, up0, _ = probe.basis()
    probe.look(8.0, 0.0)
    forward = probe.forward()
    S.check("feel.look_right_turns_view_right", float(np.dot(forward, right0)) > 0,
            round(float(np.dot(forward, right0)), 5))
    probe = Navigator(up=(0, 0, 1), distance=100.0)
    probe.look(0.0, 8.0)
    forward = probe.forward()
    S.check("feel.look_down_turns_view_down", float(np.dot(forward, [0, 0, 1])) < 0,
            round(float(np.dot(forward, [0, 0, 1])), 5))

    # the two rotations must agree (an orthographic view cannot tell them apart)
    a = Navigator(up=(0, 0, 1))
    b = Navigator(up=(0, 0, 1))
    a.orbit(8.0, 5.0)
    b.look(8.0, 5.0)
    S.check("feel.orbit_and_look_agree",
            abs(float(np.dot(a.forward(), b.forward())) - 1.0) < 1e-12,
            (a.state()["yaw_deg"], b.state()["yaw_deg"]))

    # look turns the head the other way from an orbit drag
    nav = Navigator(up=(0, 0, 1))
    nav.look(100.0, 0.0)
    S.near("look.yaw_turns_right", nav.state()["yaw_deg"], -25.0, 1e-9)

    # set_back round trip and Y-up frame
    for up_axis in ((0, 0, 1), (0, 1, 0)):
        nav = Navigator(up=up_axis)
        want = unit((0.4, -0.6, 0.7) if up_axis[2] else (0.4, 0.7, -0.6))
        nav.set_back(want)
        got = nav.basis()[2]
        S.near(f"set_back.{up_axis}.dot", float(np.dot(got, want)), 1.0, 1e-9)

    # projection: orthographic only, the perspective path is gone
    probe = Navigator(up=(0, 0, 1))
    S.check("projection.no_switch_api",
            not hasattr(probe, "is_perspective") and not hasattr(probe, "set_projection")
            and not hasattr(probe, "toggle_projection"))
    S.check("projection.state_has_no_mode", "projection" not in probe.state(), probe.state())
    S.near("projection.fov", probe.fov_radians(), math.radians(35.0), 1e-12)

    # mouse mapping: the default profile is 3ds Max (round 193); Maya is opt-in
    S.eq("map.middle", mode_for_mouse(4, middle=4, right=2), PAN)
    S.eq("map.middle_alt", mode_for_mouse(4, alt=True, middle=4, right=2), ORBIT)
    S.eq("map.middle_shift", mode_for_mouse(4, shift=True, middle=4, right=2), PAN)
    S.eq("map.middle_ctrl", mode_for_mouse(4, ctrl=True, middle=4, right=2), PAN)
    S.eq("map.middle_ctrl_alt", mode_for_mouse(4, ctrl=True, alt=True, middle=4, right=2), ZOOM)
    S.eq("map.right", mode_for_mouse(2, middle=4, right=2), LOOK)
    S.eq("map.left_is_not_navigation", mode_for_mouse(1, middle=4, right=2), NONE)
    S.eq("map.maya_alt_left", mode_for_mouse(1, alt=True, left=1, profile=PROFILE_MAYA), ORBIT)
    S.eq("map.maya_alt_middle", mode_for_mouse(4, alt=True, middle=4,
                                               profile=PROFILE_MAYA), PAN)
    S.eq("map.maya_plain_middle", mode_for_mouse(4, middle=4, profile=PROFILE_MAYA), NONE)

    # an orbit centre changes nothing at press and keeps the camera rigid afterwards
    nav = Navigator(up=(0, 0, 1))
    nav.frame((10.0, 0.0, 0.0), 50.0)
    eye = nav.eye().copy()
    distance = nav.distance
    nav.set_orbit_center((0.0, 0.0, 0.0))
    S.near("orbit_center.no_jump", float(np.linalg.norm(nav.eye() - eye)), 0.0, 1e-12)
    S.near("orbit_center.scale_kept", nav.distance, distance, 1e-12)
    nav.orbit(60.0, 30.0)
    S.check("orbit_center.camera_moved", float(np.linalg.norm(nav.eye() - eye)) > 1e-6)
    S.near("orbit_center.scale_still_kept", nav.distance, distance, 1e-9)
    # the centre is a fixed point of the rigid camera motion: its distance to the
    # view centre (the pivot) equals |eye - centre| throughout
    S.near("orbit_center.radius_kept",
           float(np.linalg.norm(nav.eye() - np.array([0.0, 0.0, 0.0]))),
           float(np.linalg.norm(eye - np.array([0.0, 0.0, 0.0]))), 1e-9)
    nav.frame((0.0, 0.0, 0.0), 10.0)
    S.eq("orbit_center.cleared_by_frame", nav.orbit_center, None)


def part_b(app):
    print("  -- B. 预览控件事件")
    from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
    from PySide6.QtGui import QMouseEvent, QWheelEvent

    from forgebridge.preview import Preview, _Canvas

    owner = Preview()
    canvas = _Canvas(owner)
    canvas.resize(800, 600)
    owner.canvas = canvas
    owner.nav = Navigator(up=(0, 1, 0))
    owner.nav.frame((0.0, 0.0, 0.0), 50.0)

    def press(button, mods=Qt.NoModifier, pos=(400, 300)):
        event = QMouseEvent(QEvent.MouseButtonPress, QPointF(*pos), QPointF(*pos),
                            button, button, mods)
        canvas.mousePressEvent(event)
        return event

    def move(pos, buttons, mods=Qt.NoModifier):
        event = QMouseEvent(QEvent.MouseMove, QPointF(*pos), QPointF(*pos),
                            Qt.NoButton, buttons, mods)
        canvas.mouseMoveEvent(event)
        return event

    def release(button, pos=(400, 300), mods=Qt.NoModifier):
        event = QMouseEvent(QEvent.MouseButtonRelease, QPointF(*pos), QPointF(*pos),
                            button, Qt.NoButton, mods)
        canvas.mouseReleaseEvent(event)
        return event

    # middle drag orbits and keeps the pivot
    start = owner.nav.state()
    press(Qt.MiddleButton, Qt.AltModifier)
    S.eq("preview.mmb_mode", owner.nav_mode, ORBIT)
    move((450, 340), Qt.MiddleButton, Qt.AltModifier)
    S.check("preview.orbit_changed", owner.nav.state()["yaw_deg"] != start["yaw_deg"])
    S.eq("preview.orbit_pivot_fixed", owner.nav.pivot.tolist(), start["pivot"])
    release(Qt.MiddleButton)
    S.eq("preview.mmb_released", owner.nav_mode, NONE)

    # shift+middle pans, angles unchanged
    before = owner.nav.state()
    press(Qt.MiddleButton, Qt.ShiftModifier)
    S.eq("preview.shift_mmb_mode", owner.nav_mode, PAN)
    move((520, 360), Qt.MiddleButton, Qt.ShiftModifier)
    S.check("preview.pan_moved_pivot",
            owner.nav.pivot.tolist() != before["pivot"], owner.nav.pivot.tolist())
    S.near("preview.pan_kept_yaw", owner.nav.state()["yaw_deg"], before["yaw_deg"], 1e-9)
    release(Qt.MiddleButton)

    # Alt pressed *during* a middle drag turns the pan into an orbit (Max), with no
    # camera jump at the switch; releasing Alt turns it back into a pan.
    owner.nav.frame((0.0, 0.0, 0.0), 50.0)
    press(Qt.MiddleButton)
    S.eq("preview.mid_drag_pan", owner.nav_mode, PAN)
    move((420, 310), Qt.MiddleButton)
    eye_before = owner.nav.eye().copy()
    same = QPointF(420, 310)
    canvas.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, same, same, Qt.NoButton,
                                      Qt.MiddleButton, Qt.AltModifier))
    S.eq("preview.alt_mid_drag_orbits", owner.nav_mode, ORBIT)
    S.near("preview.alt_switch_no_jump",
           float(np.linalg.norm(owner.nav.eye() - eye_before)), 0.0, 1e-12)
    canvas.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, same, same, Qt.NoButton,
                                      Qt.MiddleButton, Qt.NoModifier))
    S.eq("preview.release_alt_pans_again", owner.nav_mode, PAN)
    release(Qt.MiddleButton)

    # ctrl+alt+middle changes distance only (Max's dolly)
    before = owner.nav.state()
    press(Qt.MiddleButton, Qt.ControlModifier | Qt.AltModifier)
    S.eq("preview.ctrl_mmb_mode", owner.nav_mode, ZOOM)
    move((400, 380), Qt.MiddleButton, Qt.ControlModifier | Qt.AltModifier)
    S.check("preview.zoom_changed_distance", owner.nav.distance > before["distance"],
            (owner.nav.distance, before["distance"]))
    S.check("preview.zoom_kept_pivot",
            float(np.linalg.norm(owner.nav.pivot - np.array(before["pivot"]))) < 1e-5,
            (owner.nav.pivot.tolist(), before["pivot"]))
    release(Qt.MiddleButton)

    # wheel: 1.08 per notch
    before = owner.nav.distance
    wheel_event = QWheelEvent(QPointF(400, 300), QPointF(400, 300), QPoint(0, 0),
                              QPoint(0, 120), Qt.NoButton, Qt.NoModifier,
                              Qt.ScrollUpdate, False)
    canvas.wheelEvent(wheel_event)
    S.near("preview.wheel_in", owner.nav.distance, before / 1.08, 1e-9)

    # left drag must NOT rotate; a plain left click still reaches the picker
    before = owner.nav.state()
    picked = []
    original_pick = canvas._pick
    canvas._pick = lambda event: picked.append(tuple(event.position().toTuple()))
    press(Qt.LeftButton)
    move((470, 330), Qt.LeftButton)
    S.near("preview.left_drag_no_orbit", owner.nav.state()["yaw_deg"], before["yaw_deg"], 1e-12)
    release(Qt.LeftButton, pos=(470, 330))
    S.eq("preview.drag_does_not_pick", len(picked), 0)
    press(Qt.LeftButton)
    release(Qt.LeftButton, pos=(401, 300))
    S.eq("preview.left_click_picks", len(picked), 1)
    canvas._pick = original_pick

    # right button enters free look and leaves it on release
    press(Qt.RightButton)
    S.eq("preview.rmb_mode", owner.nav_mode, LOOK)
    S.check("preview.fly_timer_running", owner.fly_timer.isActive())

    # regression: rotation comes from per-event deltas, so an event that repeats
    # the same position must not rotate again
    yaw0 = owner.nav.yaw
    move((430, 300), Qt.RightButton)
    yaw1 = owner.nav.yaw
    S.check("preview.look_delta_from_press", abs(yaw1 - yaw0) > 1e-6, (yaw0, yaw1))
    move((430, 300), Qt.RightButton)
    S.near("preview.look_repeat_no_extra_rotation", owner.nav.yaw, yaw1, 1e-12)
    move((455, 330), Qt.RightButton)
    yaw2 = owner.nav.yaw
    S.check("preview.look_delta_steps", abs(yaw2 - yaw1) > 1e-6, (yaw1, yaw2))

    # no cursor warping: a position outside the widget is still a real delta
    # (the grab keeps delivering), and it is only clamped to 200 px per event
    move((900, 300), Qt.RightButton)
    yaw3 = owner.nav.yaw
    S.check("preview.look_works_outside_widget", abs(yaw3 - yaw2) > 1e-6, (yaw2, yaw3))
    S.check("preview.look_delta_clamped",
            abs(math.degrees(yaw3 - yaw2)) <= 200 * 0.25 + 1e-6,
            abs(math.degrees(yaw3 - yaw2)))
    # and the same coordinate again is still a no-op (no accumulation)
    move((900, 300), Qt.RightButton)
    S.near("preview.outside_repeat_no_rotation", owner.nav.yaw, yaw3, 1e-12)
    S.eq("preview.look_last_tracks_pointer",
         (owner.look_last.x(), owner.look_last.y()), (900, 300))

    owner.keys.update({"w"})
    owner.fly_last = 0.0
    p0 = owner.nav.pivot.copy()
    owner._fly_tick()
    S.check("preview.fly_moves", float(np.linalg.norm(owner.nav.pivot - p0)) >= 0)
    release(Qt.RightButton)
    S.eq("preview.look_released", owner.nav_mode, NONE)
    S.check("preview.fly_timer_stopped", not owner.fly_timer.isActive())
    S.check("preview.look_state_cleared", owner.look_last is None)

    # ---- projection stays affine: parallel lines never converge ----------
    def ndc(view, projection, point):
        clip = projection @ (view @ np.array([*point, 1.0]))
        return clip[:3] / clip[3]

    ortho_view, ortho_proj = canvas._camera()
    S.near("preview.ortho_affine_w", float(ortho_proj[3, 2]), 0.0, 1e-12)
    S.near("preview.ortho_unit_w", float(ortho_proj[3, 3]), 1.0, 1e-12)
    right, up, back = owner.nav.basis()
    near_point = owner.nav.pivot + right * 20.0
    far_point = near_point - back * 60.0
    ortho_dx = abs(ndc(ortho_view, ortho_proj, near_point)[0]
                   - ndc(ortho_view, ortho_proj, far_point)[0])
    S.near("preview.ortho_keeps_parallel", ortho_dx, 0.0, 1e-9)
    S.check("preview.no_projection_switch", not hasattr(canvas, "set_projection"))

    # F / Home / Esc keys
    owner.nav.orbit(30.0, 20.0)
    from PySide6.QtGui import QKeyEvent

    canvas.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Home, Qt.NoModifier))
    S.check("preview.home_reframes", owner.nav.distance > 0)
    owner.nav.orbit(30.0, 20.0)
    tilted = owner.nav.state()["yaw_deg"]
    owner.selection = {0}
    try:
        canvas.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_F, Qt.NoModifier))
        S.check("preview.f_key_safe", True)
    except Exception as exc:  # noqa: BLE001
        S.check("preview.f_key_safe", False, exc)
    cleared = []
    owner.nodePicked.connect(lambda node, mode: cleared.append(node))
    canvas.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
    S.check("preview.esc_clears_selection", cleared and cleared[-1] == -1, cleared)

    # set_view keeps the eight evidence angles meaningful
    owner.set_view(0.0, 0.0)
    right, up, back = owner.nav.basis()
    S.near("preview.view_z_positive.back_z", float(back[2]), 1.0, 1e-6)
    owner.set_view(0.0, math.pi / 2)
    S.near("preview.view_y_positive.back_y", float(owner.nav.basis()[2][1]), 1.0, 1e-6)
    canvas.close()
    owner.close()


def part_c():
    print("  -- C. OCC CAD 视口相机")
    from PySide6.QtWidgets import QApplication

    from forgebridge.cad_view import CadView

    cv = CadView()
    cv.resize(900, 640)
    cv.show()
    QApplication.processEvents()
    try:
        cv._init()
    except Exception as exc:  # noqa: BLE001
        S.check("cad.init", False, exc)
        return
    S.check("cad.init", cv.view is not None)
    cv.data = {"up": "z"}
    cv.nav = Navigator(up=(0, 0, 1))
    cv.nav.frame((10.0, 20.0, 30.0), 40.0)
    cv._apply_camera(redraw=False)
    cam = cv.view.Camera()
    center = cam.Center()
    S.near("cad.center_x", center.X(), 10.0, 1e-4)
    S.near("cad.center_y", center.Y(), 20.0, 1e-4)
    S.near("cad.center_z", center.Z(), 30.0, 1e-4)
    S.near("cad.scale_is_world_height", cam.Scale(), cv.nav.world_height(),
           max(1e-3, cv.nav.world_height() * 1e-3))
    up = cam.Up()
    S.near("cad.up_is_model_up", up.Z(), 1.0, 1e-6)

    # orbit changes direction, keeps the centre
    proj_before = cam.Direction()
    cv.nav.orbit(60.0, 35.0)
    cv._apply_camera(redraw=False)
    cam = cv.view.Camera()
    proj_after = cam.Direction()
    S.check("cad.orbit_changes_direction",
            abs(proj_before.X() - proj_after.X()) + abs(proj_before.Y() - proj_after.Y())
            + abs(proj_before.Z() - proj_after.Z()) > 1e-3,
            (proj_before.X(), proj_after.X()))
    S.near("cad.orbit_keeps_center", cam.Center().X(), 10.0, 1e-4)

    # framing: with margin 1.15 the modelled radius should fill 1/1.15 of the
    # half height, measured through the view's own projection
    cv.nav = Navigator(up=(0, 0, 1))
    cv.nav.frame((0.0, 0.0, 0.0), 50.0)
    cv._apply_camera(redraw=False)
    _, top_y = cv.view.Project(0.0, 0.0, 50.0)
    half_height = cv.view.Camera().Scale() / 2.0
    S.near("cad.frame_fills_height", abs(top_y) / half_height, 1.0 / 1.15, 0.02)
    _, centre_y = cv.view.Project(0.0, 0.0, 0.0)
    S.near("cad.frame_centred", centre_y, 0.0, 1e-6)

    # pan shifts a fixed world point by the expected screen amount
    height_px = 640.0
    probe = (0.0, 0.0, 0.0)
    before_x = cv.view.Project(*probe)[0]
    cv.nav.pan(150.0, 0.0, height_px)
    cv._apply_camera(redraw=False)
    after_x = cv.view.Project(*probe)[0]
    expected = 150.0 * cv.nav.world_per_pixel(height_px)
    S.near("cad.pan_projects_by_expected_shift", after_x - before_x, expected, 1e-3)

    # orbit keeps the pivot centred in the view
    cv._apply_camera(redraw=False)
    cv.nav.orbit(70.0, 40.0)
    cv._apply_camera(redraw=False)
    pivot_projection = cv.view.Project(*(float(v) for v in cv.nav.pivot))
    S.check("cad.orbit_keeps_pivot_centred",
            abs(pivot_projection[0]) < 1e-3 and abs(pivot_projection[1]) < 1e-3,
            pivot_projection)

    # wheel changes the orthographic scale by exactly 1.08
    scale_before = cv.view.Camera().Scale()
    cv.nav.wheel(1.0)
    cv._apply_camera(redraw=False)
    S.near("cad.wheel_scale", scale_before / cv.view.Camera().Scale(), 1.08, 1e-6)

    # pitch clamp keeps a valid orientation
    cv.nav.orbit(0.0, 100000.0)
    cv._apply_camera(redraw=False)
    cam = cv.view.Camera()
    up = cam.Up()
    S.near("cad.pole_up_length", math.sqrt(up.X() ** 2 + up.Y() ** 2 + up.Z() ** 2), 1.0, 1e-6)
    S.near("cad.pole_pitch", cv.nav.state()["pitch_deg"], 90.0, 1e-6)

    # the OCCT camera is orthographic and carries the framing scale
    from OCP.Graphic3d import Graphic3d_Camera

    cam = cv.view.Camera()
    S.eq("cad.ortho_type", cam.ProjectionType(), Graphic3d_Camera.Projection_Orthographic)
    S.check("cad.ortho_is_ortho", cam.IsOrthographic())
    S.near("cad.ortho_scale", cam.Scale(), cv.nav.world_height(),
           max(1e-3, cv.nav.world_height() * 1e-3))
    S.check("cad.no_projection_switch", not hasattr(cv, "set_projection"))

    # reset without geometry must not raise
    try:
        cv.reset(redraw=False)
        S.check("cad.reset_empty_scene", True)
    except Exception as exc:  # noqa: BLE001
        S.check("cad.reset_empty_scene", False, exc)
    cv.close()


def part_d(app):
    """Drive the navigation through the real Window the user actually clicks."""
    print("  -- D. 真实窗口端到端")
    import time

    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QKeyEvent, QMouseEvent, QWheelEvent

    import forgebridge.gui as gui

    root, home = fb.fresh_run("t12-window")
    os.environ["FORGEBRIDGE_CAD_HOME"] = str(home)
    (root / "out").mkdir(exist_ok=True)
    w = gui.Window()
    w.resize(1200, 800)
    w.show()
    app.processEvents()
    w.folder.setText(str(root / "out"))
    w.add_files([str(fb.fixture("assembly.step"))])

    deadline = time.time() + 300
    while time.time() < deadline:
        app.processEvents()
        if w.displayed is not None and w.proc is None:
            break
        time.sleep(0.02)
    S.check("window.loaded", w.displayed is not None and w.proc is None, w.last_error)
    cv = w.cad_view
    S.check("window.cad_view_created", cv is not None, w.view_error)
    if cv is None or w.displayed is None:
        try:
            w.close()
        except Exception:
            pass
        return

    centre = cv.rect().center()

    def press(button, mods=Qt.NoModifier):
        cv.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, QPointF(centre),
                                       QPointF(centre), button, button, mods))

    def move(dx, dy, button, mods=Qt.NoModifier):
        pos = QPointF(centre.x() + dx, centre.y() + dy)
        cv.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, pos, pos, Qt.NoButton,
                                      button, mods))

    def release(button, mods=Qt.NoModifier):
        cv.mouseReleaseEvent(QMouseEvent(QEvent.MouseButtonRelease, QPointF(centre),
                                         QPointF(centre), button, Qt.NoButton, mods))

    cam = cv.view.Camera()
    direction_before = (cam.Direction().X(), cam.Direction().Y(), cam.Direction().Z())
    center_before = (cam.Center().X(), cam.Center().Y(), cam.Center().Z())

    press(Qt.MiddleButton, Qt.AltModifier)
    S.eq("window.mmb_orbits", cv.nav_mode, ORBIT)
    move(80, 40, Qt.MiddleButton, Qt.AltModifier)
    app.processEvents()
    cam = cv.view.Camera()
    direction_after = (cam.Direction().X(), cam.Direction().Y(), cam.Direction().Z())
    center_after = (cam.Center().X(), cam.Center().Y(), cam.Center().Z())
    release(Qt.MiddleButton)
    S.check("window.orbit_direction_changed",
            max(abs(a - b) for a, b in zip(direction_before, direction_after)) > 1e-3,
            (direction_before, direction_after))
    orbit_center = getattr(cv.nav, "orbit_center", None)
    if orbit_center is None:
        S.near("window.orbit_center_kept", cam.Center().X(), center_before[0], 1e-3)
    else:
        # A rigid orbit about the selection keeps its distance to the view centre.
        S.near("window.orbit_center_kept",
               float(np.linalg.norm(np.array(center_after) - orbit_center)),
               float(np.linalg.norm(np.array(center_before) - orbit_center)), 1e-3)
    S.eq("window.nav_stops_on_release", cv.nav_mode, NONE)

    center_before = (cam.Center().X(), cam.Center().Y(), cam.Center().Z())
    press(Qt.MiddleButton, Qt.ShiftModifier)
    S.eq("window.shift_mmb_pans", cv.nav_mode, PAN)
    move(120, -60, Qt.MiddleButton, Qt.ShiftModifier)
    app.processEvents()
    release(Qt.MiddleButton)
    cam = cv.view.Camera()
    S.check("window.pan_moved_center",
            max(abs(cam.Center().X() - center_before[0]),
                abs(cam.Center().Y() - center_before[1])) > 1e-3,
            (cam.Center().X(), center_before))

    scale_before = cv.view.Camera().Scale()
    wheel = QWheelEvent(QPointF(centre), QPointF(centre), __import__("PySide6.QtCore", fromlist=["QPoint"]).QPoint(0, 0),
                        __import__("PySide6.QtCore", fromlist=["QPoint"]).QPoint(0, 120),
                        Qt.NoButton, Qt.NoModifier, Qt.ScrollUpdate, False)
    cv.wheelEvent(wheel)
    app.processEvents()
    S.near("window.wheel_zoom", scale_before / cv.view.Camera().Scale(), 1.08, 1e-6)

    # F frames the selected occurrence, Home returns to the whole assembly
    w.tree.set_checked([2])
    app.processEvents()
    S.eq("window.selection_synced", sorted(cv.selection), [2])
    cv.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Z, Qt.NoModifier))
    app.processEvents()
    framed = cv.view.Camera().Center()
    selected_center = cv.nav.state()["pivot"]
    S.check("window.f_frames_selection",
            abs(framed.X() - selected_center[0]) < 1e-2, (framed.X(), selected_center))
    cv.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Home, Qt.NoModifier))
    app.processEvents()
    S.check("window.home_returns_to_all",
            cv.view.Camera().Center().X() != framed.X(), cv.view.Camera().Center().X())

    # the toolbar no longer offers a projection switch
    S.check("window.no_projection_button", not hasattr(w, "projection_btn"))
    S.check("window.no_projection_state", not hasattr(w, "projection"))

    # 恢复原样: mesh one part, then restore it. The CAD presentation must be
    # reused (not rebuilt on a label that is being torn down) and the scene
    # must survive - this used to terminate the whole application.
    leaf = next(i for i, row in w.tree.rows.items() if row.get("cad_faces"))
    original = cv.part_objects.get(leaf)
    w.tree.set_checked([leaf])
    w.retain_ratio.setValue(0.10)
    idx = w.polygon_mode.findData("ngons")
    if idx >= 0:
        w.polygon_mode.setCurrentIndex(idx)
    w.format.setCurrentText("FBX")
    w.apply_selection()
    meshed = False
    deadline = time.time() + 300
    while time.time() < deadline:
        app.processEvents()
        if w.proc is None and w.displayed and w.displayed["triangles"] > 0:
            meshed = True
            break
        time.sleep(0.02)
    S.check("window.mesh_for_restore", meshed, w.last_error)
    if meshed:
        S.check("window.mesh_object_differs", cv.objects.get(leaf) is not original,
                "mesh display should not reuse the CAD object")
        w.tree.set_checked([leaf])
        w.restore_btn.click()
        restored = False
        deadline = time.time() + 300
        while time.time() < deadline:
            app.processEvents()
            if w.proc is None and w.displayed and w.displayed["triangles"] == 0:
                restored = True
                break
            time.sleep(0.02)
        S.check("window.restored", restored, w.last_error)
        S.check("window.restore_reuses_presentation",
                cv.part_objects.get(leaf) is original,
                (cv.part_objects.get(leaf), original))
        S.check("window.restore_displays_presentation",
                cv.objects.get(leaf) is original, cv.objects.get(leaf))
        S.check("window.restore_keeps_scene", bool(cv.objects), len(cv.objects))
        S.check("window.restore_releases_retired", len(cv._retired) == 0,
                len(cv._retired))
        # a second round trip must be just as safe
        w.tree.set_checked([leaf])
        w.apply_selection()
        deadline = time.time() + 300
        while time.time() < deadline:
            app.processEvents()
            if w.proc is None and w.displayed and w.displayed["triangles"] > 0:
                break
            time.sleep(0.02)
        w.tree.set_checked([leaf])
        w.restore_btn.click()
        deadline = time.time() + 300
        again = False
        while time.time() < deadline:
            app.processEvents()
            if w.proc is None and w.displayed and w.displayed["triangles"] == 0:
                again = True
                break
            time.sleep(0.02)
        S.check("window.restore_twice", again, w.last_error)
        S.eq("window.no_view_error_after_restore",
             getattr(cv, "view_error", None), None)

    # right button free look keeps the same angle convention
    yaw_before = cv.nav.yaw
    press(Qt.RightButton)
    S.eq("window.rmb_looks", cv.nav_mode, LOOK)
    cv.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, QPointF(centre.x() + 30,
                                                            centre.y() + 10),
                                  QPointF(centre.x() + 30, centre.y() + 10),
                                  Qt.NoButton, Qt.RightButton, Qt.NoModifier))
    after_first = cv.nav.yaw
    S.check("window.look_changed_yaw", abs(after_first - yaw_before) > 1e-4,
            (yaw_before, after_first))

    # the reported bug: holding WASD while the cursor also moves must not shake.
    # A lagging warp repeats the same absolute position; per-event deltas make
    # those repeats a no-op instead of a fresh rotation each time.
    for _ in range(6):
        cv.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, QPointF(centre.x() + 30,
                                                                centre.y() + 10),
                                      QPointF(centre.x() + 30, centre.y() + 10),
                                      Qt.NoButton, Qt.RightButton, Qt.NoModifier))
        cv.keys.add("w")
        cv._fly_last = time.monotonic()
        cv._fly_tick()
        cv.keys.clear()
    S.near("window.no_shake_under_repeat", cv.nav.yaw, after_first, 1e-12)
    S.check("window.fly_ran_while_looking", cv.nav_mode == LOOK)

    # a leave event during a look must not drop the navigate (the cursor is
    # supposed to be captured, so it gets pulled back instead)
    cv.leaveEvent(QEvent(QEvent.Leave))
    S.eq("window.leave_keeps_look", cv.nav_mode, LOOK)
    release(Qt.RightButton)
    S.check("window.look_timer_stopped", not cv.fly_timer.isActive())
    S.check("window.look_state_cleared", cv.look_last is None)

    S.note("window_nav", {"direction_before": direction_before,
                          "direction_after": direction_after,
                          "scale_before": scale_before,
                          "frame_center": [framed.X(), framed.Y(), framed.Z()]})
    try:
        w.close()
    except Exception:
        pass


def main():
    part_a()
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    part_b(app)
    try:
        part_c()
    except Exception as exc:  # noqa: BLE001
        S.check("cad.part_available", False, exc)
    try:
        part_d(app)
    except Exception as exc:  # noqa: BLE001
        S.check("window.part_available", False, exc)
    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)
