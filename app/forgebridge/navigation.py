"""3D viewport navigation, shared by both viewports.

Two selectable habits (Profile A = 3ds Max, Profile B = Maya) share one command set;
only the bindings differ.  The camera model itself follows the Godot 4 Scene view
camera (see the handover spec `godot-scene-camera-spec.md`): orbit, pan, zoom, a
free look while the right button is held, and F to frame the selection.

Two deliberate adaptations for a CAD world measured in millimetres:

* pan is exact screen-space motion (Godot's fixed 1/150 unit per pixel is
  tuned for an editor whose world is normalised; at 0.02 mm..2 m it is either
  useless or hypersensitive),
* fly speed follows the current view scale instead of a fixed 5 units/second,
  for the same reason, and
* W/S dolly instead of translating: an orthographic camera shows no parallax,
  so moving the eye along the view axis would be invisible.

Everything else - the mode state machine, angle clamping, the 1.08 wheel step
and the multiplicative drag zoom - follows the spec literally.
"""
from __future__ import annotations

import math

import numpy as np

NONE, ORBIT, PAN, ZOOM, LOOK = "none", "orbit", "pan", "zoom", "look"

# Two viewport habits, switched from the CAD assembly toolbar.  The command names are
# the same in both; only the mouse/key bindings differ, so nothing is decided inside a
# key handler beyond "which profile is active".
PROFILE_3DSMAX = "3dsmax"
PROFILE_MAYA = "maya"
DEFAULT_PROFILE = PROFILE_3DSMAX
PROFILE_LABELS = {PROFILE_3DSMAX: "3ds Max", PROFILE_MAYA: "Maya"}
PROFILES = (PROFILE_3DSMAX, PROFILE_MAYA)


def normalize_profile(value):
    return PROFILE_MAYA if str(value or "").strip().lower() == PROFILE_MAYA else PROFILE_3DSMAX


_ACTIVE = DEFAULT_PROFILE


def active_profile():
    return _ACTIVE


def set_active_profile(value):
    """Switch the viewport habit; the next mouse press and key use it immediately."""
    global _ACTIVE
    _ACTIVE = normalize_profile(value)
    return _ACTIVE


def nav_hint(profile=None):
    """One-line mouse hint for the given (or active) profile."""
    if (normalize_profile(profile) if profile is not None else _ACTIVE) == PROFILE_MAYA:
        return "Alt+左键环绕 · Alt+中键平移 · Alt+右键或滚轮缩放 · 右键拖拽自由环视"
    return "中键平移 · Alt+中键环绕 · Ctrl+Alt+中键或滚轮缩放 · 右键拖拽自由环视"


DEFAULTS = dict(
    orbit_sensitivity=0.25,      # degrees per pixel
    freelook_sensitivity=0.25,   # degrees per pixel
    translation_sensitivity=1.0,
    wheel_factor=1.08,
    zoom_drag_speed=1.0 / 80.0,
    invert_x=False,
    invert_y=False,
    min_distance=1e-4,
    max_distance=1e7,
    fov_deg=35.0,
    fly_pixels_per_second=320.0,  # adaptation: fly speed = this many pixels/second
    pitch_limit=math.pi / 2.0,
)


def axis_frame(up):
    """Orthonormal (ex, ey, up) with ex x ey = up."""
    up = np.asarray(up, dtype=float)
    up = up / np.linalg.norm(up)
    if abs(up[2]) > 0.5:                 # Z-up CAD world
        ex, ey = np.array([1.0, 0, 0]), np.array([0, 1.0, 0])
    else:                                # Y-up glTF world
        ex, ey = np.array([1.0, 0, 0]), np.array([0, 0, -1.0])
    return ex, ey, up


