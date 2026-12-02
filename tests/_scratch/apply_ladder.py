"""Add the measured pass that holds the retention target on top of HEAD."""
import io

P = "app/forgebridge/cad_cells.py"
s = io.open(P, encoding="utf-8").read()


def sub(old, new):
    global s
    assert s.count(old) == 1, (s.count(old), old[:70])
    s = s.replace(old, new)


sub(
    "REFINE_FLOOR = 1.0\nREFINE_ROUNDS = 3",
    "REFINE_FLOOR = 1.0\nREFINE_ROUNDS = 3\n"
    "# Steps the measured pass tries when the cell search cannot hold the target.\n"
    "_COARSER_STEPS = (60.0, 90.0)",
)

WRAPPER = '''def tessellate(encoded, source, triangles, ratio, settings):
    """Tessellate the CAD faces into iso cells, then hold the retention target.

    The angular search works on cell counts, and a count bounds the paved grid
    but not what the trim path emits inside a face: a cylinder whose rim samples
    fall out of phase loses its cut columns, its Delaunay chords cross the axis,
    and one perfectly usable step hands back twice the triangles of a finer one.
    Chasing the target through the angle alone therefore runs backwards at small
    ratios -- def 11 (245,010 source triangles) came out 24,614 / 24,614 /
    34,432 / 23,928 / 36,424 at 1/2/5/10/20%.  The step search is followed by a
    measured pass: try the coarsest permitted steps and keep the lightest mesh
    that was actually produced.  A ratio below the floor the surfaces can reach
    then always returns that floor, and never the accident of one angle.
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
    if len(best[1]) > 1.25 * target:
        # Inside a quarter of the target the saving does not pay for re-meshing
        # the whole part at another step.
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
            if candidate[3]["cad_parameters"].get("angle_refined_from_deg"):
                # This step could not be used as asked and had to be refined; an
                # even coarser one will not do better, and every probe re-meshes
                # the whole part.
                break
    parameters = best[3]["cad_parameters"]
    # Measured, not estimated: a retry can raise the mesh past the budget the
    # cell count promised, and the caller reports this to the user.
    parameters["target_unreachable"] = bool(len(best[1]) > target)
    if best is not result:
        parameters["lightest_step_deg"] = parameters["angle_deg"]
        parameters["lightest_triangles"] = len(best[1])
        parameters["steps_tried_deg"] = [settings[0], *_COARSER_STEPS]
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

io.open(P, "w", encoding="utf-8", newline="\n").write(s)
print("patched", len(s))
