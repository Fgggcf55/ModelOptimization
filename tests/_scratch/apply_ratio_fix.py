"""Re-apply the retention-ratio fix; the working tree keeps losing it."""
import io
import sys

P = "app/forgebridge/cad_cells.py"
s = io.open(P, encoding="utf-8").read()


def sub(old, new, count=1):
    global s
    assert s.count(old) == count, (s.count(old), old[:60])
    s = s.replace(old, new, count)


HELPERS = '''def _ring_points(ring, counts, extras):
    """How many distinct points a trim loop's samples give.

    ``counts`` holds cells per edge; a paving line that meets an edge replaces the
    uniform division with explicit parameters, so ask ``extras`` first.
    """
    return sum(
        (len(extras[key]) + 1) if key in extras else counts.get(key, 1)
        for key, _ in ring
    )


def _outlines_hold(faces, counts, extras):
    """Can every trimmed outline still be closed with this angular step?

    A loop of two edges that keep one cell each samples into two points, and a
    wire with no area cannot be turned into a face.  Faces that keep an iso grid
    have no outline to lose, so skip them.
    """
    for _, _, _, loops, sides in faces:
        if sides:
            continue
        for ring in loops:
            if _ring_points(ring, counts, extras) < 3:
                return False
    return True


def _refinable(message):'''

sub("def _refinable(message):", HELPERS)

OLD_SEARCH = '''    initial = policy[0]
    if angle == 0 and estimate > target and initial < 90.0:
        # A retained-triangle target is a ForgeBridge setting. Search the permitted angular
        # range using actual CAD cell counts; a manual angle always takes precedence.
        lo, hi = initial, 90.0
        counts, estimate = _grid_counts(faces, edges, (hi, small, rough), budget, extras)
        if os.environ.get("FB_WIRE_DEBUG"):
            print("[grid] hi %.2f deg -> estimate %d" % (hi, estimate))
        if estimate <= target:
            while hi - lo > 0.25:
                mid = (lo + hi) * 0.5
                candidate, size = _grid_counts(
                    faces, edges, (mid, small, rough), budget, extras
                )
                if size <= target:
                    hi, counts, estimate = mid, candidate, size
                else:
                    lo = mid
        policy = (hi, small, rough)
        trace["angle"] = policy[0]
        # Every probe overwrites the per-side cell counts, and the last probe may be
        # a rejected one; re-read the accepted policy so counts and cells agree.
        counts, estimate = _grid_counts(faces, edges, policy, budget, extras)
'''

NEW_SEARCH = '''    initial = policy[0]
    trace["start"] = initial
    if angle == 0 and estimate > target and initial < 90.0:
        # A retained-triangle target is a ForgeBridge setting. Search the permitted angular
        # range using actual CAD cell counts; a manual angle always takes precedence.
        lo, hi = initial, 90.0
        coarse, size = _grid_counts(faces, edges, (hi, small, rough), budget, extras)
        holds = _outlines_hold(faces, coarse, extras)
        if os.environ.get("FB_WIRE_DEBUG"):
            print(
                "[grid] hi %.2f deg -> estimate %d outlines %s"
                % (hi, size, "close" if holds else "degenerate")
            )
        if size <= target and holds:
            chosen = (hi, coarse, size)
            while hi - lo > 0.25:
                mid = (lo + hi) * 0.5
                candidate, size = _grid_counts(
                    faces, edges, (mid, small, rough), budget, extras
                )
                if size <= target and _outlines_hold(faces, candidate, extras):
                    hi, chosen = mid, (mid, candidate, size)
                else:
                    lo = mid
        else:
            # Nothing in the permitted range holds this target, or the coarsest step
            # has an outline it cannot close.  Take the coarsest step that still
            # closes every outline: stopping at the starting angle would hand a
            # smaller ratio a denser mesh than a larger one.
            chosen = (initial, counts, estimate)
            while hi - lo > 0.25:
                mid = (lo + hi) * 0.5
                candidate, size = _grid_counts(
                    faces, edges, (mid, small, rough), budget, extras
                )
                if _outlines_hold(faces, candidate, extras):
                    hi, chosen = mid, (mid, candidate, size)
                else:
                    lo = mid
        policy = (chosen[0], small, rough)
        trace["angle"] = policy[0]
        # Every probe overwrites the per-side cell counts, and the last probe may be
        # a rejected one; re-read the accepted policy so counts and cells agree.
        counts, estimate = _grid_counts(faces, edges, policy, budget, extras)
'''