class Navigator:
    """Orbit camera state: pivot, distance, yaw/pitch (radians)."""

    def __init__(self, up=(0, 0, 1), *, yaw=0.0, pitch=0.0, pivot=None,
                 distance=1.0, **options):
        unknown = set(options) - set(DEFAULTS)
        if unknown:
            raise TypeError("unknown navigation options: " + ", ".join(sorted(unknown)))
        self.options = dict(DEFAULTS, **options)
        self.ex, self.ey, self.up_axis = axis_frame(up)
        self.yaw = float(yaw)
        self.pitch = float(pitch)
        self.pivot = np.zeros(3) if pivot is None else np.asarray(pivot, float).copy()
        self.distance = float(distance)
        # Orbit centre, when it is not the view centre.  Max orbits a selected part
        # without re-aiming the camera: the camera turns around that point rigidly, so
        # pressing the button does not move the picture and the part stays put.  None
        # means the classic look-at orbit around ``pivot``.
        self.orbit_center = None

    # -- construction helpers ---------------------------------------------
    @classmethod
    def from_back(cls, back, up=(0, 0, 1), **kwargs):
        """Build from the pivot->eye direction, e.g. to keep an existing view."""
        nav = cls(up=up, **kwargs)
        nav.set_back(back)
        return nav

    def set_back(self, back):
        back = np.asarray(back, dtype=float)
        norm = np.linalg.norm(back)
        if norm <= 0:
            return
        back = back / norm
        sin_pitch = float(np.dot(back, self.up_axis))
        self.pitch = math.asin(max(-1.0, min(1.0, sin_pitch)))
        # the remaining component lives in the (ex, ey) plane
        self.yaw = math.atan2(float(np.dot(back, self.ey)), float(np.dot(back, self.ex)))
        self.yaw = self._wrap(self.yaw)

    @staticmethod
    def _wrap(angle):
        return (angle + math.pi) % (2.0 * math.pi) - math.pi

    def fov_radians(self):
        return math.radians(self.options["fov_deg"])

    # -- frame -------------------------------------------------------------
    def basis(self):
        """Camera axes in world space: right, up, back (all unit vectors)."""
        cy, sy = math.cos(self.yaw), math.sin(self.yaw)
        cp, sp = math.cos(self.pitch), math.sin(self.pitch)
        back = cp * (cy * self.ex + sy * self.ey) + sp * self.up_axis
        right = -sy * self.ex + cy * self.ey
        up = np.cross(back, right)
        return right, up, back

    def view_rotation(self):
        """World -> view rotation, rows are right/up/back."""
        right, up, back = self.basis()
        return np.array([right, up, back])

    def eye(self):
        return self.pivot + self.basis()[2] * self.distance

    def forward(self):
        return -self.basis()[2]

    # -- input -------------------------------------------------------------
    def orbit(self, dx_px, dy_px):
        """Drag the model: the near face follows the cursor on both axes."""
        rate = math.radians(self.options["orbit_sensitivity"])
        sx = -1.0 if self.options["invert_x"] else 1.0
        sy = -1.0 if self.options["invert_y"] else 1.0
        before = self.view_rotation()
        self.pitch = self._clamp_pitch(self.pitch + dy_px * rate * sy)
        self.yaw = self._wrap(self.yaw - dx_px * rate * sx)
        self._carry_pivot(before)

    def look(self, dx_px, dy_px):
        """Free look: moving right turns the view right, moving down looks down.

        With an orthographic camera this is the same rotation as an orbit (the
        picture cannot tell a moved eye from a moved pivot), so it uses the same
        signs; only the sensitivity and the WASD layer differ.
        """
        rate = math.radians(self.options["freelook_sensitivity"])
        sx = -1.0 if self.options["invert_x"] else 1.0
        sy = -1.0 if self.options["invert_y"] else 1.0
        before = self.view_rotation()
        self.pitch = self._clamp_pitch(self.pitch + dy_px * rate * sy)
        self.yaw = self._wrap(self.yaw - dx_px * rate * sx)
        self._carry_pivot(before)

    def _carry_pivot(self, before):
        """Finish an orbit about a scene point that is not the view centre.

        The camera is a rigid body: turning the view and carrying the pivot by the
        same rotation keeps the orbit centre fixed on screen, the scale unchanged,
        and -- crucially -- pressing the mouse moves nothing.  Without an orbit
        centre this is a no-op and the classic look-at orbit applies.
        """
        if self.orbit_center is None:
            return
        rotation = self.view_rotation().T @ before
        self.pivot = self.orbit_center + rotation @ (self.pivot - self.orbit_center)

    def set_orbit_center(self, center):
        """Orbit about a scene point without moving the camera (Max's habit)."""
        self.orbit_center = None if center is None else np.asarray(center, float)

    def _clamp_pitch(self, value):
        limit = self.options["pitch_limit"]
        return max(-limit, min(limit, value))

    def world_per_pixel(self, viewport_height_px):
        height = max(float(viewport_height_px), 1.0)
        return 2.0 * self.distance * math.tan(math.radians(self.options["fov_deg"]) / 2.0) / height

    def world_height(self):
        """Height of the visible slab in world units (orthographic parallel scale)."""
        return 2.0 * self.distance * math.tan(math.radians(self.options["fov_deg"]) / 2.0)

    def pan(self, dx_px, dy_px, viewport_height_px):
        """Move the pivot so the model follows the cursor exactly."""
        right, up, _ = self.basis()
        step = self.world_per_pixel(viewport_height_px) * self.options["translation_sensitivity"]
        self.pivot = self.pivot - right * dx_px * step + up * dy_px * step

    def zoom_drag(self, dx_px, dy_px):
        speed = self.options["zoom_drag_speed"]
        delta = dy_px
        if delta > 0:
            self.distance *= 1.0 + delta * speed
        elif delta < 0:
            self.distance /= 1.0 - delta * speed
        self._clamp_distance()

    def wheel(self, steps):
        """steps > 0 scrolls up (zoom in); Godot multiplies by 1.08 per notch."""
        factor = float(self.options["wheel_factor"]) ** float(steps)
        self.distance /= factor
        self._clamp_distance()

    def fly(self, keys, dt, viewport_height_px, *, fast=False, slow=False):
        """WASD/QE while free looking.

        A/D and Q/E slide the pivot in the view plane, which an orthographic
        camera shows exactly like Godot shows a translation. W/S would move the
        eye along the view axis, and that is invisible without perspective, so
        they dolly instead: W moves closer (zoom in), S pulls back.
        """
        right, up, back = self.basis()
        move = np.zeros(3)
        if "d" in keys:
            move = move + right
        if "a" in keys:
            move = move - right
        if "e" in keys:
            move = move + up
        if "q" in keys:
            move = move - up
        dolly = (1 if "w" in keys else 0) - (1 if "s" in keys else 0)
        if dolly == 0 and float(np.linalg.norm(move)) <= 1e-9:
            return 0.0
        speed = self.world_per_pixel(viewport_height_px) * self.options["fly_pixels_per_second"]
        if fast:
            speed *= 3.0
        if slow:
            speed *= 1.0 / 3.0
        step = speed * dt
        length = float(np.linalg.norm(move))
        if length > 1e-9:
            self.pivot = self.pivot + move / length * step
        if dolly:
            self.distance -= dolly * step
            self._clamp_distance()
        return speed

    def _clamp_distance(self):
        self.distance = max(self.options["min_distance"],
                            min(self.options["max_distance"], self.distance))

    # -- framing -----------------------------------------------------------
    def frame(self, center, radius, *, margin=1.15):
        self.pivot = np.asarray(center, dtype=float).copy()
        # Framing recentres the view, so the old selection-centred orbit no longer
        # describes what is on screen.
        self.orbit_center = None
        radius = max(float(radius), 1e-6)
        half = math.tan(math.radians(self.options["fov_deg"]) / 2.0)
        self.distance = radius / max(half, 1e-6) * margin
        self._clamp_distance()

    def frame_all(self, low, high, *, margin=1.15):
        low = np.asarray(low, dtype=float)
        high = np.asarray(high, dtype=float)
        self.frame((low + high) / 2.0, float(np.linalg.norm(high - low)) / 2.0, margin=margin)

    # -- reporting ---------------------------------------------------------
    def state(self):
        return {
            "yaw_deg": round(math.degrees(self.yaw), 3),
            "pitch_deg": round(math.degrees(self.pitch), 3),
            "distance": self.distance,
            "pivot": [round(float(v), 6) for v in self.pivot],
            "eye": [round(float(v), 6) for v in self.eye()],
        }


