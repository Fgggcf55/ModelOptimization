"""Defaults and angular decisions verified in the MoI v4 export mesher."""

import math

DEFAULT_SURFACE = (0.0, 0.0, 35.0)  # zero angle links to the part's density control


def slider_angle(position):
    if position <= 0.5:
        return round(35.0 + (12.0 - 35.0) * (2.0 * position), 2)
    return round(12.0 + (3.0 - 12.0) * (2.0 * position - 1.0), 2)


def optimization_rule(position=0.5, mode="ngons"):
    """Settings for a new desktop conversion at this slider position."""
    rule = {"ratio": position, "mode": mode}
    if mode == "ngons":
        rule.update(angle_deg=slider_angle(position), small_mm=0., rough_deg=35.)
    return rule


def angular_limit(angle, rough, minimum, span):
    return max(angle, rough) if minimum > 0 and span < minimum else angle


def surface_settings(rule):
    values = tuple(
        float(rule.get(k, v))
        for k, v in zip(("angle_deg", "small_mm", "rough_deg"), DEFAULT_SURFACE)
    )
    a, s, r = values
    if (
        not all(math.isfinite(x) for x in values)
        or not (a == 0 or 1 <= a <= 90)
        or not 0 <= s <= 1e8
        or not 1 <= r <= 90
    ):
        raise ValueError(
            "曲面角度须为 1–90°（0 为自动），小特征尺寸须为 0–100000000 毫米。"
        )
    return values