sub(OLD_SEARCH, NEW_SEARCH)

sub(
    "            attempt = (max(REFINE_FLOOR, used * 0.5), attempt[1], attempt[2])",
    '''            # Bisect back towards the step the ratio asked for before going below
            # it: a coarse step the budget chose can fail on one plate, and halving
            # from there used to land finer than a larger ratio's step.
            start = trace.get("start") or used
            nxt = (used + start) * 0.5 if used > start + 1e-9 else used * 0.5
            attempt = (max(REFINE_FLOOR, nxt), attempt[1], attempt[2])''',
)

sub(
    '''                "budget_adjusted": policy[0] != initial,''',
    '''                "budget_adjusted": policy[0] != initial,
                # The surfaces have a floor; a ratio below it cannot go lower.
                "target_unreachable": bool(ratio < 1. and estimate > target),''',
)

# --- the measured ladder -------------------------------------------------
WRAPPER = '''def tessellate(encoded, source, triangles, ratio, settings):
    """Tessellate the CAD faces into iso cells, then hold the retention target.

    The angular search works on cell counts, and those bound the paved grid but
    not what the trim path emits inside a face: a cylinder whose rim samples fall
    out of phase loses its cut columns and its Delaunay chords cross the axis, so
    one perfectly valid step can hand back twice the triangles of a finer one.
    Chasing the target through the angle alone therefore runs backwards at small
    ratios -- 1% came out heavier than 2% -- so the step search is followed by a
    measured pass: try the coarsest permitted steps and keep the lightest mesh
    that was actually produced.  A ratio below the floor the surfaces can reach
    then always returns that floor instead of the accident of one angle.
    """
    shape = _read_cached_shape(encoded)
    faces, edges = _faces(shape, tolerant=True)
    result = _refining_tessellate(
        shape, faces, edges, source, triangles, ratio, settings
    )
    if settings[0] or ratio >= 1.:
        return result
    target = math.ceil(len(triangles) * ratio) + 2
    best = result
    for coarse in _COARSER_STEPS:
        if len(best[1]) <= target:
            break
        if coarse <= settings[0] + 1.0:
            continue
        try:
            candidate = _refining_tessellate(
                shape, faces, edges, source, triangles, ratio,
                (coarse, settings[1], settings[2]),
            )
        except CAD_CANDIDATE_ERRORS:
            continue
        if len(candidate[1]) < len(best[1]):
            best = candidate
    if best is not result:
        parameters = best[3]["cad_parameters"]
        parameters["lightest_step_deg"] = parameters["angle_deg"]
        parameters["lightest_triangles"] = len(best[1])
        parameters["searched_steps_deg"] = [settings[0], *_COARSER_STEPS]
    return best


def _refining_tessellate(shape, faces, edges, source, triangles, ratio, settings):
    """Tessellate at one step, halving it if a face cannot be triangulated.
'''

sub(
    '''def tessellate(encoded, source, triangles, ratio, settings):
    """Tessellate the CAD faces into iso cells, refining the step if a face fails.
''',
    WRAPPER,
)

sub(
    '''    Set ``FB_NO_REFINE=1`` to get the previous single-attempt behaviour back.
    """
    shape = _read_cached_shape(encoded)
    faces, edges = _faces(shape, tolerant=True)
    attempt = settings''',
    '''    Set ``FB_NO_REFINE=1`` to get the previous single-attempt behaviour back.
    """
    attempt = settings''',
)

sub(
    "REFINE_FLOOR = 1.0\nREFINE_ROUNDS = 3",
    "REFINE_FLOOR = 1.0\nREFINE_ROUNDS = 3\n# Steps the measured pass tries when the cell search cannot hold the target.\n_COARSER_STEPS = (90.0, 60.0)",
)

io.open(P, "w", encoding="utf-8", newline="\n").write(s)
print("patched", len(s))