def mode_for_mouse(button, *, shift=False, ctrl=False, alt=False, middle=None,
                   left=None, right=None, profile=None):
    """Map a press to a navigation mode, decided once on press (spec rule 1).

    Profile A (3ds Max): middle drag pans, Alt+middle orbits, Ctrl+Alt+middle
    dollies, the wheel zooms.  Profile B (Maya): Alt+left orbits, Alt+middle pans,
    Alt+right dollies, the wheel zooms.  Right drag is this viewer's own free look
    in both profiles -- neither habit spends the plain right button on navigation,
    so it collides with no menu.  A profile never falls through to the other one:
    F/T/Z and the middle/right buttons mean exactly one thing at a time.
    """
    if (normalize_profile(profile) if profile is not None else _ACTIVE) == PROFILE_MAYA:
        if alt and left is not None and button == left:
            return ORBIT
        if alt and middle is not None and button == middle:
            return PAN
        if alt and right is not None and button == right:
            return ZOOM                      # dolly, same state as the wheel
        if right is not None and button == right:
            return LOOK
        return NONE
    if middle is not None and button == middle:
        if ctrl and alt:
            return ZOOM                      # dolly
        if alt:
            return ORBIT
        return PAN
    if right is not None and button == right:
        return LOOK
    return NONE
