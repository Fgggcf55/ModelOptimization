"""T27 - the two viewport habits map each mouse press to exactly one mode.

The command names are shared; only the bindings differ.  These checks pin the
differences that a user feels first (rotate / pan / dolly buttons) and the rule that
a press never falls through to the other profile: in Maya a plain middle drag is
nothing, not Max's pan.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "app"))

import fblib as fb                      # noqa: E402
from forgebridge import navigation as nav  # noqa: E402

S = fb.Suite("t27", "视口操作习惯：3ds Max / Maya 两套映射")

M, L, R = 4, 1, 2                       # Qt.MiddleButton / LeftButton / RightButton


def main():
    nav.set_active_profile(nav.PROFILE_3DSMAX)
    S.eq("max.middle_pan", nav.mode_for_mouse(M, middle=M), nav.PAN)
    S.eq("max.alt_middle_orbit", nav.mode_for_mouse(M, alt=True, middle=M), nav.ORBIT)
    S.eq("max.ctrl_alt_middle_dolly",
         nav.mode_for_mouse(M, ctrl=True, alt=True, middle=M), nav.ZOOM)
    S.eq("max.right_look", nav.mode_for_mouse(R, right=R), nav.LOOK)
    S.eq("max.plain_left_none", nav.mode_for_mouse(L, left=L), nav.NONE)

    nav.set_active_profile(nav.PROFILE_MAYA)
    S.eq("maya.alt_left_orbit", nav.mode_for_mouse(L, alt=True, left=L), nav.ORBIT)
    S.eq("maya.alt_middle_pan", nav.mode_for_mouse(M, alt=True, middle=M), nav.PAN)
    S.eq("maya.alt_right_dolly", nav.mode_for_mouse(R, alt=True, right=R), nav.ZOOM)
    S.eq("maya.right_look", nav.mode_for_mouse(R, right=R), nav.LOOK)
    S.eq("maya.plain_middle_none", nav.mode_for_mouse(M, middle=M), nav.NONE)
    S.eq("maya.plain_left_none", nav.mode_for_mouse(L, left=L), nav.NONE)

    S.eq("hint.max", nav.nav_hint(nav.PROFILE_3DSMAX).split(" · ")[0], "中键平移")
    S.eq("hint.maya", nav.nav_hint(nav.PROFILE_MAYA).split(" · ")[0], "Alt+左键环绕")

    nav.set_active_profile(nav.PROFILE_3DSMAX)   # leave the process in the default
    S.eq("restored.default", nav.active_profile(), nav.PROFILE_3DSMAX)
    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)
