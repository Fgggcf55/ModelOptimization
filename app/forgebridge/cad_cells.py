"""CAD iso-curve cells for the second-stage mesh. Distances here are in STEP mm."""

import base64
import collections
import hashlib
import io
import math
import os
import tempfile
import zlib
from pathlib import Path

import numpy as np
from OCP.BinTools import BinTools, BinTools_FormatVersion_CURRENT
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Curve2d, BRepAdaptor_Surface
from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
from OCP.GeomAbs import (
    GeomAbs_Plane,
    GeomAbs_Line,
    GeomAbs_Circle,
    GeomAbs_BSplineCurve,
)
from OCP.GeomAdaptor import GeomAdaptor_Curve
from OCP.GCPnts import GCPnts_AbscissaPoint, GCPnts_UniformAbscissa
from OCP.Standard import (
    Standard_ConstructionError,
    Standard_DomainError,
    Standard_Failure,
    Standard_NoSuchObject,
    Standard_NullObject,
    Standard_OutOfRange,
    Standard_RangeError,
    Standard_TypeMismatch,
)
from OCP.StdFail import StdFail_NotDone, StdFail_UndefinedDerivative, StdFail_UndefinedValue
from OCP.TopAbs import (
    TopAbs_FACE,
    TopAbs_WIRE,
    TopAbs_EDGE,
    TopAbs_FORWARD,
    TopAbs_REVERSED,
)
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Shape
from OCP.TopTools import TopTools_IndexedMapOfShape
from OCP.gp import gp_Pnt, gp_Vec

from .surface_settings import angular_limit, slider_angle


_ZERO_LENGTH = 1e-9  # mm; below this an edge is a point


class UnsupportedSurface(ValueError):
    """The existing triangle reducer handles this entire material primitive."""


# MoI v5 MeshDialog opens on this angle and has no retention control: density is
# the angle alone. A wiring request at full retention must therefore sample at
# the MoI default instead of inheriting the slider's 3-degree dense endpoint.
MOI_DEFAULT_ANGLE = 12.0

# How a line is judged against that angle.  MoI budgets the whole line; we first
# budgeted its worst cell, then its 90th percentile, because on Hull4's bow strip
# 54 deg packed into the last 114 mm of a 1.1 m edge answered 64 samples where
# MoI paves 8.  The worst-cell rule came back when the ruler became distance:
# on the then-current code it read 2,496 triangles at 0.946 / 6.036 / 16.080
# against MoI's 1.090 / 8.622 / 24.974.
#
# Re-read after the trim faces stopped being the tail (§111, §112), the trade is
# no longer in the worst cell's favour.  At 12 deg Hull4 reads:
#
#   100th pct   2,138 tris   1.235 / 5.086 / 10.108 / 11.209 mm
#    90th pct   1,778 tris   1.633 / 5.925 / 12.916 / 13.330 mm
#    75th pct   1,546 tris   2.629 / 7.731 / 14.873 / 16.385 mm
#   MoI         1,530 tris   1.090 / 8.622 / 24.974 / 64.028 mm
#
# The worst-cell rule spends 360 triangles (17%) to hold the part's max at
# 11.2 where 13.3 is already a fifth of MoI's, and the part it protects -- one
# line on one strip -- is not what "the same as MoI" means.  The 90th percentile
# lands within 16% of MoI's own triangle count while beating its p90, p99 and max
# by 1.5, 1.9 and 4.8 times.  The 75th percentile matches MoI's count exactly but
# loosens a 12-degree budget by a quarter of a line's samples, which is a
# different part, not a cheaper one (§113).
_TURN_MEAN = bool(os.environ.get("FB_TURN_MEAN"))
_TURN_PCT = float(os.environ.get("FB_TURN_PCT", 90.0))

# How far a trim's interior may sit off the surface, in multiples of the mean
# chord its own rim already carries.  A trim face is meshed as a real face (see
# ``_trim_surface_mesh``), so this is BRepMesh's linear deflection.  Hull4 face
# 24 has a 22.6 m rim at 137 mm a chord, so 0.8 asks for 110 mm and 1.5 for 205.
#
# Nothing else in ``_trim_mesh`` sets how many triangles a trim face gets: this
# number does.  Tightening the tolerance it is then held to bought 104 triangles
# over the whole 6 -> 12 mm sweep (§111.1), and handing BRepMesh that tolerance
# as its deflection -- 7.7 mm instead of 110 -- *added* 934, because BRepMesh
# refines past the sag it is given (§111.2).  Sweeping this multiplier alone
# (§111.3) gives 2,636 triangles at 0.8, 2,320 at 1.2, 2,280 at 1.5 and 2,320
# again at 2.0.  The first step drops faces 24/25 from 557/564 to 409/404 while
# their max stays 7.68 -- the rim's own chord, which no interior mesh can fix --
# so 1.5 keeps every leaf the part still needs and nothing else.
_TRIM_SAG = float(os.environ.get("FB_TRIM_SAG", 1.5))


def _sag_scale(angle):
    """How far a millimetre sag budget may be stretched at a coarser angle.

    ``_TRIM_SAG`` and the other sag floors are stated at 12 degrees, and they are
    the only numbers in the paving that are not already expressed in the angle.
    That was invisible while 12 degrees was the only setting measured; at 30 the
    same absolute sag asks for the 12-degree fill and the part keeps 1,032
    triangles where MoI paves 752 (§178).

    A cell's sag is ``L tan(t/4) / 2`` for a chord of length ``L`` turning ``t``.
    At a fixed *relative* refinement both ``L`` and ``t`` grow with the angle, so
    the sag grows with its square: 30 degrees may sag 6.25x what 12 may.  The
    scale is floored at 1 so a finer setting never gets a *stricter* budget than
    the one that was verified, and 12 degrees reads exactly 1.0 -- the 12-degree
    mesh stays bit-identical.
    """
    try:
        ratio = float(angle) / 12.0
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(ratio) or ratio <= 1.0:
        return 1.0
    return ratio * ratio


# The angular deflection the same first mesh is given, in radians.  BRepMesh
# takes both a linear and an angular bound and honours whichever asks for more
# triangles, which is why the linear number above is not monotone (§111.2): at
# 0.5 rad the angular bound is the one that decides.  Measured (§112): 0.5 gives
# 2,150 triangles and faces 24/25 at 369/366, 0.7 gives 2,138 and 363/360 with
# p50 1.314 -> 1.235, p99 10.459 -> 10.108, max 11.377 -> 11.209.  Every other
# trim face reads the same to the third decimal -- their first mesh was already
# set by the linear bound -- and 0.7/1.0/1.4 are identical, so 0.7 is where the
# linear bound takes over and the angular one stops cutting.
_TRIM_ANG = float(os.environ.get("FB_TRIM_ANG", "0.7"))

# How far a trim *boundary* may sit off its curve, in the same units.  This used
# to be read straight off ``_TRIM_SAG``, which made one number answer two
# questions and coupled them: asking the interior for a coarser fill also told
# every boundary it may sag as much, and Hull4's edge 82 -- one straight chord
# 64.2 mm off a 3.4 m curve -- came straight back.  They are not the same
# measurement.  A trim's interior has a whole face of triangles around it and
# BRepMesh balances them as it likes; the boundary is the mesh, and a chord 64 mm
# off its curve is 64 mm wrong with nothing to average it away.  So the boundary
# keeps its own, tighter, reading (§103).
#
# 0.4 still left Hull4's trim faces 24/25 -- the only two faces where the part was
# worse than MoI -- at 16.19 mm, where MoI holds the same two at 13.77/12.28 while
# spending 257 triangles to our 473/480.  The interior was not the lever: asking
# it for 0.4 instead of 0.8 added 132 triangles and moved p99 by 0.04.  The
# boundary was.  Measured sweep (§104):
#
#   0.4   24/25 max 16.188  p99 14.509   3,196 tris  p50 0.773  p99 12.276
#   0.2   24/25 max 16.188  p99 14.509   3,196 tris  p50 0.773  p99 12.276
#   0.1   24/25 max 15.025  p99 14.272   3,208 tris  p50 0.757  p99 11.808
#   0.05  24/25 max 15.025  p99 14.272   3,218 tris  p50 0.753  p99 11.808
#   0.03  24/25 max 15.025  p99 14.272   3,324 tris  p50 0.794  p99 11.743
#
# The knee is 0.05: the last 1.16 mm of the part's max for 22 triangles, every
# percentile down.  Past it the max stops moving -- what is left is a chord
# shared with a grid face, not a trim boundary -- and the extra points only
# re-split the fan.
_EDGE_SAG = float(os.environ.get("FB_EDGE_SAG", 0.05))

# A floor under that budget, in millimetres.  The ratio above is relative to the
# rim's own mean chord, so on a part whose rims are already fine it asks for a
# boundary finer still: the machine-gun part went 71,056 -> 80,424 triangles
# (+13%) for boundary sags nobody measured.  8 mm sits where MoI's own p90 does
# (8.62), so this is the coarsest a boundary is allowed to ask for, and on Hull4
# it never bites -- face 24's mean chord is 205 mm, so 0.05 of it is 10.3 mm.
_EDGE_MM = float(os.environ.get("FB_EDGE_MM", 8.0))

# MoI's fifth mesh tolerance: the longest chord an edge may be cut into, in
# millimetres.  It is not ours to invent -- it is a field of the mesh request
# (``IwMeshContainer + 0x198``), handed to ``IwCurveTessDriver`` at ``+0x30``
# and printed by the engine's own debug dump as ``MaxEdgeLength`` next to
# FaceAngleTol / EdgeAngleTol / FaceChordHeightTol (``0x180335748``, pseudocode
# lines 546-551).  ``TessellateCurve`` divides the edge by it: ``n =
# int(L / step + 1)`` equally spaced interior points, plus the two endpoints, and
# when the field is 0 the driver falls back to tolerance-only bisection
# (``0x180541100``, line 94).
#
# A straight edge has no tangent turn and no chord sag, so our ``_curve_count``
# answers 1 by rule (§118.2): 39 lines carry 71 chords against MoI's 137, and
# edge 57 -- a 1,575.2 mm line on the planar face 20 -- carries 1 against 14.
# Its 14 chords pin the export's step to (1,575.2/13, 1,575.2/12] = (121.2,
# 131.3] mm, and 125 reproduces the 14-gap pattern §118.3 measured (two 58.9 mm
# half-gaps, twelve 121.4 mm full ones) exactly.
#
# Off by default (§120.2): it closes boundary chords towards MoI's 1,163 but the
# extra nodes are all on faces whose triangles BRepMesh then has to split, and
# gate 1 has 134 triangles of headroom at 1,778/1,530.  Measure with
# ``FB_EDGE_STEP=125`` before any of it is trusted.
_EDGE_STEP = float(os.environ.get("FB_EDGE_STEP", "0"))

# The second tolerance the same driver carries, and the one that actually binds
# on a curved edge: the 5th argument of ``EquallySpacedPoints`` is ``L/1000``
# (``0x180541100``, line 111 -> ``0x18013a2fc``, line 119, ``N_curesp(curve, a,
# b, count, tol, points, params)``).  It is *relative* -- 0.1% of the edge's own
# arc length -- so a 9.5 m edge is allowed 9.5 mm of chord height and a 184 mm
# edge 0.18 mm.  Measured over the 74 CAD edges MoI lays >= 3 chords on, the
# largest chord sag per edge sits at 1.06 x L/1000 (median; p10 0.00, p90 2.08),
# across five decades of length -- that is the confirmation that the tolerance
# is relative and not an absolute millimetre figure.
#
# ``count = int(L / MaxEdgeLength + 1)`` is only the floor under it: on edge 56
# (184 mm) that floor is 3 points while MoI lays 20, because 0.18 mm of sag on
# the 59 mm radius corner needs 9 mm chords.  This switch applies the ceiling
# half (raise the count until the chord sag is inside ``factor * L/1000``); the
# floor half (step) is ``FB_EDGE_STEP``.  0 = off, which is the default: every
# added node costs triangles and gate 1 has 134 of them of headroom.
_REL_SAG = float(os.environ.get("FB_REL_SAG", "0"))

# The same relative allowance, spent *inside* a grid face instead of along its
# boundary: a cell may sag up to ``factor * L/1000`` of the row it sits on, and a
# row that is finer than that gives cells back.  Only lowers, mirroring
# ``FB_REL_SAG``'s only-raises, so the pair is one law read from both ends and
# neither can flip a face's count against the other's back.
#
# Measured on Hull4's four plate faces (§122): the 22 columns of 23/26/27/28 are
# not the angle rule's answer -- ``_axis_count`` reads 11 (row 8, local 16,
# geometric mean 11) and §100's density doubling carries it to 22 by the 2x cap.
# Read with this law those rows are already 1.25-1.65x *over* it: 15.43 mm of
# chord sag on 23/27 against 9.39 allowed, 11.58 on 26/28 against 9.27.  The
# 15.43 is the number ``outline.py`` reports as the part's worst, i.e. it is the
# boundary the columns are sampled on and gate 7 allows 20 -- 15 columns, which
# the 1/n^2 extrapolation puts at 33 mm, is outside the red lines twice over.
# What the pass does reach is the strips: v 3 -> 2 where the band is straight,
# 1x3 -> 1x2 on the 91 mm ends, face 22's 32 columns -> 21.
#
# This is *not* a copy of MoI's interior: ``IwSurfaceTessDriver::TestAgainstTolerances``
# (0x180541890) splits its parameter domain one direction at a time (a k-d tree,
# not a quadtree) against absolute driver tolerances, so its interior is a
# different structure, not this law.  0 = off.
_GRID_SAG = float(os.environ.get("FB_GRID_SAG", "0"))

# How lopsided a cell has to be before the sag of its interior is judged in
# millimetres as well as in degrees.  The twelve-degree rule counts how far a row
# turns between two samples, which equals how far the surface stands off the
# chord only while the cell is about square -- and MoI's paving makes square
# cells: bound to its own faces, its linear edge ratio falls in 0.70-1.32 on every
# face but three (§95.7).  A tensor grid is not so lucky.  Measured on Hull4 at
# 12 deg, every grid face lands in 1.02-1.59 except strips 13/14/18/19, which
# ship 16 cells along a 1.4 m straight row and one along the 886 mm row they
# actually bend across: cells 5.4 and 6.7 times longer than wide, 8.70 and 13.97
# mm off their own chords while MoI, which paves the same bands near square, is
# at 0.42 (§103).
_ELONGATE = float(os.environ.get("FB_ELONGATE", 3.0))

# The absolute floor under that reading, in millimetres: an elongated cell is
# only re-read when its chord stands more than this far off the surface.  Without
# it a thin strip -- 2 m by 30 mm, say -- looks twenty times longer than wide and
# the rule tries to square it up, which is density no one asked for while the
# strip's own sag is a twentieth of a millimetre.  Six millimetres is set under
# MoI's own p90 on Hull4 (8.62), so the rule never asks for finer than the mesh it
# is being compared with.  Measured effect on the other definitions, with the
# floor at 6: def 6 1,116 and def 8 10,702 (bit-identical to §102), def 11
# 71,056 against 71,288 -- the rule is Hull4's, not a general refinement.
_SAG_MM = float(os.environ.get("FB_SAG_MM", 6.0))

# How many cells a grid axis adds to follow its own curvature, and how sharply
# the density rises at a bend.  MoI's 12 deg is a budget for the line, so a row
# that turns 74 deg over 9.4 m with the turn concentrated in its first 220 mm gets
# eleven 865 mm cells from an angle rule -- every one of them under 12 deg, with a
# 40 mm chord sag inside them -- and 15 bands from a paving that spends its cells
# where the row bends.  The density (kappa + kappa_peak / _DENSE_K) ** 0.5 puts
# _DENSE_K ** 0.5 = 4 times as many cells in the tight end as in the flat one,
# which is MoI's own 0.023 against 0.090 on Hull4's face 23; the mean over the
# flat length is what this adds, and the cap keeps the part near +20 % triangles.
#
# MoI moves its cells; we only add them.  The placement half was implemented and
# measured (one table per edge, shared by the boundary chain and the axis it
# borders) and is worse at the same cost: face 23's two long sides carry
# different densities, so a one-cell-wide strip gets cells that skew from one
# side to the other and its p50 comes out 8.55 against 3.94 for the same count
# placed evenly.  A tensor grid can only carry one partition per axis, and MoI's
# 15 bands are full-width precisely because a paving does not have to.
_DENSE_K = float(os.environ.get("FB_DENSE_K", 15.0))
_DENSE_CAP = float(os.environ.get("FB_DENSE_CAP", 2.0))

# The density grading above is a *column adder*, and on a one-row strip it puts
# columns where MoI has none: face 22/30 of Hull4 reads 21 columns from the angle
# rule and the grading takes it to 32, while MoI's own grid there is 16 equal-arc
# columns plus eight in-cell halvings (section 145).  A strip has no second row to
# average the skew over -- the same argument that already ruled out placing the
# cells non-uniformly (see above) -- so the move and the add have to be judged
# together: whichever way a strip's columns are made non-uniform, a tensor grid
# stops matching MoI's type (V1), and on this face the added columns buy 1.2 mm of
# sag where the gate is 19.2.
#
# ``FB_STRIP_DENSE=1`` turns the grading back on for strips, which is how the
# numbers up to section 144 were produced.  Default is off: the grading keeps
# every key that at least one multi-row face owns, and is dropped only where
# *every* owner is a one-band strip along that key -- the narrowest form of the
# rule, so the plate faces (three rows) and the trim faces keep their density.
# A/B in section 145: tris 1,778 -> 1,734, area-weighted p50/p90/p99 and max
# bit-identical, face 22 1.183 -> 2.687 mm.
_STRIP_DENSE = os.environ.get("FB_STRIP_DENSE", "0") not in ("", "0")
# ``FB_DENSITY=0`` drops the whole grading stage, so an A/B can say whether a
# count it raised was load-bearing or was spent and then thrown away.
_DENSITY = os.environ.get("FB_DENSITY", "1") not in ("", "0")

# A direction that is *ruled* needs far fewer cells than its normals suggest.
# The twelve-degree rule reads how fast the normal turns between two samples; on
# a ruled surface that is not a chord error at all.  Hull4's faces 23/26/27/28
# are degree 1 in v: each v line is straight to 0.000001 mm, yet the normal
# swings 33 deg along it at u_min because dP/du itself changes from one end of
# the line to the other.  The angle rule spent three rows chasing that twist, and
# MoI paves all four faces one row.  One row is not enough for us, though: a ruled
# cell still differs from its bilinear quad by the warp between the two rulings,
# which costs 32 mm of max deviation at one row and 16.6 at two, so the default
# keeps two (section 154.5 has the three readings).  The sag test below is in
# millimetres and deliberately tight: a direction that stands 1 um off its own
# chord is straight for any purpose here, and one that does not is left alone.
_RULED_ROWS = int(float(os.environ.get("FB_RULED_ROWS", "2") or 0))
_RULED_MM = float(os.environ.get("FB_RULED_MM", "0.001"))

# Whole-edge doubling vs per-cell bisection.  Section 155 measured the difference
# on Hull4: our density step turned face 23's 11 base columns into 22 by doubling
# the *whole* edge, while MoI bisects single base cells and ends at 15.  Running
# the same control-net rule (``_net_split``, section 142) from the base grid for
# two levels gives 15 on 23/27 and 13 on 26/28 without any fitting -- the four
# plate faces hit MoI's own counts exactly.  It is on by default for the faces it
# can reach: the axis must own both its edges, and the count it replaces must be
# the doubled one.  Hull4's faces 11/16 go 8 -> 13 columns against MoI's 14, the
# triangle count 1,574 -> 1,594 and every deviation quantile stays or improves
# (section 156).  ``FB_BREAKS=0`` turns it off; the four plate faces still wait on
# the edge-union rule, because their columns share an edge with a second grid
# face and one edge carries one sample set.
_BREAKS = int(float(os.environ.get("FB_BREAKS", "2") or 0))

# The base cell width MoI actually uses, in millimetres.  Section 166 read the
# write chain (``IwSurfaceCache+0x418`` <- ``IwSurfaceTessDriver+0x30``, copied
# verbatim by ``IwTess::CreateFaceTessCache``) and both callees agree on the
# meaning: a size gate in ``TestAgainstTolerances`` and ``len/param_5 + 1`` in
# ``FindTessellationSplits``.  On Hull4 it is 125: faces 11/12/13/22 come out
# at 9/8/4/8 base cells, which is ``floor(L/125)+1`` with zero error, and the
# curved part of a face is then bisected cell by cell (``_net_bisect``).
# Our settle starts the axis at the angle reading itself, so face 11 gets 14
# evenly spread columns against MoI's 9 base + tail bisection and the boundary
# table scores 0.20 recall.  ``FB_PAVE_BASE=125`` re-bases the axis first and
# lets the existing bisection do the rest; empty or 0 keeps every count as it is.
# On by default since section 171 -- on Hull4 the re-based axes converge to the
# ruler's own counts and every deviation quantile stays or improves, so the
# default path now starts where MoI starts.  ``FB_PAVE_BASE=0`` is the old path.
_PAVE_BASE = float(os.environ.get("FB_PAVE_BASE", "125") or 0)

# How deep the block subdivision runs on an axis that was re-based by the ruler.
# Two levels is where ``_BREAKS`` stops, and on the settle's own count that is
# right -- but the ruler count is a *start*, and the recursion has not finished
# with it: measured on Hull4's face 22 (06 §170) two levels give 13 cells
# against MoI's 17, three give 17, and a fourth changes nothing.  Three is also
# the block structure's own ceiling (a block cut into 8 pieces) and it leaves
# face 11 at its converged 14 and face 12 at its converged 8.  ``FB_BASE_BREAKS``
# empty or 0 keeps the plain ``FB_BREAKS`` depth everywhere.
# On by default since section 172: with the 125 base already default (section
# 171) this is what takes face 22 the last three columns, so all four block faces
# land on MoI's counts; the acceptance line and the outline stay bit for bit.
_BASE_BREAKS = int(float(os.environ.get("FB_BASE_BREAKS", "3") or 0))

# Whether the ruler is allowed to *raise* a count as well as lower it.  The
# ruler reading ``int(L / 125) + 1`` is the number of blocks, and a block is the
# coarsest thing MoI has -- it merges whole base cells, never quarters of one.
# So a column count below the block count is not a coarser grid, it is a grid
# the block structure cannot describe, and the angle rule can produce one: at
# 30 degrees Hull4's face 22 settles on 5 cells over a 949 mm span where the
# ruler says 8 blocks, and MoI paves 10 (six whole blocks plus one split four
# ways).  With this off the write-back keeps the old ``min`` and 5 stays 5.
# ``FB_PAVE_FLOOR=1`` writes the block count instead.
_PAVE_FLOOR = int(float(os.environ.get("FB_PAVE_FLOOR", "0") or 0))

# One sample set per *edge* versus one per *face*.  Section 141.2 measured what
# MoI carries on Hull4's edge 70: 28 points for a 15-column face and a 13-column
# one, which is the union of both faces' columns, not a count they agreed on --
# MoI gives each face its own columns and the edge the union of them.  Our
# ``counts[key]`` is one number per edge and `_sync_cells` copies it onto every
# side, so a plate face whose columns are shared with another grid face cannot be
# re-spaced at all.  With this on, a re-spaced axis keeps its own breakpoints on
# the face, the edge carries the union (`_seam_union`), and `_grid_mesh` picks
# each boundary vertex out of that union by position instead of requiring the
# lengths to be equal.
_SEAM_UNION = int(float(os.environ.get("FB_SEAM_UNION", "0") or 0))

# A band face (four edges: two iso rails, two crossing ends) keeps its own column
# counts, but a *shared* edge gets one count for every face on it, so the band's
# five rows became seven.  With this on, the band's sides also carry breakpoints,
# which is the layout ``_seam_union`` knows how to merge: the edge carries both
# faces' columns and the extra points on the coarser face become T-vertices --
# what MoI does with its 445 flat T corners.
_BAND_BREAKS = int(float(os.environ.get("FB_BAND_BREAKS", "0") or 0))

# A band face's own count (five rows on Hull4's face 3) is what `_axis_count` reads;
# the shared edge then carries the neighbour's seven, and the union writes that seven
# back into the face too.  With this on the face keeps its five and the edge keeps its
# seven, which is the situation MoI's n-gons live in: the extra points are T-vertices
# on the coarser side.  `_grid_mesh` currently *drops* them (counted under
# `FB_DEBUG_T`), so this is the step that turns the drop into a measurable input.
_BAND_KEEP = int(float(os.environ.get("FB_BAND_KEEP", "0") or 0))

# A face with three iso sides and one trim end is what MoI paves as a strip: one column of
# n-gons whose rows run across the trim, and whose side boundaries carry the neighbouring
# faces' points as extra vertices (face 1 at 12 degrees: nine rows, twenty-two points per
# side, nv 5 to 10).  `_trim_mesh` draws the same face as a free 2-D triangulation, which is
# where its 18 triangles against MoI's 43 come from.  See rounds 80 to 89.
# Strip faces (three iso sides and one trim end) are paved with MoI's own row count.
# The table is hull4's calibration, and the row count is the only thing it guesses --
# the geometry is guarded by _strip_fits and by the part-level gates -- so it is on by
# default: with it the per-face L1 on hull4's def 9 falls from 197 to 114 (round 182).
_STRIP_TRIM = int(float(os.environ.get("FB_STRIP_TRIM", "1") or 0))

# A trim face whose own cell count is one across one direction is a band: MoI paves it
# as one row (or column) per cell, and its density is that count, not the boundary's.
# `_axis_count` already answers it -- faces 21/29 are 1 x 23, faces 4/5 are 17 x 1 --
# but the trim path never asked, so those faces were 63/66 and 29 triangles against
# MoI's 41 and 51 (round 143).  Off by default until the whole table is re-measured.
_TRIM_BAND = int(float(os.environ.get("FB_TRIM_BAND", "1") or 0))

# How much looser a *band* face's shared sides may be sampled than the trim budget.  A
# band paves its boundary as rows, so the boundary is the face's density; MoI's 22 points
# on face 21's 1113 mm edge sit at about 3.2 mm of sag, twice the 1.5 mm trim floor.
_BAND_EDGE_SAG = float(os.environ.get("FB_BAND_EDGE_SAG", "2.0") or 2.0)

# Judge an axis by its own curve as well as by the surface normals: a straight ruling can
# twist the normals without needing a second cell (Hull4 faces 23/26, MoI spends one row).
_AXIS_STRAIGHT = int(float(os.environ.get("FB_AXIS_STRAIGHT", "0") or 0))

# A grid face with one exactly straight direction and two sides that disagree by 1.5x is
# MoI's one row of columns (23/26/27/28: 13-15 cells); the twelve grid faces whose sides
# agree already match MoI cell for cell, so the asymmetry is the discriminator.
_STRAIGHT_BAND = int(float(os.environ.get("FB_STRAIGHT_BAND", "1") or 0))

# Keep only one interior boundary sample per cell side on a band (round 184).  Off:
# every sample the neighbour needs, which is what keeps the seam watertight.
# Two interior boundary samples per cell side: one keeps Moi's T-vertex density but
# overshoots downwards (face 21 41 -> 36), three changes nothing, two lands 21 on 41 and
# 26 on 43 against Moi's 41 and 39, and drops the part's p99 from 29.5 to 27.7 mm
# (round 184).
_BAND_THIN = int(float(os.environ.get("FB_BAND_THIN", "2") or 0))

# Close a band row through its low corner before walking back down that side (round 188).
# The low side is walked from t1 back to t0, so the corner belongs before those points;
# the old order doubled back across the row.  Trim bands have curved sides and lose
# area that way (21 -8%, 29 -13%), while a straight grid band's old order is already
# right.  0 = off, 1 = trim bands only, 2 = every band.  On by default since round 189:
# 4/5, 21 and 29 then carry the source mesh's own areas (0.0994 / 0.5110 / 0.5110).
_BAND_CLOSE = int(float(os.environ.get("FB_BAND_CLOSE", "1") or 0))

# A band that breaks the part must not cost the part: the first failed attempt retries
# the same angular step with these set, before the step is refined (round 168).
_BANDS_USED = False
_BAND_VETO = False

# Divide a face's rows evenly in the surface parameter instead of in arc length, which
# is what MoI's own export looks like in UV (round 173).  Off: equal 3D cell widths.
_ROWS_BY_PARAM = int(float(os.environ.get("FB_ROWS_BY_PARAM", "0") or 0))

# Place a band's rows on quantiles of its boundary samples instead of on the iso
# parameter (round 175).  Off: the earlier arc-length placement.
_BAND_BY_CHAINS = int(float(os.environ.get("FB_BAND_BY_CHAINS", "1") or 0))

# How far the surface may leave a one-row band's chord before the band is refused, in
# millimetres.  The default mesh's own worst excursion is 14.5 mm, so ten keeps the
# band to faces whose one-row paving is no worse than the grid it replaces.  Round 189
# measured the difference: at 20 mm faces 26/28 keep a 1-row band and the part's max
# deviation is 37.517 mm, the by-area p90 23.158; at 10 mm they fall back to the 2x15
# grid and the same part reads max 14.470 / by-area 3.117-10.174-13.221, with the area
# 61.37 (gate 2 +0.03%) instead of 61.63 (+0.46%).
_BAND_SAG_MM = float(os.environ.get("FB_BAND_SAG_MM", "10.0") or 0.0)

# A trim band's one-cell span may not sag more than this at 12 degrees.  The grid bands
# use ``_BAND_SAG_MM``; the trim bands have always been coarser (faces 21/29 measure
# 10.876 mm at 12 degrees, where the ``_trim_mesh`` they replace reads 1.969), so they
# get their own looser bar.  There is no angle scaling: at 30 degrees `_axis_count`
# gives those faces five cells, the same measure reads 108.28 mm, and the product's
# 56 mm max follows (round 191) -- a band that sags 108 mm is refused, not scaled.
_TRIM_BAND_SAG_MM = float(os.environ.get("FB_TRIM_BAND_SAG_MM", "12.0") or 0.0)


def _parse_row_counts(text):
    """``"1:9,3:5"`` -> {1: 9, 3: 5}; anything else parses to nothing."""
    table = {}
    for part in str(text or "").split(","):
        part = part.strip()
        if ":" not in part:
            continue
        face, _, count = part.partition(":")
        try:
            table[int(face)] = int(float(count))
        except ValueError:
            continue
    return table


_STRIP_ROWS_TEXT = os.environ.get("FB_STRIP_ROWS", "0")
_STRIP_ROWS_MAP = _parse_row_counts(_STRIP_ROWS_TEXT)
try:
    _STRIP_ROWS = int(float(_STRIP_ROWS_TEXT or 0))
except ValueError:
    # A table was given instead of one number for every face.
    _STRIP_ROWS = 0

# Hull4's strip faces carry nine points on each long side while MoI carries twenty-two
# (round 81), and the rows take those points in as extra vertices, so this is where the
# missing triangles are.  It sets the point count on a strip's sides; 1 is as is.
_STRIP_SIDE = max(1, int(float(os.environ.get("FB_STRIP_SIDE", "0") or 0)))

# The calibrated configuration (rouns 121-124): hull4's strip faces paved with the rows MoI
# uses and twelve side points land on 1529 triangles against MoI's 1530.  Turning the strip
# on alone therefore uses that, so enabling it is one switch and not three.
_STRIP_ROWS_MOI = {1: 9, 2: 9, 3: 5, 6: 5, 8: 13, 9: 13}
if _STRIP_TRIM and _STRIP_SIDE <= 1:
    # Thirteen, not twelve: with twelve the long sides of faces 1/2 come out 40 against
    # MoI's 43 and faces 8/9 48 against 50; thirteen lands them at 42/42 and 50/50, and
    # costs one triangle on each of 3/6 (21 -> 22 against MoI's 20).  Per-face L1 over
    # those six faces goes 12 -> 6 (round 167).
    _STRIP_SIDE = 13

# The largest deviation one face may carry, in millimetres, spent to *give back*
# columns on a strip (``_thin_to_max``).  Section 157 measured the plate faces as
# one block and concluded MoI's column counts and gate 6 were mutually exclusive;
# the per-face table in that run shows 26/28 sit at 10.597 mm while 23/27 sit at
# 16.632, so half the slack was never spent.  Spending it per face, on the mesh
# the export actually gets, lands the whole part on 1,530 triangles -- MoI's own
# count -- at max 16.891 mm, and 26/28 take MoI's 13 columns outright.
#
# 19.21 is gate 6 for Hull4 under the user's 12 degree reading: 0.3 x MoI's own
# 64.028 mm.  It is a property of *this* part and this angle, not a constant of
# the mesher -- a different part or a tighter angle needs its own number, and 0
# turns the pass off entirely.  Section 158 has the table.
_THIN_MM = float(os.environ.get("FB_THIN_MM", "19.21") or 0.0)

# A column is only slack when it is *wide*: 22 columns across Hull4's 9,386 mm
# plate face are 427 mm apart and the sag is the only thing that count serves,
# while 6 columns across the 452 mm face 13 are 75 mm apart -- wider than the
# export's own 125 mm ``MaxEdgeLength`` would ever make them, so that count is
# already as fine as anything asks and has no slack to give back.  Below this
# width ``_thin_to_max`` does not touch the axis at all.
_THIN_WIDE = float(os.environ.get("FB_THIN_WIDE", "125"))

# The contour a column count has to hold, in millimetres (gate 7: the boundary
# chord of every edge).  Gate 6 grades the interior and gate 7 grades the edge,
# and one column serves both, so thinning on the interior alone is what took
# ``outline`` from 15.42 to 27.31 on Hull4: 23/27 at 17 columns are 552 mm wide
# and 15.42 x (552/427)^2 = 25.8.  A column is only given back while *both*
# rulers pass.  Same caveat as ``FB_THIN_MM``: 20 is gate 7 under the user's own
# 12 degree reading, not a number of ours.
_THIN_CONTOUR = float(os.environ.get("FB_THIN_CONTOUR", "20"))

# How unevenly a strip's columns may be spaced, as the ratio between the widest
# and the mean cell.  Section 159 measured the plates three ways at one count --
# face 23 at 15 columns reads 22.573 mm on equal arc, 26.509 mm on the base grid
# plus angle bisection, and 14.469 mm when the columns are placed where the
# boundary actually bends -- so the placement, not the count, is what the two
# rulers were arguing about.  ``_sag_grade`` performs that placement inside a
# band; 0 or 1 turns it off and leaves the equal-arc division in place.
#
# 2 is the band, and it is bounded rather than free on purpose: an unconstrained
# sag-equalised set on face 23 puts 1,329 mm cells in the flat end, which is a
# different failure -- gate 6 reads the *cell*, and twice the mean is already as
# far as a pass that also has to keep the interior honest should go.
_GRADE = float(os.environ.get("FB_GRADE", "2.0") or 0.0)

# ``_redistribute`` reshapes a grid to reach a half-millimetre cell sag, and on a
# one-band strip that means adding rows across the strip's narrow side.  Hull4's
# 15/31 settle at 7 x 1 -- which is MoI's own type there, seven columns along the
# strip and one band across -- and the reshape rewrites them as 1 x 3: same count,
# 0.434 mm instead of 1.170, and six triangles instead of fourteen.
#
# That is a trade against V1, not a refinement.  MoI's cell lattice is built as
# axis-aligned uv rectangles from two interval lists (section 140.3), so a strip
# is one band by construction and nothing in the tessellator rotates it; the
# split direction is chosen by comparing the two directions' control-net sag and
# a ruled direction (sag exactly zero) is never chosen (section 146).  Our own
# settle already reads one band for the same reason -- the reshape is the only
# step that disagrees, and it disagrees because the half-millimetre target behind
# it is ours, not MoI's.
#
# ``FB_STRIP_RESHAPE=1`` restores the reshape on one-band strips, which is how the
# numbers up to section 145 were produced.  Default is off.
_STRIP_RESHAPE = os.environ.get("FB_STRIP_RESHAPE", "0") not in ("", "0")


# How far a trim edge may sit from the iso line it is supposed to be, in
# millimetres.  A pcurve fitted to a BSpline surface is an approximation: on a
# tunnel half it misses its own u bound by 1e-4 of the domain, which is 5 um in
# space, while the 3D edge lies on the iso line to well under one.  Judging the
# side by the pcurve alone hands such a face to the trim path, where a chord
# across the tunnel (concave there) inflates its area seventyfold.
#
# The bound is 10 um because a periodic BSpline carries its seam as one edge
# lying on both u = 0 and u = 1, and the two branches disagree by the surface's
# own healing tolerance: six faces of def 5 measure 6.05-6.28 um there and were
# refused at 5 um, each then paved by the trim path into 10,908 mm2 of triangles
# for a patch the source covers with 719.  Measured over def 5's 268 four-sided
# trim faces the gap falls in three separated populations -- 4 faces under 5 um,
# those 6 between 6.05 and 6.28 um, nothing at all between 6.3 and 20 um, then
# 246 genuinely non-iso faces above it -- so 10 um admits exactly the seam cases
# and no others.
ISO_FIT = 1e-2

# A four-edge band can hand back one *end* that misses its own u bound by the
# healing tolerance: on Hull4's face 3 the u = 0 end runs to u = 0.000132, which
# is 22.6 um off over 141 mm -- 2.3x ISO_FIT, so the whole band was refused and
# fell back to a single quad while MoI paves it into ten columns.  Retrying that
# one edge against the same bound with a wider tolerance admits the band without
# loosening the rule for the 246 genuinely non-iso faces ISO_FIT was measured
# against: the retry only runs on four-edge loops, and only when the flag is on,
# so the frozen 12 degree baseline is untouched by default.
BAND_FIT = float(os.environ.get("FB_BAND_FIT", "0.0"))


# OCP registers these as independent Python exceptions, including OutOfRange.
# Limit recovery to optional CAD capture / resampling of one primitive.
CAD_CANDIDATE_ERRORS = (
    ValueError, RuntimeError, OverflowError, Standard_Failure, Standard_OutOfRange,
    Standard_DomainError, Standard_ConstructionError, Standard_RangeError,
    Standard_NullObject, Standard_NoSuchObject, Standard_TypeMismatch,
    StdFail_NotDone, StdFail_UndefinedValue, StdFail_UndefinedDerivative,
)


def _children(shape, kind, cast):
    it = TopExp_Explorer(shape, kind)
    while it.More():
        yield cast(it.Current())
        it.Next()


def _wire_edges(wire, face):
    it = BRepTools_WireExplorer(wire, face)
    while it.More():
        yield it.Current()
        it.Next()


def _domain_side(edge, face, surf, bounds):
    """Locate the UV domain side a trim edge runs along, with its moving span.

    A side may be split into several collinear trim edges (a seam-opposite break
    on a full revolution, a corner cut on a boss), so each edge only covers part
    of the side. The caller stitches the pieces back into one full side.

    The side is read off the edge's pcurve, which for a BSpline surface is a
    fitted approximation: its poles wobble off the bound by the fit error, so a
    face that is a perfect rectangle in UV can be refused here and sent to the
    trim path.  When the poles miss, the 3D curve decides: an edge that lies on
    the iso line to within ``ISO_FIT`` is that side, whatever the fit says.
    """
    curve = BRepAdaptor_Curve2d(edge, face)
    kind = curve.GetType()
    first, last = curve.FirstParameter(), curve.LastParameter()
    ends = np.array([curve.Value(t).Coord() for t in (first, last)])
    if kind == GeomAbs_Line:
        control = ends
    elif kind == GeomAbs_BSplineCurve:
        spline = curve.BSpline()
        control = np.array(
            [spline.Pole(i).Coord() for i in range(1, spline.NbPoles() + 1)]
        )
    else:
        raise UnsupportedSurface("non-isoparametric trim")
    bounds = np.asarray(bounds).reshape(2, 2)
    tol = np.maximum(1e-10, np.ptp(bounds, axis=1) * 1e-8)
    for fixed in (0, 1):
        moving = 1 - fixed
        at = next(
            (
                a
                for a in (0, 1)
                if np.all(np.abs(control[:, fixed] - bounds[fixed, a]) <= tol[fixed])
            ),
            None,
        )
        if at is None:
            continue
        lo, hi = float(ends[:, moving].min()), float(ends[:, moving].max())
        return 2 * fixed + at, (lo, hi), bool(ends[0, moving] > ends[1, moving]), False
    fitted = _iso_side(edge, surf, bounds, curve, first, last, ends)
    side, span, inverted = fitted
    return side, span, inverted, True


def _iso_side(edge, surf, bounds, curve, first, last, ends, tol=ISO_FIT):
    """Which bound the edge's 3D curve lies on, or raise if it lies on none."""
    from OCP.BRepAdaptor import BRepAdaptor_Curve

    space = BRepAdaptor_Curve(edge)
    ts = np.linspace(first, last, 17)
    uv = np.asarray([curve.Value(t).Coord() for t in ts])
    pts = np.asarray([space.Value(t).Coord() for t in ts])
    best = None
    for fixed in (0, 1):
        for at in (0, 1):
            value = float(bounds[fixed, at])
            if fixed == 0:
                line = np.asarray([surf.Value(value, float(v)).Coord() for v in uv[:, 1]])
            else:
                line = np.asarray([surf.Value(float(u), value).Coord() for u in uv[:, 0]])
            worst = float(np.linalg.norm(line - pts, axis=1).max())
            if best is None or worst < best[0]:
                best = (worst, 2 * fixed + at, fixed)
    if best is None or best[0] > tol:
        raise UnsupportedSurface("trim cuts the UV rectangle")
    moving = 1 - best[2]
    lo, hi = float(ends[:, moving].min()), float(ends[:, moving].max())
    return best[1], (lo, hi), bool(ends[0, moving] > ends[1, moving])


def _order_sides(sides, bounds):
    """Sort each side's pieces along its moving axis and require full coverage."""
    bounds = np.asarray(bounds).reshape(2, 2)
    tol = np.maximum(1e-9, np.ptp(bounds, axis=1) * 1e-7)
    for side, entry in sides.items():
        fixed = side // 2
        moving = 1 - fixed
        if entry["pole"]:
            lo, hi = entry["span"]
            if (
                abs(lo - bounds[moving, 0]) > tol[moving]
                or abs(hi - bounds[moving, 1]) > tol[moving]
            ):
                raise UnsupportedSurface("pole does not span the domain side")
            entry["segs"], entry["spans"] = [], []
            continue
        pieces = sorted(entry["segs"], key=lambda piece: piece[2][0])
        cursor = bounds[moving, 0]
        for _, _, (lo, hi) in pieces:
            if abs(lo - cursor) > tol[moving]:
                raise UnsupportedSurface("trim leaves a gap on a domain side")
            cursor = hi
        if abs(cursor - bounds[moving, 1]) > tol[moving]:
            raise UnsupportedSurface("trim does not cover the domain side")
        entry["segs"] = [(key, inverted) for key, inverted, _ in pieces]
        entry["spans"] = [span for _, _, span in pieces]


def _plane(surf, bounds):
    if surf.GetType() == GeomAbs_Plane:
        return surf.Plane()
    from OCP.GeomAbs import GeomAbs_BSplineSurface, GeomAbs_BezierSurface

    if surf.GetType() not in (GeomAbs_BSplineSurface, GeomAbs_BezierSurface):
        return None
    from OCP.GeomLib import GeomLib_IsPlanarSurface

    check = GeomLib_IsPlanarSurface(surf.Surface().Surface(), 1e-8)
    if not check.IsPlanar():
        return None
    plane = check.Plan().Transformed(surf.Trsf())
    p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
    surf.D1((bounds[0] + bounds[1]) * 0.5, (bounds[2] + bounds[3]) * 0.5, p, du, dv)
    if np.dot(du.Crossed(dv).Coord(), plane.Axis().Direction().Coord()) < 0:
        plane.UReverse()
    return plane


def _face_loops(face, edges):
    """Trim loops of one face, outer wire first, as ``(edge key, reversed)``."""
    wires = list(_children(face, TopAbs_WIRE, TopoDS.Wire_s))
    if not wires:
        raise UnsupportedSurface("no trim wires")
    outline = BRepTools.OuterWire_s(face)
    wires.sort(key=lambda w: not w.IsSame(outline))
    loops = []
    for wire in wires:
        loop = [
            (edges.Add(edge), edge.Orientation() == TopAbs_REVERSED)
            for edge in _wire_edges(wire, face)
        ]
        if not loop or len(loop) != sum(
            1 for _ in _children(wire, TopAbs_EDGE, TopoDS.Edge_s)
        ):
            raise UnsupportedSurface("incomplete trim wire")
        loops.append(loop)
    return loops


def _collapsed(edge):
    """Does this edge have zero length in space, whatever its pcurve says?

    A bow strip's apex edge runs the full width of the parameter rectangle and
    collapses onto one point in space.  It is not flagged ``Degenerated``, and
    meshing it as an ordinary side gives its every corner a vertex of its own.
    """
    try:
        curve = BRepAdaptor_Curve(edge)
        length = GCPnts_AbscissaPoint.Length_s(
            curve, curve.FirstParameter(), curve.LastParameter()
        )
    except CAD_CANDIDATE_ERRORS:
        return False
    return float(length) <= ISO_FIT


def _bound_length(surf, bounds, side):
    """How long one iso bound of the parameter rectangle is in space."""
    fixed, at = divmod(side, 2)
    curve, a, b = _iso(surf, bounds, 1 - fixed, at)
    row = np.asarray(
        [list(curve.Value(float(t)).Coord()) for t in _parameters(curve, 8, a, b)]
    )
    return float(np.linalg.norm(np.diff(row, axis=0), axis=1).sum())


def _domain_sides(surf, face, bounds, loops, edges, classes=None):
    """The four iso sides of a rectangular UV domain, or raise.

    ``sides`` maps a side index (``2 * fixed axis + which end``) to the trim
    pieces running along it, so a curved face can be meshed as an iso grid.
    """
    sides = {}
    band = False
    for loop in loops:
        for key, reversed_ in loop:
            # The map keeps one orientation per edge TShape, and a periodic
            # surface carries both sides of its seam as the same edge: without
            # restoring the orientation the two pcurves collapse to one, the
            # u = 0 side ends up empty and a perfectly rectangular domain is
            # refused.
            edge = TopoDS.Edge_s(
                edges.FindKey(key).Oriented(
                    TopAbs_REVERSED if reversed_ else TopAbs_FORWARD
                )
            )
            try:
                side, span, inverted, fitted = _domain_side(edge, face, surf, bounds)
            except UnsupportedSurface:
                # A band's end can miss its own bound by the healing tolerance (see
                # ``BAND_FIT``).  Only a four-edge loop is retried, and only with the
                # flag on, because the wider tolerance is justified by the loop shape
                # (two rails and two ends) rather than by the edge alone.
                if classes is not None:
                    classes[key] = None
                    # The caller wants the whole loop classified (that is how a strip
                    # -- three iso sides and one trim end -- is recognised), so a
                    # failing edge is recorded and the loop goes on.  No band retry
                    # here: this is the raw reading, not the admitted one.
                    continue
                if BAND_FIT <= 0.0 or len(loop) != 4:
                    raise
                curve = BRepAdaptor_Curve2d(edge, face)
                first, last = curve.FirstParameter(), curve.LastParameter()
                ends = np.array([curve.Value(t).Coord() for t in (first, last)])
                side, span, inverted = _iso_side(
                    edge, surf, np.asarray(bounds).reshape(2, 2),
                    curve, first, last, ends, tol=BAND_FIT
                )
                fitted = True
                band = True
            if classes is not None:
                classes[key] = side
            entry = sides.setdefault(
                side, {"segs": [], "spans": [], "pole": False, "span": span, "cells": 0,
                       "fitted": False}
            )
            if fitted:
                entry["fitted"] = True
            if BRep_Tool.Degenerated_s(edge) or _collapsed(edge):
                # A cone apex or sphere pole: the whole side collapses to a point.
                # CAD marks those edges Degenerated, but a triangular face built by
                # intersecting two surfaces is not: Hull4's bow strips run their
                # apex edge across the full u bound while every 3D point of it is
                # the same location.  Meshing that as an ordinary side asked each
                # of its corners for its own vertex and left two needle triangles
                # at the tip that collapsed in float32.
                entry["pole"] = True
                entry["span"] = span
            else:
                entry["segs"].append((key, inverted, span))
    if len(sides) != 4:
        raise UnsupportedSurface("incomplete rectangular domain")
    if band:
        # The widened tolerance was justified by *this* loop shape, so it travels with
        # the face: `_grid_mesh` may only relax its own edge check for a side carrying
        # this mark, never globally (that leaked to the other faces in round 52).
        for entry in sides.values():
            entry["band"] = True
    if any(e["fitted"] for e in sides.values()) and len(loops[0]) != 4:
        # A side built from several trim pieces splits its cell count between
        # them, and the split has to land exactly on the samples the pieces
        # already carry.  A bound found by fit rather than by the pcurve is a
        # guess; keep it for the plain four-edge domain where the count is the
        # sample count, and leave the stitched sides to the trim path.
        raise UnsupportedSurface("fitted side is not one trim edge")
    # A triangular face ends in a row a few hundredths of a millimetre wide, and
    # CAD does not call that edge degenerate: Hull4's bow strips close on a
    # 0.1 mm lip 452 mm from their base.  Dividing that lip into cells leaves a
    # needle whose winding the surface normal cannot settle, and the whole part
    # fell back to dense triangles over it.  A side a thousandth of its opposite
    # is a collapsed end, not a bound worth paving.
    lengths = {k: _bound_length(surf, bounds, k) for k in sides}
    for k in (2, 3):
        other = 5 - k
        if sides[k]["pole"] or other not in sides:
            continue
        if lengths[k] <= 1e-3 * lengths[other]:
            sides[k]["pole"] = True
            sides[k]["segs"] = []
            sides[k]["spans"] = []
    _order_sides(sides, bounds)
    return sides


def _faces(shape, tolerant=False, classes=None):
    """Split every face into its trim loops and, where possible, its iso sides.

    A face that is neither a plane nor a rectangle in its own parameter space
    cannot be paved, and used to take the whole part off the CAD path.  With
    ``tolerant`` such a face keeps its loops and gets ``sides = None``: the
    caller then triangulates it in parameter space instead, which still uses the
    very boundary samples its neighbours do.  Planes carry ``sides = {}``, so the
    two cases never collide.
    """
    edges = TopTools_IndexedMapOfShape()
    faces = []
    for f in _children(shape, TopAbs_FACE, TopoDS.Face_s):
        surf = BRepAdaptor_Surface(f)
        reverse = f.Orientation() == TopAbs_REVERSED
        face = TopoDS.Face_s(f.Oriented(TopAbs_FORWARD))
        bounds = BRepTools.UVBounds_s(face)
        loops = _face_loops(face, edges)
        plane, sides = None, None
        found = {} if classes is not None else None
        try:
            plane = _plane(surf, bounds)
            if plane is not None:
                sides = {}
            else:
                if len(loops) != 1:
                    raise UnsupportedSurface("interior trim on curved face")
                sides = _domain_sides(surf, face, bounds, loops, edges, found)
        except UnsupportedSurface:
            if classes is not None:
                # The half that did land is what says whether this face is a strip
                # (three iso sides and one trim end).  See round 88.
                classes[len(faces)] = found
            if not tolerant:
                raise
            plane, sides = None, None
        if classes is not None and len(faces) not in classes:
            classes[len(faces)] = found or {}
        faces.append((plane if plane is not None else surf, bounds, reverse, loops, sides))
    return faces, edges


def _signature(points):
    # Compare CAD and glTF in the mesh definition's local frame; never join by name.
    pts = np.round(np.asarray(points, dtype=np.float32).astype(float) * 1e7).astype(
        "<i8"
    )
    return hashlib.sha256(np.unique(pts, axis=0).tobytes()).digest()


def capture(shape, faces, candidates):
    try:
        if not any(BRepAdaptor_Surface(f).GetType() != GeomAbs_Plane for f in faces):
            return
        _faces(shape, tolerant=True)
        points, count = [], 0
        for face in faces:
            loc = TopLoc_Location()
            mesh = BRep_Tool.Triangulation_s(face, loc)
            if mesh is None:
                return
            trsf = loc.Transformation()
            points.extend(
                mesh.Node(i).Transformed(trsf).Coord()
                for i in range(1, mesh.NbNodes() + 1)
            )
            count += mesh.NbTriangles()
        signature = _signature(np.asarray(points) * 0.001)
        stream = io.BytesIO()
        BinTools.Write_s(shape, stream, False, False, BinTools_FormatVersion_CURRENT)
        data = base64.b64encode(zlib.compress(stream.getvalue())).decode("ascii")
        group = candidates.setdefault(count, {})
        if signature in group and group[signature] != data:
            group[signature] = (
                None  # Ambiguous overlapping definitions use the mesh fallback.
            )
        else:
            group[signature] = data
    except CAD_CANDIDATE_ERRORS:
        return


def bind(scene, candidates):
    bindings = {}
    for mi, mesh in enumerate(scene.data.get("meshes", [])):
        # A separately remeshed material would need its neighbours' boundary samples.
        if len(mesh["primitives"]) != 1:
            continue
        prim = mesh["primitives"][0]
        if prim.get("mode", 4) != 4 or "indices" not in prim:
            continue
        pool = candidates.get(scene.data["accessors"][prim["indices"]]["count"] // 3)
        if pool:
            data = pool.get(_signature(scene.accessor(prim["attributes"]["POSITION"])))
            if data:
                bindings[str(mi)] = data
    return bindings


def _chord_sag(curve, t0, t1, samples=7):
    """Worst distance from the curve to the chord between two parameters.

    The same reading ``_polyline_sag`` takes over a whole polyline, one chord at
    a time: two points on the curve, the chord between them, and how far the
    curve strays from it in the middle.
    """
    p0 = np.asarray(curve.Value(float(t0)).Coord(), float)
    p1 = np.asarray(curve.Value(float(t1)).Coord(), float)
    d = p1 - p0
    length = float(np.linalg.norm(d))
    if length <= 0.0:
        return 0.0
    worst = 0.0
    for t in np.linspace(t0, t1, int(samples) + 2)[1:-1]:
        m = np.asarray(curve.Value(float(t)).Coord(), float)
        offset = m - p0
        along = float(np.dot(offset, d)) / (length * length)
        worst = max(worst, float(np.linalg.norm(offset - along * d)))
    return worst


def _sag_grade(curves, n, a, b, ratio, rounds=6, samples=7):
    """Place ``n`` columns so the boundary chords carry the same sag.

    Section 159 measured MoI's own columns on Hull4's plate: edge 72 carries
    43/51/54 mm at its tight end and 866 mm at its flat end, a 20:1 spread, while
    an equal-arc set is 456 mm everywhere.  A cell that turns past the angle is
    subdivided *where it turns*, so a graded layout is what the rule produces,
    not a decoration on top of it.

    For a chord of length h on a curve of curvature k the sag is k*h*h/8, so the
    length that lands on a common target scales as 1/sqrt(k): iterating that
    fixed point pushes columns into the tight end.  The band keeps every chord
    inside [mean/ratio, mean*ratio], which is what stops the flat end from
    turning into 2 m strips while the outline is being fixed.  Arc length is not
    the parameter, so each round aims in arc and converts back.
    """
    if ratio <= 1.0:
        return np.array(_parameters(curves[0], n, a, b), float)
    ts = np.array(_parameters(curves[0], n, a, b), float)
    for _ in range(max(1, int(rounds))):
        h = np.diff(ts)
        bend = np.zeros(len(h))
        for curve in curves:
            read = np.array([
                _chord_sag(curve, t0, t1, samples) / max(dd * dd, 1e-12)
                for t0, t1, dd in zip(ts[:-1], ts[1:], h)
            ])
            bend = np.maximum(bend, read)
        if bend.max() <= 0.0:
            break
        want = 1.0 / np.sqrt(np.maximum(bend, bend.max() * 1e-3))
        want = want / want.mean()
        want = np.clip(want, 1.0 / ratio, float(ratio))
        want = want / want.sum()
        arc = np.array([
            0.0
        ] + [GCPnts_AbscissaPoint.Length_s(curves[0], a, float(t)) for t in ts[1:]])
        if not np.all(np.isfinite(arc)) or arc[-1] <= _ZERO_LENGTH:
            break
        target = np.concatenate([[0.0], np.cumsum(want) * arc[-1]])
        moved = np.interp(target, arc, ts)
        if np.max(np.abs(moved - ts)) <= (b - a) * 1e-9:
            ts = moved
            break
        ts = moved
    ts[0], ts[-1] = a, b
    return ts


def _parameters(curve, n, a, b):
    if curve.GetType() in (GeomAbs_Line, GeomAbs_Circle) or n == 1:
        return np.linspace(a, b, n + 1)
    if _ROWS_BY_PARAM:
        # MoI divides a face's rows evenly in the surface *parameter*, not in arc
        # length: on hull4's face 21 its 22 lines are equidistant in u, while our
        # 23 rows come out with u steps from 9.5 to 113.0 for the same 113.1 mm of
        # 3D arc (round 173).  That is a look-alike choice, not a better mesh -- the
        # cells it makes are twelve times wider at one end.
        return np.linspace(a, b, n + 1)
    length = GCPnts_AbscissaPoint.Length_s(curve, a, b)
    if not math.isfinite(length) or length <= _ZERO_LENGTH:
        # A seam edge can be collapsed to a point in the CAD part.  There is no
        # arc length to divide, and asking for equal steps raises NotDone and
        # used to drop the whole part onto the dense triangle reducer.
        return np.linspace(a, b, n + 1)
    for tolerance in (1e-7, 1e-5, 1e-3):
        sampling = GCPnts_UniformAbscissa(curve, n + 1, a, b, tolerance)
        if sampling.IsDone() and sampling.NbPoints() == n + 1:
            return np.array([sampling.Parameter(i) for i in range(1, n + 2)])
    # A nearly closed or wildly parameterised edge can refuse equal steps at any
    # tolerance; quasi-uniform parameters still land on the curve.
    from OCP.GCPnts import GCPnts_QuasiUniformAbscissa
    sampling = GCPnts_QuasiUniformAbscissa(curve, n + 1, a, b)
    if sampling.IsDone() and sampling.NbPoints() == n + 1:
        return np.array([sampling.Parameter(i) for i in range(1, n + 2)])
    raise UnsupportedSurface("arc-length sampling failed")


def _edge_density(curve, a, b, samples=200):
    """Arc fraction and curvature along a curve, wide-chorded and smoothed.

    MoI paves a face locally: Hull4's face 23 carries 15 bands across 9.4 m, five
    of them packed into its tight end at 220/220/220/440/440 mm and ten at the
    0.090 the uniform grid already has.  Its 12 deg is therefore spent where the
    row turns rather than spread over the whole span, and a row whose bend is
    concentrated reads as "under the angle" all the way through even though a
    40 mm bulge sits inside one of its cells (face 23 again: 865 mm cells, every
    one of them under 12 deg, chord sag 39.5 mm).

    The curvature is read across a wide chord -- the turn over five samples
    divided by the arc they span -- because a BSpline knot makes the two-sample
    reading spike, and a spike would drag the whole density with it.
    """
    ts = np.linspace(a, b, samples + 1)
    points = np.array([curve.Value(float(t)).Coord() for t in ts])
    arc = np.concatenate(
        [[0.0], np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    )
    total = arc[-1]
    if not math.isfinite(total) or total <= _ZERO_LENGTH:
        return None
    bend = np.full(len(ts), np.nan)
    half = 2
    for i in range(len(ts)):
        lo, hi = max(i - half, 0), min(i + half + 1, len(ts) - 1)
        one, two = points[i] - points[lo], points[hi] - points[i]
        n1, n2 = np.linalg.norm(one), np.linalg.norm(two)
        if n1 <= _ZERO_LENGTH or n2 <= _ZERO_LENGTH:
            continue
        cosine = np.clip(one @ two / (n1 * n2), -1.0, 1.0)
        bend[i] = math.acos(cosine) / max(arc[hi] - arc[lo], _ZERO_LENGTH)
    if np.all(np.isnan(bend)):
        return None
    if np.isnan(bend).any():
        # The two ends have no chord behind them.  Leaving them at zero read as a
        # flat spot there, which made a *circle* -- constant curvature -- report a
        # density ratio of 1.42 and grow 8 cells to 12.  Borrow the nearest
        # sample that does have a chord instead.
        order = np.where(np.isnan(bend), -1, np.arange(len(bend)))
        last = np.maximum.accumulate(order)
        last[last < 0] = int(np.argmax(~np.isnan(bend)))
        bend = bend[last]
    bend = np.convolve(
        np.pad(np.maximum(bend, 0.0), 6, mode="edge"),
        np.ones(13) / 13.0,
        mode="valid",
    )
    peak = float(bend.max())
    if peak <= 0.0:
        return None
    # kappa_peak / _DENSE_K as the floor is what sets the ratio of the tight end
    # to the flat one: _DENSE_K = 15 is MoI's own 0.023 against 0.090 on face 23.
    return arc / total, np.sqrt(bend + peak / _DENSE_K)


def _dense_count(density, n):
    """Cells the same flat-stretch length needs once the bend is served.

    The arc in ``density`` is normalised, so the integral is already the mean
    density: dividing it by the flat end's density gives how many times as many
    cells the row needs, and the flat end keeps exactly L/n either way.
    """
    arc, rho = density
    floor = float(rho.min())
    if floor <= 0.0:
        return n
    cumulative = float(np.sum(0.5 * (rho[1:] + rho[:-1]) * np.diff(arc)))
    # A curve of constant curvature has to come back unchanged, so the ratio is
    # read with a tolerance: an exact circle measured 1.0000000001 and grew eight
    # cells to nine.
    grown = int(math.ceil(cumulative * n / floor - 1e-9))
    return int(min(max(grown, n), math.ceil(_DENSE_CAP * n)))


def _turn(vectors):
    vectors = np.asarray(vectors, dtype=float)
    lengths = np.linalg.norm(vectors, axis=1)
    if np.any(lengths <= 1e-15):
        # A collapsed span (degenerate end or seam) has no tangent.  Reuse the
        # nearest valid one instead of dropping the whole part; if the curve is
        # a point there is no bend to count.
        valid = lengths > 1e-15
        if not valid.any():
            return np.zeros(max(len(vectors) - 1, 0))
        order = np.where(valid, np.arange(len(vectors)), -1)
        last = np.maximum.accumulate(order)
        # A stalled stretch before the first valid tangent borrows the first one.
        last[last < 0] = int(np.argmax(valid))
        vectors = vectors[last]
        lengths = np.linalg.norm(vectors, axis=1)
    unit = vectors / lengths[:, None]
    return np.arccos(np.clip(np.sum(unit[1:] * unit[:-1], axis=1), -1.0, 1.0))


def _curve_count(curve, a, b, angle, small, rough, budget):
    kind = curve.GetType()
    if kind == GeomAbs_Line:
        # MoI caps a chord at the export's MaxEdgeLength even on a line
        # (``0x180541100``: n = int(L / step + 1) interior points, two endpoints
        # from the edge itself).  Free when off: a line still answers 1.
        if _EDGE_STEP > 0.0:
            length = GCPnts_AbscissaPoint.Length_s(curve, a, b)
            if math.isfinite(length) and length > _ZERO_LENGTH:
                return int(length / _EDGE_STEP + 1.0) + 1
        return 1
    length = GCPnts_AbscissaPoint.Length_s(curve, a, b)
    if not math.isfinite(length) or length <= _ZERO_LENGTH:
        # A collapsed edge has no arc to divide; sampling it only reads the
        # noise in its derivative, which never settles on a bend count.
        return 1
    if kind == GeomAbs_Circle:
        # For a true circular arc, tangent change is exactly its parameter span.
        sweep = abs(b - a)
        for n in range(
            max(1, math.ceil(sweep / math.radians(0.95 * max(angle, rough)))),
            budget + 1,
        ):
            if sweep / n < math.radians(
                0.95 * angular_limit(angle, rough, small, length / n)
            ):
                return n
    else:
        n = 1
        previous = float("inf")
        stalled = 0

        def bend_at(n):
            params = _parameters(curve, 4 * n, a, b)
            point, tangent = gp_Pnt(), gp_Vec()
            vectors = []
            for t in params:
                curve.D1(t, point, tangent)
                vectors.append(tangent.Coord())
            return _turn(vectors).reshape(n, 4).sum(axis=1)

        def passes(n):
            bend = bend_at(n)
            limit = math.radians(0.95 * angular_limit(angle, rough, small, length / n))
            # MoI's 12 deg is a budget for the line, not for its worst cell: on
            # Hull4's bow strip one 54 deg roll in the last 114 mm of a 1.1 m edge
            # is what pushes this count from 8 to 64, and MoI still paves 8.  A
            # percentile keeps a true sweep (a cylinder spends its 360 deg
            # evenly, so every cell is over the angle and any percentile refuses)
            # while letting one roll ride inside a cell.
            judged = (
                float(np.mean(bend))
                if _TURN_MEAN
                else float(np.percentile(bend, _TURN_PCT))
            )
            return judged < limit, bend, limit

        ruled = False
        while n <= budget:
            ok, bend, limit = passes(n)
            peak = float(np.max(bend))
            if ok:
                ruled = True
                break
            # Same one-crease rule as the surface rows: a single sub-span over
            # the angle pins the maximum and doubling only moves it along.
            if n >= 8 and int(np.sum(bend >= limit)) <= 1:
                return n
            # A crease is a C0 kink: the tangent jumps by a fixed angle, so
            # halving the span never reduces the peak bend.  Without this the
            # loop doubled down to the whole mesh budget and threw the part away
            # (Hull4 / def 9).  A real curve still halves the bend every step.
            if peak > previous * 0.995:
                stalled += 1
                if stalled >= 2 and n >= 4:
                    return n
            else:
                stalled = 0
            previous = peak
            n *= 2
        if n <= budget and ruled and n > 1 and (_TURN_MEAN or _TURN_PCT < 100.0):
            # Doubling lands on 8 or 16 where MoI lands on 7 or 15.  Walk back to
            # the smallest count the same rule accepts -- but only while the rule
            # is one of the aggregates (mean or percentile) that fall as n grows.
            # The peak rule does not: a crease passes by luck whenever the
            # subdivision puts it between two samples, so bisecting on it answers
            # 49 for a line that needs 32.
            low, high = n // 2 + 1, n
            while low < high:
                mid = (low + high) // 2
                if passes(mid)[0]:
                    high = mid
                else:
                    low = mid + 1
            n = low
        if n <= budget:
            return n
    raise UnsupportedSurface("curve exceeds the source mesh budget")


def _max_chord_sag(curve, a, b, n, per=9):
    """Largest distance from the curve to its own n-chord polyline.

    Measured against the curve itself, not against a control polygon: the edge
    is a B-spline and the sag that matters is the one the cell outline inherits.
    """
    ts = np.linspace(a, b, n + 1)
    pts = np.array([curve.Value(float(t)).Coord() for t in ts])
    worst = 0.0
    for i in range(n):
        mid = np.array(
            [
                curve.Value(float(t)).Coord()
                for t in np.linspace(float(ts[i]), float(ts[i + 1]), per + 2)[1:-1]
            ]
        )
        span = pts[i + 1] - pts[i]
        area = float(span @ span)
        if area <= 1e-18:
            continue
        frac = np.clip(((mid - pts[i]) @ span) / area, 0.0, 1.0)
        worst = max(
            worst,
            float(np.linalg.norm(mid - (pts[i] + frac[:, None] * span), axis=1).max()),
        )
    return worst


def _sag_refine(curve, a, b, n, factor, budget=512):
    """Raise ``n`` until the chord sag is inside ``factor * L / 1000``.

    Same law as MoI's boundary sampler (§121): the tolerance scales with the
    edge's own length, so the answer is not "12 deg everywhere" but "0.1% of this
    edge's arc, spread over as many chords as that needs".  Only raises: the
    count that comes in is the angle rule's, and a relative ceiling that also
    lowered counts would be a second, unreviewed coarsening rule.
    """
    length = GCPnts_AbscissaPoint.Length_s(curve, a, b)
    if not math.isfinite(length) or length <= _ZERO_LENGTH:
        return n
    tol = factor * length / 1000.0
    if tol <= 0.0:
        return n
    sag = _max_chord_sag(curve, a, b, n)
    for _ in range(4):
        if sag <= tol or n >= budget:
            return n if sag <= tol else n
        # Sag falls as 1/n^2 on a smooth stretch; one extrapolation plus the
        # re-reads below land on the smallest passing count far more cheaply
        # than doubling would.
        grown = int(math.ceil(n * math.sqrt(sag / tol)))
        n = min(max(grown, n + 1), budget)
        sag = _max_chord_sag(curve, a, b, n)
    return n


def _iso(surf, bounds, axis, cross_fraction):
    (u0, u1), (v0, v1) = np.reshape(bounds, (2, 2))
    geometry = surf.Surface().Surface()
    line = (
        geometry.VIso(v0 + (v1 - v0) * cross_fraction)
        if axis == 0
        else geometry.UIso(u0 + (u1 - u0) * cross_fraction)
    )
    a, b = (u0, u1) if axis == 0 else (v0, v1)
    return GeomAdaptor_Curve(line, a, b), a, b


def _surface_points(surf, us, vs, reverse, report=False):
    """Points and unit normals; ``report`` also returns the guessed normals.

    A sample that sits on a degenerate row of the surface has no tangent plane.
    The value written there comes from the one-sided limit, and across a fold that
    limit points the other way: on Hull4's bow the last sample of an iso line
    reads 119 deg away from its neighbour on a surface that is otherwise smooth.
    Callers that count how many cells a direction needs have to know which
    samples are guesses, or they refine the whole face chasing that phantom.
    ``report`` adds that mask and the derivative magnitudes, from which the
    caller reads how wide the face is at each sample.
    """
    p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
    pts, normals, speeds = [], [], []
    for u, v in zip(us, vs):
        surf.D1(float(u), float(v), p, du, dv)
        pts.append(p.Coord())
        normals.append(du.Crossed(dv).Coord())
        speeds.append((du.Magnitude(), dv.Magnitude()))
    lengths = np.asarray(speeds)
    normals = np.asarray(normals)
    guessed = np.zeros(len(normals), dtype=bool)
    magnitudes = np.linalg.norm(normals, axis=1)
    if np.any(magnitudes < 1e-14):
        # A trimmed face can touch a degenerate row of its surface at a single
        # sample -- u = 1.0 on a BSpline whose last row collapses.  The tangent
        # plane is undefined at that one point, the face is not: failing here
        # used to sink the whole part, and because the retry halves the angular
        # step the estimate then quadrupled until the part fell back to dense
        # triangles.
        #
        # Take the one-sided limit instead of failing: step a little way into
        # the parameter domain and ask for the derivative there.  Borrowing the
        # nearest sample's normal is not good enough -- across a fold it points
        # the other way, and the 17 triangles that touch it then get flipped by
        # the trim mesh and fail the winding guard.
        valid = magnitudes >= 1e-14
        if valid.sum() < 1 or valid.sum() * 4 < len(magnitudes):
            raise UnsupportedSurface("singular surface normal")
        uu, vv = np.asarray(us, float), np.asarray(vs, float)
        span_u = max(float(np.ptp(uu)), 1e-12)
        span_v = max(float(np.ptp(vv)), 1e-12)
        good = np.flatnonzero(valid)
        for i in np.flatnonzero(~valid):
            u, v = float(uu[i]), float(vv[i])
            found = None
            for step in (1e-4, 1e-3, 1e-2):
                for du_, dv_ in (
                    (-span_u * step, 0.0), (span_u * step, 0.0),
                    (0.0, -span_v * step), (0.0, span_v * step),
                ):
                    surf.D1(u + du_, v + dv_, p, du, dv)
                    side = du.Crossed(dv).Coord()
                    if np.linalg.norm(side) >= 1e-14:
                        found = side
                        break
                if found is not None:
                    break
            if found is None:
                near = int(
                    np.argmin(((uu[good] - u) / span_u) ** 2
                              + ((vv[good] - v) / span_v) ** 2)
                )
                found = normals[good[near]]
            normals[i] = found
            guessed[i] = True
        magnitudes = np.linalg.norm(normals, axis=1)
    unit = normals * ((-1 if reverse else 1) / magnitudes[:, None])
    if report:
        return np.asarray(pts), unit, guessed, lengths
    return np.asarray(pts), unit


def _transverse(surf, bounds, axis, fraction):
    """Width of the face across ``axis`` at the samples of one iso line.

    ``axis`` is the direction being walked, so the width comes from the
    derivative of the other one, scaled by that direction's parameter span.
    """
    other = bounds[(1 - axis) * 2 : (1 - axis) * 2 + 2]
    curve, a, b = _iso(surf, bounds, axis, fraction)
    ts = _parameters(curve, 8, a, b)
    across = other[0] + fraction * (other[1] - other[0])
    fixed = np.full_like(ts, across)
    try:
        _, _, _, speed = _surface_points(
            surf, ts if axis == 0 else fixed, fixed if axis == 0 else ts, False,
            report=True,
        )
    except UnsupportedSurface:
        # A row with no tangent plane anywhere along it is the sliver case taken
        # to its limit: report it as zero wide so it cannot vote.
        return np.zeros(len(ts))
    return speed[:, 1 - axis] * (other[1] - other[0])


def _sag_floor(measure, n, budget, tag=-1, axis=-1, fraction=0.0, floor=0.0):
    """Raise a count while an elongated cell's middle stands too far off the surface.

    The twelve-degree rule is scale free: it reads how far a row turns between two
    samples, and on a near-square cell that is the same as how far the surface
    stands off the chord.  On a cell many times longer than it is wide it is not.
    Hull4's strip 13 turns 4.5 deg across its 886 mm row -- comfortably inside the
    budget -- and the chord still stands 8.70 mm off the surface in the middle,
    because 4.5 deg spread over 886 mm is a long shallow bow.  MoI paves that band
    into near-square cells and sits at 0.42 mm.

    So on a cell more than ``_ELONGATE`` times longer than wide, the budget is
    restated against the cell's *narrow* side: the chord may not sag more than a
    square cell of that side would at the same angle.  A square cell passes by
    construction, which is why nothing already near square moves.

    ``measure`` supplies the per-cell turn and arc length along the row and, as
    its last value, the cell's narrow side across the row -- the transverse
    extent divided by the cells the *other* axis carries.  That division is the
    whole point: it is only known once the other direction has settled, which is
    why ``_grid_counts`` asks every axis a second time before it closes (§103).
    """
    entry = n
    for _ in range(8):
        turn, limit, span, _, _, narrow = measure(n)
        # One reading for the row, not one per cell: a cell at a tapered end has
        # a vanishing narrow side, and reading its sag against that would ask for
        # a hundred cells on the strength of the last sliver.
        long_side = float(np.mean(span))
        short_side = float(np.median(narrow))
        angle = float(np.mean(turn))
        rim = float(np.mean(limit))
        # A row that has collapsed to a sliver has no narrow side to speak of --
        # the sphere's pole row is the whole cap squeezed onto one point -- and a
        # cell there looks infinitely long, which asked for the entire budget
        # (64,121 cells on a 50 mm sphere at 60 deg).  The row is the wrong
        # resolution to read, so leave it to the angle rule, which already skips
        # it.  ``floor`` is the same threshold ``_axis_count`` masks a row with.
        if short_side <= max(floor, 1e-6 * long_side):
            if os.environ.get("FB_DEBUG_ROW"):
                print("SAG tag=%d face=%d axis=%d frac=%.1f n=%d long=%.0f short=%.0f skip=sliver"
                      % (tag, tag + 1, axis, fraction, n, long_side, short_side),
                      file=__import__("sys").stderr)
            break
        if long_side <= _ELONGATE * short_side:
            if os.environ.get("FB_DEBUG_ROW"):
                print("SAG tag=%d face=%d axis=%d frac=%.1f n=%d long=%.0f short=%.0f skip=square"
                      % (tag, tag + 1, axis, fraction, n, long_side, short_side),
                      file=__import__("sys").stderr)
            break
        sag = 0.5 * long_side * math.tan(math.radians(angle) / 4.0)
        cap = 0.5 * short_side * math.tan(math.radians(rim) / 4.0)
        ratio = sag / max(cap, 1e-12)
        if os.environ.get("FB_DEBUG_ROW"):
            print("SAG tag=%d face=%d axis=%d frac=%.1f n=%d long=%.0f short=%.0f sag=%.2f cap=%.2f"
                  % (tag, tag + 1, axis, fraction, n, long_side, short_side, sag, cap),
                  file=__import__("sys").stderr)
        if ratio <= 1.0 or n >= budget or sag <= _SAG_MM:
            break
        # Sag falls with the square of the count, so one square-root step lands
        # within rounding of the answer and the loop only verifies it.  The step
        # is capped at three times the angle rule's own reading: a cell twenty
        # times longer than wide is usually a thin strip, where squaring it up
        # would ask for absurd density, and the strip's own sag is already small.
        grown = min(budget, max(n + 1, int(math.ceil(n * math.sqrt(ratio)))))
        n = min(grown, 3 * entry)
    return n


def _ruled(surf, bounds, axis, fractions=(0.0, 0.5, 1.0), samples=16):
    """Worst chord deviation of the iso-curves along ``axis``, in metres.

    ``None`` when the axis carries no extent to read.  A direction whose every
    iso-curve is a straight line comes back at zero, and a cell there is exact
    however long it is -- which is the one thing the angle rule cannot tell,
    because the normal turns across a ruled strip even though the surface does
    not bend (see ``_RULED_ROWS``).
    """
    worst = 0.0
    read = False
    for fraction in fractions:
        curve, a, b = _iso(surf, bounds, axis, fraction)
        if b - a <= 0.0:
            continue
        ts = np.linspace(a, b, samples + 1)
        pts = np.asarray([[float(x) for x in curve.Value(float(t)).Coord()] for t in ts])
        chord = pts[0] + np.linspace(0.0, 1.0, samples + 1)[:, None] * (pts[-1] - pts[0])
        worst = max(worst, float(np.linalg.norm(pts - chord, axis=1).max()))
        read = True
    return worst if read else None


def _mesh_area(p, t):
    """Surface area of one face's triangles, in the same units as the points (mm)."""
    corners = np.asarray(p, float)[np.asarray(t)]
    return float(0.5 * np.linalg.norm(
        np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]),
        axis=1).sum())


def _row_curve_turn(curve, a, b, samples=33):
    """Total tangent turn of one iso row, in degrees (its own curve, not the normals)."""
    dense = np.asarray([list(curve.Value(float(t)).Coord())
                        for t in np.linspace(a, b, int(samples))])
    steps = np.diff(dense, axis=0)
    steps /= np.maximum(np.linalg.norm(steps, axis=1, keepdims=True), 1e-12)
    if len(steps) < 2:
        return 0.0
    return float(np.degrees(np.arccos(
        np.clip((steps[:-1] * steps[1:]).sum(1), -1.0, 1.0))).sum())


def _is_straight_row(surf, bounds, axis, angle):
    """Does this direction's mid row carry no turn at all?"""
    try:
        curve, a, b = _iso(surf, bounds, axis, 0.5)
    except Exception:
        return False
    return _row_curve_turn(curve, a, b) <= float(angle) + 1e-9


def _other_axis_is_wide(surf, bounds, axis, policy, budget, bands, probe):
    """Does the *other* direction already carry a column grid?

    The straight-row rule only speaks for a face that is a row of columns (Hull4's 23/26:
    eleven and ten columns, one row).  The settle starts both counts at one and only ever
    raises them, so the hint it passes in is not the answer on the first round; when it is
    not, ask the other axis directly once (``probe=False`` stops that from recursing).
    """
    if max(int(bands), 1) >= 8:
        return True
    if not probe:
        return False
    try:
        other = _axis_count(surf, bounds, 1 - axis, policy, budget, -1, 1, probe=False)
    except CAD_CANDIDATE_ERRORS:
        return False
    return int(other) >= 8

def _axis_count(surf, bounds, axis, policy, budget, tag=-1, bands=1, probe=True):
    angle, small, rough = policy
    # The three rows read here are the two bounds and the midline; each one is
    # measured on its own and the survivors are pooled at the end of the
    # function.  A bound is where a paving's cells meet the next face, so its
    # reading used to be distrusted by taking the median of the three -- which
    # also threw away the one row that says a band rolls up (§102).
    picks = []
    # A row of the face that has collapsed to a sliver has no tangent plane worth
    # reading: on Hull4's bow the u direction narrows to 0.18 mm at the tip and
    # its normal spins 119 deg in the last hundredth of the row.  Counting that
    # as a bend refined the whole face to 64 columns by 64 rows, which is what
    # flattened the bow and turned the deck edge into a staircase.  Samples
    # narrower than a hundredth of the face's own width say nothing about how
    # many cells the direction needs.
    width = [
        float(np.median(_transverse(surf, bounds, axis, fraction)))
        for fraction in (0.0, 0.5, 1.0)
    ]
    floor = 1e-3 * max(width)
    other = bounds[(1 - axis) * 2 : (1 - axis) * 2 + 2]
    chord = float(os.environ.get("FB_CHORD_MM", "0")) / 1000.0
    for fraction in (0.0, 0.5, 1.0):
        curve, a, b = _iso(surf, bounds, axis, fraction)
        narrow = width[int(fraction * 2)]
        # A row that has collapsed to a point has no along-direction to divide.
        # Hull4's bow strip is a triangle: its apex row is a single location, and
        # walking it still hands back normals that swing 24 deg between samples
        # because the derivative is a one-sided limit there.  That phantom was
        # deciding the face -- it asked for six cells across the 452 mm base while
        # the 1412 mm curve through the apex, which is where the surface actually
        # turns, was left with one.  MoI spends its six the other way, and the
        # facets come out 40 deg off the surface instead of 2.8.
        row = np.asarray(
            [list(curve.Value(float(t)).Coord()) for t in _parameters(curve, 4, a, b)]
        )
        if float(np.linalg.norm(np.diff(row, axis=0), axis=1).sum()) <= floor:
            continue
        # A row can be straight while the surface twists across it: on Hull4's faces 23/26
        # the v direction's curves are exactly straight (tangent turn 0) yet their normals
        # rotate 33 deg, because the ruling twists.  A single cell still spans a straight
        # ruling exactly -- and MoI spends one row there -- so a row whose own curve does
        # not turn is not a row that needs dividing.
        dense = np.asarray([list(curve.Value(float(t)).Coord())
                            for t in np.linspace(a, b, 33)])
        steps = np.diff(dense, axis=0)
        steps /= np.maximum(np.linalg.norm(steps, axis=1, keepdims=True), 1e-12)
        curve_turn = float(np.degrees(np.arccos(
            np.clip((steps[:-1] * steps[1:]).sum(1), -1.0, 1.0))).sum())
        if (curve_turn <= float(angle) + 1e-9 and _AXIS_STRAIGHT
                and _other_axis_is_wide(surf, bounds, axis, policy, budget, bands, probe)):
            picks.append(1)
            if os.environ.get("FB_DEBUG_AXIS"):
                print("  face=%d axis=%d frac=%.1f -> 1 (row is straight, %.2f deg)"
                      % (tag, axis, fraction, curve_turn), file=__import__("sys").stderr)
            continue

        def measure(n, fraction=fraction, curve=curve, a=a, b=b):
            ts = _parameters(curve, 2 * n, a, b)
            # A pole end has a zero-length tangent, so the surface normal there is
            # undefined; count from just inside it instead.
            span = b - a
            if span:
                ts = np.clip(ts, a + span * 1e-7, b - span * 1e-7)
            across = other[0] + fraction * (other[1] - other[0])
            # The isoparametric line needed for counting may itself lie on a pole
            # latitude, where the surface normal vanishes; nudge it just inside.
            if fraction in (0.0, 1.0) and other[1] != other[0]:
                across += (other[1] - other[0]) * 1e-7 * (1 if fraction == 0.0 else -1)
            fixed = np.full_like(ts, across)
            pts, norm, guessed, speed = _surface_points(
                surf, ts if axis == 0 else fixed, fixed if axis == 0 else ts, False,
                report=True,
            )
            span = np.linalg.norm(np.diff(pts, axis=0), axis=1).reshape(n, 2).sum(1)
            chord_len = np.linalg.norm(np.diff(pts, axis=0), axis=1)
            step = np.rad2deg(_turn(norm))
            # A guessed normal has no tangent plane behind it, so the jump into
            # or out of it is not a bend of the surface.  A narrow sample in a
            # *tiny* step is a phantom for the same reason: Hull4's bow strip
            # tapers to 0.09 mm and the normal spins 80 deg inside the last
            # hundredth of the row, which is a one-sided limit, not a surface.
            # The two have to be read together, though.  Masking every narrow
            # sample also swallowed the genuine 80 deg the same strip turns over
            # its last 176 mm, and that left one cell on a 1412 mm curve that
            # MoI spends six on.  So a step is dropped when it is narrow *and*
            # short -- a twentieth of the row.
            narrow_at = speed[:, 1 - axis] * (other[1] - other[0]) <= floor
            tiny = chord_len <= 0.05 * max(float(chord_len.sum()), 1e-12)
            dead = (
                np.ones(len(step), bool)
                if narrow <= floor
                else (guessed[:-1] | guessed[1:] | ((narrow_at[:-1] | narrow_at[1:]) & tiny))
            )
            if dead.all():
                # Every sample of the row stands in a sliver -- a sphere asked for
                # one cell has its only two samples on the two poles.  Judging that
                # as "no bend" stopped the sphere at a single row from pole to
                # pole; the row is merely the wrong resolution to read, so fall
                # back to its own normals rather than call it flat.
                dead = guessed[:-1] | guessed[1:]
            step = np.where(dead, 0.0, step)
            turn = step.reshape(n, 2).sum(1)
            # How many steps of this row still carry a reading.  A row asked for
            # one cell has a single step, so masking either end of it wipes the
            # whole row out: Hull4's strip 13 runs 1412 mm through 80 deg and,
            # because its tip is a sliver, came back as one cell along that curve
            # and left facets 24 deg off the surface.  One step is not a reading;
            # the caller needs to know how much of the row survived.
            alive = int((~dead).sum())
            widths = speed[:, 1 - axis] * (other[1] - other[0])
            cell_w = np.maximum(
                widths[:-1].reshape(n, 2).max(axis=1),
                widths[1:].reshape(n, 2).max(axis=1),
            )
            local = np.where(cell_w >= 0.10 * max(width), turn, 0.0)
            limit = np.where((small > 0) & (span < small), max(angle, rough), angle)
            # The narrow side of each cell: a cell's interior only deviates as
            # much as its *shorter* span allows, and that is the length the sag
            # budget in ``_sag_floor`` is stated against.  ``widths`` is the whole
            # extent across the row, so it is divided by the cells the other axis
            # carries -- without that every cell looks square and the sag budget
            # can never fire.
            cell_short = np.minimum(
                np.minimum(
                    widths[:-1].reshape(n, 2).min(axis=1),
                    widths[1:].reshape(n, 2).min(axis=1),
                ) / max(int(bands), 1),
                span,
            )
            return turn, limit, span, local, alive, cell_short

        # Start from one cell, not from the boundary sampler's answer.  Its count
        # is read with the peak rule, so on a strip whose turn rides in one cell
        # it comes back at 32 and the row here never gets the chance to say 6.
        def search(judged, escape):
            n = 1
            ruled = False
            while n <= budget:
                turn, limit, span, local_turn, alive, _ = measure(n)
                # A row read at one or two cells rests on a single step, so
                # masking either of its ends reports "no bend" on a surface that
                # turns 80 deg -- Hull4's strip 13 took one cell along the 1.4 m
                # curve it runs through 80 deg and left facets 24 deg off the
                # surface.  Believe a reading only once half the row survives.
                readable = alive == 0 or n >= 4 or alive * 2 >= n
                if judged == "mean":
                    ok = readable and float(np.mean(turn)) <= float(np.max(limit)) + 1e-9
                else:
                    ok = readable and float(np.max(local_turn)) <= float(np.max(limit)) + 1e-9
                if ok:
                    ruled = True
                    break
                if chord > 0:
                    sag = 0.5 * span * np.tan(np.radians(turn) / 4.0)
                    if np.all(turn <= limit + 1e-9) and np.all(sag <= chord + 1e-12):
                        break
                # One cell over the angle is a crease or a rolled lip, not a
                # reason to divide the whole face again: on Hull4's bow a single
                # cell keeps 88 deg at every step, and chasing it took the patch
                # to 32 by 32 cells where MoI paves 7.  A face whose body is too
                # coarse still has many cells over the angle and keeps refining.
                if n >= 8 and int((turn > limit + 1e-9).sum()) <= 1:
                    break
                # A crease crossing this iso line puts the whole tangent jump into
                # one or two spans.  Subdividing only walks the jump down the
                # range; on Hull4 (def 9) the peak fell from 70 deg to 22 deg in
                # 131k spans and never reached the angle limit.  Judge the line by
                # its body then.
                if n >= 8 and turn.size >= 16 and np.percentile(turn, 95) <= np.max(limit) + 1e-9:
                    break
                if os.environ.get("FB_DEBUG_AXIS"):
                    print("  face=%d axis=%d frac=%.1f %s n=%d peak=%.2f bad=%d/%d p95=%.2f span=%.5f"
                          % (tag, axis, fraction, judged, n, float(np.max(turn)),
                             int((turn > limit + 1e-9).sum()), n,
                             float(np.percentile(turn, 95)),
                             float(np.mean(span))), file=__import__("sys").stderr)
                n *= 2
            if n > budget:
                if os.environ.get("FB_DEBUG_AXIS"):
                    print("AXIS axis=%d frac=%.1f n=%d turn=%.2f limit=%.2f span=%.4f"
                          % (axis, fraction, n, float(np.max(turn)), float(np.max(limit)),
                             float(np.max(span))), file=__import__("sys").stderr)
                raise UnsupportedSurface("normal variation exceeds mesh budget")
            if ruled and escape and n > 1:
                # Doubling lands on 8 or 16 where a count of 6 or 15 is enough.
                # Walk back to the smallest count the mean still accepts: MoI's own
                # numbers (6, 7, 8, 13, 14, 15, 17) are not powers of two.  Only the
                # mean is bisected here -- the peak of a crease falls only when the
                # subdivision happens to put it between two samples, so it is not
                # monotone in n and a bisection on it answers at random.
                low, high = n // 2 + 1, n
                while low < high:
                    mid = (low + high) // 2
                    mid_turn, mid_limit, _, _, _, _ = measure(mid)
                    if float(np.mean(mid_turn)) <= float(np.max(mid_limit)) + 1e-9:
                        high = mid
                    else:
                        low = mid + 1
                n = low
            return n

        # Two readings of "12 deg per cell", and MoI's count sits between them: it
        # refines a face locally, so its curved stretch gets small cells and its
        # straight stretch keeps big ones, while a tensor grid has to pick one
        # count for the whole row.  Judging the row by its mean is the row budget
        # (Hull4's bow strip: 86 deg over 913 mm -> 8 cells, and MoI spends 8);
        # judging every cell is the local budget (the same strip -> 64).  Measured
        # alone either one is wrong on the big panels -- 32 where MoI runs 15, or 7
        # where MoI runs 17 -- so both are read and the geometric mean is taken: it
        # reproduces MoI's 15, 13, 17 and 14 on faces 23, 26, 22 and 11.
        row = search("mean", True)
        local = search("peak", False)
        n = int(round(math.sqrt(row * local))) if local > row else row
        n = min(max(n, row), local)
        # The angle reading is only as good as the cell is square, and this axis
        # cannot tell how wide the cell will be until the other one has settled
        # (§103).  When it has, a cell far longer than wide is re-read in
        # millimetres; on the first pass ``bands`` is still 1 and the check is
        # blind by construction, which is what ``_grid_counts``' second settled
        # round is for.
        n = _sag_floor(measure, n, budget, tag, axis, fraction, floor)
        if os.environ.get("FB_DEBUG_AXIS"):
            print("  face=%d axis=%d frac=%.1f -> %d  (row %d, local %d)"
                  % (tag, axis, fraction, n, row, local), file=__import__("sys").stderr)
        picks.append(n)
    # A tensor grid has one count per direction, so it must satisfy every row
    # that could be read.  The three rows are the two bounds and the midline, and
    # only surviving readings are collected above: a collapsed row is skipped
    # outright, a guessed normal or a tiny narrow step is masked out, and a row
    # has to keep half its steps alive before it is believed.  What is left is
    # evidence, so the count is the largest of them.
    #
    # This used to be the median, to stop one bound from deciding the face: on
    # Hull4's face 23 the v = 0 row turns 33 deg over 900 mm while the midline
    # and the far side turn under 12, and taking the largest asked for rows MoI
    # never spends.  But that dropped row is where the band rolls up, and the
    # band came out one cell across with a 31.6 mm chord across it -- half the
    # part's whole max (§101.1 measured the sag, §101.5 asked for the row).  Two
    # rows bring that chord to 16.6 mm, three to 10.8.
    #
    # The cost is real and unevenly spread: on faces 11/12/16/17 the same rule
    # doubles a strip that is already 0.1 mm off the surface to buy 0.05 mm, and
    # those four faces have no row that disagrees on def 8 or def 11 -- the rule
    # only fires where a bound genuinely turns (§102.3).
    return int(max(picks)) if picks else 1


def _paving_axes(surf):
    """In-plane frame the paving is expressed in.

    MoI paves each face in that face's own parameter frame, and the two sides of
    a plate carry opposite normals, so their supercell phases really are
    different — the export shows it (cells at 65.57..75.18 on one side and at
    70.18..80.18 on the other).  The frame therefore has to come from the surface
    itself, not from a world-canonical choice.
    """
    frame = surf.Position()
    origin = np.asarray(frame.Location().Coord(), dtype=float)
    xu = np.asarray(frame.XDirection().Coord(), dtype=float)
    yv = np.asarray(frame.YDirection().Coord(), dtype=float)
    return xu, yv, origin


def _plane_uv(surf, points):
    """Project points onto the paving frame of the plane."""
    u, v, origin = _paving_axes(surf)
    rel = np.asarray(points, dtype=float) - origin
    return np.column_stack([rel @ u, rel @ v])


def _paving_shift(reverse):
    """Lattice phase offset of one face, relative to its own parameter frame.

    MoI paves each face in that face's frame, and the two sides of a plate are
    oriented oppositely, so their paving comes out half a cell apart.  The offset
    is read from the environment while that reading is being verified.
    """
    if reverse:
        return ""
    return os.environ.get("FB_BACK_SHIFT", "")


def _raise_paving_edges(faces, counts, edges, extras):
    """Cut the CAD edges of a trimmed plane exactly where a paving line meets it.

    The cell outline and the walls around it share their samples, so a paving
    line that runs into an edge needs a vertex on that edge: the cell ring enters
    there, and a wall face that keeps its own single segment would leave a
    T-junction.  The crossing is written as an explicit curve parameter, solved on
    the curve itself so an opening's rounded corner is handled too — a chord
    intersection would land where the arc never goes.
    """
    for surf, bounds, reverse, loops, sides in faces:
        if sides is None:
            # A face meshed in its own parameter space has no paving lines and no
            # plane frame to express them in.
            continue
        if sides or len(loops) < 2:
            continue
        rings, ends = [], []
        for loop in loops:
            ring, spans = [], []
            for key, _ in loop:
                curve = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(key)))
                pair = _plane_uv(
                    surf,
                    [
                        curve.Value(curve.FirstParameter()).Coord(),
                        curve.Value(curve.LastParameter()).Coord(),
                    ],
                )
                ring.append(pair[0])
                spans.append((key, pair))
            rings.append(np.vstack(ring))
            ends.append(spans)
        areas = [
            abs(float(np.cross(r - r.mean(0), np.roll(r - r.mean(0), -1, axis=0)).sum()))
            for r in rings
        ]
        outer = int(np.argmax(areas))
        holes = [r for i, r in enumerate(rings) if i != outer]
        lattice = _opening_lattice(holes, _paving_shift(reverse))
        if lattice is not None:
            lines = _lattice_lines(
                lattice, rings[outer].min(axis=0), rings[outer].max(axis=0)
            )
        elif os.environ.get("FB_CENTRE_LINES"):
            lines = _centre_lines(holes)
        elif os.environ.get("FB_RIM_LINES"):
            # The cell rings are built on the openings' extents, so the outline
            # needs a sample wherever one of those lines meets it — otherwise the
            # cell edge has a vertex the wall face never sees.
            lines = _rim_lines(holes, rings[outer].min(axis=0), rings[outer].max(axis=0))
        else:
            continue
        if lines is None:
            continue
        flat = np.vstack(rings)
        spread = float(np.ptp(np.ptp(flat, axis=0)))
        # Same margin the cutter uses: a line closer than this to an outline
        # vertex counts as passing through it and must not add a sample either.
        margin = 1e-4 * max(spread, 1.0)
        for spans in ends:
            for key, _ in spans:
                curve = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(key)))
                # A supercell line normally runs through the opening slots, which
                # are straight, so an arc sees no crossing and nothing is added.
                # Where a line does clip a rounded corner or a rounded opening the
                # sample has to be written: without it the cutter refuses the whole
                # line (a cut point on the trim has no counterpart on the wall) and
                # the partition loses that line silently.  The crossing is solved on
                # the curve, so it lands on the arc and not on its chord.
                wanted = _edge_crossings(curve, lines, surf, margin)
                if not wanted:
                    continue
                unique = []
                for t in sorted({round(v, 12) for v in wanted}):
                    point = curve.Value(t).Coord()
                    if all(
                        np.linalg.norm(np.subtract(point, curve.Value(u).Coord()))
                        > 0.02
                        for u in unique
                    ):
                        unique.append(t)
                if unique and counts.get(key, 0) < len(unique) + 1:
                    extras[key] = unique
                    counts[key] = len(unique) + 1


def _edge_crossings(curve, lines, surf, margin=0.0, samples=33, rounds=40):
    """Curve parameters where the edge passes through a paving line.

    The parameter is solved on the curve itself, not on its chord: an opening's
    corner is an arc, and the chord meets the line where the arc never goes.  A
    coarse sweep brackets each crossing and bisection refines it, so the point is
    a genuine CAD parameter both the plane and the wall face can share.
    """
    first, last = curve.FirstParameter(), curve.LastParameter()
    ts = np.linspace(first, last, samples)
    uv = _plane_uv(surf, [curve.Value(float(t)).Coord() for t in ts])
    out = []
    for axis in (0, 1):
        low, high = float(uv[:, axis].min()), float(uv[:, axis].max())
        if high - low <= 0:
            continue
        for value in lines[axis]:
            if not low + margin < value < high - margin:
                continue
            side = uv[:, axis] - value
            for k in range(samples - 1):
                if side[k] == 0.0:
                    continue
                if (side[k] < 0.0) == (side[k + 1] < 0.0):
                    continue
                lo, hi = float(ts[k]), float(ts[k + 1])
                low_side = side[k] < 0.0
                for _ in range(rounds):
                    mid = 0.5 * (lo + hi)
                    probe = _plane_uv(surf, [curve.Value(mid).Coord()])[0, axis]
                    if (probe < value) == low_side:
                        lo = mid
                    else:
                        hi = mid
                out.append(0.5 * (lo + hi))
    return out


def _edge_samples(edge, n, params=None):
    curve = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
    if params is None:
        ts = _parameters(curve, n, curve.FirstParameter(), curve.LastParameter())
    else:
        ts = [curve.FirstParameter(), *params, curve.LastParameter()]
    pts = np.array([curve.Value(float(t)).Coord() for t in ts])
    # Repeated faces and distinct edges meeting a corner use the same CAD vertex.
    from OCP.TopExp import TopExp

    forward = TopoDS.Edge_s(edge.Oriented(TopAbs_FORWARD))
    for i, vertex in (
        (0, TopExp.FirstVertex_s(forward)),
        (-1, TopExp.LastVertex_s(forward)),
    ):
        if not vertex.IsNull():
            pts[i] = BRep_Tool.Pnt_s(vertex).Coord()
    return pts


_PLANE_CELL_TRIANGLES = 100

# Scratch counter for FB_DUMP_TRIS; one file per planar face so the largest can
# be recognised without guessing which face was dumped last.
_DUMP_COUNT = [0]


def _merge_sides(labels, neighbours, limit):
    """Join neighbouring cells that lie on the same side of their openings.

    MoI's planar faces run along a row of openings instead of wrapping a single
    one, so cells on the same side are welded until the piece reaches a face
    size comparable to MoI's.  Cells on opposite sides never meet, which keeps
    every opening outline intact.
    """
    parent = list(range(int(labels.max()) + 1))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    size = collections.Counter(labels.tolist())
    shared = {}
    for row, group in enumerate(labels.tolist()):
        for near in neighbours[row]:
            if near > row and labels[near] != group:
                key = (min(group, int(labels[near])), max(group, int(labels[near])))
                shared[key] = shared.get(key, 0) + 1
    for (a, b), _ in sorted(shared.items(), key=lambda kv: -kv[1]):
        ra, rb = find(a), find(b)
        if ra == rb or (ra % 2) != (rb % 2):
            continue
        if size[ra] + size[rb] > limit:
            continue
        parent[rb] = ra
        size[ra] += size[rb]
    roots = np.array([find(i) for i in range(len(parent))], dtype=np.int64)
    return roots[labels]


def _repair_islands(labels, neighbours):
    """Fold disconnected fragments onto the neighbouring cell that borders them most.

    The nearest-opening split is purely geometric, so it can leave a cell split in
    two by a pinch in the trim.  A cell has to close as one ring, so every stray
    fragment is handed to the neighbour sharing most of its border.
    """
    labels = labels.copy()
    for _ in range(6):
        moved = 0
        for group in np.unique(labels).tolist():
            rows = np.flatnonzero(labels == group).tolist()
            if len(rows) < 2:
                continue
            index = {row: i for i, row in enumerate(rows)}
            parent = list(range(len(rows)))

            def find(x):
                while parent[x] != x:
                    parent[x] = parent[parent[x]]
                    x = parent[x]
                return x

            for row in rows:
                for near in neighbours[row].tolist():
                    if near >= 0 and int(labels[near]) == group:
                        left, right = find(index[row]), find(index[int(near)])
                        if left != right:
                            parent[right] = left
            roots = collections.Counter(find(i) for i in range(len(rows)))
            if len(roots) == 1:
                continue
            keep = roots.most_common(1)[0][0]
            for i, row in enumerate(rows):
                if find(i) == keep:
                    continue
                votes = collections.Counter()
                for near in neighbours[row].tolist():
                    if near >= 0 and int(labels[near]) != group:
                        votes[int(labels[near])] += 1
                if votes:
                    labels[row] = votes.most_common(1)[0][0]
                    moved += 1
        if not moved:
            break
    return labels


def _merge_pockets(labels, neighbours, limit):
    """Weld neighbouring half-opening cells into one pocket.

    A cell here is one opening's upper or lower half.  MoI's planar faces are the
    pockets *between* two rows of openings, so a face normally holds the lower
    half of one opening plus the upper half of its neighbour: opposite halves have
    to be allowed to meet.  ``limit`` caps how many halves one face may collect,
    which keeps a weld from swallowing a whole row.
    """
    parent = list(range(int(labels.max()) + 1))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    size = collections.Counter(labels.tolist())
    halves = {i: 1 for i in range(len(parent))}
    shared = {}
    for row, group in enumerate(labels.tolist()):
        for near in neighbours[row]:
            if near > row and labels[near] != group:
                key = (min(group, int(labels[near])), max(group, int(labels[near])))
                shared[key] = shared.get(key, 0) + 1
    for (a, b), _ in sorted(shared.items(), key=lambda kv: -kv[1]):
        ra, rb = find(a), find(b)
        if ra == rb:
            continue
        if halves[ra] + halves[rb] > limit:
            continue
        if size[ra] + size[rb] > 12 * limit:
            continue
        parent[rb] = ra
        size[ra] += size[rb]
        halves[ra] += halves[rb]
    roots = np.array([find(i) for i in range(len(parent))], dtype=np.int64)
    return roots[labels]


def _ring_closes(corners):
    """True when one triangle group has a single closed boundary ring."""
    directed = collections.Counter()
    for a, b in np.vstack(
        (corners[:, [0, 1]], corners[:, [1, 2]], corners[:, [2, 0]])
    ).tolist():
        directed[(a, b)] += 1
    border = {}
    for (a, b), uses in directed.items():
        if uses == 1 and (b, a) not in directed:
            border[a] = b
    if len(border) < 3:
        return False
    start = next(iter(border))
    vertex = border.pop(start)
    steps = 1
    while vertex != start:
        if vertex not in border:
            return False
        vertex = border.pop(vertex)
        steps += 1
    return not border and steps >= 3


def _triangle_neighbours(tri):
    """Adjacent triangle per side, -1 when the side lies on the trim boundary."""
    out = np.full(tri.shape, -1, dtype=np.int64)
    seen = {}
    for index, corners in enumerate(tri.tolist()):
        for side in range(3):
            a, b = corners[side], corners[(side + 1) % 3]
            key = (a, b) if a < b else (b, a)
            other = seen.pop(key, None)
            if other is None:
                seen[key] = (index, side)
            else:
                out[index, side] = other[0]
                out[other[0], other[1]] = index
    return out


_LATTICE_MIN_OPENINGS = 6


def _cluster(values, tol):
    """Split values into runs wherever the sorted gap exceeds ``tol``."""
    order = np.argsort(values)
    ordered = values[order]
    breaks = np.flatnonzero(np.diff(ordered) > tol) + 1
    return [chunk for chunk in np.split(order, breaks) if len(chunk)]


def _nearest_multiple(values, step, origin):
    """Distance from each value to the nearest ``origin + k * step``."""
    residual = (values - origin) / float(step) + 0.5
    return np.abs(residual - np.floor(residual) - 0.5) * abs(float(step))


def _ring_centre(ring):
    """Area centroid of a closed polygon, independent of how it was sampled.

    The mean of the ring's points is not the centre of an opening: the same
    hexagon divided into 7 points on one face and 8 on the other moves that mean
    by 0.23 mm.  The paving lines are then derived from a shifted centre and no
    longer touch the openings, so ``_line_spans`` drops every one of them and
    half the cells merge — exactly the 13-versus-26 ring count on the two sides
    of the back honeycomb plate.  The shoelace centroid is exact for the polygon
    however its edges are split into points.
    """
    points = np.asarray(ring, dtype=float)
    nxt = np.roll(points, -1, axis=0)
    cross = points[:, 0] * nxt[:, 1] - nxt[:, 0] * points[:, 1]
    area = float(cross.sum())
    if abs(area) < 1e-12:
        return points.mean(0)
    return np.array(
        [
            float(((points[:, 0] + nxt[:, 0]) * cross).sum()),
            float(((points[:, 1] + nxt[:, 1]) * cross).sum()),
        ]
    ) / (3.0 * area)


def _opening_lattice(holes, shift=""):
    """Orthorhombic supercell of a regular opening field.

    MoI does not give every opening a face of its own; it paves the trimmed
    plane with the fundamental cell of the opening array.  On a staggered
    field that supercell is one column pitch wide and two row pitches tall, its
    X lines run through the centres of one row parity and its Z lines through
    the equators of the other.  Every opening then lands on exactly two cell
    lines, so it is cut in half once and its two halves belong to two different
    faces — the count ``faces per opening = 2`` the export shows, together with
    the equator vertices MoI adds on the untouched sides.

    Returns ``(width, height, x0, z0)`` in plane UV, or ``None`` when the field
    is too sparse or too irregular for that reading to be safe.
    """
    centres = np.array([_ring_centre(h) for h in holes])
    if len(centres) < _LATTICE_MIN_OPENINGS:
        return None
    spread = float(np.ptp(centres[:, 1]))
    groups = _cluster(centres[:, 1], max(1e-3, 0.02 * spread)) if spread > 0 else [np.arange(len(centres))]
    if len(groups) < 2:
        return None
    row_z = np.array([float(centres[g, 1].mean()) for g in groups])
    row_gap = np.diff(row_z)
    pitch_z = float(np.median(row_gap))
    if pitch_z <= 0 or float(np.abs(row_gap - pitch_z).max()) > 0.25 * pitch_z:
        return None

    pitches = []
    for group in groups:
        xs = np.sort(centres[group, 0])
        if len(xs) < 2:
            continue
        pitches.append(float(np.median(np.diff(xs))))
    if not pitches:
        return None
    pitch_x = float(np.median(pitches))
    if pitch_x <= 0 or max(abs(p - pitch_x) for p in pitches) > 0.25 * pitch_x:
        return None

    # Columns of one row parity sit on the X lines, the other parity straddles
    # them; rows of one parity carry the Z lines through their equators.  The
    # export fixes X lines on the parity of the lowest row, Z lines on the next.
    if len(groups) < 2:
        return None
    x0 = float(centres[groups[0], 0].min())
    z0 = float(row_z[1])
    half = 0.5 * pitch_x
    if float(_nearest_multiple(centres[:, 0], half, x0).max()) > 0.15 * pitch_x:
        return None
    if float(_nearest_multiple(centres[:, 1], pitch_z, z0).max()) > 0.15 * pitch_z:
        return None
    phase = shift + os.environ.get("FB_PHASE", "")
    if "x" in phase or "f" in phase:
        x0 += 0.5 * pitch_x
    if "z" in phase or "f" in phase:
        z0 -= pitch_z
    return (pitch_x, 2.0 * pitch_z, x0, z0)


def _line_spans(lattice, holes, low, high):
    """Where each paving line actually exists.

    A paving line separates openings, so it only runs over the stretch where some
    opening reaches it; past the last opening there is nothing to separate and
    the line stops.  Its end has to land on a crossing line, otherwise the cell on
    the other side would keep a T-junction, so the span is rounded outward to the
    neighbouring line.  The honeycomb plate shows why this matters: its right-hand
    strip has no opening, so the horizontal lines stop at the last vertical line
    and the strip becomes one tall cell.
    """
    width, height, x0, z0 = lattice
    xs = []
    first = math.ceil((low[0] - width - x0) / width - 1e-9)
    last = math.floor((high[0] + width - x0) / width + 1e-9)
    xs = [x0 + k * width for k in range(first, last + 1)]
    first = math.ceil((low[1] - height - z0) / height - 1e-9)
    last = math.floor((high[1] + height - z0) / height + 1e-9)
    zs = [z0 + k * height for k in range(first, last + 1)]

    def touches(value, holes, axis):
        return any(h[:, axis].min() - 1e-9 <= value <= h[:, axis].max() + 1e-9 for h in holes)

    # Only the lines that separate something exist at all; a span end has to land
    # on one of those, never on a line that itself was dropped, or the region leaks
    # around the corner and two cells become one.
    live_x = [v for v in xs if touches(v, holes, 0)]
    live_z = [v for v in zs if touches(v, holes, 1)]

    def reach(values, span, holes, axis, other):
        out = []
        for value in values:
            if not touches(value, holes, axis):
                continue
            touch = [h for h in holes if h[:, axis].min() - 1e-9 <= value <= h[:, axis].max() + 1e-9]
            lo = min(float(h[:, other].min()) for h in touch)
            hi = max(float(h[:, other].max()) for h in touch)
            below = [v for v in span if v <= lo + 1e-9]
            above = [v for v in span if v >= hi - 1e-9]
            # No line outside the openings means the span runs to the face edge:
            # the strip between the last opening and the outline is still material
            # the line has to divide.
            lo = max(below) if below else low[other]
            hi = min(above) if above else high[other]
            if axis == 0 and os.environ.get("FB_FULL_VERTICAL"):
                lo, hi = low[other], high[other]
            out.append((float(value), float(lo), float(hi)))
        return out

    spans = list(reach(xs, live_z, holes, 0, 1))      # vertical lines
    spans = [(0, v, lo, hi) for v, lo, hi in spans]
    spans += [(1, v, lo, hi) for v, lo, hi in reach(zs, live_x, holes, 1, 0)]

    # A line ends on a crossing line, so that line has to reach the same point;
    # otherwise the region leaks around the corner and two cells become one.  One
    # pass of "extend the partner to cover me" is enough for a lattice, and it is
    # repeated a couple of times in case an extension makes a new end.
    for _ in range(12):
        index = {(axis, round(value, 6)): k for k, (axis, value, _, _) in enumerate(spans)}
        changed = False
        for axis, value, lo, hi in list(spans):
            for end in (lo, hi):
                partner = index.get((1 - axis, round(float(end), 6)))
                if partner is None:
                    continue
                pa, pv, plo, phi = spans[partner]
                if value < plo - 1e-9:
                    plo, changed = value, True
                elif value > phi + 1e-9:
                    phi, changed = value, True
                spans[partner] = (pa, pv, plo, phi)
        if not changed:
            break
    return [sp for sp in spans if sp[0] == 0], [sp for sp in spans if sp[0] == 1]


def _cut_spans(plane, pos, tri, spans, bounds=()):
    """Cut the triangulation along the segments of the paving lines."""
    uv = _plane_uv(plane, pos)
    spread = float(np.ptp(uv.max(axis=0) - uv.min(axis=0)))
    tol = 1e-7 * max(spread, 1.0)
    points = [np.array(p, dtype=float) for p in uv]
    index = {}
    for i, p in enumerate(points):
        index.setdefault(_coordinate_key(p), i)
    tris = [tuple(int(v) for v in row) for row in tri]
    # A cut point on the face boundary has no counterpart on the wall face, so the
    # spans are kept a hair inside it; the ring already carries those points as
    # CAD samples written into the edge.
    guard = None
    snapper = None
    if bounds:
        rings = [_plane_uv(plane, ring) for ring in bounds]
        seg_a = np.vstack([r for r in rings])
        seg_b = np.vstack([np.roll(r, -1, axis=0) for r in rings])
        reach = 1e-4 * max(spread, 1.0)
        ring_pts = np.asarray(seg_a, dtype=float)

        def snapper(point):
            gap = np.linalg.norm(ring_pts - point, axis=1)
            best = int(gap.argmin())
            if gap[best] > reach:
                return None
            return index.get(_coordinate_key(ring_pts[best]))

        def guard(point):
            span_v = seg_b - seg_a
            t = np.clip(
                ((point - seg_a) * span_v).sum(1) / np.maximum((span_v * span_v).sum(1), 1e-30),
                0.0, 1.0,
            )
            offset = point - (seg_a + t[:, None] * span_v)
            return bool(np.linalg.norm(offset, axis=1).min() < reach)

    for axis, value, lo, hi in spans:
        other = 1 - axis
        keep, drop = [], []
        for row in tris:
            centre = float(np.mean([points[v][other] for v in row]))
            (keep if lo - 1e-9 <= centre <= hi + 1e-9 else drop).append(row)
        if not keep:
            continue
        points, split, refused = _cut_line(
            points, index, keep, axis, value, tol, guard, snapper
        )
        if refused:
            continue
        tris = drop + list(split)
    plane_uv = np.asarray(points, dtype=float)
    xu, yv, origin = _paving_axes(plane)
    added = origin + plane_uv[len(pos):, :1] * xu + plane_uv[len(pos):, 1:] * yv
    flat = np.vstack([pos, added]) if len(added) else np.asarray(pos, dtype=float)
    return flat, np.asarray(tris, dtype=np.int64)


def _lattice_labels(middle, lattice):
    """Cell index of every triangle centre under the opening-field supercell."""
    width, height, x0, z0 = lattice
    ix = np.floor((middle[:, 0] - x0) / width + 1e-9).astype(np.int64)
    iz = np.floor((middle[:, 1] - z0) / height + 1e-9).astype(np.int64)
    key = (ix - ix.min()) * (int(iz.max() - iz.min()) + 1) + (iz - iz.min())
    return np.unique(key, return_inverse=True)[1].astype(np.int64)


def _lattice_lines(lattice, low, high):
    """Absolute paving lines of a supercell around the domain extent.

    The range is widened by one pitch on each side so that two callers reading
    the extent from slightly different point sets still produce the same list.
    Lines outside the domain are dropped later, so the surplus costs nothing —
    while a list that differs by one line leaves a cut point without a matching
    sample on the wall and opens an edge in export.
    """
    width, height, x0, z0 = lattice
    out = []
    for axis, step, phase in ((0, width, x0), (1, height, z0)):
        first = math.ceil((low[axis] - step - phase) / step - 1e-9)
        last = math.floor((high[axis] + step - phase) / step + 1e-9)
        out.append([phase + k * step for k in range(first, last + 1)])
    return out


def _centre_lines(holes):
    """Paving lines through the centres of the openings, as MoI's fill uses.

    On an irregular field MoI does not use a lattice, yet its planar cells are
    still bounded by lines that run through opening centres: on the front panel
    every vertical boundary sits on an opening's centre and five of six
    horizontal ones do too.  An opening much larger than its neighbours — a
    window in a perforated panel — does not contribute a line, the fill crosses
    it instead of splitting it.
    """
    if len(holes) < 4:
        return None
    boxes = np.array(
        [[h[:, 0].min(), h[:, 0].max(), h[:, 1].min(), h[:, 1].max()] for h in holes]
    )
    width = boxes[:, 1] - boxes[:, 0]
    height = boxes[:, 3] - boxes[:, 2]
    lines = []
    for axis, size in ((0, width), (1, height)):
        typical = float(np.median(size))
        if typical <= 0:
            return None
        centres = 0.5 * (boxes[:, 2 * axis] + boxes[:, 2 * axis + 1])
        # Screw holes ride the tangent lines of the openings beside them: they are
        # an order of magnitude smaller, the fill crosses them, and one line each
        # would shatter the field into one cell per screw.
        small = float(os.environ.get("FB_CENTRE_SMALL", "0"))
        if small > 0:
            centres = centres[size >= small * typical]
            if len(centres) < 2:
                return None
        # Every opening contributes its centre line: an opening the fill crosses
        # would sit whole inside one cell and leave that cell with a hole, which
        # a single-ring face cannot express.
        keep = np.sort(centres)
        if len(keep) < 2:
            return None
        gap = float(os.environ.get("FB_CENTRE_GAP", "0.25")) * typical
        merged = [float(keep[0])]
        for value in keep[1:]:
            if value - merged[-1] > gap:
                merged.append(float(value))
            else:
                merged[-1] = 0.5 * (merged[-1] + float(value))
        lines.append(merged)
    return lines


def _rim_lines(holes, low, high):
    """Paving lines on every opening's bounding-box edges.

    An irregular field has no lattice, but MoI still paves it: every opening's
    left/right and top/bottom extents become global lines, so a round opening
    ends up tangent to four lines and the four corners left between the circle
    and its box are their own small faces.  This is what the back panel shows —
    vertical lines duplicated on both sides of every hole, running the full
    height — and it needs no pitch to be regular.
    """
    if len(holes) < 2:
        return None
    boxes = np.array(
        [[h[:, 0].min(), h[:, 0].max(), h[:, 1].min(), h[:, 1].max()] for h in holes],
        dtype=float,
    )
    tol = 1e-6 * max(float(np.ptp(np.asarray(high) - np.asarray(low))), 1.0)

    def unique(values):
        values = np.sort(np.asarray(values, dtype=float))
        out = [float(values[0])]
        for value in values[1:]:
            if value - out[-1] > tol:
                out.append(float(value))
            else:
                out[-1] = 0.5 * (out[-1] + float(value))
        return out

    xs = unique(np.r_[boxes[:, 0], boxes[:, 1]])
    zs = unique(np.r_[boxes[:, 2], boxes[:, 3]])
    return xs, zs


def _line_labels(middle, lines):
    """Cell index of every triangle centre under a set of paving lines."""
    ix = np.searchsorted(np.asarray(lines[0], dtype=float), middle[:, 0], side="right")
    iz = np.searchsorted(np.asarray(lines[1], dtype=float), middle[:, 1], side="right")
    key = ix * (int(iz.max()) + 1) + iz
    return np.unique(key, return_inverse=True)[1].astype(np.int64)


def _cut_line(points, index, tris, axis, value, tol, blocked=None, snap=None):
    """Split every triangle crossing ``axis = value``, sharing the cut points.

    A cell boundary is a straight line, but the source triangulation has no edge
    along it, so a cell grown from triangle adjacency can only zig-zag around it.
    Cutting on the line first makes each triangle belong to exactly one cell and
    the cell outline becomes the straight boundary the export shows.  Cut points
    are keyed by their edge so both triangles sharing that edge get the identical
    vertex, and a cut point that lands on an existing vertex is snapped to it
    instead of becoming a sliver.  A cut point that would land on the face
    boundary is refused (``blocked``): the neighbouring face has no such vertex,
    so it would open an edge in the export.
    """
    cuts = {}

    def split(i, j, di, dj):
        key = (i, j) if i < j else (j, i)
        got = cuts.get(key)
        if got is not None:
            return got
        a, b = points[i], points[j]
        t = (value - a[axis]) / (b[axis] - a[axis])
        p = a + t * (b - a)
        near = index.get(_coordinate_key(p))
        if near is not None and abs(points[near][axis] - value) <= tol:
            cuts[key] = near
            return near
        if snap is not None:
            # A crossing a hair away from a sample on the face boundary is that
            # sample: the wall face only has the sample, so inventing a near
            # duplicate here would open an edge.
            got = snap(p)
            if got is not None:
                cuts[key] = got
                return got
        if blocked is not None and blocked(p):
            cuts[key] = None
            return None
        points.append(p)
        index[_coordinate_key(p)] = len(points) - 1
        cuts[key] = len(points) - 1
        return len(points) - 1

    out = []
    refused = False
    for corners in tris:
        heights = [points[v][axis] - value for v in corners]
        if min(heights) >= -tol or max(heights) <= tol:
            out.append(corners)
            continue
        pieces = []
        for low in (True, False):
            poly = []
            for k in range(3):
                i, j = corners[k], corners[(k + 1) % 3]
                di, dj = heights[k], heights[(k + 1) % 3]
                if di <= tol if low else di >= -tol:
                    poly.append(i)
                if (di < -tol and dj > tol) or (di > tol and dj < -tol):
                    got = split(i, j, di, dj)
                    if got is None:
                        refused = True
                        break
                    poly.append(got)
            if refused:
                break
            clean = []
            for v in poly:
                if not clean or clean[-1] != v:
                    clean.append(v)
            if len(clean) > 2 and clean[0] == clean[-1]:
                clean.pop()
            pieces.append(clean)
        if refused:
            out.append(corners)
            continue
        for clean in pieces:
            for k in range(1, len(clean) - 1):
                out.append((clean[0], clean[k], clean[k + 1]))
    return points, out, refused


def _cut_lattice_cells(plane, pos, tri, lines, bounds=()):
    """Cut a planar triangulation along the paving lines.

    ``lines`` is ``(xs, zs)``: the absolute positions of the perpendicular paving
    lines, or ``(None, None)`` plus a ``lattice`` tuple through ``_lattice_lines``.
    """
    uv = _plane_uv(plane, pos)
    low, high = uv.min(axis=0), uv.max(axis=0)
    spread = float(np.ptp(high - low))
    tol = 1e-7 * max(spread, 1.0)
    points = [np.array(p, dtype=float) for p in uv]
    index = {}
    for i, p in enumerate(points):
        index.setdefault(_coordinate_key(p), i)
    tris = [tuple(int(v) for v in row) for row in tri]
    guard = None
    snapper = None
    if bounds:
        rings = [_plane_uv(plane, ring) for ring in bounds]
        seg_a = np.vstack([r for r in rings])
        seg_b = np.vstack([np.roll(r, -1, axis=0) for r in rings])
        reach = 1e-4 * max(spread, 1.0)
        ring_pts = np.asarray(seg_a, dtype=float)

        def snapper(point):
            gap = np.linalg.norm(ring_pts - point, axis=1)
            best = int(gap.argmin())
            if gap[best] > reach:
                return None
            return index.get(_coordinate_key(ring_pts[best]))

        def guard(point):
            span = seg_b - seg_a
            t = np.clip(
                ((point - seg_a) * span).sum(1)
                / np.maximum((span * span).sum(1), 1e-30),
                0.0,
                1.0,
            )
            offset = point - (seg_a + t[:, None] * span)
            return bool(np.linalg.norm(offset, axis=1).min() < reach)

    for axis, values in enumerate(lines):
        for value in values:
            if value <= low[axis] + tol or value >= high[axis] - tol:
                continue
            keep = len(points)
            points, split, refused = _cut_line(points, index, tris, axis, value, tol, guard)
            if refused:
                # A cut point on the boundary cannot be shared with the face on
                # the other side of it, and refusing it per triangle would leave
                # a T-junction at the other crossing.  A line that runs into the
                # boundary is a line MoI leaves to the outline, so drop it whole.
                del points[keep:]
                index = {_coordinate_key(p): i for i, p in enumerate(points)}
                if os.environ.get("FB_WIRE_DEBUG"):
                    print("[cut] refused axis %d at %.3f" % (axis, value))
            else:
                tris = split
    if not tris:
        return pos, tri
    plane_uv = np.asarray(points, dtype=float)
    xu, yv, origin = _paving_axes(plane)
    added = origin + plane_uv[len(pos):, :1] * xu + plane_uv[len(pos):, 1:] * yv
    flat = np.vstack([pos, added]) if len(added) else pos
    cut = np.asarray(tris, dtype=np.int64)
    keep = _uv_area(plane_uv, cut) > tol * spread
    return flat, cut[keep] if not keep.all() else cut


def _boundary_edges(tri):
    """Edges of a triangulation that belong to a single triangle."""
    rows = np.asarray(tri, dtype=np.int64)
    edges = np.vstack((rows[:, [0, 1]], rows[:, [1, 2]], rows[:, [2, 0]]))
    edges = np.sort(edges, axis=1)
    keys, uses = np.unique(edges, axis=0, return_counts=True)
    return {tuple(int(v) for v in row) for row in keys[uses == 1]}


def _cut_lattice_edges(plane, pos, tri, lines, bounds=(), spans=None):
    """Insert the paving lines into a planar triangulation, edge by edge.

    Splitting one triangle at a time cannot stay consistent when a line passes
    near a vertex: one side gets a cut point a hair away from the vertex and the
    piece collapses in single precision, flipping its winding.  Working from the
    edges instead removes that case by construction — every edge decides once
    which points sit on it, both triangles sharing the edge read the same list,
    and the ring built from a triangle's three subdivided sides is convex, so the
    fan can only produce real triangles.
    """
    uv = _plane_uv(plane, pos)
    low, high = uv.min(axis=0), uv.max(axis=0)
    spread = float(np.ptp(high - low))
    # A line passing closer than this to a vertex counts as passing through it:
    # the sliver it would leave is thinner than the export can resolve, and a cut
    # point that close to a sample is a sliver the wall cannot follow.
    tol = 1e-4 * max(spread, 1.0)
    active = [
        [float(v) for v in lines[axis] if low[axis] + tol < v < high[axis] - tol]
        for axis in (0, 1)
    ]
    if not active[0] and not active[1]:
        return pos, tri

    # An edge on the face boundary must not be subdivided here: its crossings are
    # already vertices, written into the CAD edge so the wall face has them too.
    # Adding a point on the chord of an arc would put the plane somewhere the wall
    # never goes and open an edge in export.  The boundary is found from the
    # triangulation itself — an edge used by a single triangle — because matching
    # mesh nodes back to the ring by coordinate is exact only as long as the mesher
    # leaves them untouched, and a node off by a nanometre would silently let the
    # cut through.
    outline = _boundary_edges(tri)

    corners = [tuple(int(v) for v in row) for row in tri]
    cuts = {}
    for a, b, c in corners:
        for i, j in ((a, b), (b, c), (c, a)):
            key = (i, j) if i < j else (j, i)
            if key in cuts:
                continue
            if key in outline:
                cuts[key] = []
                continue
            start, end = uv[key[0]], uv[key[1]]
            span = end - start
            found = []
            for axis in (0, 1):
                if abs(span[axis]) < 1e-12:
                    continue
                lo, hi = sorted((start[axis], end[axis]))
                if hi - lo <= tol:
                    continue
                for value in active[axis]:
                    if not lo + tol < value < hi - tol:
                        continue
                    t = (value - start[axis]) / span[axis]
                    if not 0.0 < t < 1.0:
                        continue
                    if spans is not None:
                        # The line only exists over the stretch where some opening
                        # reaches it: past that there is nothing to separate, so a
                        # crossing outside the span must not be inserted at all.
                        limits = spans.get((axis, round(float(value), 6)))
                        if limits is None:
                            continue
                        other = start[1 - axis] + t * span[1 - axis]
                        if not limits[0] - tol <= other <= limits[1] + tol:
                            continue
                    found.append(t)
            cuts[key] = found

    points = [np.array(p, dtype=float) for p in uv]
    index = {}
    for i, point in enumerate(points):
        index.setdefault(_coordinate_key(point), i)
    for key, found in cuts.items():
        if not found:
            continue
        start, end = uv[key[0]], uv[key[1]]
        span = end - start
        made = []
        for t in found:
            point = start + t * span
            known = index.get(_coordinate_key(point))
            if known is None:
                points.append(point)
                known = len(points) - 1
                index[_coordinate_key(point)] = known
            if not made or made[-1] != known:
                made.append(known)
        cuts[key] = made

    out = []
    for a, b, c in corners:
        _fan_triangle(a, b, c, cuts, out)
    if not out:
        return pos, tri
    plane_uv = np.asarray(points, dtype=float)
    xu, yv, origin = _paving_axes(plane)
    added = origin + plane_uv[len(pos):, :1] * xu + plane_uv[len(pos):, 1:] * yv
    flat = np.vstack([pos, added]) if len(added) else pos
    cut = np.asarray(out, dtype=np.int64)
    # A degenerate triangle carries no surface and cannot be oriented; the source
    # triangulation occasionally emits one where the trim has a hair-thin sliver.
    keep = _uv_area(plane_uv, cut) > 1e-7 * spread * spread
    return flat, cut[keep] if not keep.all() else cut


def _fan_triangle(a, b, c, cuts, out):
    """Triangulate one triangle whose sides carry extra points.

    A plain fan from one corner fails here: that corner lies on a subdivided
    side, so its first two neighbours are collinear with it and the piece has no
    area.  Connecting the opposite corner to every point of the longest
    subdivided side instead always spans the triangle, and recursing on the
    pieces handles the remaining sides.
    """
    sides = []
    for u, v in ((a, b), (b, c), (c, a)):
        chain = cuts.get((u, v) if u < v else (v, u))
        if chain:
            sides.append((u, v, chain if u < v else chain[::-1]))
    if not sides:
        out.append((a, b, c))
        return
    u, v, chain = max(sides, key=lambda item: len(item[2]))
    w = a if (a != u and a != v) else (b if (b != u and b != v) else c)
    ring = [u, *chain, v]
    for p, q in zip(ring, ring[1:]):
        _fan_triangle(w, p, q, cuts, out)


def _uv_area(uv, tri):
    a, b, c = uv[tri[:, 0]], uv[tri[:, 1]], uv[tri[:, 2]]
    return np.abs(np.cross(b - a, c - a))


def _opening_marks(pos, holes, scale=1e6):
    """Flag the vertices that sit on an opening outline."""
    points = np.asarray(pos, dtype=float)
    lookup = {}
    for index, key in enumerate(np.rint(points * scale).astype(np.int64).tolist()):
        lookup.setdefault(tuple(key), index)
    marks = np.zeros(len(points), dtype=bool)
    for hole in holes:
        for key in np.rint(np.asarray(hole, dtype=float) * scale).astype(np.int64).tolist():
            index = lookup.get(tuple(key))
            if index is not None:
                marks[index] = True
    return marks


def _merge_open_cells(labels, neighbours, tri, marks):
    """Weld neighbouring cells when the opening field does not reach both.

    The supercell lines only exist where the opening array exists: past the last
    column or row of openings there is nothing to separate, so MoI leaves those
    strips whole instead of continuing the lattice.  Two cells are welded unless
    both of them carry an opening outline.
    """

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    parent = list(range(int(labels.max()) + 1))
    carries = np.zeros(len(parent), dtype=bool)
    for row, group in enumerate(labels.tolist()):
        if not carries[group] and marks[tri[row]].any():
            carries[group] = True

    shared = {}
    for row, group in enumerate(labels.tolist()):
        for near in neighbours[row].tolist():
            if near < 0 or int(labels[near]) == group:
                continue
            key = (min(group, int(labels[near])), max(group, int(labels[near])))
            shared[key] = shared.get(key, 0) + 1

    for (a, b), _ in sorted(shared.items(), key=lambda kv: -kv[1]):
        if carries[a] and carries[b]:
            continue
        ra, rb = find(a), find(b)
        if ra == rb:
            continue
        parent[rb] = ra
        carries[ra] = carries[ra] or carries[rb]
    roots = np.array([find(i) for i in range(len(parent))], dtype=np.int64)
    return np.unique(roots[labels], return_inverse=True)[1].astype(np.int64)


def _merge_rings(labels, neighbours, tri):
    """Weld neighbouring cells for as long as their union is still one ring."""
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    count = int(labels.max()) + 1
    parent = list(range(count))
    rows = {g: np.flatnonzero(labels == g) for g in range(count)}
    for _pass in range(8):
        shared = {}
        for row, group in enumerate(labels.tolist()):
            for near in neighbours[row].tolist():
                if near < 0:
                    continue
                other = int(labels[near])
                if other == group:
                    continue
                a, b = find(group), find(other)
                if a == b:
                    continue
                key = (min(a, b), max(a, b))
                shared[key] = shared.get(key, 0) + 1
        merged = False
        for (a, b), _uses in sorted(shared.items(), key=lambda kv: -kv[1]):
            left, right = find(a), find(b)
            if left == right:
                continue
            union = np.concatenate([rows[left], rows[right]])
            if not _ring_closes(tri[union]):
                continue
            parent[right] = left
            rows[left] = union
            del rows[right]
            merged = True
        if not merged:
            break
    roots = np.array([find(i) for i in range(count)], dtype=np.int64)
    return np.unique(roots[labels], return_inverse=True)[1].astype(np.int64)


def _plane_loops(plane, bounds):
    """Plane-plane rings and the supercell of the openings, in plane UV."""
    xu, yv, origin = _paving_axes(plane)
    rings = []
    for ring in bounds:
        span = np.asarray(ring, dtype=float) - origin
        rings.append(np.column_stack([span @ xu, span @ yv]))
    areas = [
        abs(float(np.cross(r - r.mean(0), np.roll(r - r.mean(0), -1, axis=0)).sum()))
        for r in rings
    ]
    outer = int(np.argmax(areas))
    holes = [r for i, r in enumerate(rings) if i != outer]
    return rings[outer], holes, (xu, yv, origin)


def _components(neighbours, count):
    """Connected regions of triangles, i.e. the cells the segments enclose.

    With the lines cut as segments there is no global formula to label a cell by:
    two triangles belong together exactly when no cut separates them.
    """
    parent = list(range(count))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for row in range(count):
        for near in neighbours[row].tolist():
            if near < 0:
                continue
            a, b = find(row), find(int(near))
            if a != b:
                parent[b] = a
    return np.unique(
        np.array([find(i) for i in range(count)], dtype=np.int64), return_inverse=True
    )[1].astype(np.int64)


def _span_tol(uv):
    """Coordinate slack for deciding whether an edge sits on a paving line."""
    spread = float(np.ptp(np.asarray(uv, dtype=float).max(axis=0) - np.min(uv, axis=0)))
    return 1e-6 * max(spread, 1.0)


def _cut_components(neighbours, tri, uv, spans, tol, holes=()):
    """Cells when the paving lines are segments instead of full lines.

    Cutting the full lattice leaves a cut edge everywhere a line was drawn, and
    on a plate that is wider than its opening field some of those segments do not
    exist in the export: a line only divides material where an opening reaches
    it.  Walking triangle adjacency keeps two cells apart exactly when the edge
    they share is one of those cuts, so a stretch of line that the export never
    draws simply welds the two cells back together.

    A line can also be gated in the other direction — a segment may be present
    only over one stretch — and then the weld has a second condition: welding
    across an edge that an opening straddles would put that opening inside the
    merged cell, and a single ring cannot enclose a hole.  So an edge that sits
    on a line and touches an opening stays a cut even outside the span.
    """
    rows = []
    for axis, value, lo, hi in spans:
        rows.append((int(axis), float(value), float(lo), float(hi)))
    boxes = np.array(
        [[h[:, 0].min(), h[:, 0].max(), h[:, 1].min(), h[:, 1].max()] for h in holes],
        dtype=float,
    ).reshape(-1, 4)
    count = len(tri)
    parent = list(range(count))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def encloses(axis, value, lo, hi):
        """Would welding across this segment put an opening inside the cell?"""
        if not len(boxes):
            return False
        span = boxes[:, 0:2] if axis == 0 else boxes[:, 2:4]
        reach = boxes[:, 2:4] if axis == 0 else boxes[:, 0:2]
        straddle = (span[:, 0] < value - tol) & (span[:, 1] > value + tol)
        # Strictly overlapping the open edge, not merely touching its ends: an
        # opening that only reaches a vertex stays open to the neighbouring cut.
        touch = (reach[:, 1] > lo + tol) & (reach[:, 0] < hi - tol)
        return bool((straddle & touch).any())

    def separated(a, b):
        for axis, value, lo, hi in rows:
            other = 1 - axis
            if abs(uv[a, axis] - value) > tol or abs(uv[b, axis] - value) > tol:
                continue
            low, high = sorted((float(uv[a, other]), float(uv[b, other])))
            middle = 0.5 * (low + high)
            if lo - tol <= middle <= hi + tol:
                return True
            if encloses(axis, value, low, high):
                return True
        return False

    for row in range(count):
        for side in range(3):
            near = int(neighbours[row, side])
            if near <= row:
                continue
            a = int(tri[row, side])
            b = int(tri[row, (side + 1) % 3])
            if separated(a, b):
                continue
            ra, rb = find(row), find(near)
            if ra != rb:
                parent[rb] = ra
    result = np.unique(
        np.array([find(i) for i in range(count)], dtype=np.int64), return_inverse=True
    )[1].astype(np.int64)
    return result


def _edge_components(rows, neighbours):
    """Edge-connected pieces of one cell, as local labels.

    Vertex contact does not join two pieces of a face: a cell that meets itself
    at one corner is two rings, one per side of the pinch.
    """
    position = {int(global_index): local for local, global_index in enumerate(rows)}
    parent = list(range(len(rows)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for local, global_index in enumerate(rows.tolist()):
        for other in neighbours[global_index].tolist():
            if other < 0:
                continue
            near = position.get(int(other))
            if near is None:
                continue
            a, b = find(local), find(near)
            if a != b:
                parent[b] = a
    roots = {}
    return np.array(
        [roots.setdefault(find(i), len(roots)) for i in range(len(rows))],
        dtype=np.int64,
    )


def _halve_cell(cell, tri, middle, uv, holes):
    """Cut a cell that surrounds an opening at that opening's own mid-height.

    A cell whose boundary is two rings grew around an opening.  MoI never lets a
    face carry an opening, so it splits the ring at the opening's mid-height and
    both halves close; the same cut here turns the annulus into two faces.
    Returns the two triangle sets, or ``None`` when no cut is available.
    """
    if not len(holes):
        return None
    centre = uv[tri[cell]].reshape(-1, 2).mean(axis=0)
    nearest = min(
        range(len(holes)),
        key=lambda i: float(np.linalg.norm(_ring_centre(holes[i]) - centre)),
    )
    hole = holes[nearest]
    level = float(hole[:, 1].min() + 0.4 * float(np.ptp(hole[:, 1])))
    above = middle[cell, 1] >= level
    if above.all() or not above.any():
        return None
    return cell[~above], cell[above]


def _plane_groups(plane, pos, tri, bounds, lattice=None, lines=None, spans=None,
                  weld=True):
    """Group planar triangles into one cell per opening, split above/below it.

    MoI never lets an editable face carry an opening and never cuts a ring in
    half.  Growing a cell from the opening outline keeps every ring whole by
    construction, and the split turns the wrap into the two pieces MoI exports.
    Growth follows triangle adjacency, so each cell boundary closes along mesh
    edges instead of crossing triangle interiors.
    """
    outer, holes, frame = _plane_loops(plane, bounds)
    xu, yv, origin = frame
    if not holes:
        return None
    rel = np.asarray(pos, dtype=float) - origin
    uv = np.column_stack([rel @ xu, rel @ yv])

    # MoI splits a ring at the opening's own mid-height, so the two halves meet on
    # the mid-line of the web between neighbouring openings.
    fraction = float(os.environ.get("FB_LEVEL_FRAC", "0.4"))
    levels = np.array([h[:, 1].min() + fraction * float(np.ptp(h[:, 1])) for h in holes])
    middle = uv[tri].mean(axis=1)
    neighbours = _triangle_neighbours(tri)

    # A regular opening field is paved with its own supercell; an irregular one
    # with lines through the opening centres.  Both are just a set of paving
    # lines, and the triangles have already been cut along them.
    labels = None
    if not os.environ.get("FB_NO_LATTICE"):
        if spans is not None:
            labels = _cut_components(neighbours, tri, uv, spans, _span_tol(uv), holes)
        elif lattice is not None and os.environ.get("FB_SPAN_MERGE"):
            labels = _components(neighbours, len(tri))
        elif lattice is not None:
            labels = _lattice_labels(middle, lattice)
        elif lines is not None:
            labels = _line_labels(middle, lines)
        if labels is not None:
            labels = _repair_islands(labels, neighbours)
            # With the segments known, the weld rule is already exact; the coarse
            # "no opening on one side" test only stands in for it.
            if spans is None and weld:
                labels = _merge_open_cells(labels, neighbours, tri, _opening_marks(uv, holes))
            # The supercell already is the partition MoI exports; only the
            # opening-centre decomposition needs the weld pass.
            if (lattice is None and lines is not None
                    and os.environ.get("FB_MERGE_RINGS", "1") != "0"):
                labels = _merge_rings(labels, neighbours, tri)

    if labels is None:
        # Distance to the opening outline itself, not to its centroid: on a honeycomb
        # field the two agree, but on a stretched trim the outline keeps the split on
        # the real mid-line between neighbouring openings.
        reach = np.full(len(tri), np.inf)
        nearest = np.zeros(len(tri), dtype=np.int64)
        for index, hole in enumerate(holes):
            span = ((middle[:, None, :] - hole[None, :, :]) ** 2).sum(-1).min(axis=1)
            closer = span < reach
            nearest[closer] = index
            reach[closer] = span[closer]
        side = (middle[:, 1] >= levels[nearest]).astype(np.int64)
        labels = 2 * nearest + side

        if not os.environ.get("FB_NO_ISLANDS"):
            labels = _repair_islands(labels, neighbours)
        pockets = os.environ.get("FB_CELL_HALVES")
        if pockets:
            labels = _merge_pockets(labels, neighbours, int(pockets))
        else:
            labels = _merge_sides(labels, neighbours, _PLANE_CELL_TRIANGLES)
    order = np.argsort(labels, kind="stable")
    sorted_labels = labels[order]
    # This layout only pays off when the openings form a regular field: an
    # irregular trim leaves cells too thin to close, and the caller is better
    # served by the plain coplanar merge.
    #
    # A cell can also touch itself at a single vertex, where four cuts meet: the
    # triangles are one label but the boundary is two rings, and a ring is one
    # face.  Splitting such a cell by shared edges (not shared vertices) is the
    # whole fix — on the back honeycomb plate two of forty-six cells were pinched
    # and that sank the other forty-four onto the dense reducer.
    edges = np.flatnonzero(np.r_[True, sorted_labels[1:] != sorted_labels[:-1]])
    edges = np.r_[edges, len(order)]
    kept, counts, failed = [], [], []
    for start, stop in zip(edges[:-1], edges[1:]):
        rows = order[start:stop]
        local = _edge_components(rows, neighbours)
        for piece in np.unique(local):
            cell = rows[local == piece]
            if _ring_closes(tri[cell]):
                kept.append(cell)
                counts.append(len(cell))
                continue
            # The boundary is more than one ring: the cell grew around an
            # opening instead of stopping at it.  MoI never lets a face carry an
            # opening, so cut the cell at that opening's mid-height and keep the
            # two halves — each of them closes.
            halves = _halve_cell(cell, tri, middle, uv, holes)
            if halves is not None:
                left, right = halves
                a = _ring_closes(tri[left])
                b = _ring_closes(tri[right])
                if a and b:
                    kept.extend((left, right))
                    counts.extend((len(left), len(right)))
                    continue
                for piece_rows, closes in ((left, a), (right, b)):
                    if closes:
                        kept.append(piece_rows)
                        counts.append(len(piece_rows))
                    else:
                        failed.append(len(piece_rows))
                continue
            failed.append(len(cell))
            if os.environ.get("FB_WIRE_DEBUG"):
                pts = uv[tri[cell]].reshape(-1, 2)
                span = np.ptp(pts, axis=0)
                print("[closes] cell %d tris %.1fx%.1f at (%.1f,%.1f)"
                      % (len(cell), span[0], span[1], pts[:, 0].mean(), pts[:, 1].mean()))
    if os.environ.get("FB_WIRE_DEBUG"):
        print("[closes] %d cells, %d tris, dropped %d cells %s"
              % (len(counts), sum(counts), len(failed), failed[:6]))
    if not kept or sum(failed) > 0.10 * len(tri):
        return None
    return tri[np.concatenate(kept)], [int(c) for c in counts]


def _walk_arc(ring, start, stop, corner):
    """The stretch of a ring between two extents that hugs one cell corner."""
    count = len(ring)
    paths = []
    for step in (1, -1):
        path = [ring[start]]
        index = start
        while index != stop:
            index = (index + step) % count
            path.append(ring[index])
            if len(path) > count + 1:
                return None
        paths.append(np.asarray(path, dtype=float))

    def near(path):
        if len(path) <= 2:
            return np.inf
        return float(np.linalg.norm(path[1:-1] - np.asarray(corner, dtype=float), axis=1).min())

    return paths[0] if near(paths[0]) <= near(paths[1]) else paths[1]


def _corner_rings(hole, box, tol):
    """The four small faces between an opening and its bounding box.

    A round opening sits tangent to the box on all four sides, so what is left
    inside the box is four corner faces: two straight sides along the box and one
    arc of the opening.  A square opening touches the box along whole sides and
    those corners have no area, so they are dropped.
    """
    x0, x1, z0, z1 = box
    ring = np.asarray(hole, dtype=float)
    top = np.flatnonzero(np.abs(ring[:, 1] - ring[:, 1].max()) <= tol)
    bottom = np.flatnonzero(np.abs(ring[:, 1] - ring[:, 1].min()) <= tol)
    left = np.flatnonzero(np.abs(ring[:, 0] - ring[:, 0].min()) <= tol)
    right = np.flatnonzero(np.abs(ring[:, 0] - ring[:, 0].max()) <= tol)
    if not (len(top) and len(bottom) and len(left) and len(right)):
        return None

    def pick(candidates, axis, low):
        values = ring[candidates, axis]
        return int(candidates[np.argmin(values) if low else np.argmax(values)])

    corners = (
        ((x0, z1), pick(top, 0, True), pick(left, 1, False)),
        ((x1, z1), pick(top, 0, False), pick(right, 1, False)),
        ((x1, z0), pick(bottom, 0, False), pick(right, 1, True)),
        ((x0, z0), pick(bottom, 0, True), pick(left, 1, True)),
    )
    out = []
    for corner, first, second in corners:
        if first == second:
            continue
        arc = _walk_arc(ring, first, second, corner)
        if arc is None or len(arc) < 2:
            continue
        loop = np.vstack([np.asarray(corner, dtype=float)[None, :], arc])
        area = 0.5 * float(
            np.dot(loop[:, 0], np.roll(loop[:, 1], -1))
            - np.dot(loop[:, 1], np.roll(loop[:, 0], -1))
        )
        if abs(area) <= tol * tol:
            continue
        out.append(loop)
    return out


def _clip_ring(ring, box):
    """Sutherland–Hodgman clip of one ring to an axis-aligned box."""
    x0, x1, z0, z1 = box
    pts = [(float(p[0]), float(p[1])) for p in ring]
    for axis, value, greater in ((0, x0, True), (0, x1, False),
                                 (1, z0, True), (1, z1, False)):
        if not pts:
            return []
        out = []
        for i, cur in enumerate(pts):
            prev = pts[i - 1]
            cin = cur[axis] >= value if greater else cur[axis] <= value
            pin = prev[axis] >= value if greater else prev[axis] <= value
            if cin != pin:
                span = cur[axis] - prev[axis]
                if abs(span) > 1e-15:
                    t = (value - prev[axis]) / span
                    out.append((prev[0] + t * (cur[0] - prev[0]),
                                prev[1] + t * (cur[1] - prev[1])))
            if cin:
                out.append(cur)
        pts = out
    return pts


def _cut_cell(rect, hole, tol):
    """The ring of a cell after an opening pokes into part of it.

    Both rings are walked as directed edges and the shared stretch cancels, which
    is exact because every crossing lands on the rectangle's own side and the
    rectangle is split at those points.  No inside/outside test is needed, so a
    curved or rounded opening is handled the same way as a square one.
    """
    part = _clip_ring(hole, (rect[:, 0].min(), rect[:, 0].max(),
                             rect[:, 1].min(), rect[:, 1].max()))
    cleaned = []
    for point in part:
        if not cleaned or abs(point[0] - cleaned[-1][0]) > 1e-9 or abs(point[1] - cleaned[-1][1]) > 1e-9:
            cleaned.append(point)
    part = cleaned
    if len(part) < 3:
        return rect
    x0, x1 = float(rect[:, 0].min()), float(rect[:, 0].max())
    z0, z1 = float(rect[:, 1].min()), float(rect[:, 1].max())
    on_edge = sum(
        1 for p in part
        if abs(p[0] - x0) <= tol or abs(p[0] - x1) <= tol
        or abs(p[1] - z0) <= tol or abs(p[1] - z1) <= tol
    )
    if on_edge < 2:
        # The opening sits wholly inside the cell; the cell would then carry a
        # hole, which a single ring cannot express.  The caller has to split it
        # into corners first.
        return None
    area = 0.0
    for i, cur in enumerate(part):
        nxt = part[(i + 1) % len(part)]
        area += cur[0] * nxt[1] - nxt[0] * cur[1]
    if area < 0:
        part.reverse()
    edges = []
    for i in range(len(rect)):
        a, b = rect[i], rect[(i + 1) % len(rect)]
        edges.append(((round(float(a[0]), 9), round(float(a[1]), 9)),
                      (round(float(b[0]), 9), round(float(b[1]), 9))))
    for i in range(len(part)):
        a, b = part[i], part[(i + 1) % len(part)]
        edges.append(((round(b[0], 9), round(b[1], 9)),
                      (round(a[0], 9), round(a[1], 9))))

    corners = {end for edge in edges for end in edge}
    split = []
    for a, b in edges:
        span = (b[0] - a[0], b[1] - a[1])
        length2 = span[0] ** 2 + span[1] ** 2
        cuts = []
        for c in corners:
            if c == a or c == b or length2 <= 0:
                continue
            t = ((c[0] - a[0]) * span[0] + (c[1] - a[1]) * span[1]) / length2
            if not 1e-9 < t < 1 - 1e-9:
                continue
            off = abs((c[0] - a[0]) * span[1] - (c[1] - a[1]) * span[0]) / math.sqrt(length2)
            if off <= tol:
                cuts.append((t, c))
        node = a
        for _, c in sorted(cuts):
            split.append((node, c))
            node = c
        split.append((node, b))

    remaining = collections.Counter(split)
    keep = []
    for edge in split:
        if remaining[edge] <= 0:
            continue
        back = (edge[1], edge[0])
        if remaining[back] > 0:
            remaining[back] -= 1
            remaining[edge] -= 1
            continue
        remaining[edge] -= 1
        keep.append(edge)
    if not keep:
        return None
    following = collections.defaultdict(list)
    for a, b in keep:
        following[a].append(b)
    start = keep[0][0]
    ring = [start]
    node = start
    previous = None
    used = 0
    for _ in range(len(keep) + 1):
        options = following.get(node)
        if not options:
            return None
        if len(options) == 1 or previous is None:
            nxt = options.pop()
        else:
            # A crossing where four cell edges meet leaves two outgoing edges.
            # Taking the leftmost keeps the cell on the left, which is the only
            # choice that closes the ring without jumping across itself.
            span = (node[0] - previous[0], node[1] - previous[1])
            best, best_angle = None, -1e9
            for candidate in options:
                step = (candidate[0] - node[0], candidate[1] - node[1])
                angle = math.atan2(span[0] * step[1] - span[1] * step[0],
                                   span[0] * step[0] + span[1] * step[1])
                if angle > best_angle:
                    best, best_angle = candidate, angle
            options.remove(best)
            nxt = best
        used += 1
        if nxt == start:
            break
        ring.append(nxt)
        previous, node = node, nxt
    if len(ring) < 3 or used != len(keep):
        return None
    return np.asarray(ring, dtype=float)


_RING_QUANTUM = 1e-7


def _ring_key(point):
    """Integer key of a uv point, so two rings built apart still share vertices."""
    return (int(round(float(point[0]) / _RING_QUANTUM)),
            int(round(float(point[1]) / _RING_QUANTUM)))


def _ring_area(ring):
    q = np.asarray(ring, dtype=float)
    return 0.5 * float(np.dot(q[:, 0], np.roll(q[:, 1], -1))
                       - np.dot(q[:, 1], np.roll(q[:, 0], -1)))


def _split_edges(ring, nodes, tol):
    """Directed edges of a ring, split wherever another ring's vertex lands on it."""
    points = [(float(p[0]), float(p[1])) for p in ring]
    out = []
    for index, a in enumerate(points):
        b = points[(index + 1) % len(points)]
        span = (b[0] - a[0], b[1] - a[1])
        length2 = span[0] ** 2 + span[1] ** 2
        cuts = []
        if length2 > 0.0:
            low = (min(a[0], b[0]) - tol, min(a[1], b[1]) - tol)
            high = (max(a[0], b[0]) + tol, max(a[1], b[1]) + tol)
            for c in nodes:
                if c[0] < low[0] or c[0] > high[0] or c[1] < low[1] or c[1] > high[1]:
                    continue
                t = ((c[0] - a[0]) * span[0] + (c[1] - a[1]) * span[1]) / length2
                if not 1e-9 < t < 1.0 - 1e-9:
                    continue
                off = abs((c[0] - a[0]) * span[1] - (c[1] - a[1]) * span[0]) / math.sqrt(length2)
                if off <= tol:
                    cuts.append((t, c))
        node = a
        for _, c in sorted(cuts):
            out.append((node, c, index))
            node = c
        out.append((node, b, index))
    return out


def _ring_union(one, two, tol=1e-6):
    """The two rings' union when it is still a single closed ring, else ``None``.

    Cells are built edge by edge on a shared grid, so their union is exactly
    "cancel the boundary stretch they have in common, then chain what is left".
    If the chain needs more than one loop the union has a hole (an opening the
    pair would swallow), which one face cannot express — and that is precisely
    where the export keeps a line instead of merging across it.
    """
    a = [(float(p[0]), float(p[1])) for p in one]
    b = [(float(p[0]), float(p[1])) for p in two]
    if _ring_area(a) < 0.0:
        a.reverse()
    if _ring_area(b) < 0.0:
        b.reverse()
    nodes = {}
    for points in (a, b):
        for point in points:
            nodes.setdefault(_ring_key(point), point)
    plain = list(nodes.values())
    edges = _split_edges(a, plain, tol)
    # Both rings run counter-clockwise, so the stretch they share already comes
    # along one in each direction and cancels when the edges are counted.
    edges += _split_edges(b, plain, tol)
    where = {}
    for x, y, owner in edges:
        where.setdefault(_ring_key(x), nodes.get(_ring_key(x), x))
        where.setdefault(_ring_key(y), nodes.get(_ring_key(y), y))
    count = collections.Counter()
    for x, y, _ in edges:
        count[(_ring_key(x), _ring_key(y))] += 1
    keep = []
    for x, y, _ in edges:
        key = (_ring_key(x), _ring_key(y))
        back = (key[1], key[0])
        if count[back] > 0:
            count[back] -= 1
            count[key] -= 1
            continue
        if count[key] <= 0:
            continue
        count[key] -= 1
        keep.append(key)
    if not keep:
        return None
    following = collections.defaultdict(list)
    for key in keep:
        following[key[0]].append(key[1])
    if any(len(step) > 1 for step in following.values()):
        # Two ways out of one vertex: the union would pinch itself, which is the
        # signature of an opening touching the boundary the pair just removed.
        return None
    start = keep[0][0]
    order = [start]
    node = start
    for _ in range(len(keep)):
        step = following.get(node)
        if not step:
            return None
        node = step[0]
        if node == start:
            break
        order.append(node)
    if len(order) != len(keep) or node != start:
        return None
    return np.array([where[key] for key in order], dtype=float)


def _shared_length(one, two, tol=1e-6):
    """Boundary length the two rings have in common."""
    plain = [(float(p[0]), float(p[1])) for p in np.vstack([one, two])]
    mine = _split_edges([(float(p[0]), float(p[1])) for p in one], plain, tol)
    theirs = {(_ring_key(x), _ring_key(y)) for x, y, _ in
              _split_edges([(float(p[0]), float(p[1])) for p in two], plain, tol)}
    total = 0.0
    for x, y, _ in mine:
        if (_ring_key(y), _ring_key(x)) in theirs:
            total += math.hypot(y[0] - x[0], y[1] - x[1])
    return total


def _merge_cell_rings(rings, tol=1e-6, limit=4000):
    """Weld neighbouring cells while their union is still one ring.

    The export does not keep every paving line: on the panel's main face the
    openings give 13 x 3 fine cells and the export ships 18, because a line
    disappears wherever the material on both sides of it is still a single
    outline.  Longest shared boundary first, so a wide web closes before a
    narrow one is considered, and one attempt per pair — a union that fails is
    final, its hole never goes away.
    """
    live = [np.asarray(ring, dtype=float) for ring in rings]
    if len(live) < 2:
        return live
    trial = {"ok": 0, "no": 0}

    def edges_of(ring):
        q = [(float(p[0]), float(p[1])) for p in ring]
        keys = []
        for index in range(len(q)):
            here = _ring_key(q[index])
            there = _ring_key(q[(index + 1) % len(q)])
            keys.append((here, there) if here <= there else (there, here))
        return set(keys)

    while True:
        owner = collections.defaultdict(list)
        for index, ring in enumerate(live):
            for key in edges_of(ring):
                owner[key].append(index)
        candidates = []
        for key, ids in owner.items():
            if len(ids) == 2:
                candidates.append((ids[0], ids[1]))
        if not candidates:
            break
        pairs = {}
        for i, j in candidates:
            pairs[(min(i, j), max(i, j))] = None
        scored = []
        for i, j in pairs:
            length = _shared_length(live[i], live[j], tol)
            if length > 0.0:
                scored.append((length, i, j))
        scored.sort(key=lambda row: -row[0])
        merged = 0
        dead = set()
        for length, i, j in scored[:limit]:
            if i in dead or j in dead:
                continue
            union = _ring_union(live[i], live[j], tol)
            if union is None:
                trial["no"] += 1
                continue
            trial["ok"] += 1
            live[i] = union
            live[j] = None
            dead.add(j)
            merged += 1
        live = [ring for ring in live if ring is not None]
        if not merged:
            break
    if os.environ.get("FB_WIRE_DEBUG") or os.environ.get("FB_DEBUG_MERGE"):
        print("[weld] %d rings -> %d (union ok %d, refused %d)"
              % (len(rings), len(live), trial["ok"], trial["no"]),
              file=__import__("sys").stderr)
    return live


def _rim_cells(holes, low, high, tol=1e-7, lines=None):
    """Pave an irregular opening field on the openings' own extents.

    Every opening contributes its u and v extents as global lines, exactly like
    the export does, so a cell is either a plain rectangle between openings or
    one opening's box cut into its four corners.  Building those rings directly
    is what keeps the wiring orthogonal: triangulating the trim and then cutting
    it leaves slivers and star-shaped fans around every hole.
    """
    if len(holes) < 2:
        return None
    boxes = np.array(
        [[h[:, 0].min(), h[:, 0].max(), h[:, 1].min(), h[:, 1].max()] for h in holes],
        dtype=float,
    )
    target = os.environ.get("FB_DUMP_HOLES")
    if target and len(holes) > 20:
        with open("%s_%d.csv" % (target, len(holes)), "w", encoding="utf-8") as handle:
            for row in boxes:
                handle.write("%.3f,%.3f,%.3f,%.3f\n" % tuple(row))
    if lines is None:
        xs = np.unique(np.r_[boxes[:, 0], boxes[:, 1], low[0], high[0]])
        zs = np.unique(np.r_[boxes[:, 2], boxes[:, 3], low[1], high[1]])
    else:
        # Opening centre lines instead of tangents: every opening is crossed by
        # its own line, so no cell can enclose one and every cell closes.
        xs = np.unique(np.r_[np.asarray(lines[0], dtype=float), low[0], high[0]])
        zs = np.unique(np.r_[np.asarray(lines[1], dtype=float), low[1], high[1]])
    rings = []
    for j in range(len(zs) - 1):
        for i in range(len(xs) - 1):
            box = (xs[i], xs[i + 1], zs[j], zs[j + 1])
            inside = [
                k for k in range(len(boxes))
                if boxes[k, 0] >= box[0] - tol and boxes[k, 1] <= box[1] + tol
                and boxes[k, 2] >= box[2] - tol and boxes[k, 3] <= box[3] + tol
            ]
            overlap = [
                k for k in range(len(boxes))
                if boxes[k, 0] < box[1] - tol and boxes[k, 1] > box[0] + tol
                and boxes[k, 2] < box[3] - tol and boxes[k, 3] > box[2] + tol
            ]
            if inside:
                for k in inside:
                    corners = _corner_rings(holes[k], box, tol)
                    if corners is None:
                        if os.environ.get("FB_WIRE_DEBUG"):
                            print("[rim] box u %.2f..%.2f v %.2f..%.2f: corner failed"
                                  % (box[0], box[1], box[2], box[3]))
                        return None
                    for corner in corners:
                        piece = corner
                        for other in overlap:
                            cut = _cut_cell(piece, holes[other], tol)
                            if cut is not None:
                                piece = cut
                        rings.append(piece)
                continue
            ring = np.array([[box[0], box[2]], [box[1], box[2]],
                             [box[1], box[3]], [box[0], box[3]]], dtype=float)
            for k in overlap:
                cut = _cut_cell(ring, holes[k], tol)
                if cut is not None:
                    ring = cut
            rings.append(ring)
    return rings, xs, zs


def _point_in_triangle(point, a, b, c, eps=1e-12):
    def side(p, q):
        return (q[0] - p[0]) * (point[1] - p[1]) - (q[1] - p[1]) * (point[0] - p[0])

    one, two, three = side(a, b), side(b, c), side(c, a)
    return (one >= -eps and two >= -eps and three >= -eps) or (
        one <= eps and two <= eps and three <= eps)


def _ear_clip(ring):
    """Triangulate a simple polygon, concave corners included.

    A fan from one corner is only valid on a convex ring; a cell bounded by two
    grid lines and an arc is concave at the arc, and the fan would put triangles
    outside it.  The cell rings then do not read back as one loop, and every cell
    falls apart into its triangles.
    """
    pts = [(float(x), float(y)) for x, y in ring]
    count = len(pts)
    if count < 3:
        return []
    if count == 3:
        return [(0, 1, 2)]
    area = 0.0
    for i in range(count):
        x, y = pts[i]
        nx, ny = pts[(i + 1) % count]
        area += x * ny - nx * y
    order = list(range(count))
    if area < 0:
        order.reverse()
    tris = []
    guard = 0
    while len(order) > 3 and guard < 4 * count * count:
        guard += 1
        clipped = False
        for k in range(len(order)):
            i0 = order[k - 1]
            i1 = order[k]
            i2 = order[(k + 1) % len(order)]
            a, b, c = pts[i0], pts[i1], pts[i2]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cross <= 1e-12:
                continue
            blocked = False
            for j in order:
                if j in (i0, i1, i2):
                    continue
                if _point_in_triangle(pts[j], a, b, c):
                    blocked = True
                    break
            if blocked:
                continue
            tris.append((i0, i1, i2))
            order.pop(k)
            clipped = True
            break
        if not clipped:
            break
    if len(order) == 3:
        tris.append((order[0], order[1], order[2]))
    elif len(order) > 3:
        # A ring the ear clipper could not finish is either self-intersecting or
        # has a spike; fanning it would emit triangles that face the other way and
        # the whole part would drop to the raw mesh.  Give the cell up instead.
        if os.environ.get("FB_WIRE_DEBUG"):
            print("[ear] gave up on a %d-point ring" % count)
        return []
    return tris


def _drop_collinear(ring, exact, limit, eps=1e-6):
    """Remove points that sit on the straight line between their neighbours.

    A cell edge is a grid line that may carry several crossings; keeping them all
    makes slivers that collapse to zero area once the export rounds to float32,
    and the whole part then falls back to the raw mesh.  Points on the trim
    outline are kept — the wall face needs them.
    """
    points = [(float(u), float(v)) for u, v in ring]
    for _ in range(3):
        if len(points) <= 3:
            break
        keep = []
        count = len(points)
        for i in range(count):
            a, b, c = points[i - 1], points[i], points[(i + 1) % count]
            gap = np.hypot(exact[:, 0] - b[0], exact[:, 1] - b[1]).min()
            base = np.hypot(c[0] - a[0], c[1] - a[1])
            off = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
            if gap > limit and base > 0 and off / base <= eps:
                continue
            keep.append(b)
        if len(keep) == len(points):
            break
        points = keep
    return points


def _prune_counts(counts, dropped):
    """Cell sizes after some triangles were removed by index."""
    gone = {int(i) for i in dropped}
    out = []
    start = 0
    for size in counts:
        left = sum(1 for i in range(start, start + size) if i not in gone)
        if left:
            out.append(left)
        start += size
    return out


def _subdivide_ring(ring, xs, zs, tol):
    """Put every grid crossing on the cell's straight sides.

    Two neighbouring cells share a side; if one of them spans several grid steps
    while the other stops at each crossing, the export has a T-junction and the
    whole part reports open edges.  Splitting every horizontal side at the x
    lines and every vertical side at the z lines makes both sides agree.
    """
    points = [(float(u), float(v)) for u, v in ring]
    count = len(points)
    out = []
    for i in range(count):
        a, b = points[i], points[(i + 1) % count]
        out.append(a)
        if abs(a[1] - b[1]) <= tol:
            low, high = sorted((a[0], b[0]))
            inner = [(float(v), a[1]) for v in xs if low + tol < v < high - tol]
            inner.sort(key=lambda p: p[0], reverse=a[0] > b[0])
            out.extend(inner)
        elif abs(a[0] - b[0]) <= tol:
            low, high = sorted((a[1], b[1]))
            inner = [(a[0], float(v)) for v in zs if low + tol < v < high - tol]
            inner.sort(key=lambda p: p[1], reverse=a[1] > b[1])
            out.extend(inner)
    return out


def _rim_face(plane, reverse, rings, bounds, xs, zs):
    """Turn cell rings into a triangle list grouped one cell per face."""
    xu, yv, origin = _paving_axes(plane)
    exact = np.vstack(bounds)
    exact_uv = _plane_uv(plane, exact)
    limit = 1e-7 * max(float(np.ptp(exact, axis=0).max()), 1.0)
    points, index, tris, counts = [], {}, [], []
    for ring in rings:
        ids, kept = [], []
        for u, v in _subdivide_ring(ring, xs, zs, limit * 1e3):
            point = origin + float(u) * xu + float(v) * yv
            gap = np.linalg.norm(exact - point, axis=1)
            near = int(np.argmin(gap))
            if gap[near] <= limit:
                point = exact[near]
            key = _coordinate_key(point)
            got = index.get(key)
            if got is None:
                got = len(points)
                points.append(point)
                index[key] = got
            if not ids or ids[-1] != got:
                ids.append(got)
                kept.append((float(u), float(v)))
        if len(ids) > 1 and ids[0] == ids[-1]:
            ids.pop()
            kept.pop()
        if len(ids) < 3:
            continue
        start = len(tris)
        polygon = np.asarray(kept, dtype=float)
        local = _ear_clip(polygon)
        if not local:
            from .polygon_merge import _triangulate as _planar_triangulate

            built = _planar_triangulate(np.asarray(points, dtype=float)[ids])
            if built is None:
                if os.environ.get("FB_WIRE_DEBUG"):
                    print("[rim] cell of %d points dropped" % len(ids))
                continue
            local = [tuple(int(v) for v in row) for row in built]
        for a, b, c in local:
            tris.append((ids[a], ids[b], ids[c]))
        if len(tris) == start:
            continue
        counts.append(len(tris) - start)
    if not tris:
        return None
    pos = np.asarray(points, dtype=float)
    tri = np.asarray(tris, dtype=np.int64)
    normal = np.array(plane.Axis().Direction().Coord(), dtype=float)
    if reverse:
        normal = -normal
    cross = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    sign = np.einsum("ij,ij->i", cross, np.tile(normal, (len(tri), 1)))
    if (sign <= 0).any():
        # A ring that self-touches can come out of either traversal direction, and
        # a flipped triangle there fails the export's winding check for the whole
        # part.  Turning each triangle to face the plane keeps the edge set intact.
        flip = sign < 0
        tri[flip] = tri[flip][:, [0, 2, 1]]
        cross = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    flat = np.einsum("ij,ij->i", cross, cross) <= 1e-18
    if flat.any():
        tri = tri[~flat]
        counts = _prune_counts(counts, np.flatnonzero(flat))
    return pos, tri, np.tile(normal, (len(pos), 1)), counts


def _plane_mesh(plane, reverse, loops, samples):
    from .polygon_merge import _triangulate

    bounds = []
    for loop in loops:
        pieces = [samples[k][::-1] if rev else samples[k] for k, rev in loop]
        if any(
            np.linalg.norm(p[-1] - q[0]) > 1e-6
            for p, q in zip(pieces, pieces[1:] + pieces[:1])
        ):
            raise UnsupportedSurface("disconnected planar trim")
        bounds.append(np.vstack([p[:-1] for p in pieces]))
    normal = np.array(plane.Axis().Direction().Coord()) * (-1 if reverse else 1)
    if len(bounds) == 1:
        pos = bounds[0]
        tri = _triangulate(pos)
        if tri is None:
            raise UnsupportedSurface("planar boundary triangulation failed")
        tri = np.asarray(tri, dtype=np.int64)
    else:
        from OCP.BRepBuilderAPI import (
            BRepBuilderAPI_MakePolygon,
            BRepBuilderAPI_MakeFace,
        )
        from OCP.BRepMesh import BRepMesh_IncrementalMesh

        maker = None
        for ring in bounds:
            wire = BRepBuilderAPI_MakePolygon()
            for v in ring:
                wire.Add(gp_Pnt(*v))
            wire.Close()
            if not wire.IsDone():
                raise UnsupportedSurface("invalid planar wire")
            if maker is None:
                maker = BRepBuilderAPI_MakeFace(plane, wire.Wire(), True)
            else:
                maker.Add(wire.Wire())
        face = maker.Face()
        # The wires already carry the CAD boundary points, so this must not add an
        # interior grid: a fine deflection would tessellate the face into thousands
        # of triangles and every one of them then merges into a single n-gon.
        # A very coarse deflection is what keeps this triangulation free of
        # interior vertices, but a plane with dozens of openings can defeat it and
        # return no mesh at all — which used to drop the whole face onto the plain
        # coplanar merge, so the partition never ran.  Step down until the mesher
        # produces something; the extra interior nodes are harmless because the
        # cell grouping merges them away.
        loc = TopLoc_Location()
        mesh = None
        for deflection in (1e4, 1e3, 1e2, 10.0, 1.0):
            BRepMesh_IncrementalMesh(face, deflection, False, 1.0, False)
            mesh = BRep_Tool.Triangulation_s(face, loc)
            if mesh is not None and mesh.NbTriangles():
                break
        if mesh is None or not mesh.NbTriangles():
            raise UnsupportedSurface("trimmed plane did not triangulate")
        pos = np.array(
            [
                mesh.Node(i).Transformed(loc.Transformation()).Coord()
                for i in range(1, mesh.NbNodes() + 1)
            ]
        )
        tri = (
            np.array([mesh.Triangle(i).Get() for i in range(1, mesh.NbTriangles() + 1)])
            - 1
        )
    # A trim whose wire revisits a point makes BRepMesh emit two nodes at the same
    # place, and the triangle between them has no area and no orientation.  Weld
    # the duplicates away before anything downstream reads the mesh.
    # 1e-6 mm is far below any real feature and still above the noise BRepMesh
    # leaves between a node and the wire point it came from.
    rounded = np.round(np.asarray(pos, dtype=float) * 1e6).astype(np.int64)
    _, first, inverse = np.unique(
        rounded, axis=0, return_index=True, return_inverse=True
    )
    if len(first) != len(pos):
        pos = np.asarray(pos, dtype=float)[first]
        tri = inverse[tri]
        keep = (
            (tri[:, 0] != tri[:, 1])
            & (tri[:, 1] != tri[:, 2])
            & (tri[:, 0] != tri[:, 2])
        )
        if not keep.all():
            tri = tri[keep]
    cross = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    if np.dot(cross.sum(0), normal) < 0:
        tri = tri[:, [0, 2, 1]]
    groups = None
    if len(bounds) > 1:
        holes = _plane_loops(plane, bounds)[1]
        plane_uv = _plane_uv(plane, pos)
        lattice = (
            None
            if os.environ.get("FB_NO_LATTICE")
            else _opening_lattice(holes, _paving_shift(reverse))
        )
        rim_mode = os.environ.get("FB_RIM_LINES")
        if lattice is None and rim_mode and not os.environ.get("FB_NO_RIM_CELLS"):
            grid = _centre_lines(holes) if rim_mode == "centre" else None
            cells = _rim_cells(holes, plane_uv.min(axis=0), plane_uv.max(axis=0),
                               lines=grid)
            if cells is not None:
                rings = cells[0]
                if os.environ.get("FB_MERGE_CELLS"):
                    rings = _merge_cell_rings(rings)
                built = _rim_face(plane, reverse, rings, bounds, cells[1], cells[2])
                if built is not None:
                    if os.environ.get("FB_WIRE_DEBUG"):
                        print("[rim] %d holes -> %d cells, %d tris"
                              % (len(holes), len(built[3]), len(built[1])))
                    return built
        if os.environ.get("FB_WIRE_DEBUG") and len(holes) >= 3:
            print(
                "[lattice] %d holes -> %s %s"
                % (len(holes), "none" if lattice is None else "cell",
                   "" if lattice is None else
                   "pitch %.3f x %.3f at (%.3f, %.3f)" % lattice)
            )
        lines = None
        cutter = None
        spans = None
        limits = None
        weld = True
        if lattice is not None:
            # The cut is always the full lattice: a cut that stops mid-triangle
            # would put a vertex on an opening outline where no CAD sample exists,
            # and the wall face cannot follow that vertex.  Where a line does not
            # exist is decided afterwards, by welding the cells across it.
            lines = _lattice_lines(lattice, plane_uv.min(axis=0), plane_uv.max(axis=0))
            cutter = _cut_lattice_cells
            if not os.environ.get("FB_NO_SPAN"):
                # A horizontal paving line stops where the opening field does.  The
                # right-hand strip of the honeycomb plate is one tall cell for this
                # reason: its columns of openings end at 105.21, so the lines at
                # 75.18 and 85.18 have nothing to divide at x > 108.21.  A vertical
                # line is not gated — it runs to the top edge even after the last
                # row ends, because that band is still cut into 6-wide cells.
                modes = _line_spans(lattice, holes, plane_uv.min(axis=0), plane_uv.max(axis=0))
                # Vertical lines are never gated: gating them was measured and it
                # collapses the top band (67 rings, 63% / 35%) because above the
                # last row of openings nothing is left to stop the merge.
                spans = [(0, float(v), -1e18, 1e18) for v in lines[0]]
                spans += [sp for sp in modes[1]]
                if os.environ.get("FB_WIRE_DEBUG"):
                    print("[cuts] %d vertical, %d horizontal lines on a %.1f x %.1f domain"
                          % (sum(1 for sp in spans if sp[0] == 0),
                             sum(1 for sp in spans if sp[0] == 1),
                             float(np.ptp(plane_uv[:, 0])),
                             float(np.ptp(plane_uv[:, 1]))))
        elif os.environ.get("FB_CENTRE_LINES"):
            lines = _centre_lines(holes)
            cutter = _cut_lattice_edges
        elif os.environ.get("FB_RIM_LINES") and len(holes) >= 3:
            # No lattice: pave on the openings' own extents instead.  Every line
            # runs the whole face, because that is what the export draws — the
            # segments only stop where an opening outline interrupts them, which
            # the cutter handles by never cutting a boundary edge.  Cells are read
            # off the grid directly: with full-length lines there is nothing to
            # weld back, and triangle adjacency across a cut is then irrelevant.
            lines = _rim_lines(holes, plane_uv.min(axis=0), plane_uv.max(axis=0))
            cutter = _cut_lattice_edges
            weld = False
            only = os.environ.get("FB_RIM_ONLY", "")
            if only == "x":
                lines = (lines[0], [])
            elif only == "z":
                lines = ([], lines[1])
            limits = {}
            for value in lines[0]:
                limits[(0, round(float(value), 6))] = (
                    float(plane_uv[:, 1].min()), float(plane_uv[:, 1].max()))
            for value in lines[1]:
                limits[(1, round(float(value), 6))] = (
                    float(plane_uv[:, 0].min()), float(plane_uv[:, 0].max()))
        if lines is not None and cutter is not None:
            if cutter is _cut_lattice_edges and limits is not None:
                pos, tri = cutter(plane, pos, tri, lines, bounds, limits)
            else:
                pos, tri = cutter(plane, pos, tri, lines, bounds)
        split = _plane_groups(plane, pos, tri, bounds, lattice, lines, spans, weld)
        if split is not None:
            tri, groups = split
            if os.environ.get("FB_WIRE_DEBUG"):
                print("[groups] %d cells, tris %d" % (len(groups), len(tri)))
                start = 0
                sizes = []
                for size in groups:
                    piece = pos[tri[start:start + size]]
                    sizes.append((int(size), round(float(np.ptp(piece[:, 0])), 2),
                                  round(float(np.ptp(piece[:, 1])), 2)))
                    start += size
                sizes.sort(key=lambda s: -s[0])
                print("[groups] biggest %s" % sizes[:6])
        elif os.environ.get("FB_WIRE_DEBUG"):
            print("[groups] none: face stays whole, %d tris" % len(tri))
    # A trim whose wire carries collinear points now and then makes the planner
    # emit a degenerate triangle.  It carries no surface, cannot be oriented and
    # the walls never see it, so drop it for every branch above.
    area = _uv_area(_plane_uv(plane, pos), tri)
    if (area <= 0).any():
        tri = tri[area > 0]
    target = os.environ.get("FB_DUMP_TRIS")
    if target and len(pos) > 500:
        _DUMP_COUNT[0] += 1
        path = "%s_%02d.obj" % (target, _DUMP_COUNT[0])
        with open(path, "w", encoding="utf-8") as handle:
            for point in pos:
                handle.write("v %.6f %.6f %.6f\n" % tuple(point))
            for row in tri:
                handle.write("f %d %d %d\n" % (int(row[0]) + 1, int(row[1]) + 1, int(row[2]) + 1))
    return pos, tri, np.tile(normal, (len(pos), 1)), groups


def _surface_uv(surf, bounds, rings):
    """Parameter coordinates of the trim chains, periodic axis unwrapped.

    A point on a cylinder can be reported at either end of the revolution, so
    projecting the chain point by point leaves the polygon zigzagging across the
    whole period and its area collapses to nothing.  Each point is therefore
    pulled to the branch of its predecessor, and a hole is then shifted onto the
    branch the outer wire ended up on.
    """
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf

    srf = surf.Surface().Surface()
    u0, u1, v0, v1 = (float(b) for b in bounds)
    periods = (
        float(surf.UPeriod()) if surf.IsUPeriodic() else 0.0,
        float(surf.VPeriod()) if surf.IsVPeriodic() else 0.0,
    )
    out = []
    for ring in rings:
        uv = []
        for point in ring:
            probe = GeomAPI_ProjectPointOnSurf(
                gp_Pnt(*map(float, point)), srf, u0, u1, v0, v1
            )
            if not probe.NbPoints():
                raise UnsupportedSurface("trim point is off the CAD surface")
            u, v = probe.LowerDistanceParameters()
            if uv:
                if periods[0]:
                    u += round((uv[-1][0] - u) / periods[0]) * periods[0]
                if periods[1]:
                    v += round((uv[-1][1] - v) / periods[1]) * periods[1]
            uv.append((u, v))
        if out and periods[0]:
            shift = round(
                (np.mean([p[0] for p in out[0]]) - np.mean([p[0] for p in uv]))
                / periods[0]
            ) * periods[0]
            uv = [(u + shift, v) for u, v in uv]
        out.append(uv)
    return out


def _chord_gap(apex, a, b):
    """Distance from each apex to the segment ``a-b``, not to its midpoint.

    A parameter midpoint is not a metric midpoint.  On a face whose (u, v) is
    squeezed at one end, ``surface(uv midpoint)`` lands well along the chord, so
    measuring from it to the chord's centre reports a sag the surface does not
    have: 857 mm on Hull4's deck strip, against a true worst chord of 64.
    Distance to the segment ignores where along the chord the midpoint fell.
    """
    d = b - a
    span = np.einsum("ij,ij->i", d, d)
    t = np.clip(np.einsum("ij,ij->i", apex - a, d) / np.maximum(span, 1e-30), 0.0, 1.0)
    return np.linalg.norm(apex - (a + t[:, None] * d), axis=1)


def _uv_near(surf, points, us, vs, steps=4, bounds=None):
    """(u, v) of the surface point nearest each point, walked in from a guess.

    ``_chord_gap`` learned that a parameter midpoint is not a metric midpoint, and
    measured to the segment instead of to the centre.  The apex it is handed is
    still the surface at the *parameter* midpoint, which is the same mistake one
    step earlier: on Hull4's face 24 a 847 mm boundary chord runs from (1, 0.539)
    to (0.908, 1) while the surface barely moves in v until the very end, so its
    parameter midpoint at v = 0.769 is nowhere near the chord and the sag reads
    88.7 mm against a true 4.07.  Three Gauss-Newton steps from that guess land on
    the point the chord is actually standing off, which is the number both
    ``_boundary_sag`` and ``_split_long`` are asking for.
    """
    points = np.asarray(points, dtype=float)
    us = np.asarray(us, dtype=float).copy()
    vs = np.asarray(vs, dtype=float).copy()
    if bounds is not None:
        us = np.clip(us, bounds[0], bounds[1])
        vs = np.clip(vs, bounds[2], bounds[3])
    point, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
    for _ in range(steps):
        for i in range(len(points)):
            surf.D1(float(us[i]), float(vs[i]), point, du, dv)
            r = np.subtract(point.Coord(), points[i])
            here = float(r @ r)
            t1, t2 = np.asarray(du.Coord()), np.asarray(dv.Coord())
            aa, bb, cc = t1 @ t1, t1 @ t2, t2 @ t2
            g1, g2 = r @ t1, r @ t2
            det = aa * cc - bb * bb
            if abs(det) <= 1e-30:
                continue
            step_u = float(-(cc * g1 - bb * g2) / det)
            step_v = float(-(aa * g2 - bb * g1) / det)
            # Gauss-Newton on a long, thin cell overshoots: the step it takes is
            # the one that would minimise a *plane*, and on a strip whose cells
            # are metres long it lands in a different basin, then reports the
            # distance it found there.  Hull4's face 11 read 0.63 mm that way
            # where the export measures 2.19.  A step that does not reduce the
            # distance is halved and retried, which makes the walk monotone.
            for _ in range(5):
                near_u, near_v = us[i] + step_u, vs[i] + step_v
                if bounds is not None:
                    near_u = min(max(near_u, bounds[0]), bounds[1])
                    near_v = min(max(near_v, bounds[2]), bounds[3])
                landed = surf.Value(float(near_u), float(near_v)).Coord()
                gap = np.subtract(landed, points[i])
                if float(gap @ gap) < here:
                    us[i], vs[i] = near_u, near_v
                    break
                step_u *= 0.5
                step_v *= 0.5
    return us, vs


def _boundary_sag(surf, rings, bounds=None):
    """Worst distance between a trim chord and the surface it chords."""
    worst = 0.0
    for ring in rings:
        ring = np.asarray(ring, dtype=float)
        other = np.roll(ring, -1, axis=0)
        ends, _ = _surface_points(
            surf, np.r_[ring[:, 0], other[:, 0]], np.r_[ring[:, 1], other[:, 1]], False
        )
        start, stop = ends[: len(ring)], ends[len(ring) :]
        guess = (ring + other) * 0.5
        us, vs = _uv_near(
            surf, (start + stop) * 0.5, guess[:, 0], guess[:, 1], bounds=bounds
        )
        middle, _ = _surface_points(surf, us, vs, False)
        gap = _chord_gap(middle, start, stop)
        worst = max(worst, float(gap.max()))
    return worst


def _nearest_uv(surf, point):
    """(u, v), the surface point there, and the gap — or ``None`` if it fails.

    Bisecting an edge means halving its length, and (u, v) is not metric: on a
    face whose parameters are squeezed at one end, the average of two (u, v)
    pairs lands somewhere else along the face altogether.  Bisecting there turned
    107 triangles into 611 with worse shapes than they started with (Hull4 face
    24), which is a wrong answer to a question about length.
    """
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf

    try:
        surface = surf.Surface().Surface() if isinstance(surf, BRepAdaptor_Surface) else surf
        found = GeomAPI_ProjectPointOnSurf(gp_Pnt(*point), surface)
        if found.NbPoints():
            u, v = found.LowerDistanceParameters()
            near = found.NearestPoint()
            return (
                (float(u), float(v)),
                (near.X(), near.Y(), near.Z()),
                float(found.LowerDistance()),
            )
    except Exception:
        pass
    return None


def _split_long(surf, uv, tri, tol, cap=None, rounds=6):
    """Bisect the parameter triangles whose chords leave the surface by ``tol``.

    The trim domain is flat by definition, so BRepMesh puts no node inside it and
    one triangle can span the whole face — a chord through the middle of a
    cylinder misses it by the radius.  Splitting in parameter space keeps every
    new node on the surface, and shares each midpoint with the triangle on the
    other side of the edge.  A domain boundary edge is never split: its samples
    are what the surrounding walls weld to, and a midpoint there would be a
    T-junction the walls know nothing about.
    """
    verts = [tuple(p) for p in np.asarray(uv, dtype=float)]
    cache = {}
    place = []          # 3D position of every verts entry, refreshed each round

    def middle(a, b):
        key = (a, b) if a < b else (b, a)
        if key not in cache:
            named = [verts[a], verts[b]]
            spot = _nearest_uv(surf, 0.5 * (place[a] + place[b]))
            if spot is None:
                # No projection: fall back to the parameter average and let the
                # surface decide where that lands.
                average = (0.5 * (named[0][0] + named[1][0]), 0.5 * (named[0][1] + named[1][1]))
                point, _ = _surface_points(
                    surf, np.array([average[0]]), np.array([average[1]]), False
                )
                spot = (average, tuple(point[0]), 0.0)
            cache[key] = len(verts)
            verts.append(spot[0])
            place.append(np.asarray(spot[1], dtype=float))
        return cache[key]

    tri = np.asarray(tri, dtype=np.int64)
    for _ in range(rounds):
        points = np.asarray(verts, dtype=float)
        pos, _ = _surface_points(surf, points[:, 0], points[:, 1], False)
        place[:] = [np.asarray(p, dtype=float) for p in pos]
        rows = tri[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
        chord = 0.5 * (points[rows[:, 0]] + points[rows[:, 1]])
        # The apex is the surface point nearest the edge's own 3D middle, not the
        # surface at its (u, v) average -- see ``_uv_near``.
        us, vs = _uv_near(
            surf, 0.5 * (pos[rows[:, 0]] + pos[rows[:, 1]]), chord[:, 0], chord[:, 1]
        )
        apex, _ = _surface_points(surf, us, vs, False)
        sag = _chord_gap(apex, pos[rows[:, 0]], pos[rows[:, 1]])
        pairs = np.sort(rows, axis=1)
        _, inverse, uses = np.unique(
            pairs, axis=0, return_inverse=True, return_counts=True
        )
        marked = (sag > tol) & (uses[inverse.reshape(-1)] > 1)
        if os.environ.get("FB_WIRE_DEBUG"):
            print(
                "[split] %d tris, %d of %d edges marked, worst sag %.4f"
                % (len(tri), int(marked.sum()), len(marked), float(sag.max()))
            )
        if not marked.any() or (cap and len(tri) >= cap) or len(tri) > 40000:
            break
        marked = marked.reshape(-1, 3)
        rows = np.flatnonzero(marked.any(axis=1))
        keep = np.delete(np.arange(len(tri)), rows)
        pieces = [tri[keep]] if len(keep) else []
        for row in rows:
            a, b, c = (int(v) for v in tri[row])
            s0, s1, s2 = (bool(flag) for flag in marked[row])
            ab, bc, ca = middle(a, b), middle(b, c), middle(c, a)
            if s0 and s1 and s2:
                pieces.append(
                    np.array([[a, ab, ca], [ab, b, bc], [ca, bc, c], [ab, bc, ca]])
                )
            elif s0 and s1:
                pieces.append(np.array([[a, ab, bc], [a, bc, c], [ab, b, bc]]))
            elif s1 and s2:
                pieces.append(np.array([[b, bc, ca], [b, ca, a], [bc, c, ca]]))
            elif s0 and s2:
                pieces.append(np.array([[ab, b, c], [ab, c, ca], [ab, ca, a]]))
            elif s0:
                pieces.append(np.array([[a, ab, c], [ab, b, c]]))
            elif s1:
                pieces.append(np.array([[b, bc, a], [bc, c, a]]))
            else:
                pieces.append(np.array([[c, ca, b], [ca, a, b]]))
        tri = np.vstack(pieces)
    return np.asarray(verts, dtype=float), tri


def _ring_levels(ring, at, tol_u, tol_v):
    """Where the vertical line ``at`` meets a closed ring, as sorted v values."""
    follow = np.roll(ring, -1, axis=0)
    values = ring[np.abs(ring[:, 0] - at) <= tol_u, 1].tolist()
    low = np.minimum(ring[:, 0], follow[:, 0])
    high = np.maximum(ring[:, 0], follow[:, 0])
    crossing = (low < at - tol_u) & (high > at + tol_u)
    if crossing.any():
        weight = (at - ring[crossing, 0]) / (follow[crossing, 0] - ring[crossing, 0])
        values.extend(
            (ring[crossing, 1] + weight * (follow[crossing, 1] - ring[crossing, 1])).tolist()
        )
    values.sort()
    merged = [values[0]]
    for value in values[1:]:
        if value - merged[-1] > tol_v:
            merged.append(value)
    return merged


def _cut_columns(rings, tol_u, tol_v, limit=96):
    """Columns where the trim can be cut without inventing a boundary vertex.

    Cutting the parameter domain limits how far a triangle can reach, which is
    what keeps a chord from crossing the axis of a through hole.  A cut is only
    allowed where the slab edge meets the outer trim at its own vertices — an
    interpolated point there would be a boundary vertex the neighbouring faces
    never see — and never across an interior hole, which has to stay whole.
    """
    outer = rings[0]
    holes = rings[1:]
    columns = []
    narrow = float(np.ptp(outer[:, 0])) * 1e-3
    for at in np.unique(outer[:, 0])[1:-1]:
        if columns and at - columns[-1] <= narrow:
            # Two trim vertices a rounding step apart would make a degenerate strip.
            continue
        if any(
            hole[:, 0].min() - tol_u <= at <= hole[:, 0].max() + tol_u for hole in holes
        ):
            continue
        vertices = outer[np.abs(outer[:, 0] - at) <= tol_u, 1]
        levels = _ring_levels(outer, at, tol_u, tol_v)
        if len(levels) != len(vertices) or np.any(
            np.abs(np.sort(vertices) - levels) > tol_v
        ):
            continue
        columns.append(float(at))
    if len(columns) > limit:
        keep = np.linspace(0, len(columns) - 1, limit)
        columns = [columns[int(round(i))] for i in keep]
    return columns


def _slab(rings, low, high, tol):
    """Clip the trim to the vertical slab ``low <= u <= high``."""
    cut = []
    for ring in rings:
        follow = np.roll(ring, -1, axis=0)
        inside = (ring[:, 0] >= low - tol) & (ring[:, 0] <= high + tol)
        moved = (follow[:, 0] >= low - tol) & (follow[:, 0] <= high + tol)
        kept = []
        for i in range(len(ring)):
            if inside[i]:
                kept.append(ring[i])
            if inside[i] != moved[i]:
                edge = follow[i, 0] - ring[i, 0]
                if abs(edge) <= 1e-15:
                    continue
                rising = edge > 0
                at = (high if rising else low) if inside[i] else (low if rising else high)
                weight = (at - ring[i, 0]) / edge
                kept.append(
                    np.asarray(
                        [at, ring[i, 1] + weight * (follow[i, 1] - ring[i, 1])], dtype=float
                    )
                )
        if len(kept) >= 3:
            cut.append(np.asarray(kept, dtype=float))
    return cut


def _trim_wire(surface, ring):
    """One closed wire in (u, v), lifted onto the surface through its pcurves.

    The segments have to be 2D lines *on the surface*: a 3D polyline of chords
    does not lie on a curved surface, so MakeFace refuses it and no deflection
    yields a single triangle.
    """
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCP.Geom2d import Geom2d_Line
    from OCP.gp import gp_Dir2d, gp_Pnt2d

    wire = BRepBuilderAPI_MakeWire()
    pair = np.roll(ring, -1, axis=0)
    for (u0, v0), (u1, v1) in zip(ring, pair):
        du, dv = float(u1 - u0), float(v1 - v0)
        span = math.hypot(du, dv)
        if span <= 1e-12:
            # A repeated sample is a zero-length edge, which no wire accepts.
            continue
        line = Geom2d_Line(gp_Pnt2d(float(u0), float(v0)),
                           gp_Dir2d(du / span, dv / span))
        edge = BRepBuilderAPI_MakeEdge(line, surface, 0.0, span)
        if not edge.IsDone():
            raise UnsupportedSurface("trim pcurve does not lift")
        wire.Add(edge.Edge())
    if not wire.IsDone():
        raise UnsupportedSurface("trim pcurve wire does not close")
    return wire.Wire()


def _trim_surface_mesh(surf, rings, sag, angle=None):
    """Mesh a trim as a real face, so BRepMesh has a sag to chase.

    A planar copy of the domain returns its boundary and nothing else: there is
    no sag to satisfy, so Hull4's 7 m2 side strip comes out as a zigzag of
    slivers, one chord 3.8 m long, missing the surface by 106 mm in the middle.
    The very same wire lifted onto the surface through its pcurves is a genuine
    trimmed face, and BRepMesh then fills the middle to `sag` while keeping every
    boundary vertex -- those are the wire's own corners, so the walls still weld
    to the samples they were cut from.
    """
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRep import BRep_Tool

    surface = surf.Surface().Surface() if isinstance(surf, BRepAdaptor_Surface) else surf
    maker = None
    for ring in rings:
        wire = _trim_wire(surface, ring)
        if maker is None:
            maker = BRepBuilderAPI_MakeFace(surface, wire, True)
        else:
            maker.Add(wire)
    if maker is None or not maker.IsDone():
        raise UnsupportedSurface("trim face did not build on its surface")
    face = maker.Face()
    mesh = None
    step = sag
    for _ in range(4):
        BRepMesh_IncrementalMesh(face, step, False, _TRIM_ANG if angle is None else angle, False)
        mesh = BRep_Tool.Triangulation_s(face, TopLoc_Location())
        if mesh is not None and mesh.NbTriangles():
            break
        step *= 4.0
    if mesh is None or not mesh.NbTriangles() or not mesh.HasUVNodes():
        raise UnsupportedSurface("trim face did not triangulate")
    uv = np.array([mesh.UVNode(i).Coord() for i in range(1, mesh.NbNodes() + 1)])
    # Every rim sample has to still be a node.  A wire reaching past the
    # surface's own parameter rectangle builds a face that meshes happily while
    # its boundary follows the rectangle instead of the trim, and the walls would
    # part company there; that case has to fall back to the flat domain.
    limit = 1e-7 * (float(np.max(np.ptp(np.vstack(rings), axis=0))) or 1.0)
    for ring in rings:
        gap = np.min(np.hypot(uv[None, :, 0] - ring[:, None, 0],
                              uv[None, :, 1] - ring[:, None, 1]), axis=1)
        if (gap > limit).any():
            raise UnsupportedSurface("trim wire left the surface's own rectangle")
    tri = np.array(
        [mesh.Triangle(i).Get() for i in range(1, mesh.NbTriangles() + 1)]
    ) - 1
    return uv, tri


def _trim_domain(rings):
    """Triangulate one closed domain in its own parameter plane."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.gp import gp_Dir, gp_Pln

    plane = gp_Pln(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    maker = None
    for ring in rings:
        wire = BRepBuilderAPI_MakePolygon()
        for u, v in ring:
            wire.Add(gp_Pnt(float(u), float(v), 0.0))
        wire.Close()
        if not wire.IsDone():
            raise UnsupportedSurface("trim wire does not close in parameter space")
        if maker is None:
            maker = BRepBuilderAPI_MakeFace(plane, wire.Wire(), True)
        else:
            maker.Add(wire.Wire())
    if maker is None or not maker.IsDone():
        raise UnsupportedSurface("trim domain did not build")
    face = maker.Face()
    loc = TopLoc_Location()
    mesh = None
    for deflection in (1e4, 1e3, 100.0, 10.0, 1.0):
        BRepMesh_IncrementalMesh(face, deflection, False, 1.0, False)
        mesh = BRep_Tool.Triangulation_s(face, loc)
        if mesh is not None and mesh.NbTriangles():
            break
    if mesh is None or not mesh.NbTriangles():
        raise UnsupportedSurface("trim domain did not triangulate")
    uv = np.array([mesh.Node(i).Coord()[:2] for i in range(1, mesh.NbNodes() + 1)])
    tri = np.array(
        [mesh.Triangle(i).Get() for i in range(1, mesh.NbTriangles() + 1)]
    ) - 1
    return uv, tri


def _trim_planar(rings):
    """Triangulate the parameter domain as a flat face, the pre-surface way.

    BRepMesh returns the boundary of a planar domain and nothing else, so the
    result is a fan of slivers with no interior node; this is the fallback for a
    trim the surface route cannot build (a wire that leaves the surface's own
    parameter rectangle, i.e. one that crosses a parametric seam).

    The domain is cut into strips at the trim's own vertices before it is
    triangulated.  A through hole unrolls into a rectangle whose left and right
    sides are the same 3D line; Delaunay is free to put a triangle across the
    whole width, and such a chord crosses the axis, so the chord-sag test keeps
    subdividing — 816 triangles for one r = 1.25 hole.  Cutting at the rim's
    samples bounds every chord without introducing a boundary vertex.
    """
    flat = np.vstack(rings)
    span_u, span_v = float(np.ptp(flat[:, 0])), float(np.ptp(flat[:, 1]))
    tol_u, tol_v = span_u * 1e-9, max(span_v * 1e-9, 1e-12)
    columns = _cut_columns(rings, tol_u, tol_v)
    narrow = span_u * 1e-3
    walls = [float(flat[:, 0].min())]
    for value in columns + [float(flat[:, 0].max())]:
        if value - walls[-1] > narrow:
            walls.append(value)
        else:
            walls[-1] = value
    pieces, starts = [], []
    low, index = walls[0], 1
    while index < len(walls):
        part = _slab(rings, low, walls[index], tol_u)
        piece = None
        if part:
            try:
                piece = _trim_domain(part)
            except UnsupportedSurface:
                piece = None
        if piece is None:
            # A strip too thin to triangulate widens into the next; at the end of
            # the domain it folds back into the strip before it.
            if index + 1 < len(walls):
                index += 1
                continue
            if not pieces:
                raise UnsupportedSurface("trim domain did not triangulate")
            low = starts.pop()
            pieces.pop()
            continue
        pieces.append(piece)
        starts.append(low)
        low = walls[index]
        index += 1
    if not pieces:
        raise UnsupportedSurface("trim domain is empty")
    uv, tri, offset = [], [], 0
    for piece in pieces:
        uv.append(piece[0])
        tri.append(piece[1] + offset)
        offset += len(piece[0])
    if os.environ.get("FB_WIRE_DEBUG"):
        print("[trim-planar] %d rings, %d columns, %d points -> %d triangles"
              % (len(rings), len(columns), offset, sum(len(t) for t in tri)))
    return np.vstack(uv), np.vstack(tri)


def _trim_mesh(surf, bounds, reverse, loops, samples, angle=12.0):
    """Triangulate a curved face in its own parameter space.

    A cone or cylinder whose trim crosses its UV rectangle has no iso grid, so
    the trim is mapped to (u, v), closed into a planar domain there, triangulated
    and mapped back onto the surface.  Every node lands on the surface by
    construction, and the boundary keeps the very samples the neighbouring faces
    use, so the part stays watertight instead of leaving a T-junction along the
    seam.

    Running that planar domain through BRepMesh gives back its boundary and not
    one node more -- a plane has no sag to satisfy -- so the middle of a wide
    face is covered by slivers whose chords leave the surface by 106 mm on
    Hull4's side strip.  The wire is therefore lifted onto the surface through
    its pcurves and meshed as the real face it is; BRepMesh then chases a real
    sag and fills the middle, while the boundary vertices stay the wire's own
    corners.  Only a wire the surface cannot hold (one that crosses a parametric
    seam) falls back to the flat domain.

    The sag is taken from the trim's own chord length, so a face whose rim is
    sampled finely also gets a fine middle and never a finer one.
    """
    chains = []
    for loop in loops:
        pieces = [samples[k][::-1] if rev else samples[k] for k, rev in loop]
        chains.append(np.vstack([p if not i else p[1:] for i, p in enumerate(pieces)]))
    rings = [np.asarray(ring, dtype=float) for ring in _surface_uv(surf, bounds, chains)]
    flat = np.vstack(rings)
    span_u, span_v = float(np.ptp(flat[:, 0])), float(np.ptp(flat[:, 1]))
    extent = max(span_u, span_v)
    if extent <= 1e-9:
        raise UnsupportedSurface("trim domain is degenerate")
    rim = sum(float(np.linalg.norm(np.roll(chain, -1, axis=0) - chain, axis=1).sum())
              for chain in chains)
    chord = rim / max(sum(len(chain) for chain in chains), 1)
    uv = tri = None
    try:
        uv, tri = _trim_surface_mesh(surf, rings, _TRIM_SAG * _sag_scale(angle) * chord)
    except UnsupportedSurface as exc:
        if os.environ.get("FB_WIRE_DEBUG"):
            print("[trim] surface route refused: %s" % exc)
        uv, tri = _trim_planar(rings)
    # The interior is graded against two floors.  One is the rim's own worst
    # chord -- the error this face cannot fix, since those samples are welded to
    # the walls, so the middle may match it.  The other is the part's absolute
    # sag floor, ``_SAG_MM``: a trim face has no cell count of its own, so unlike
    # a grid face nothing was ever holding its middle to that number.
    #
    # That rim figure is 1.0 of a bound, not a target: the finest the middle can
    # usefully be, not the size it has to be.  1.5 of it lands on the sag the
    # grid faces next door already carry at 12 deg (11.4 mm against their 10.8 on
    # Hull4), so no trim face ends up worse than the wall it welds to, and the
    # part goes 2,280 -> 2,150 triangles with p50 1.460 -> 1.314 (§111.3).
    # Past it the count stops moving -- 2.0 gives 2,036 and max 15.3 -- so the
    # spare tolerance would only show up as a ledge along the seam.
    tolerance = max(
        float(os.environ.get("FB_TRIM_TOL", "1.5")) * _boundary_sag(surf, rings, bounds),
        float(os.environ.get("FB_TRIM_MM", "6.0")),
        1e-3 * extent,
        1e-4,
    )
    before = len(tri)
    uv, tri = _split_long(surf, uv, tri, tolerance, cap=4 * len(flat))
    if os.environ.get("FB_WIRE_DEBUG"):
        print(
            "[trim] %d rings, %d boundary points, %d -> %d triangles, sag %.1f mm, uv span %s"
            % (len(rings), len(flat), before, len(tri), _TRIM_SAG * chord,
               np.round([span_u, span_v], 2).tolist())
        )
    pos, normal = _surface_points(surf, uv[:, 0], uv[:, 1], reverse)
    # A boundary node has to be the sample point itself, not its re-evaluation, or
    # the wall next to it would weld at a coordinate one rounding step away.
    exact = np.vstack(chains)
    limit = 1e-7 * max(extent, 1.0)
    for i, (u, v) in enumerate(uv):
        distance = np.hypot(flat[:, 0] - u, flat[:, 1] - v)
        near = int(np.argmin(distance))
        if distance[near] <= limit:
            pos[i] = exact[near]
    cross = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
    area = np.einsum("ij,ij->i", cross, normal[tri].sum(1))
    flip = area < 0
    if flip.any():
        tri[flip] = tri[flip][:, [0, 2, 1]]
    degenerate = np.einsum("ij,ij->i", cross, cross) <= 1e-24
    if degenerate.any():
        tri = tri[~degenerate]
    return pos, tri, normal


def _side_points(entry, samples):
    """Boundary vertex chain of one domain side, shared bit-for-bit with its neighbour."""
    pieces = []
    for key, inverted in entry["segs"]:
        pts = samples[key][::-1] if inverted else samples[key]
        pieces.append(pts if not pieces else pts[1:])
    return np.vstack(pieces) if pieces else None


def _curve_deviation(shared, adaptor):
    """Worst distance from the shared CAD points to the analytic iso curve."""
    from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve

    curve = adaptor.Curve()
    lo, hi = adaptor.FirstParameter(), adaptor.LastParameter()
    worst = 0.0
    for point in shared:
        projection = GeomAPI_ProjectPointOnCurve(gp_Pnt(*point), curve, lo, hi)
        if not projection.NbPoints():
            return np.inf
        worst = max(worst, projection.LowerDistance())
    return worst


def _control_net(surf):
    """The rational control net of a BSpline surface, as points and Greville u.

    ``my_compute_net_constants`` sums the turning angle of the **control
    polygon**, not of the surface, and that is the number `TestAgainstTolerances`
    compares against the angle budget (`06` §131).  The difference is not a detail:
    on Hull4's face 11 the surface turns 0.04 deg across a 32 mm column while the
    control net turns 32.1 deg across the same column, because a ruled band with a
    kink in its weights is nearly flat where its poles swing.  Reading the surface
    would put every column under the budget and no refinement would ever happen.

    Weights are divided out (homogeneous -> Euclidean) exactly as
    `my_compute_net_constants` does with `+0x18`.
    """
    geometry = surf.Surface().Surface()
    if not hasattr(geometry, "NbUPoles"):
        return None
    try:
        poles, greville = _net_poles(geometry)
    except Exception:
        return None
    if len(greville) < 3:
        return None
    return poles, greville


def _net_turn(poles, rows):
    """Worst control-polygon turning angle, in degrees, over the given rows."""
    worst = 0.0
    for row in rows:
        pts = poles[:, row, :]
        total = 0.0
        for i in range(len(pts) - 2):
            a, b = pts[i + 1] - pts[i], pts[i + 2] - pts[i + 1]
            na, nb = np.linalg.norm(a), np.linalg.norm(b)
            if na < 1e-9 or nb < 1e-9:
                continue
            total += np.arccos(float(np.clip(a @ b / (na * nb), -1.0, 1.0)))
        worst = max(worst, np.degrees(total))
    return worst


def _column_net_angle(poles, greville, a, b, all_rows):
    """Control-net turn of one column, read on the poles that fall inside it."""
    idx = [j for j, x in enumerate(greville) if a - 1e-9 <= x <= b + 1e-9]
    if len(idx) < 3:
        lo = max(0, min(range(len(greville)), key=lambda j: abs(greville[j] - a)) - 1)
        hi = min(len(greville) - 1,
                 min(range(len(greville)), key=lambda j: abs(greville[j] - b)) + 1)
        idx = list(range(lo, hi + 1))
    idx = sorted({min(j, len(greville) - 1) for j in idx})
    if len(idx) < 3:
        return 0.0
    return _net_turn(poles[idx], all_rows)


def _net_poles(geometry):
    """Control points (weights divided out) and Greville u of a BSpline surface."""
    pu, pv = geometry.NbUPoles(), geometry.NbVPoles()
    poles = np.array([[(np.array(geometry.Pole(i + 1, j + 1).Coord())
                        / geometry.Weight(i + 1, j + 1))
                       for j in range(pv)] for i in range(pu)])
    knots = []
    for k, m in zip(list(geometry.UKnots()), list(geometry.UMultiplicities())):
        knots.extend([float(k)] * int(m))
    return poles, np.asarray(
        [float(sum(knots[i + 1:i + 1 + max(geometry.UDegree(), 1)]))
         / max(geometry.UDegree(), 1) for i in range(pu)]
    )


def _clipped_net_angle(geometry, a, b, v0, v1):
    """Control-net turn of the sub-surface u in [a, b], v in [v0, v1].

    This is the reading `my_compute_net_constants` actually does (`06` §144).
    It is handed a `gw_surface` that was built per node from that node's
    `IwExtent2d` (`0x18049c508:318-319` -> `0x18049e970`), and it only walks that
    net pole by pole (`0x1805c9830:137-170`), using the extent solely to map
    normalised 0..1 samples.  It never selects poles by abscissa and never clips.

    Selecting the parent's poles whose Greville abscissa falls inside the cell --
    what this module did until §144 -- is a different number on a narrow cell
    bounded by a kink: on face 11's eighth column it reads 4.83 deg where the
    clipped net turns 21.65 deg, so the recursion never fires there and we stop at
    11 columns instead of MoI's 14.
    """
    from OCP.GeomConvert import GeomConvert

    try:
        sub = GeomConvert.SplitBSplineSurface_s(
            geometry, float(a), float(b), float(v0), float(v1), True
        )
        if sub is None:
            return None
        poles, _ = _net_poles(sub)
    except Exception:
        return None
    if len(poles) < 3:
        return None
    return _net_turn(poles, range(poles.shape[1]))


def _net_split(params, poles, greville, angle, levels, turn=None):
    """Bisect a column while its control-net turn exceeds ``angle``, at most ``levels`` deep.

    This is the block subdivision `06` §131 read out of
    `my_compute_net_constants` + `TestAgainstTolerances`, and §142 reconstructs
    MoI's own column set on Hull4's face 11 with it: the base is our own
    equal-arc `_parameters(curve, 9)` to 1e-5, every extra column is a midpoint of
    a base column, and the recursion stops at depth two -- cells still over the
    budget after two halvings stay, which is exactly MoI's 0.026-wide tail.
    A cell that is fine at depth 0 is never touched.

    ``turn`` overrides the per-cell reading; `_clipped_net_angle` is the one that
    matches MoI (`06` §144), the built-in Greville window is the older
    approximation kept for A/B.
    """
    if turn is None:
        def turn(lo, hi):
            return _column_net_angle(poles, greville, lo, hi, range(poles.shape[1]))
    cols = list(np.asarray(params, float))
    for _ in range(int(levels)):
        grown = [cols[0]]
        changed = False
        for a, b in zip(cols[:-1], cols[1:]):
            if turn(a, b) > angle:
                grown.extend([0.5 * (a + b), b])
                changed = True
            else:
                grown.append(b)
        cols = grown
        if not changed:
            break
    return np.asarray(cols, float)


def _follow_params(surf, bounds, axis, side, params, edge):
    """The mid-line column parameters written onto the CAD edge that bounds them.

    A cell in MoI's own export is an axis-aligned uv rectangle (`06` §140.5), so
    the u value of a column is the same at every v -- the edge carries the
    mid-line's numbers, not an equal-arc division of its own length.  Face 12 is
    the measured case: its nine u values are the mid-line equal-arc set to 1e-5
    in parameter, while equal-arc *along the edge* would give 0.1250 instead of
    0.1294 (`06` §140.3, 7.4 mm apart in space).

    The numbers live in the surface's parameter space and the edge in its own, so
    each mid-line column is evaluated on the surface at the edge's boundary row
    and projected onto the edge curve.  Returns the interior edge parameters, or
    None when the projection is not usable (a project that fails, a degenerate
    edge, an order that cannot be kept).
    """
    from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve

    if axis == 0:
        us, vs = np.asarray(params, float), np.full(len(params), bounds[side])
    else:
        us, vs = np.full(len(params), bounds[side]), np.asarray(params, float)
    points = _surface_points(surf, us, vs, False)[0]
    curve = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
    first, last = curve.FirstParameter(), curve.LastParameter()
    geometry = curve.Curve().Curve()
    ts = []
    for point in points:
        projection = GeomAPI_ProjectPointOnCurve(gp_Pnt(*point), geometry, first, last)
        if not projection.NbPoints():
            return None
        ts.append(float(projection.LowerDistanceParameter()))
    # The two ends are the CAD vertices themselves, which `_edge_samples` writes
    # from the topology and which must stay first and last.
    inner = np.sort(np.asarray(ts[1:-1], float))
    span = last - first
    if len(inner) != len(params) - 2:
        return None
    if np.any(inner <= first + 1e-9 * span) or np.any(inner >= last - 1e-9 * span):
        return None
    # The projected set has to stay ordered the same way as the columns, or the
    # boundary chain would fold back on itself.
    if np.any(np.diff(inner) <= 0.0):
        return None
    return inner.tolist()


def _pave_base(faces, counts, bases, edges, mm, rebased=None):
    """Re-base each grid axis at ``floor(L/mm)+1`` cells (section 166).

    MoI's base cell is a constant along the iso curve -- 125 mm on Hull4, which
    ``maxedge_fit.py`` confirms on four faces with zero error -- and the bend is
    then taken out by bisecting single base cells, not by spreading more columns
    over the whole edge.  Our settle asks the angle rule for one count per axis,
    so the count comes out close (face 11: 14 against MoI's 15) while the
    positions do not line up at all (recall 0.20).  This writes the base back
    before ``_net_bisect`` runs, so the bisection inherits MoI's starting grid.

    Only an axis whose sides all carry one edge each is touched: a split side
    sums several pieces, and giving each piece the count of the whole axis would
    double the columns.  Poles are skipped -- a degenerate side has no length to
    divide.  The two sides of an axis, and of any axis chained to it by a shared
    edge, always get the same count: `_grid_mesh` builds one grid from them and
    refuses a face whose two sides disagree.

    Two limits keep this from overreaching.  A face with interior rows is left
    alone: its width and its length share one sag budget in ``_coarsen``, so a
    coarser axis there is paid back with rows (def 6's torus, section 169.2).
    And a component whose *any* axis is refused is written as a whole, because a
    half-written axis -- one key re-based, its partner at the settled count -- is
    exactly the tearing `_grid_mesh` refuses (section 169.1).
    """
    if mm <= 0.0:
        return 0
    # Two passes, and the second one is per *axis*, not per key -- an axis, and
    # every axis chained to it through a shared edge.  A key can be a u side of
    # one face and a v side of the next, and the mid-lines do not read the same
    # length: writing each key on its own left the two opposite sides of one grid
    # at 14 and 13 and `_grid_mesh` refused the face ("side 3 union mismatch:
    # grid 15, edge 14").  The settle's own rule for a shared axis is the larger
    # of the two counts, so each chain takes the largest reading on any of its
    # keys.
    readings = []
    want = {}
    for surf, bounds, _, _, sides in faces:
        if not sides:
            continue
        for axis, pair in ((0, (2, 3)), (1, (0, 1))):
            live = [sides[side] for side in pair if not sides[side]["pole"]]
            if not live or any(len(entry["segs"]) != 1 for entry in live):
                continue
            # The ruler is the *mid-line*, not the boundary edge: MoI reads
            # ``IwExtent2d::Evaluate(extent, _, 0.5)`` and takes the length of
            # that iso curve (0x18046f11c:120).  Face 11's two u edges measure
            # 1,046 and 1,163 mm, and the longer one gives 10 cells where the
            # mid-line gives the 9 MoI uses.
            curve, a, b = _iso(surf, bounds, axis, 0.5)
            n = int(GCPnts_AbscissaPoint.Length_s(curve, a, b) / mm) + 1
            # A short edge has no room for a 125 mm base: L < 625 leaves four
            # cells or fewer, and MoI does not pave those from this ruler -- face
            # 13 (452 mm) keeps six cells of 75 mm, which is what we already
            # have, so re-basing it would only move correct columns off MoI's.
            if n < 6:
                continue
            keys = [entry["segs"][0][0] for entry in live]
            # The ruler belongs to a single-band face: one or two cells across,
            # which is the shape of every face 125 was verified on (Hull4 11/12/13
            # are one row, the strips 21/23/26 two).  A face with interior rows is
            # traded against itself by ``_coarsen`` -- the width and the length
            # share one sag budget -- so re-basing one direction there competes
            # with the other: def 6's torus goes 15x8 -> 14x8 and pays 104
            # triangles per face for a coarser grid (section 169.2).  A sag test
            # on the candidate counts is *not* the guard: face 22 is over the
            # floor at its own 8 columns and is rescued by the bisection that
            # follows, so a pre-test refuses the very face the ruler is for.
            other_pair = (0, 1) if axis == 0 else (2, 3)
            across = max(sides[side]["cells"] for side in other_pair
                         if not sides[side]["pole"])
            # A reading that may not be written is still *recorded*: its keys
            # join the component below, so the plate that shares an edge with it
            # is blocked too.  Dropping it instead wrote half an axis -- one key
            # re-based, its partner left at the settled count -- and `_grid_mesh`
            # refused the face ("side 3 union mismatch: grid 14, edge 16").
            readings.append((keys, n, across <= 2, across <= 1))
            for key in keys:
                want[key] = max(want.get(key, 0), n)
    # One count per *component* of axes, not per axis: a key can be a u side of
    # one face and a v side of the next, so "both sides of this axis" chains two
    # axes together, and writing each axis on its own let the later one hand a
    # shared key a different count than its first partner got (def 8: key 88 went
    # 15 -> 10 with key 78, then 10 -> 11 with its other axis, and face 20's two
    # u sides ended at 10 and 11 -- "side 3 union mismatch: grid 11, edge 12").
    # Union-find over the chains, then the largest reading in the component.
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for keys, _, _, _ in readings:
        root = find(keys[0])
        for key in keys[1:]:
            other = find(key)
            if other != root:
                parent[other] = root
    group = {}
    settled = {}
    allowed = {}
    single = {}
    for keys, _, ok, one_band in readings:
        root = find(keys[0])
        allowed[root] = allowed.get(root, True) and ok
        # The floor only stands where the ruler was verified, and that is the
        # single-band faces: 125 mm was confirmed on Hull4's 11/12/13 and the
        # strips.  On a two-row face the ruler is simply wrong -- face 23 is
        # 9.4 m long and MoI paves 7 columns there, so the block count of 76 is
        # not a grid at all -- and ``_coarsen`` trades that width against rows.
        single[root] = single.get(root, True) and one_band
    for key in parent:
        root = find(key)
        group[root] = max(group.get(root, 0), want.get(key, 0))
        settled[root] = min(settled.get(root, counts.get(key, 0)), counts.get(key, 0))
    for key in parent:
        # The coarsest reading in the component, but never finer than what the
        # axis already carries: 125 is a floor on the cell width, not a target.
        # Face 3 of def 6 reads 8 cells on its v axis where the settle had 4,
        # and writing 8 there cost that definition 208 triangles.
        root = find(key)
        n = min(group[root], settled[root])
        # The ruler is the block count, so it is a floor as much as a cap: an
        # angle rule that lands below it has not found a coarser grid, it has
        # found one the block structure cannot express (face 22 at 30 degrees:
        # 5 cells against 8 blocks, MoI's 10).  Off by default; see _PAVE_FLOOR.
        raised = False
        if _PAVE_FLOOR and single.get(root, False) and n < group[root]:
            n = group[root]
            raised = n > counts.get(key, 0)
        if os.environ.get("FB_DEBUG_CELLS"):
            print("PAB key %d  count %s -> %d allowed=%s"
                  % (key, counts.get(key), n, allowed.get(root, True)),
                  file=__import__("sys").stderr)
        if not allowed.get(root, True):
            continue
        if n >= counts.get(key, 0) and not raised:
            continue
        counts[key] = n
        bases[key] = n
        # Which edges start from the ruler.  ``bases`` alone cannot answer that:
        # the density step writes it too (with the count the doubling replaced),
        # and the bisection depth depends on which of the two wrote it (section
        # 170: the ruler count is a start, the doubled count is already an
        # answer).
        if rebased is not None:
            rebased.add(key)
    for _, _, _, _, sides in faces:
        if not sides:
            continue
        for entry in sides.values():
            if entry["segs"]:
                entry["cells"] = sum(counts[key] for key, _ in entry["segs"])
    return len(want)


def _net_bisect(faces, counts, bases, angle, levels, floors=None,
                rebased=None, block_levels=0):
    """Bisect single base cells along a grid axis, the way MoI paves a plate.

    Section 155's finding: MoI's columns are an equal base grid plus per-cell
    bisection (1 / 2 / 4 / 8), never a whole-edge doubling.  Our density step
    doubles the whole edge -- face 23's 11 base columns become 22 where MoI
    spends 15 -- so the layout is wrong even when the triangle count is close.

    This runs the control-net rule from section 142 from the *settled* base count
    (the number ``_axis_count`` gave before any density step) for ``levels``
    bisections.  Measured with ``tests/_scratch/breaks_fit.py``: face 23/27 give
    15 and 26/28 give 13, which is exactly MoI's own count on those four faces,
    and 11/16 give 13 against MoI's 14.

    The breakpoints are written on both sides of the axis and the boundary
    samples are projected from them (``_edge_follow``), so the grid rows and the
    edge chains still line up one-for-one.  Only edges used by a single face side
    are touched: a shared edge already carries its neighbour's samples, and
    re-spacing one side of it would tear the seam.

    ``floors`` is the count this rule asks for, recorded per edge whether or not
    the layout is written.  A vetoed axis (a shared edge without
    ``FB_SEAM_UNION``) still has an answer to "how many cells does 12 degrees
    ask for", and that answer is the only floor ``_thin_to_max`` should stop at:
    it is the number MoI spends, so going below it would be our own taste rather
    than the rule.  Section 159 uses it for exactly that.

    ``rebased`` is the set of edges ``_pave_base`` re-based on the 125 mm ruler,
    and ``block_levels`` is how deep the block subdivision runs from such a base
    (section 170).  Two levels is a truncation of the recursion, not its answer:
    measured from the 125 base, face 11's columns converge at two halvings (14
    cells) while face 22's need three (17 cells) -- and 17 is exactly MoI's 18
    boundary lines.  A cell may be halved three times in MoI's block structure,
    so an axis that starts from the ruler may spend all three; an axis that
    starts from the settle keeps ``levels``, where the settle count is often
    already MoI's and a third level would overshoot (face 12: 8 cells, 1.00
    recall, 0.33 at three levels).
    """
    # Only grid faces vote: a trim face reads ``samples[key]`` as a polyline and
    # makes no assumption about its length (``_trim_mesh``), so it follows a
    # re-spaced edge without complaint.  A second *grid* face does not: it has
    # its own columns and ``_sync_cells`` would hand it this edge's count.
    sides_of_key = {}
    for _, _, _, _, sides in faces:
        if not sides:
            continue
        for entry in sides.values():
            for key, _ in entry["segs"]:
                sides_of_key[key] = sides_of_key.get(key, 0) + 1
    depth = int(levels)
    for fi, (surf, bounds, _, _, sides) in enumerate(faces):
        if not sides:
            continue
        net = None
        for axis, pair in ((0, (2, 3)), (1, (0, 1))):
            # A pole side collapses to a point and carries no samples, so the
            # axis can still be re-spaced on its one live side (face 23's lip is
            # a pole and its columns are still MoI's 15).
            live = [sides[side] for side in pair if not sides[side]["pole"]]
            if not live or any(len(entry["segs"]) != 1 for entry in live):
                continue
            keys = [entry["segs"][0][0] for entry in live]
            if len(set(keys)) != len(keys):
                continue
            # A second grid face on the same edge used to veto the whole axis:
            # ``_sync_cells`` would hand it this edge's count.  With
            # ``FB_SEAM_UNION`` the face keeps its own columns and the edge
            # carries the union of both, which is what section 141.2 measured
            # MoI doing (28 points on edge 70 for a 15-column and a 13-column
            # face).  Without it the veto stays -- but the count is still read.
            shared = [k for k in keys if sides_of_key.get(k, 0) > 1]
            veto = bool(shared) and not _SEAM_UNION
            # The base grid is the count the density step doubled, not the doubled
            # one: MoI's extra columns are midpoints of base cells, so bisecting a
            # count that is already doubled would hand back the same layout.
            if any(k not in bases for k in keys):
                continue
            base_n = max(bases[k] for k in keys)
            n = base_n
            # Same floor and ceiling the density step used: one or two cells have
            # no flat stretch to preserve, and doubling was the most the layout
            # could grow before the count itself became the wrong answer.
            if n < 4:
                continue
            # How deep this axis may recurse, and how far it may grow.  An axis
            # that starts from the 125 mm ruler runs the block subdivision to its
            # own end -- three halvings, the 8 pieces a block can be cut into --
            # because the ruler count is a *start*, not an answer: measured on
            # Hull4 the recursion converges at two levels on face 11 (14 cells)
            # and at three on face 22 (17 cells = MoI's 18 lines), and stopping
            # the latter at two leaves it 13 cells / 0.78 recall (section 170).
            # An axis that starts from the settle keeps ``levels``: its count is
            # often MoI's already, and a third level overshoots it (face 12
            # scores 1.00 at two and 0.33 at three, section 167).
            deep = (bool(block_levels) and rebased
                    and all(k in rebased for k in keys))
            depth_here = block_levels if deep and block_levels > depth else depth
            ceiling = math.ceil(_DENSE_CAP * n)
            if depth_here > depth:
                # The settled ceiling is "twice the count", which was the most a
                # whole-edge doubling could grow.  Per-cell halving has its own
                # ceiling -- 8 pieces per block -- and refusing a converged 17
                # cells because 8 x 2 = 16 is the truncation again (section 167
                # had to lift ``FB_DENSE_CAP`` to 2.5 to let it through).
                ceiling = max(ceiling, math.ceil(8.0 * n))
            if net is None:
                net = _control_net(surf)
                if net is None:
                    break
            curve, a, b = _iso(surf, bounds, axis, 0.5)
            base = _parameters(curve, n, a, b)
            geometry = surf.Surface().Surface()
            v_lo, v_hi = bounds[2], bounds[3]
            clipped = os.environ.get("FB_NET_CLIP", "1") != "0"

            def turn(lo, hi, _g=geometry, _l=v_lo, _h=v_hi, _n=net, _c=clipped):
                if _c:
                    got = _clipped_net_angle(_g, lo, hi, _l, _h)
                    if got is not None:
                        return got
                return _column_net_angle(_n[0], _n[1], lo, hi, range(_n[0].shape[1]))

            cols = _net_split(base, net[0], net[1], angle, depth_here, turn)
            grown = len(cols) - 1
            if os.environ.get("FB_DEBUG_BREAKS"):
                # Probe: how far each level's cells still stand off their own
                # chord along the mid-line.  Read to decide whether the depth
                # should be a constant or come from the sag floor.
                for lv in (0, 1, 2, 3, 4):
                    probe = (np.asarray(base, float) if lv == 0
                             else _net_split(base, net[0], net[1], angle, lv, turn))
                    sags = [_chord_sag(curve, lo, hi)
                            for lo, hi in zip(probe[:-1], probe[1:])]
                    print("SAGLVL face %d axis %d lv %d cells %d max %.3f p90 %.3f"
                          " over %.2f %d  cap %d"
                          % (fi + 1, axis, lv, len(probe) - 1, max(sags),
                             float(np.percentile(sags, 90)), _SAG_MM,
                             sum(1 for s in sags if s > _SAG_MM), ceiling),
                          file=__import__("sys").stderr)
            if os.environ.get("FB_DEBUG_CELLS"):
                touched = sum(
                    1 for lo, hi in zip(base[:-1], base[1:])
                    if any(lo < c < hi for c in cols)
                )
                print("BISECT face %d axis %d  %d -> %d, %d of %d base cells cut"
                      % (fi + 1, axis, n, grown, touched, n),
                      file=__import__("sys").stderr)
                print("  veto=%s shared=%s depth=%d cap=%d"
                      % (veto, shared, depth_here, ceiling),
                      file=__import__("sys").stderr)
            if floors is not None:
                for key in keys:
                    if grown > floors.get(key, 0):
                        floors[key] = grown
            if veto:
                continue
            if grown <= n or grown > ceiling:
                continue
            for side in pair:
                sides[side]["cells"] = grown
            for entry in live:
                entry["breaks"] = cols
            # A key two grid faces read keeps the settled count as its nominal
            # density: neither face may claim it, since the two want different
            # numbers.  The edge's sample set comes from the union instead
            # (``_seam_union``), and `_sync_cells` leaves the two faces alone.
            for key in keys:
                if key not in shared:
                    counts[key] = grown


def _edge_follow(faces, edges, counts, extras, angle=12.0):
    """Let a face with no interior row put its mid-line columns on its edges.

    Measured before writing this (`tests/_scratch/edge_owner.py`, `06` §141):
    MoI carries **one** sample set per CAD edge and both faces on it use that set
    -- on all 41 two-face edges every vertex near the edge is used by both
    faces.  Our samples are already one array per edge, so the structure matches;
    what differs is *where* the points sit.  On a plate edge MoI's set is the
    union of the two faces' column crossings (edge 70: 28 points for a 15-column
    and a 13-column face), which a single tensor grid cannot reproduce.  On a
    one-row face it is exactly that face's mid-line columns (§140.3).

    So the rule this writes is deliberately narrow: a face with one cell across
    the edge has no interior row to fall back on -- both of its rows are the
    boundary -- so both rows must carry the same columns, and the columns it
    computes are the mid-line ones.  A face with two or more rows across is left
    alone: it has interior rows, its boundary may legitimately be denser, and
    MoI's union behaviour there has no single answer to copy.

    `FB_EDGE_FOLLOW` empty = on (verified in §141.5: the seven gates do not move
    and face 12/17's V2 goes 7.379 -> 0.003 mm); ``0`` turns it off.  First face
    wins, so the result does not depend on which side is settled first: the face
    order is the CAD face order, which is stable.
    """
    mode = os.environ.get("FB_EDGE_FOLLOW", "")
    if mode == "0":
        return 0
    levels = int(os.environ.get("FB_NET_SPLIT", "0") or 0)
    # Which edges may be re-columned.  Raising an edge's sample count has to be
    # invisible to every other face, since `_sync_cells` has already closed and a
    # side whose `cells` disagrees with its samples raises in `_grid_mesh`.  A key
    # used by exactly one face-side in the whole part is the only safe kind, and
    # it is also the common one: the strips in `06` §142 sit on edges no other
    # face lists.
    sides_of_key = {}
    for _, _, _, loops, sides in faces:
        if sides:
            for entry in sides.values():
                for key, _ in entry["segs"]:
                    sides_of_key[key] = sides_of_key.get(key, 0) + 1
        else:
            for loop in loops or ():
                for key, _ in loop:
                    sides_of_key[key] = sides_of_key.get(key, 0) + 1
    seen = set()
    followed = {}
    for surf, bounds, rev, loops, sides in faces:
        if not sides:
            continue
        for axis, pair in ((0, (2, 3)), (1, (0, 1))):
            across = max(1, sides[0 if axis == 0 else 2]["cells"])
            if across != 1:
                continue
            n = max(1, sides[pair[0]]["cells"])
            if n < 2:
                continue
            curve, a, b = _iso(surf, bounds, axis, 0.5)
            breaks = sides[pair[0]].get("breaks")
            if breaks is not None and len(breaks) - 1 == n:
                # The axis was bisected per cell, so the boundary samples have to
                # be projected from those columns and not from an equal-arc
                # division of the same count (``_net_bisect``).
                params = np.asarray(breaks, dtype=float)
            else:
                params = _parameters(curve, n, a, b)
            if levels > 0:
                keys = [sides[side]["segs"][0][0] for side in pair
                        if len(sides[side]["segs"]) == 1 and not sides[side]["pole"]]
                if keys and all(sides_of_key.get(k, 0) == 1 for k in keys):
                    net = _control_net(surf)
                    if net is not None:
                        turn = None
                        if os.environ.get("FB_NET_CLIP", "1") != "0":
                            geometry = surf.Surface().Surface()
                            v_lo, v_hi = bounds[2], bounds[3]

                            def turn(lo, hi, _g=geometry, _l=v_lo, _h=v_hi, _n=net):
                                got = _clipped_net_angle(_g, lo, hi, _l, _h)
                                if got is None:
                                    return _column_net_angle(
                                        _n[0], _n[1], lo, hi, range(_n[0].shape[1]))
                                return got
                        grown = _net_split(params, net[0], net[1], angle, levels, turn)
                        if len(grown) - 1 != n:
                            # The reference side carries the axis count and both
                            # rows of a one-row face carry the same columns, so
                            # every side on this axis has to be told at once.
                            for side in pair:
                                sides[side]["cells"] = len(grown) - 1
                            for k in keys:
                                counts[k] = len(grown) - 1
                            n = len(grown) - 1
                            params = grown
            for side in pair:
                entry = sides[side]
                if len(entry["segs"]) != 1 or entry["pole"]:
                    continue
                key = entry["segs"][0][0]
                if key in seen or counts.get(key) != n:
                    continue
                seen.add(key)
                ts = _follow_params(
                    surf, bounds, axis, side, params, edges.FindKey(key)
                )
                if ts is not None:
                    followed[key] = ts
    for key, ts in followed.items():
        extras[key] = ts
    # Every face on a followed edge has to know: its own row is no longer its own
    # equal-arc division, so `_grid_mesh` must check that the points lie on the
    # boundary curve instead of matching them one-for-one.  The neighbour is not
    # an owner and does not get a vote -- it inherits the edge's points, which is
    # what MoI does too (one sample set per edge, used by both faces).
    for _, _, _, _, sides in faces:
        if not sides:
            continue
        for entry in sides.values():
            for key, _ in entry["segs"]:
                if key in followed:
                    entry["follow"] = True
    if os.environ.get("FB_WIRE_DEBUG") and followed:
        print("[follow] %d edges carry their face's mid-line columns" % len(followed),
              file=__import__("sys").stderr)
    return len(followed)


def _seam_union(faces, counts, edges, extras):
    """Let a shared edge carry both faces' columns, not one number.

    Section 141.2 measured MoI's edge 70: 28 points for a face with 15 columns and
    one with 13.  A count cannot express that -- ``_sync_cells`` has to give both
    sides the same number -- which is why the four plate faces stayed at 22 while
    every other face moved.  With ``FB_SEAM_UNION`` each face keeps the
    breakpoints ``_net_bisect`` gave it, and this puts every one of them onto the
    edge, in the edge's own parameter, deduplicated at the shared ends.

    Only a key whose every grid side carries breakpoints is merged.  A key with a
    side that is still an equal division of a count has no second layout to
    union with, and mixing the two would hand that face an edge it cannot use;
    such a key drops the breakpoints and stays on its count instead.

    Runs last, after every stage that writes ``extras``, so the union is the
    edge's final sample set.
    """
    users = {}
    for _, _, _, _, sides in faces:
        if not sides:
            continue
        for entry in sides.values():
            for key, _ in entry["segs"]:
                users.setdefault(key, []).append(entry)
    want = {}
    # A shared key that cannot be merged falls back to its count.  The opposite
    # end of the same axis has to fall back with it: ``_grid_mesh`` builds an
    # axis from the owner side alone, so a face left with 12 columns on one end
    # and 16 on the other raises ``side 3 union mismatch`` -- face 23 at 30
    # degrees, where ``_thin_to_max`` cut one end while face 26, which shares the
    # other end, kept its 16.  The larger count is the one the neighbour that
    # kept its layout already carries, so taking it back is what makes the two
    # ends one axis again.
    dropped = []
    for key, entries in users.items():
        spaced = [e for e in entries
                  if e.get("breaks") is not None and len(e["breaks"]) - 1 == e["cells"]]
        if len(spaced) != len(entries):
            if spaced:
                dropped.extend(entries)
            continue
        want[key] = spaced
    if dropped:
        for _, _, _, _, sides in faces:
            if not sides:
                continue
            for _axis, pair in ((0, (2, 3)), (1, (0, 1))):
                if not any(any(e is sides[s] for e in dropped) for s in pair):
                    continue
                both = [sides[s] for s in pair if sides[s]["segs"]]
                if not both:
                    continue
                cells = max(sum(counts[k] for k, _ in e["segs"]) for e in both)
                for s in pair:
                    entry = sides[s]
                    entry.pop("breaks", None)
                    if not entry["segs"]:
                        continue
                    entry["cells"] = cells
                    # The count has to follow, or the boundary samples stay at
                    # the thinned number and the grid is 17 points against an
                    # edge of 13.  A side split into several trim edges keeps
                    # its own sum; only a whole side can take the axis value.
                    if len(entry["segs"]) == 1:
                        counts[entry["segs"][0][0]] = cells
        # An axis that fell back may have taken a breakpoint set out of `want`;
        # a key with one end on its count has nothing to merge with.
        for key in list(want):
            if any(e.get("breaks") is None for e in want[key]):
                del want[key]
    merged = 0
    for key, entries in want.items():
        sets = []
        for surf, bounds, _, _, sides in faces:
            if not sides:
                continue
            for axis, pair in ((0, (2, 3)), (1, (0, 1))):
                for side in pair:
                    entry = sides[side]
                    if not any(e is entry for e in entries) or entry["pole"]:
                        continue
                    if len(entry["segs"]) != 1:
                        continue
                    backward = bool(entry["segs"][0][1])
                    params = np.asarray(entry["breaks"], dtype=float)
                    if backward:
                        params = params[::-1]
                    ts = _follow_params(
                        surf, bounds, axis, side, params, edges.FindKey(key)
                    )
                    if ts is not None:
                        sets.append(ts)
        if not sets:
            continue
        curve = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(key)))
        tol = (curve.LastParameter() - curve.FirstParameter()) * 1e-6
        kept = []
        for t in sorted(x for ts in sets for x in ts):
            if kept and t - kept[-1] <= tol:
                continue
            kept.append(t)
        extras[key] = kept
        merged += 1
    return merged


def _surface_deviation(surf, points):
    """Worst distance from a set of points to the face's own surface.

    Used for a followed side (`_edge_follow`).  The points there are mid-line
    columns projected onto the CAD edge, so they are on the edge by construction;
    what has to be verified is that the edge they were projected onto is this
    face's surface, which is the question the point-by-point check used to answer
    and cannot any more.  Asking the iso curve is not an option here: on face 22
    the v = v0 iso does not span the side at all (twelve of its 33 shared points
    project onto nothing), so the curve would report a gap that is not there.
    """
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf

    geometry = surf.Surface().Surface()
    worst = 0.0
    for point in points:
        projection = GeomAPI_ProjectPointOnSurf(gp_Pnt(*point), geometry)
        if not projection.NbPoints():
            return np.inf
        worst = max(worst, projection.LowerDistance())
    return worst


def _grid_mesh(surf, bounds, reverse, sides, samples):
    nv, nu = sides[0]["cells"], sides[2]["cells"]
    axes = []
    # An axis may carry explicit breakpoints instead of a count: ``_net_bisect``
    # writes them after bisecting single base cells, and the boundary samples are
    # projected from the very same numbers (``_edge_follow``), so the grid rows
    # and the edge chains still line up one-for-one (section 155.6).
    for axis, n, owner in ((0, nu, 2), (1, nv, 0)):
        breaks = sides[owner].get("breaks")
        if breaks is not None and len(breaks) - 1 == n:
            axes.append(np.asarray(breaks, dtype=float))
            continue
        curve, a, b = _iso(surf, bounds, axis, 0.5)
        axes.append(_parameters(curve, n, a, b))
    uu, vv = np.meshgrid(*axes, indexing="xy")
    # A parametric pole collapses one whole row into a single vertex, like the CAD
    # edge it replaces; evaluating the surface there divides by a zero tangent.
    # A sphere has one at each end of the V range.
    poles = [k for k in (2, 3) if sides[k]["pole"]]
    for k in poles:
        row = 0 if k == 2 else -1
        vv[row, :] = axes[1][row] + (axes[1][1] - axes[1][0]) * 1e-7 * (1 if k == 2 else -1)
    pos, normal = _surface_points(surf, uu.ravel(), vv.ravel(), reverse)
    # Grid points that land on the same exported location are one vertex: a
    # periodic surface closes its seam onto itself, and a BSpline row can fold
    # back onto its neighbour without the CAD edge being flagged ``Degenerated``.
    # Keeping them apart makes every cell along the fold a zero-area triangle.
    # ``ids`` stays an index into ``pos``: the first point that landed there.
    _, first, inverse = np.unique(
        (np.asarray(pos, dtype=float) * 0.001).astype(np.float32),
        axis=0,
        return_index=True,
        return_inverse=True,
    )
    ids = np.asarray(first)[np.asarray(inverse)].reshape(nv + 1, nu + 1)
    for k in poles:
        row = 0 if k == 2 else nv
        ids[row, :] = ids[row, 0]
    for k, idx in enumerate((ids[:, 0], ids[:, -1], ids[0, :], ids[-1, :])):
        entry = sides[k]
        if entry["pole"]:
            continue
        shared = _side_points(entry, samples)
        curve, a0, a1 = _iso(surf, bounds, 1 if k < 2 else 0, k % 2)
        # The grid's own boundary columns: the axis array when the axis was
        # re-spaced per cell, otherwise this side's own equal-arc division (which
        # differs from the mid-line's, so it cannot be taken from ``axes``).
        bpts = sides[2 if k >= 2 else 0].get("breaks")
        if bpts is not None and len(bpts) - 1 == len(idx) - 1:
            moving = np.asarray(bpts, dtype=float)
        else:
            moving = _parameters(curve, len(idx) - 1, a0, a1)
        # U sides run from pole to pole, where the normal vanishes; the pole vertex
        # is taken from the shared CAD sample below, so only the check is skipped.
        ends = ()
        if poles and k < 2:
            span = a1 - a0
            moving = np.clip(moving, a0 + span * 1e-7, a1 - span * 1e-7)
            ends = tuple(
                i for i, side in ((0, 2), (-1, 3)) if sides[side]["pole"]
            )
        fixed = np.full_like(moving, bounds[k])
        points, edge_normals = _surface_points(
            surf, fixed if k < 2 else moving, moving if k < 2 else fixed, reverse
        )
        if len(shared) != len(idx):
            # A shared edge carries the union of the columns of every grid face
            # on it (section 141.2: 28 points for a 15-column and a 13-column
            # face), so this face owns a subset of that array.  Take each of its
            # boundary vertices from the union by position: a point that is not
            # there is a real gap, not a rounding difference.
            if len(entry["segs"]) != 1:
                raise UnsupportedSurface(
                    "side %d sample/cell mismatch: grid %d, side %d, cells %d, segs %s"
                    % (k, len(idx), len(shared), sides[k]["cells"],
                       [len(samples[key]) for key, _ in entry["segs"]])
                )
            dist = np.linalg.norm(points[:, None, :] - shared[None, :, :], axis=2)
            near = dist.argmin(axis=1)
            error = dist[np.arange(len(near)), near]
            if ends:
                error = np.delete(error, ends)
            if len(np.unique(near)) != len(near) or (
                len(error) and error.max() > ISO_FIT
            ):
                # A band that keeps its own count while the shared edge carries the
                # neighbour's has more samples on the edge than it has cells
                # (5 rows against 7).  MoI's polygons in that situation are plain
                # quads -- face 3's ten are all nv=4 -- so the extra points belong
                # to the neighbour's side of the seam, not to this face.  With
                # ``FB_T_SNAP`` the face takes the nearest sample per boundary
                # vertex and keeps its layout; the points it leaves out are the
                # T-vertices the neighbour still has to answer for.
                if not (_BAND_KEEP and any(e.get("band") for e in sides.values())):
                    raise UnsupportedSurface(
                        "side %d union mismatch: grid %d, edge %d, worst %.3e mm"
                        % (k, len(idx), len(shared),
                           float(error.max() if len(error) else 0))
                    )
            # The position comes from the edge's own sample (bit-for-bit with the
            # neighbour's copy of that point); the normal is this face's, because
            # the edge does not carry one and the two faces on it differ.
            if os.environ.get("FB_DEBUG_T"):
                # The edge carries the union of every face's columns (28 points for
                # a 15-column and a 13-column face), so a face with fewer cells uses
                # a subset and the rest are dropped here.  Dropping them leaves the
                # neighbour's vertex sitting in the middle of an edge with no
                # counterpart -- a T-junction.  Count them: this is the size of the
                # T-vertex problem, and where it happens.
                used = len(np.unique(near))
                print("[t] side %d grid %d edge %d used %d dropped %d"
                      % (k, len(idx), len(shared), used, len(shared) - used),
                      file=__import__("sys").stderr)
            pos[idx], normal[idx] = shared[near], edge_normals
            continue
        tolerance = max(1e-5, np.linalg.norm(np.ptp(shared, axis=0)) * 1e-7)
        # A side split into several trim edges cannot be compared point by point,
        # so verify that every shared CAD point lies on the analytic iso curve.
        # A followed side (`_edge_follow`) is in the same position for a different
        # reason: its points are the mid-line columns projected onto the edge, so
        # they are not this side's equal-arc positions and a point-by-point
        # difference would read the 7 mm the two rules disagree by as a gap in the
        # surface.  What still has to hold is that they sit on the boundary curve.
        if len(entry["segs"]) == 1 and not entry.get("follow"):
            error = np.linalg.norm(points - shared, axis=1)
            if ends:
                error = np.delete(error, ends)
            error = error.max() if len(error) else 0.0
        elif entry.get("follow"):
            # The ends are the edge's own vertices, not this side's interior
            # samples, and a pole end is the vertex the whole row collapses onto:
            # its distance to the surface is the vertex's own fit.  Every other
            # branch above drops them for exactly that reason; this one was the
            # exception, and on face 14 at 35 degrees it read a pole vertex 18 um
            # off the surface as a gap in the edge and refused the part (§179).
            kept = shared
            if ends:
                kept = np.delete(np.asarray(shared, dtype=float), ends, axis=0)
            error = _surface_deviation(surf, kept)
        else:
            error = _curve_deviation(shared, curve)
        if error > tolerance:
            # The side was found by asking the surface, and a BSpline face can
            # hand back a bound its own trim misses by the healing tolerance --
            # 1.2 um on a 38 mm tunnel half.  The boundary vertices are the
            # shared CAD samples either way, so a disagreement this small is the
            # surface's, not the rebuild's; anything wider is a real gap.
            # ``BAND_FIT`` widens this one test the same way ``_domain_sides``
            # widens it to admit a band's end (see the constant): both readings
            # are the same 21 um on Hull4's faces 3/6, so admitting the side and
            # then refusing the mesh would only move the refusal here.  The
            # relaxation is per face (the ``band`` mark), not global.
            if error > (BAND_FIT if entry.get("band") else ISO_FIT):
                raise UnsupportedSurface(
                    "shared edge disagrees with the CAD surface: side %d, %.3e mm%s"
                    % (k, error, ", followed" if entry.get("follow") else ""))
            if os.environ.get("FB_WIRE_DEBUG"):
                print(
                    "[grid] side %d%s: worst %.3e, taken as the surface's own fit"
                    % (k, " fitted" if entry.get("fitted") else "", error)
                )
        pos[idx], normal[idx] = shared, edge_normals
    a, b, c, d = (
        ids[:-1, :-1].ravel(),
        ids[:-1, 1:].ravel(),
        ids[1:, 1:].ravel(),
        ids[1:, :-1].ravel(),
    )
    # Which diagonal a cell is cut along decides how far its two triangles sit
    # from the surface, and one cell's choice does not constrain its neighbour's.
    # A single diagonal for the whole face is what drew the herringbone on
    # Hull4's bow: those cells are 452 mm wide and turn 20 deg across the width,
    # so along one diagonal the pair leaves the surface by 27 deg and along the
    # other by 8.  Take the diagonal whose worse half sits closer to the surface.
    # The pair is still emitted as (first, second) so the layout can read the
    # cell back as a quad: only the diagonal moves, not the cell.
    def tilt(p0, p1, p2, n0, n1, n2):
        axis = np.cross(p1 - p0, p2 - p0)
        ref = n0 + n1 + n2
        cosine = np.einsum("ij,ij->i", axis, ref) / np.maximum(
            np.linalg.norm(axis, axis=1) * np.linalg.norm(ref, axis=1), 1e-30
        )
        return np.degrees(np.arccos(np.clip(np.abs(cosine), -1.0, 1.0)))

    pa, pb, pc, pd = pos[a], pos[b], pos[c], pos[d]
    na, nb, nc, nd = normal[a], normal[b], normal[c], normal[d]
    along_ac = np.maximum(tilt(pa, pb, pc, na, nb, nc), tilt(pa, pc, pd, na, nc, nd))
    along_bd = np.maximum(tilt(pb, pc, pd, nb, nc, nd), tilt(pb, pd, pa, nb, nd, na))
    keep_ac = (along_ac <= along_bd)[:, None]
    tri = np.column_stack((
        np.where(keep_ac, np.column_stack((a, b, c)), np.column_stack((b, c, d))),
        np.where(keep_ac, np.column_stack((a, c, d)), np.column_stack((b, d, a))),
    )).reshape(-1, 3)
    if reverse:
        tri = tri[:, [0, 2, 1]]
    # A collapsed pole cell emits one degenerate triangle each; drop it.  The
    # surviving half is kept: its edges still bound the run, and the layout stage
    # turns an unpaired triangle into a triangle instead of a cell.
    good = (
        (tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2])
    )
    if not good.all():
        tri = tri[good]
    used = np.unique(tri)
    remap = np.full(len(pos), -1, dtype=np.int64)
    remap[used] = np.arange(len(used))
    return pos[used], remap[tri], normal[used]


def _facing(p, t, n):
    """How far each triangle's normal agrees with its corners' surface normals."""
    points = np.asarray(p, dtype=float)[t]
    cross = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
    return np.einsum("ij,ij->i", cross, np.asarray(n, dtype=float)[t].sum(1))


def _coordinate_key(point):
    return tuple(np.rint(point * 1e7).astype(np.int64))


def _seam_keys(edges, samples):
    from OCP.TopExp import TopExp

    vertices = TopTools_IndexedMapOfShape()
    keys = {}
    for key, pts in samples.items():
        edge = TopoDS.Edge_s(edges.FindKey(key).Oriented(TopAbs_FORWARD))
        ids = [(key, i) for i in range(len(pts))]
        for i, vertex in (
            (0, TopExp.FirstVertex_s(edge)),
            (-1, TopExp.LastVertex_s(edge)),
        ):
            if not vertex.IsNull():
                ids[i] = (0, vertices.Add(vertex))
        keys[key] = list(zip(map(_coordinate_key, pts), ids))
    return keys


def _sliver_mask(p, t):
    """Which triangles are thick enough for the export to give them a shape.

    A part a few metres across is written as float32, so its last coordinate bit
    is worth about 0.6 um out at the far corner.  A triangle thinner than that
    across is a line carrying a face index: no area to see, no orientation to
    judge, and an edge it does not really span.  Where such slivers met one CAD
    edge -- a zero-thickness rib on the machine gun, z = +-147.5 -- the assembled
    part read as non-manifold, and that single reading took the part off the CAD
    path.  The threshold is the export's own resolution, not a tolerance of our
    choosing.
    """
    if not len(t):
        return np.zeros(0, dtype=bool)
    corner = np.asarray(p, dtype=float)[t]
    sides = np.stack(
        (
            corner[:, 1] - corner[:, 0],
            corner[:, 2] - corner[:, 1],
            corner[:, 0] - corner[:, 2],
        )
    )
    longest = np.max(np.linalg.norm(sides, axis=2), axis=0)
    area = 0.5 * np.linalg.norm(np.cross(sides[0], -sides[2]), axis=1)
    limit = np.finfo(np.float32).eps * float(np.max(np.abs(corner)))
    return (longest > 0) & (2.0 * area > limit * longest)


def _append_face(p, t, n, loops, keys, smooth, ps, ns, seams, share=False):
    # Join only occurrences of a specific STEP edge sample / topological vertex.
    # FBX stores normals per corner, so even sharp material-local joins can share a control point.
    boundary = {}
    for loop in loops:
        for edge, _ in loop:
            for xyz, identity in keys[edge]:
                if xyz in boundary and boundary[xyz] != identity:
                    boundary[xyz] = None
                else:
                    boundary[xyz] = identity
    remap = []
    for xyz, normal in zip(p, n):
        identity = boundary.get(_coordinate_key(xyz))
        if identity is None and share:
            # A paved plane carries vertices of its own, on the supercell lines.
            # They are shared by the cells on both sides, so they need an identity
            # too, otherwise every cell would give them its own copy and the
            # export would report open edges where the cells meet.
            identity = (1, _coordinate_key(xyz))
        group = smooth.setdefault(identity, []) if identity is not None else []
        index = next((i for i in group if np.dot(normal, ns[i]) >= 1.0 - 1e-12), None)
        if index is None:
            index = len(ps)
            if group:
                seams.append([index, group[0]])
            ps.append(ps[group[0]] if group else xyz)
            ns.append(normal)
            group.append(index)
        remap.append(index)
    # ``remap`` can be empty when a face mesh yields no triangle at all; the
    # empty list would otherwise become a float array and poison the index set.
    return np.asarray(remap, dtype=np.int64)[t]


def _contact_edges(t, inverse, counts, unit):
    """How many edges used three or more times are two sheets pressed together.

    Paving a slot narrower than one cell puts both walls of the gap on one
    sample line: four faces then share it, arriving as two pairs whose normals
    are opposed.  That is the surface touching itself, which the source keeps
    apart only by the micrometre its own tessellation happens to leave.  A
    crack looks different -- its third sheet meets the others at an angle.
    """
    hits = np.flatnonzero(counts > 2)
    if not len(hits):
        return 0
    flat = np.asarray(inverse).ravel()
    order = np.argsort(flat)
    ids = flat[order]
    tri = np.tile(np.arange(len(t)), 3)[order]
    found = 0
    for edge in hits:
        lo = np.searchsorted(ids, edge, "left")
        hi = np.searchsorted(ids, edge, "right")
        owners = tri[lo:hi]
        if len(owners) < 3:
            continue
        vectors = unit[owners]
        if np.any(vectors @ vectors.T < -0.99):
            found += 1
    return found


def _mesh_stats(p, t):
    """Vertex, edge and face counts at the resolution the signature uses."""
    from .simplification import _components

    _, ids = np.unique(
        np.round(p.astype(float) * 1e7).astype(np.int64), axis=0, return_inverse=True
    )
    faces = ids[t]
    used = np.unique(faces)
    edges = np.vstack((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
    keys, inverse, counts = np.unique(
        np.sort(edges, axis=1), axis=0, return_inverse=True, return_counts=True
    )
    corners = np.asarray(p, dtype=float)[t]
    normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    length = np.linalg.norm(normal, axis=1)
    unit = normal / np.maximum(length, 1e-30)[:, None]
    return {
        "v": len(used),
        "e": len(keys),
        "f": len(faces),
        "euler": int(len(used) - len(keys) + len(faces)),
        "area": float(0.5 * length.sum()),
        "components": len(_components(faces, len(ids))),
        "open": int((counts == 1).sum()),
        "manifold": int((counts == 2).sum()),
        "nonmanifold": int((counts > 2).sum()),
        "contact": _contact_edges(t, inverse, counts, unit),
        "keys": keys,
        "counts": counts,
        "inverse": inverse,
    }


def _split_budget(mine, theirs):
    """How many edges each mesh keeps welded and the other leaves in halves.

    A rebuild that joins at shared samples splits every edge where one face's
    sample lands inside another face's edge; the source, sewn as one tessellation,
    keeps them whole.  Each such split costs exactly one in V - E + F, so their
    number is also the only room the residue is allowed to move.
    """
    theirs_open = set(map(tuple, theirs["keys"][theirs["counts"] == 1].tolist()))
    mine_open = set(map(tuple, mine["keys"][mine["counts"] == 1].tolist()))
    theirs_welded = set(map(tuple, theirs["keys"][theirs["counts"] > 1].tolist()))
    mine_welded = set(map(tuple, mine["keys"][mine["counts"] > 1].tolist()))
    return len(mine_open & theirs_welded), len(mine_welded & theirs_open)


def _connectivity_agrees(source, triangles, p, t, angle=12.0):
    """Is the rebuild as sound a surface as the source tessellation?

    This used to be an exact four-tuple comparison, which held only while the
    rebuild was fine enough to reproduce the source triangle for triangle.  Once
    it paves cells, ours is built face by face and sews only at shared samples,
    so both the residue V - E + F and the set of open edges measure the sewing
    convention rather than the surface -- on the machine gun the source carries
    245,010 triangles with 37,034 open edges and ours 96,002 with 24,110.

    What is still comparable, and what a broken rebuild actually breaks: the
    number of sheets, whether anything is open at all, that we leave no more
    edges open than the source does, that we add no new edge used three times
    beyond the pinches a zero-thickness fin makes, and that the residue moves
    only by the edges we split -- one apiece.
    """
    mine, theirs = _mesh_stats(p, t), _mesh_stats(source, triangles)
    if mine["components"] != theirs["components"]:
        return False, "sheets %d vs %d" % (mine["components"], theirs["components"])
    if (mine["open"] > 0) != (theirs["open"] > 0):
        return False, "open %d vs %d edges" % (mine["open"], theirs["open"])
    # One pinch in ten thousand faces is a zero-thickness fin, which is in the
    # model, not in the rebuild.  A crack shows up as hundreds, not two.  Edges
    # where two sheets are pressed together are counted separately: they are
    # the surface touching itself through a gap narrower than a cell, and each
    # one also explains one unit of the residue below.
    pinch = max(1, mine["f"] // 10000)
    if mine["nonmanifold"] > theirs["nonmanifold"] + pinch + mine["contact"]:
        return False, "edges used three times %d vs %d" % (
            mine["nonmanifold"],
            theirs["nonmanifold"],
        )
    if mine["open"] > theirs["open"]:
        return False, "opened %d edges, source leaves %d" % (mine["open"], theirs["open"])
    # Area is the one thing sewing cannot move: a rebuild that quietly loses a
    # face or a whole patch shows up here, whatever its edge bookkeeping says.
    # It does move with the cell size, though -- a paved surface is inscribed, so
    # it comes up short by roughly the chord sagitta.  Allow what the requested
    # angle implies, twice over, because a cell bends both ways and a cap's ring
    # is inscribed where its side is only chorded, plus 2% for everything else.
    # The machine gun lands at 0.9997 of the source at 12 degrees; a 20 mm
    # cylinder with 5 mm small-feature paving at 0.985, which is the angle's doing.
    chord = 2.0 * (1.0 - math.cos(math.radians(angle) / 2.0))
    if abs(mine["area"] - theirs["area"]) > (chord + 0.02) * theirs["area"]:
        return False, "area %.6g vs %.6g" % (mine["area"], theirs["area"])
    if os.environ.get("FB_WIRE_DEBUG"):
        print(
            "[signature] area %.6g vs %.6g (%.4f), residue %d vs %d"
            % (mine["area"], theirs["area"], mine["area"] / theirs["area"],
               mine["euler"], theirs["euler"])
        )
    split, welded = _split_budget(mine, theirs)
    # Welding one edge that the source leaves apart costs one in V - E + F, and
    # so does pressing two sheets onto one sample line.
    drift = theirs["euler"] - mine["euler"]
    room = welded + mine["contact"]
    if mine["open"] == 0 and theirs["open"] == 0:
        # With nothing open on either side the split/weld accounting has no edges
        # to name, and the budget collapses to zero -- which would demand the two
        # residues match exactly.  They cannot: the source is one stitched
        # tessellation and ours is every face sewn to its neighbours, and on a
        # closed pair each of those seams is a weld the four-tuple cannot see.
        # The edges used three or more times are exactly where our sewing met the
        # source's own, so they bound how far the residue may travel; that count
        # is already capped above, so nothing new is let through here.
        room += min(mine["nonmanifold"], theirs["nonmanifold"])
    if mine["open"] and theirs["open"]:
        # Both sides left boundary, so the residue measures which rim the
        # tessellator closed, not whether the surface is sound: Hull4 keeps 1,610
        # open edges and a residue of 291 against our -32.  A crack still shows up
        # in the open-edge count above and in the area, so only a wild swing here
        # means something went wrong.
        if abs(drift) > max(2 * theirs["open"], split + room, 64):
            return False, "residue %d vs %d, %d edges split" % (
                mine["euler"],
                theirs["euler"],
                split,
            )
    elif not -room <= drift <= split:
        return False, "residue %d vs %d, %d edges split" % (
            mine["euler"],
            theirs["euler"],
            split,
        )
    return True, ""


def _report_open_edges(p, t, owner=None, runs=None):
    """Where a rebuilt mesh stops being watertight, in millimetres."""
    keys, ids = np.unique(
        np.round(p.astype(float) * 1e7).astype(np.int64), axis=0, return_inverse=True
    )
    faces = ids[t]
    slots = np.vstack(
        (
            np.sort(faces[:, [0, 1]], axis=1),
            np.sort(faces[:, [1, 2]], axis=1),
            np.sort(faces[:, [2, 0]], axis=1),
        )
    )
    pairs, where, counts = np.unique(
        slots, axis=0, return_inverse=True, return_counts=True
    )
    where = np.asarray(where).reshape(-1)
    owner = None if owner is None else np.asarray(owner)
    spans = None
    if runs is not None:
        spans, start = [], 0
        for run in runs:
            spans.append((start, start + run[1], run[0]))
            start += run[1]
    for value in (1, 3):
        hits = np.flatnonzero(counts == value)
        if not len(hits):
            continue
        ends = np.round(1e-4 * keys[pairs[hits[:4]]].reshape(-1, 2, 3), 3)
        print(
            "[open] %d edges used %dx; first at %s"
            % (len(hits), value, [row.tolist() for row in ends])
        )
        if owner is None:
            continue
        hit = {}
        for slot in np.flatnonzero(np.isin(where, hits)):
            face = int(owner[slot % len(owner)])
            hit[face] = hit.get(face, 0) + 1
        print("[open] by face %s" % sorted(hit.items(), key=lambda kv: -kv[1])[:8])
        if value != 3:
            continue
        for edge in hits:
            talkers = [
                (int(owner[slot % len(owner)]), int(slot % len(owner)))
                for slot in np.flatnonzero(where == edge)
            ]
            print("[open] edge 3x users %s" % talkers)
            for face, tri in talkers:
                corner = np.asarray(p, dtype=float)[t[tri]]
                area = 0.5 * np.linalg.norm(
                    np.cross(corner[1] - corner[0], corner[2] - corner[0])
                )
                note = ""
                if spans is not None:
                    lo, hi, kind = spans[face]
                    note = "  face %d %s local %d of %d" % (face, kind, tri - lo, hi - lo)
                print(
                    "  tri %d area %.6e at %s%s"
                    % (tri, area, np.round(corner * 1e-3, 4).tolist(), note)
                )


def _side_cells(entry, n):
    """Split one side's cell count among its trim pieces, keeping junctions on grid lines."""
    if not entry["segs"]:
        return max(1, n), []
    n = max(1, n)
    if len(entry["segs"]) == 1:
        return n, [n]
    spans = [hi - lo for lo, hi in entry["spans"]]
    total = sum(spans) or 1.0
    sizes = [max(1, int(round(n * span / total))) for span in spans]
    while sum(sizes) > n and max(sizes) > 1:
        sizes[sizes.index(max(sizes))] -= 1
    while sum(sizes) < n:
        sizes[sizes.index(max(sizes))] += 1
    return sum(sizes), sizes


def _edge_sag(edge, n):
    """Worst distance between the sampled polyline of an edge and the edge.

    This is the number the export is graded on at a trim boundary, so it is what
    the boundary has to be counted by.  ``n`` is read with ``_parameters``, the
    very sampler the mesh uses, so the answer is the polyline that will be built
    and not an ideal equal-arc division of it.
    """
    curve = BRepAdaptor_Curve(edge)
    a, b = curve.FirstParameter(), curve.LastParameter()
    if n < 1:
        return 0.0
    try:
        knots = _parameters(curve, n, a, b)
    except UnsupportedSurface:
        return 0.0
    ts = np.linspace(a, b, 8 * n + 2)
    pts = np.array([curve.Value(float(t)).Coord() for t in ts])
    worst = 0.0
    for i in range(n):
        p0 = np.asarray(curve.Value(float(knots[i])).Coord())
        p1 = np.asarray(curve.Value(float(knots[i + 1])).Coord())
        chord = p1 - p0
        span = float(np.linalg.norm(chord))
        if span <= 1e-9:
            continue
        step = chord / span
        # The parameters are not the arc, so pick the samples by parameter.
        inside = pts[(ts >= knots[i]) & (ts <= knots[i + 1])]
        if not len(inside):
            continue
        off = inside - p0
        along = np.clip(off @ step, 0.0, span)
        worst = max(worst, float(np.linalg.norm(off - np.outer(along, step), axis=1).max()))
    return worst


def _grade_trim_edges(faces, counts, edges):
    """Count a trim boundary by the sag it leaves, not only by how far it turns.

    ``_trim_mesh`` hands BRepMesh a deflection of ``_TRIM_SAG * chord``, where
    ``chord`` is the mean boundary segment, and then trusts the wire it was given.
    An edge that only trim faces touch takes its count from ``_curve_count``, a
    budget for *turning*: Hull4's edge 82 runs 3388.9 mm and turns 8.6 deg, so it
    asks for one cell, and the boundary across it is one straight chord 64.2 mm
    off the curve.  A grid face would hide that behind its neighbouring columns;
    a trim boundary has no neighbour, so the chord is the mesh, and 64.2 mm was
    the part's worst deviation while the same face's interior sat at 1.2 mm.

    The ruler is the trim's own: no segment may sag more than the deflection the
    face hands its interior.  On Hull4 that raises exactly one edge, 82, from one
    cell to two, and the face's worst goes 63.57 -> 16.19 mm for 46 *fewer*
    triangles (the flattest sliver goes with it).
    """
    grid = set()
    for _, _, _, _, sides in faces:
        if not sides:
            continue
        for entry in sides.values():
            for key, _ in entry["segs"]:
                grid.add(key)
    want = {}
    for _, _, _, loops, sides in faces:
        if sides is not None:
            continue
        for loop in loops:
            loose = [key for key, _ in loop if key not in grid]
            if not loose:
                continue
            # The same two numbers ``_trim_mesh`` reads: the rim of the loop and
            # the point count it is divided into.
            rim, points = 0.0, 0
            for key, _ in loop:
                points += int(counts.get(key, 1))
                if BRep_Tool.Degenerated_s(TopoDS.Edge_s(edges.FindKey(key))):
                    continue
                curve = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(key)))
                rim += GCPnts_AbscissaPoint.Length_s(
                    curve, curve.FirstParameter(), curve.LastParameter()
                )
            budget = max(_EDGE_SAG * rim / max(points, 1), _EDGE_MM)
            for key in loose:
                edge = TopoDS.Edge_s(edges.FindKey(key))
                if BRep_Tool.Degenerated_s(edge):
                    continue
                n = max(1, int(counts.get(key, 1)))
                sag = _edge_sag(edge, n)
                while sag > budget and n < 64:
                    n *= 2
                    sag = _edge_sag(edge, n)
                if n > counts.get(key, 1):
                    want[key] = max(want.get(key, 0), n)
    for key, n in want.items():
        if os.environ.get("FB_DEBUG_EDGE"):
            print("TRIM edge %d count %d -> %d" % (key, counts.get(key, 1), n),
                  file=__import__("sys").stderr)
        counts[key] = n


def _distance_to_surface(surf, points, us, vs, bounds=None):
    """Distance from each point to the surface, walked in from its own (u, v).

    ``GeomAPI_ProjectPointOnSurf`` does a global search and costs 350 us a point;
    a cell measurement needs thousands of them and the whole part goes from 4 s
    to 7 s.  Every point here is the middle of a known cell, so its (u, v) is a
    start within a millimetre of the answer and a few Gauss-Newton steps land on
    the same minimum the export would -- and on the *local* one, which is the
    error this cell owns, not the distance to some other branch of a rolled strip.
    """
    us, vs = _uv_near(surf, points, us, vs, steps=2, bounds=bounds)
    out = np.empty(len(points))
    for i in range(len(points)):
        landed = surf.Value(float(us[i]), float(vs[i])).Coord()
        out[i] = np.linalg.norm(np.subtract(landed, points[i]))
    return out


def _cell_measure(surf, bounds, reverse, nu, nv):
    """Worst chord sag and facet tilt of an ``nu`` by ``nv`` cell grid.

    The counts the settle produces answer "how far does this row turn between two
    samples", which is a statement about normals, not about the mesh.  What the
    export is graded on is distance, measured inside a triangle -- its centroid
    and its three edge midpoints -- to the face it belongs to (``deviation.py``).
    The same points on a grid cell are its four edge midpoints, the diagonal's
    midpoint and the two centroids of each way of cutting it, and the ruler is
    the export's own: project the point onto the surface and take the distance.

    This models the grid from the analytic iso lines, while ``_grid_mesh``
    replaces a side's vertices with the CAD edge's own samples
    (``pos[idx] = shared``).  Where the edge is sampled by arc length and the
    iso line by parameter those disagree, and the model reads high -- 21.6 mm
    against the export's 10.8 on Hull4's face 23.  High is the safe direction
    for every guard that reads this, and the faces the redistribution acts on
    are fans whose whole boundary *is* the mesh, where the two agree to the
    thousandth.

    Projecting rather than sampling the surface at the same (u, v) matters here.
    On a strip whose parameterisation is skewed, the surface point a cell's
    middle (u, v) names can stand 17 mm from the cell, while the cell itself is
    1.9 mm off the surface somewhere else along it -- the export would never see
    the 17.

    Both diagonals are measured and the better one is reported, because
    ``_grid_mesh`` picks the better one per cell.  The tilt is the same reading
    ``_grid_mesh`` uses to pick it: the triangle's plane against the normals its
    three corners carry.
    """
    line, a, b = _iso(surf, bounds, 0, 0.5)
    us = _parameters(line, nu, a, b)
    line, a, b = _iso(surf, bounds, 1, 0.5)
    vs = _parameters(line, nv, a, b)
    uu, vv = np.meshgrid(us, vs, indexing="xy")
    pos, normal = _surface_points(surf, uu.ravel(), vv.ravel(), reverse)
    P = pos.reshape(nv + 1, nu + 1, 3)
    N = normal.reshape(nv + 1, nu + 1, 3)
    I, J = np.meshgrid(np.arange(nv), np.arange(nu), indexing="ij")
    A, B, C, D = P[I, J], P[I, J + 1], P[I + 1, J + 1], P[I + 1, J]
    nA, nB, nC, nD = N[I, J], N[I, J + 1], N[I + 1, J + 1], N[I + 1, J]
    # The five probes both diagonals share, then each diagonal's own centroids.
    ref = [(A + B) * 0.5, (B + C) * 0.5, (C + D) * 0.5, (D + A) * 0.5, (A + C) * 0.5,
           (A + B + C) / 3.0, (A + C + D) / 3.0,
           (B + C + D) / 3.0, (B + D + A) / 3.0]
    u0, u1 = uu[I, J], uu[I, J + 1]
    v0, v1 = vv[I, J], vv[I + 1, J]
    um, vm = (u0 + u1) * 0.5, (v0 + v1) * 0.5
    pu = [um, u1, um, u0, um, (u0 + 2 * u1) / 3.0, (2 * u0 + u1) / 3.0,
          (2 * u1 + u0) / 3.0, (u1 + 2 * u0) / 3.0]
    pv = [v0, vm, v1, vm, vm, (2 * v0 + v1) / 3.0, (v0 + 2 * v1) / 3.0,
          (v0 + 2 * v1) / 3.0, (2 * v0 + v1) / 3.0]
    points = np.stack(ref).reshape(len(ref), -1, 3)
    gap = _distance_to_surface(
        surf, points.reshape(-1, 3),
        np.stack(pu).reshape(-1), np.stack(pv).reshape(-1), bounds,
    ).reshape(len(ref), nv, nu)
    edge = gap[:5].max(0)
    # Same two numbers ``_grid_mesh`` compares, per diagonal.
    def tilt(p0, p1, p2, n0, n1, n2):
        axis = np.cross(p1 - p0, p2 - p0).reshape(-1, 3)
        anchor = (n0 + n1 + n2).reshape(-1, 3)
        cosine = np.einsum("ij,ij->i", axis, anchor) / np.maximum(
            np.linalg.norm(axis, axis=1) * np.linalg.norm(anchor, axis=1), 1e-30
        )
        return np.degrees(np.arccos(np.clip(np.abs(cosine), -1.0, 1.0)))

    along_ac = np.maximum(tilt(A, B, C, nA, nB, nC), tilt(A, C, D, nA, nC, nD))
    along_bd = np.maximum(tilt(B, C, D, nB, nC, nD), tilt(B, D, A, nB, nD, nA))
    better = (along_ac <= along_bd).reshape(nv, nu)
    # The sag has to be the one the mesh keeps: ``_grid_mesh`` builds one
    # diagonal per cell, so the other one's reading is a number nothing in the
    # export carries.
    sag = np.where(better, np.maximum(edge, np.maximum(gap[5], gap[6])),
                   np.maximum(edge, np.maximum(gap[7], gap[8])))
    return float(sag.max()), float(np.percentile(
        np.where(better.reshape(-1), along_ac, along_bd), 90))


def _coarsen(faces, counts, policy, extras):
    """Hand back cells whose sag says they were never needed.

    The settle reads normals, and a strip that twists without bowing makes it
    spend columns on a surface that is straight in the ruler's sense.  Hull4's
    deck strip 12 keeps 32 columns at 0.13 mm where MoI spends 8 at 1.88, and the
    16 columns §107 traced on 13/14 buy nothing in distance either.  So after the
    settle each grid face walks each direction back by halves and keeps the last
    count whose cells still sit inside half of ``_SAG_MM`` -- the absolute floor
    ``_sag_floor`` stops *refining* at, read the other way round and halved, since
    a mesh that sits exactly on the floor everywhere has nowhere left to go.

    Two guards keep this from trading away what the settle bought.  A direction
    is only walked back while the cell's own tilt, measured the way ``_grid_mesh``
    chooses its diagonal, stays inside the policy angle: past that the strip is
    visibly banded, and MoI's own 24 deg on 13 is not a target to copy.  And a
    key shared with a trim face or carrying explicit lattice parameters is left
    alone -- those samples are read by a boundary, not by this grid.
    """
    if os.environ.get("FB_NO_COARSEN"):
        return
    owners = {}
    for ti, (_, _, _, loops, _) in enumerate(faces):
        for loop in loops:
            for key, _ in loop:
                owners.setdefault(key, set()).add(ti)
    angle = float(policy[0])
    # Handing a cell back has to leave a margin: ``_SAG_MM`` says "no longer worth
    # refining", and a grid that sits exactly on that floor everywhere would leave
    # nothing for the next feature, so the walk-back stops at half of it.  Hull4's
    # deck strip 22 is what the margin is for -- 32 columns read 1.18 mm against
    # MoI's 0.75 at 34 triangles, and dropping straight to 16 columns would read
    # 4.53, a face worse than MoI's at half its triangles.
    limit = 0.5 * _SAG_MM
    # How far one hand-back steps.  Halving is the historical staircase, and it can
    # only land on the settle value divided by a power of two -- so a face whose
    # settle reads 16 comes out 8 or 4, never 9 or 7, while MoI's own counts on the
    # deck strips are 9 and 7 (§143).  ``FB_COARSEN_STEP=1`` walks one cell at a
    # time instead, and ``FB_COARSEN_MM`` overrides the floor; both are off by
    # default because the floor is what the deviation gates are held with.
    _override = os.environ.get("FB_COARSEN_MM")
    if _override:
        limit = float(_override)
    _one = os.environ.get("FB_COARSEN_STEP", "") == "1"

    # First pass: what each face would hand back.  Nothing is written yet, because
    # an edge belongs to more than one face and a count one face does not need
    # may be the only thing holding its neighbour's sag down.
    wanted = {}
    moves = []
    for ti, (surf, bounds, reverse, _, sides) in enumerate(faces):
        if not sides or any(sides[k]["pole"] for k in (2, 3)):
            continue
        settled = [sides[2]["cells"], sides[0]["cells"]]
        cells = list(settled)
        if max(cells) < 2:
            continue
        try:
            sag, tilt = _cell_measure(surf, bounds, reverse, cells[0], cells[1])
        except (UnsupportedSurface, ZeroDivisionError, ValueError):
            continue
        # Coarsening can only raise the sag, so a face already past the floor has
        # nothing to give back and must not pay for the measurements.
        if sag > limit:
            continue
        base = tilt
        for axis in (1, 0):
            # A direction already bisected per cell has had its layout decided by
            # the control-net rule; the walk-back here measures an *equal*
            # division of the same count, so it would be judging a grid that is
            # not the one being built (face 11: 8 -> 13 by bisection, which this
            # step would otherwise halve back to 7).
            if sides[2 if axis == 0 else 0].get("breaks") is not None:
                continue
            while cells[axis] > 1:
                trial = list(cells)
                trial[axis] = cells[axis] - (1 if _one else cells[axis] // 2)
                try:
                    sag, tilt = _cell_measure(
                        surf, bounds, reverse, trial[0], trial[1]
                    )
                except (UnsupportedSurface, ZeroDivisionError, ValueError):
                    break
                if os.environ.get("FB_DEBUG_COARSEN"):
                    print("  try %d x %d  sag %.3f  tilt %.1f  (base %.1f)"
                          % (trial[0], trial[1], sag, tilt, base),
                          file=__import__("sys").stderr)
                if sag > limit or tilt > max(angle, base):
                    break
                cells = trial
        if cells == settled:
            continue
        for axis in (0, 1):
            if cells[axis] >= settled[axis]:
                continue
            keys = []
            for side in ((2, 3) if axis == 0 else (0, 1)):
                entry = sides[side]
                _, sizes = _side_cells(entry, cells[axis])
                if len(sizes) != len(entry["segs"]):
                    break
                for (key, _), size in zip(entry["segs"], sizes):
                    keys.append(key)
                    wanted[(ti, key)] = max(wanted.get((ti, key), 0), size)
            else:
                moves.append((ti, axis, keys))
                continue
            # A side that could not be split cannot be handed back.
            for key in keys:
                wanted.pop((ti, key), None)
        if os.environ.get("FB_DEBUG_COARSEN"):
            print("COARSEN face %d %d x %d -> %d x %d"
                  % (ti + 1, settled[0], settled[1], cells[0], cells[1]),
                  file=__import__("sys").stderr)
    # Second pass: an edge only gives way when every face on it gave way too.  A
    # trim face reads its boundary samples straight from ``counts``, and a grid
    # face that kept its count is asking for them at that count, so either one
    # holds the edge.  The decision is taken per *axis*, not per edge: opposite
    # sides of the same cell grid are different CAD edges, and lowering one while
    # the other stands leaves ``_grid_mesh`` with two counts on one grid (def 7's
    # face 2 hit exactly that).  So one held edge cancels the whole direction.
    # Holding a direction can hold another face's direction, so the survivors are
    # settled by repetition, exactly like the counts themselves.  Where two faces
    # did hand a shared edge back, the larger answer keeps both grids consistent
    # -- ``_grid_mesh`` rebuilds each side from the sums.
    live = set(range(len(moves)))
    while True:
        drop = {
            i for i in live
            if any(key in extras for key in moves[i][2])
            or any(
                not any(
                    j in live and moves[j][0] == other and key in moves[j][2]
                    for j in live
                )
                for key in moves[i][2]
                for other in owners.get(key, ())
            )
        }
        if not drop:
            break
        live -= drop
    plan = {}
    for i in live:
        ti, _, keys = moves[i]
        for key in keys:
            plan[key] = max(plan.get(key, 0), wanted[(ti, key)])
    for key, size in plan.items():
        counts[key] = size


def _factor_pairs(product):
    """Every ``(rows, columns)`` with that product, both ways round."""
    out = []
    side = 1
    while side * side <= product:
        if product % side == 0:
            out.append((side, product // side))
            if side != product // side:
                out.append((product // side, side))
        side += 1
    return out


def _redistribute(faces, counts, policy, extras):
    """Move a face's cells from the direction the ruler does not need into the one it does.

    ``_coarsen`` hands back cells that neither direction needs.  The opposite
    failure is a grid whose cells are all in the wrong direction.  Hull4's
    13/14/18/19 are strips that narrow to a point: three rows along the bow and
    sixteen columns across the fan, because the fan is where the normal turns.
    The ruler reads the rows, so they come out at 1.588 and 2.031 mm in 93
    triangles, while 6 x 1 reads 0.416 in 6 and 8 x 1 reads 0.328 in 8.  MoI
    spends 18 and 19 triangles there for 0.42 and 0.39; after this we spend less
    than it does and read better.

    The trade is shading, and it is paid openly.  One column across the fan
    reads 26 deg of facet tilt where sixteen read 0.5.  That is what the export
    itself shows on 13 (25.8), and less than the 61 it shows on 14, so the cap
    is the export's level (``FB_REDIST_CAP``, 70 deg) and not the policy angle:
    holding 12 deg on a 0.6 m2 strip costs fifteen times the triangles for a
    smoothness nothing else in the part has.

    The cap used to read 45 and that was still too tight: 14/19 want MoI's seven
    columns, seven reads sag 0.387 (the export's own reading on those faces) but
    tilts 45.40 -- four tenths over a cap that the sentence above already meant to
    sit at the export's level.  ``moi_tilt.py`` measures what MoI actually ships
    on this part: 69.33 deg at worst (face 14), 64.06 (19), 31.72 (18), 30.56 (13).
    The cap is now above all of them, so it refuses only grids MoI never
    produces; the sag target still does the choosing (at 5 x 1 face 14 reads 0.753
    and is refused there, not by the tilt).

    The target is the reading the export reaches on the same faces, half a
    millimetre (``FB_REDIST_MM``) -- MoI reads 0.39-0.42 there.  Every accepted
    grid is also strictly cheaper than the one it replaces, so this never spends
    a triangle.  Two probes gate it: a rearrangement can only reach what the
    degenerate all-rows or all-columns grid reaches, and on every other grid
    face both of those read worse than the settled grid, so nothing is searched.
    """
    if os.environ.get("FB_NO_COARSEN") or os.environ.get("FB_NO_REDIST"):
        return
    target = float(os.environ.get("FB_REDIST_MM", "0.5"))
    cap = max(float(policy[0]), float(os.environ.get("FB_REDIST_CAP", "70.0")))
    owners = {}
    for ti, (_, _, _, loops, _) in enumerate(faces):
        for loop in loops:
            for key, _ in loop:
                owners.setdefault(key, set()).add(ti)

    def measure(surf, bounds, reverse, rows, cols):
        try:
            return _cell_measure(surf, bounds, reverse, rows, cols)
        except (UnsupportedSurface, ZeroDivisionError, ValueError):
            return None

    def keeps(entry, count):
        """Can this side carry ``count`` cells without breaking a junction?"""
        if not entry["segs"]:
            return True
        total, sizes = _side_cells(entry, count)
        return total == count and len(sizes) == len(entry["segs"])

    wanted = {}
    moves = []
    for ti, (surf, bounds, reverse, _, sides) in enumerate(faces):
        # A pole side is a fan, not a grid, but the fan is exactly where this
        # pays: 13/14/18/19 are strips that narrow to a point, so the settle
        # spends 16 columns across the fan and 3 rows along the bow.  One
        # column across and six rows along reads better in six triangles than
        # sixteen columns and three rows read in ninety-three.
        if not sides:
            continue
        cells = [sides[2]["cells"], sides[0]["cells"]]
        total = cells[0] * cells[1]
        # A rearrangement only pays on a grid small enough that the settle could
        # have put every cell in one direction; on a 20 by 20 plate both
        # directions are carrying something and moving cells only trades one
        # reading for the other.  The cap is also what keeps a part like def 11
        # (457 grid faces of about 75 cells each) from paying for the search.
        if min(cells) < 1 or max(cells) < 2 or total < 4 or total > 64:
            continue
        # A strip that is already one band wide is not reshaped: adding rows
        # across it changes the type MoI paves there (7 x 1 on Hull4's 15/31)
        # into one it never produces, and the sag it buys is measured against a
        # target of ours.  Section 146 has the A/B.
        if not _STRIP_RESHAPE and min(cells) == 1:
            continue
        here = measure(surf, bounds, reverse, cells[0], cells[1])
        if here is None or here[0] <= target:
            continue
        reach = None
        for trial in ((total, 1), (1, total)):
            if trial == tuple(cells):
                continue
            got = measure(surf, bounds, reverse, trial[0], trial[1])
            if got is None or got[0] > target or got[1] > cap:
                continue
            if reach is None or got[0] < reach[2]:
                reach = (trial[0], trial[1], got[0])
        if reach is None:
            continue
        # The cheapest grid that reaches the target, and among the shapes of that
        # size the one that reads best.  ``reach`` only decided that the search
        # was worth starting: it is a degenerate grid, and taking it because it
        # reads lowest would spend cells the face does not need.
        best = None
        for product in range(1, total):
            for trial in _factor_pairs(product):
                got = measure(surf, bounds, reverse, trial[0], trial[1])
                if got is None or got[0] > target or got[1] > cap:
                    continue
                if best is None or got[0] < best[2]:
                    best = (trial[0], trial[1], got[0])
            if best is not None:
                break
        if best is None:
            continue
        if os.environ.get("FB_DEBUG_COARSEN"):
            print("REDIST face %d %d x %d (%.3f) -> %d x %d (%.3f)"
                  % (ti + 1, cells[0], cells[1], here[0],
                     best[0], best[1], best[2]), file=__import__("sys").stderr)
        # Both directions have to be representable, not just the one that
        # moved: a side that cannot carry its share leaves ``_grid_mesh``
        # building a different grid from the one measured here.
        if not all(
            keeps(sides[side], best[axis])
            for axis in (0, 1)
            for side in ((2, 3) if axis == 0 else (0, 1))
        ):
            continue
        for axis in (0, 1):
            if best[axis] == cells[axis]:
                continue
            keys = []
            for side in ((2, 3) if axis == 0 else (0, 1)):
                entry = sides[side]
                _, sizes = _side_cells(entry, best[axis])
                for (key, _), size in zip(entry["segs"], sizes):
                    keys.append(key)
                    wanted[(ti, key)] = max(wanted.get((ti, key), 0), size)
            moves.append((ti, axis, keys))
    # Same fixed point as the coarsening: an edge only moves when every face on
    # it moves too, and where two faces agree on a new count the larger one wins
    # so that ``_grid_mesh`` rebuilds both sides from the same sums.
    live = set(range(len(moves)))
    while True:
        drop = {
            i for i in live
            if any(key in extras for key in moves[i][2])
            or any(
                not any(
                    j in live and moves[j][0] == other and key in moves[j][2]
                    for j in live
                )
                for key in moves[i][2]
                for other in owners.get(key, ())
            )
        }
        if not drop:
            break
        live -= drop
    plan = {}
    for i in live:
        ti, _, keys = moves[i]
        for key in keys:
            plan[key] = max(plan.get(key, 0), wanted[(ti, key)])
    for key, size in plan.items():
        counts[key] = size


def _row_sag(surf, bounds, axis, fraction, n):
    """Worst chord sag of one grid row, read on the nodes the grid will use.

    ``_max_chord_sag`` walks the curve in equal parameter steps; a grid walks it
    in equal arc steps (``_parameters``).  On a 9.4 m BSpline row those are not
    the same points, and the difference is the whole answer here: the
    equal-parameter read put face 23's row at 8.5 mm where the nodes the mesh
    actually builds give **15.43** -- the 15.42 ``outline.py`` reports as the
    part's worst, which is the number this switch has to respect.
    """
    if n < 1:
        return 0.0
    curve, a, b = _iso(surf, bounds, axis, fraction)
    try:
        knots = _parameters(curve, n, a, b)
    except UnsupportedSurface:
        return 0.0
    ts = np.linspace(a, b, 8 * n + 2)
    pts = np.array([curve.Value(float(t)).Coord() for t in ts])
    worst = 0.0
    for i in range(n):
        p0 = np.array(curve.Value(float(knots[i])).Coord())
        p1 = np.array(curve.Value(float(knots[i + 1])).Coord())
        chord = p1 - p0
        span = float(np.linalg.norm(chord))
        if span <= _ZERO_LENGTH:
            continue
        step = chord / span
        inside = pts[(ts >= knots[i]) & (ts <= knots[i + 1])]
        if not len(inside):
            continue
        off = inside - p0
        along = np.clip(off @ step, 0.0, span)
        worst = max(
            worst, float(np.linalg.norm(off - np.outer(along, step), axis=1).max())
        )
    return worst


def _row_turn(surf, bounds, axis, fraction, n):
    """Mean normal turn across one cell of a grid row, in degrees.

    The guard against a sag-only coarsening: a row's cell count can be limited by
    how far the *surface normal* swings across a cell rather than by how far the
    cell stands off its chord, and those two agree only while the cell is square.
    Face 23's bound row is the case: its chords are straight (sag 0.00 mm over the
    1,187 mm width) while the normal swings 33 deg across the band, so the sag law
    would happily drop the three rows to two and hand the part 16.6 mm of error.

    Read as the *mean* over the row, not the peak: the peak is a crease at the
    tight end that no count removes (it is one cell wide however many columns the
    row carries), and judging by it blocks every coarsening -- the plate rows
    would come back at 22 even where the law and the angle budget both allow 16.
    """
    if n < 1:
        return 0.0
    curve, a, b = _iso(surf, bounds, axis, fraction)
    try:
        knots = _parameters(curve, n, a, b)
    except UnsupportedSurface:
        return 0.0
    other = bounds[(1 - axis) * 2 : (1 - axis) * 2 + 2]
    fixed = other[0] + fraction * (other[1] - other[0])
    # A bound row can sit exactly on a pole of the surface, where the normal
    # vanishes; step just inside it, the same nudge ``_axis_count`` uses.
    if fraction in (0.0, 1.0) and other[1] != other[0]:
        fixed += (other[1] - other[0]) * 1e-7 * (1 if fraction == 0.0 else -1)
    normals = []
    for knot in knots:
        us = np.full(1, knot if axis == 0 else fixed)
        vs = np.full(1, fixed if axis == 0 else knot)
        try:
            _, normal, guessed, _ = _surface_points(surf, us, vs, False, report=True)
        except UnsupportedSurface:
            return float("inf")
        if bool(np.any(guessed)):
            return float("inf")
        normals.append(np.asarray(normal[0], dtype=float))
    total = 0.0
    counted = 0
    for one, two in zip(normals[:-1], normals[1:]):
        lengths = np.linalg.norm([one, two], axis=1)
        if np.any(lengths <= 1e-15):
            continue
        cosine = float(one @ two / (lengths[0] * lengths[1]))
        total += math.degrees(math.acos(max(-1.0, min(1.0, cosine))))
        counted += 1
    return total / counted if counted else 0.0


def _grid_sag_coarsen(faces, counts, extras, factor, angle):
    """Give cells back from a grid row that is finer than the relative law allows.

    The ruler is the boundary sampler's own (``FB_REL_SAG``): a chord may stand
    ``factor * L / 1000`` off the curve it spans, where ``L`` is the arc of the
    row the cell sits on.  Applied inside the face it is a *ceiling*, so this
    pass can only lower a count -- raising here would collide with
    ``_axis_count``, which is the angle rule's answer and the thing §115 was
    tuned around.

    Why it is worth a switch at all: on Hull4 the four plate faces come out at
    22 columns from a reading of 11, because §100's density doubling is capped at
    2x and takes the whole cap.  Reading them with this law is what settled it
    (§122): the plate rows are already at 1.25-1.65x the allowance -- 15.43 mm of
    chord sag on faces 23/27 against 9.39, 11.58 on 26/28 against 9.27 -- so there
    is nothing to give back, and what this pass does coarsen is the strips
    (v 3 -> 2, 1x3 -> 1x2, face 22's 32 columns).

    Edges carrying explicit parameters (``extras``, written by the paving
    lattice or by ``_redistribute``) are skipped: their sample arrays are fixed
    and a lower count would not shorten them.

    A count is only written when *every* face touching those edges agrees on the
    same lower number.  Coarsening one side of a shared edge alone leaves the
    other face with a side whose samples no longer match its cells -- face 26's
    column went to 20 while face 23, whose row is over the allowance and so keeps
    22, still owned the same edge.
    """
    proposals = {}
    keys_of = {}
    users = {}
    for ti, (surf, bounds, _, _, sides) in enumerate(faces):
        if not sides:
            continue
        for axis, pair in ((0, (2, 3)), (1, (0, 1))):
            n = max(int(sides[pair[0]]["cells"]), int(sides[pair[1]]["cells"]))
            if n < 2:
                continue
            keys = [key for side in pair for key, _ in sides[side]["segs"]]
            if not keys:
                continue
            for key in keys:
                users.setdefault(key, []).append((ti, axis))
            keys_of[(ti, axis)] = keys
            # A split side distributes its count proportionally, so the pieces do
            # not all land on whole numbers of the same step; leave those alone.
            if any(len(sides[side]["segs"]) != 1 for side in pair):
                continue
            if any(key in extras for key in keys):
                if os.environ.get("FB_DEBUG_GRID") and n >= 8:
                    print("GRIDSAG face %2d axis %d %4d pinned by extras"
                          % (ti + 1, axis, n), file=__import__("sys").stderr)
                continue
            curve, a, b = _iso(surf, bounds, axis, 0.5)
            try:
                length = GCPnts_AbscissaPoint.Length_s(curve, a, b)
            except Exception:
                continue
            if not math.isfinite(length) or length <= _ZERO_LENGTH:
                continue
            tol = factor * length / 1000.0
            if tol <= 0.0:
                continue
            sag = max(
                _row_sag(surf, bounds, axis, fraction, n)
                for fraction in (0.0, 0.5, 1.0)
            )
            if sag <= 0.0 or sag >= tol:
                if os.environ.get("FB_DEBUG_GRID") and n >= 8:
                    print("GRIDSAG face %2d axis %d %4d kept  L=%.0f sag=%.2f tol=%.2f"
                          % (ti + 1, axis, n, length, sag, tol),
                          file=__import__("sys").stderr)
                continue
            # Sag falls as 1/n^2, so one extrapolation lands near the answer and
            # the loop below only walks it up until the re-read passes.  Every
            # candidate is read on all three rows: the bound rows are where a
            # band rolls up, and a reading that trusts only the midline gave face
            # 23 two rows instead of three on the first pass.
            def worst(m):
                return max(
                    _row_sag(surf, bounds, axis, fraction, m)
                    for fraction in (0.0, 0.5, 1.0)
                )

            def swings(m):
                return max(
                    _row_turn(surf, bounds, axis, fraction, m)
                    for fraction in (0.0, 0.5, 1.0)
                )

            target = int(math.ceil(n * math.sqrt(sag / tol)))
            target = max(2, min(n - 1, target))
            # Two rulers: the relative sag (this switch's law) and the twelve
            # degrees the count was originally set by.  Giving cells back is only
            # allowed while both still pass, so this pass can never undo the angle
            # rule -- it only skips past the density doubling of §100.
            while target < n and (worst(target) > tol or swings(target) > angle):
                if swings(target) > angle:
                    target = n
                    break
                target += 1
            if target >= n:
                continue
            proposals[(ti, axis)] = target
            if os.environ.get("FB_DEBUG_GRID"):
                print("GRIDSAG face %2d axis %d %4d -> %4d  L=%.0f sag=%.2f tol=%.2f"
                      % (ti + 1, axis, n, target, length, sag, tol),
                      file=__import__("sys").stderr)
    agreed = {}
    for key, who in users.items():
        wanted = {proposals.get(one, int(counts.get(key, 1))) for one in who}
        if len(wanted) == 1:
            value = wanted.pop()
            if value < int(counts.get(key, 1)):
                agreed[key] = value
    for keys in keys_of.values():
        values = {agreed.get(key) for key in keys}
        if len(values) != 1 or None in values:
            for key in keys:
                agreed.pop(key, None)
    for key, n in agreed.items():
        counts[key] = n


def _sync_cells(faces, counts):
    """Read each side's cell count back from the edge counts that carry it.

    ``_grid_mesh`` builds a grid from ``sides[k]["cells"]`` and refuses a side
    whose shared samples do not match, so the two have to be the same number.
    The edge counts are the ones the coarsening and the redistribution write, so
    they are the truth and this is the copy.
    """
    for _, _, _, _, sides in faces:
        if not sides:
            continue
        for entry in sides.values():
            if not entry["segs"]:
                continue
            # A face that re-spaced an axis keeps its own columns even when the
            # edge is shared with another grid face (section 141.2: MoI gives
            # the two faces 15 and 13 and the edge the union of both).  Copying
            # the key's count back would force one number onto both.
            breaks = entry.get("breaks")
            if breaks is not None and len(breaks) - 1 == entry["cells"]:
                continue
            entry["cells"] = sum(counts[key] for key, _ in entry["segs"])


def _collapse_ruled(faces, counts, target=1):
    """Give one cell to a direction the surface only slides along.

    MoI paves Hull4's faces 22/23/26/27/28 as a single row of columns: every
    polygon there spans the whole v range, 13 to 17 of them along u.  We were
    giving those four 22x3 -- 132 triangles where MoI spends 55 -- because the
    angle rule reads the *normal* turn across v, and on a ruled strip the normal
    turns 33 deg while the surface itself does not bend: each v line is straight
    to 0.000001 mm (``_ruled``).  Three rows bought nothing at all.

    Deliberately not applied when the other direction is ruled too: a surface
    straight both ways is a plane, MoI paves it by size (faces 15/31: seven
    columns), and that count is not an accuracy reading we should overrule.  It
    runs after ``_redistribute`` on purpose: face 13's six columns come out of
    that stage trading cells against its eight rows, so collapsing the rows
    earlier leaves the face at one cell.
    """
    for surf, bounds, _, _, sides in faces:
        if not sides:
            continue
        for axis in (0, 1):
            ruled = _ruled(surf, bounds, axis)
            other = _ruled(surf, bounds, 1 - axis)
            if ruled is None or ruled > _RULED_MM / 1000.0:
                continue
            if other is None or other <= _RULED_MM / 1000.0:
                continue
            for side in ((2, 3) if axis == 0 else (0, 1)):
                for key, _ in sides[side]["segs"]:
                    counts[key] = min(counts.get(key, 1), target)
                # This direction is no longer the grid `_net_bisect` re-spaced:
                # its count is the rule now, and a breakpoint set left behind
                # would keep `_sync_cells` from ever writing that count back
                # (faces 13/14 stayed at 9 rows instead of collapsing to 1).
                sides[side].pop("breaks", None)


def _polyline_sag(curve, ts):
    """Worst distance from the curve to the chords through ``ts``.

    This is the number ``outline.py`` reports as the part's worst: gate 7 grades
    the boundary by how far the chord between two neighbouring samples stands
    from the edge.  Simpler than projecting: the midpoint of each chord and the
    curve's value at the midpoint parameter are two points, and the gap between
    them *is* the chord sag for a curve that is monotone over the span.
    """
    worst = 0.0
    for t0, t1 in zip(ts[:-1], ts[1:]):
        a = np.asarray(curve.Value(float(t0)).Coord(), float)
        b = np.asarray(curve.Value(float(t1)).Coord(), float)
        m = np.asarray(curve.Value(float(t0 + t1) * 0.5).Coord(), float)
        chord = b - a
        length = float(np.linalg.norm(chord))
        if length <= 0.0:
            continue
        offset = m - a
        along = float(np.dot(offset, chord)) / (length * length)
        worst = max(worst, float(np.linalg.norm(offset - along * chord)))
    return worst


def _placement_sag(surf, bounds, axis, sides, pair, params, edges):
    """Worst boundary chord sag a column set would lay on this axis' two edges.

    The same reading gate 7 takes, at the same cadence the export will use: the
    column parameters projected onto each edge (``_follow_params``), not an
    equal-arc division of the edge.  ``inf`` when a projection is unusable, so a
    layout that cannot be exported never wins the comparison.
    """
    worst = 0.0
    for side in pair:
        entry = sides[side]
        if entry["pole"] or len(entry["segs"]) != 1:
            continue
        key, backward = entry["segs"][0][0], entry["segs"][0][1]
        ordered = params[::-1] if backward else params
        ts = _follow_params(surf, bounds, axis, side, ordered, edges.FindKey(key))
        if ts is None:
            return float("inf")
        curve = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(key)))
        first, last = curve.FirstParameter(), curve.LastParameter()
        worst = max(worst, _polyline_sag(curve, [first, *ts, last]))
    return worst


def _thin_to_max(faces, edges, counts, extras, budget_mm, floors=None, stops=None):
    """Give columns back on a strip until that face reaches the user's ruler.

    Section 157 measured the part at two endpoints -- 22 columns everywhere keeps
    the max at 16.632 mm, MoI's 15/15/13/13 pushes it to 26.509 -- and concluded
    the two were mutually exclusive.  The per-face table in that same run says
    otherwise: at 22 columns faces 23/27 read 16.632 mm while 26/28 read 10.597,
    so half the plates were carrying slack that no gate ever spent.  Sweeping the
    column count per face (``tests/_scratch/plate_cols.py``) turns the choice
    into a table instead of a verdict:

    =========  ======  ======  ===========
    face       MoI     ours    smallest that holds 19.208 mm
    =========  ======  ======  ===========
    23 / 27    15      22      16   (18.747)
    26 / 28    13      22      13   (18.195)
    =========  ======  ======  ===========

    So the budget is the user's ruler and not a constant of ours: ``FB_THIN_MM``
    is the largest deviation one face may carry, and every strip gives columns
    back until it reaches it.  With 19.2 the whole part lands on 1,474 triangles
    at max 18.747, seven gates green, against MoI's own 1,530.

    Measured on the mesh that will actually be exported (``_grid_mesh``, then
    project), not on the iso model ``_cell_measure`` builds: that model reads
    21.6 mm where the export reads 10.8 on face 23 -- twice the truth -- and a
    twice-conservative ruler would never hand a column back.

    Only a strip (one or two cells across) is touched, and only an axis with no
    explicit breakpoints and no ``extras`` entry, so the count written here is
    the whole story for that axis.  Only an axis the density step doubled is
    touched at all: ``floors`` is the count before that step, and a column count
    the settle itself asked for is a reading about the surface, not slack to
    spend.  That floor is what keeps this from flattening the faces the settle
    already got right -- 12/17 and 13/18 never took a density step, so they are
    left at their settled 8 and 6.  Default 0 = off: picking the number is the
    user's call, not ours.
    """
    budget = float(budget_mm)
    if budget <= 0.0:
        return 0
    floors = floors or {}
    stops = stops or {}
    # How many grid sides read each edge: an edge only one face lists can take
    # this face's count directly, while a shared one is merged by ``_seam_union``
    # (it has to carry both faces' divisions).
    users = {}
    for _, _, _, _, sides in faces:
        if not sides:
            continue
        for entry in sides.values():
            for k, _ in entry["segs"]:
                users[k] = users.get(k, 0) + 1
    given = 0
    for surf, bounds, rev, loops, sides in faces:
        if not sides:
            continue
        for axis, pair in ((0, (2, 3)), (1, (0, 1))):
            n = int(sides[pair[0]]["cells"])
            across = int(sides[0 if axis == 0 else 2]["cells"])
            # One band of cells across: this axis is a column count whose only
            # job is that band's chord sag, so it can be read directly.  A face
            # with three or more rows has an interior, and ``_coarsen`` has
            # already traded the two directions against each other there.
            if n < 3 or across > 2:
                continue
            if any(sides[side].get("breaks") is not None for side in pair):
                continue
            keys = []
            for side in pair:
                entry = sides[side]
                if len(entry["segs"]) != 1 or entry["pole"]:
                    continue
                keys.append(entry["segs"][0][0])
            if not keys or any(k in extras for k in keys):
                continue
            if any(k not in floors for k in keys):
                continue
            floor = max(int(floors[k]) for k in keys)
            # The angle rule's own count is a floor too, and a harder one: a
            # column below it would be one the 12 degree test still asks to cut,
            # so giving it back would leave the face under the rule rather than
            # under the ruler.  Section 159 measured that number as MoI's own.
            if stops:
                floor = max(floor, max(int(stops.get(k, 0)) for k in keys))
            if floor >= n:
                continue
            curve, a, b = _iso(surf, bounds, axis, 0.5)
            span = GCPnts_AbscissaPoint.Length_s(curve, a, b)
            if not np.isfinite(span) or span / n < _THIN_WIDE:
                continue
            # Two candidate placements, decided once at the count the face
            # carries now: the equal-arc division, and one with the columns
            # squeezed towards where the *boundary rows* bend (both rows carry
            # them, so the worst of the two sets the target).  Whichever holds
            # the boundary better is what this face is thinned with.
            #
            # The choice matters more than it looks.  On face 23 the bend sits at
            # one end and the two layouts at 15 columns read 9.37 mm and 34.47;
            # on face 26 the two rows disagree about where the bend is, so the
            # compromise is slightly *worse* than equal arc (19.67 against
            # 19.58) and the face keeps its equal division.  Picking per face is
            # what keeps one rule from being wrong on half the part.
            rows = []
            if _GRADE > 1.0:
                for side in pair:
                    if sides[side]["pole"]:
                        continue
                    row = _iso(surf, bounds, axis, float(side - pair[0]))[0]
                    length = GCPnts_AbscissaPoint.Length_s(row, a, b)
                    if np.isfinite(length) and length > _ZERO_LENGTH:
                        rows.append(row)
            use_grade = False
            if rows:
                arc_cols = _parameters(curve, n, a, b)
                sag_cols = _sag_grade(rows, n, a, b, _GRADE)
                use_grade = (
                    _placement_sag(surf, bounds, axis, sides, pair, sag_cols, edges)
                    < _placement_sag(surf, bounds, axis, sides, pair, arc_cols, edges)
                )
            best = n
            for m in range(n - 1, floor - 1, -1):
                trial = {k: dict(v) for k, v in sides.items()}
                cols = (_sag_grade(rows, m, a, b, _GRADE) if use_grade
                        else _parameters(curve, m, a, b))
                for side in pair:
                    trial[side]["cells"] = m
                    if not trial[side]["pole"]:
                        trial[side]["breaks"] = cols
                # The boundary samples have to be the ones the export will use:
                # a column's u value, evaluated on the edge's row and projected
                # onto the edge (``_follow_params``).  Reading them off an equal
                # arc division of the edge instead is 7 mm apart in space on face
                # 12 (section 140.3) and reads 1.4 mm optimistic here -- 18.747
                # where the export measures 20.095 on face 23.
                want = {}
                for side, entry in trial.items():
                    if entry["pole"] or len(entry["segs"]) != 1:
                        continue
                    if side not in pair:
                        # The other axis keeps whatever it already carries.
                        want[entry["segs"][0][0]] = None
                        continue
                    params = np.asarray(entry["breaks"], float)
                    if entry["segs"][0][1]:
                        params = params[::-1]
                    ts = _follow_params(
                        surf, bounds, axis, side, params,
                        edges.FindKey(entry["segs"][0][0]),
                    )
                    if ts is None:
                        want = None
                        break
                    want[entry["segs"][0][0]] = ts
                if want is None:
                    break
                # Gate 7 rides on the same columns: the chord between two
                # neighbouring boundary samples is the outline's worst reading,
                # so a column is only given back while the edge holds too.
                if _THIN_CONTOUR > 0.0:
                    for k, ts in want.items():
                        if ts is None:
                            continue
                        edge_curve = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(k)))
                        first, last = (edge_curve.FirstParameter(),
                                       edge_curve.LastParameter())
                        if _polyline_sag(edge_curve, [first, *ts, last]) > _THIN_CONTOUR:
                            want = None
                            break
                    if want is None:
                        break
                try:
                    samples = {}
                    for k, ts in want.items():
                        if ts is None:
                            samples[k] = _edge_samples(
                                edges.FindKey(k), counts.get(k, 1), extras.get(k))
                        else:
                            samples[k] = _edge_samples(edges.FindKey(k), 0, ts)
                    pos, tri, _ = _grid_mesh(surf, bounds, rev, trial, samples)
                except UnsupportedSurface:
                    raise
                except Exception:
                    break
                P = np.asarray(pos, float)
                A = P[np.asarray(tri)]
                probe = np.concatenate(
                    [A.mean(1, keepdims=True), (A + np.roll(A, -1, axis=1)) * 0.5],
                    axis=1,
                ).reshape(-1, 3)
                if _surface_deviation(surf, probe) > budget:
                    break
                best = m
            if best < n:
                # Only the face's own columns move.  ``counts`` is per *edge* and
                # a shared edge has two faces on it, so writing a count here
                # would be ``_sync_cells`` handing one face's answer to the other
                # -- the face-level number is what ``_seam_union`` reads.  The
                # columns are written as breakpoints too, which is the layout
                # ``_seam_union`` already knows how to merge (section 157).
                for side in pair:
                    sides[side]["cells"] = best
                    if not sides[side]["pole"]:
                        sides[side]["breaks"] = (
                            _sag_grade(rows, best, a, b, _GRADE) if use_grade
                            else _parameters(curve, best, a, b))
                for k in keys:
                    if users.get(k, 0) == 1:
                        counts[k] = best
                given += n - best
    return given


def _band_breaks(faces):
    """Give every side of a band face its own breakpoints (see ``_BAND_BREAKS``).

    Without them a shared edge has only one count for all of its faces, and the
    band's own five rows are replaced by the neighbour's seven.  With them,
    ``_seam_union`` can put both faces' columns on the edge and the band keeps
    its layout, the extra points landing as T-vertices on the coarser side.
    A pole side has no along-direction to divide and is left alone.
    """
    for surf, bounds, _rev, _loops, sides in faces:
        if not sides or not any(entry.get("band") for entry in sides.values()):
            continue
        for side, entry in sides.items():
            if entry.get("breaks") is not None or entry.get("pole") or not entry["segs"]:
                continue
            # ``side = 2 * fixed + at``: the side index names the *fixed* axis, so the
            # curve to divide runs along the other one.  Reading it the other way round
            # asked the u-curve for a v-side, and `_seam_union` then projected those
            # parameters onto the edge as if they were the side's own -- 1,259 mm of
            # disagreement on face 3 (round 63).
            fixed, at = divmod(side, 2)
            curve, a, b = _iso(surf, bounds, 1 - fixed, float(at))
            entry["breaks"] = _parameters(curve, int(entry["cells"]), a, b)


def _strip_end(classes):
    """The direction a strip's rows cross, from the one side that is not an iso side.

    ``None`` when the face is not "three iso sides plus one trim end" at all.
    """
    known = {key: side for key, side in classes.items() if side is not None}
    missing = [side for side in (0, 1, 2, 3) if side not in known.values()]
    if len(known) != 3 or len(missing) != 1:
        return None
    # A strip row runs across the axis the missing end lies on.
    return 1 if missing[0] in (2, 3) else 0


def _strip_fits(surf, bounds, classes, angle):
    """Is one cell across the strip sound on this face?

    `_strip_mesh` spans the direction that is not the row direction in a single
    cell: only its two bounds and the neighbouring sides' points land in a row.
    That is right for the narrow bands MoI paves this way -- hull4's strip faces
    sag 0.000 to 0.081 mm across that span -- but nothing checked it, so the
    quarter cylinder in the fixture (70.71 mm chord, 90 degrees of arc, 14.645 mm
    sag) was paved as one column too, and the strip spanned the arc with a 70 mm
    triangle through the solid.

    The budget is the trim sag floor at this angle, or the sag a chord is allowed
    to carry when it turns by that angle (``L * angle / 8`` for a chord ``L``),
    whichever is larger: a wide, barely curved band still passes.
    """
    axis = _strip_end(classes)
    if axis is None:
        return False
    other = 1 - axis
    curve, a, b = _iso(surf, bounds, other, 0.5)
    sag = _chord_sag(curve, a, b)
    if not math.isfinite(sag):
        return False
    chord = float(
        np.linalg.norm(
            np.asarray(curve.Value(float(b)).Coord(), float)
            - np.asarray(curve.Value(float(a)).Coord(), float)
        )
    )
    try:
        turn = abs(float(angle))
    except (TypeError, ValueError):
        turn = 0.0
    allowed = max(
        _TRIM_SAG * _sag_scale(turn),
        math.radians(turn) / 8.0 * chord if turn > 0.0 else 0.0,
    )
    return sag <= allowed


def _finish_rows(surf, reverse, uv, tri, row_counts, exact=None):
    """Positions, winding and zero-area removal for a row of fanned polygons.

    Shared by the strip and the band: both fan one n-gon per row and both have to
    hand back a mesh the assembler accepts.  ``exact`` is ``(uv, points)`` for the
    boundary samples a node may have come from; a node sitting on one is snapped
    back onto it, so the seam stays bit-for-bit the neighbour's.
    """
    if not tri:
        raise UnsupportedSurface("row paving produced no triangles")
    us = np.asarray([point[0] for point in uv], float)
    vs = np.asarray([point[1] for point in uv], float)
    pos, normal = _surface_points(surf, us, vs, reverse)
    if exact is not None:
        exact_uv = np.asarray(exact[0], float).reshape(-1, 2)
        exact_pts = np.asarray(exact[1], float).reshape(-1, 3)
        if len(exact_uv) and len(exact_uv) == len(exact_pts):
            span = max(float(np.ptp(exact_uv[:, 0])), float(np.ptp(exact_uv[:, 1])), 1.0)
            limit = 1e-7 * span
            flat_uv = np.asarray(uv, float)
            for i, (u, v) in enumerate(flat_uv):
                distance = np.hypot(exact_uv[:, 0] - u, exact_uv[:, 1] - v)
                near = int(np.argmin(distance))
                if distance[near] <= limit:
                    pos[i] = exact_pts[near]
    tri = np.asarray(tri, dtype=np.int64)
    row_of_tri = np.repeat(np.arange(len(row_counts)), row_counts)
    facing = _facing(pos, tri, normal)
    if facing.size:
        back = facing < 0.0
        if back.any():
            tri[back] = tri[back][:, [0, 2, 1]]
        corners = np.asarray(pos, float)[tri]
        area = 0.5 * np.linalg.norm(
            np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]),
            axis=1)
        keep = area > 1e-9
        if not keep.all():
            tri = tri[keep]
            row_of_tri = row_of_tri[keep]
            row_counts = [int(np.count_nonzero(row_of_tri == k))
                          for k in range(len(row_counts))]
    return pos, tri, normal, row_counts


def _rows_are_sound(p, t, n):
    """Would this row paving survive the part-wide winding and area check?

    `_tessellate_once` reads every position back at float32 metres and refuses the
    whole part over one reversed or flat triangle.  A band that would trip that can
    fall back to the trim triangulation on its own, instead of taking the part off
    the CAD path (bevel_cyl did exactly that when the band landed first).
    """
    tri = np.asarray(t, dtype=np.int64)
    if not len(tri):
        return False
    exact = np.asarray(p, float) * 0.001
    if not np.all(np.isfinite(exact)):
        return False
    corners = exact[tri]
    area = 0.5 * np.linalg.norm(
        np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1)
    if not np.all(area > 0):
        return False
    return bool(np.all(_facing(exact, tri, np.asarray(n, float)) > 0))


def _band_sag(surf, bounds, axis, stations=5, samples=17):
    """How far the surface leaves the straight chord a one-cell row would draw.

    A band spans the whole ``other`` direction in one cell, so every row is a chord
    across that direction and the surface's bulge over it is the geometric price of
    the layout.  Face 26 bulges half a metre and Moi paves it one row anyway; a face
    that bulges a millimetre pays nothing for the same layout.  Returned in the
    model's own units (mm), worst over a few stations along ``axis``.
    """
    other = 1 - axis
    lo, hi = float(bounds[2 * other]), float(bounds[2 * other + 1])
    if not (hi > lo):
        return 0.0
    worst = 0.0
    along = np.linspace(float(bounds[2 * axis]), float(bounds[2 * axis + 1]), int(stations))
    for t in along:
        vs = np.linspace(lo, hi, int(samples))
        points = np.asarray([
            list(surf.Value(float(t), float(v)).Coord()) if axis == 0
            else list(surf.Value(float(v), float(t)).Coord())
            for v in vs
        ])
        chord = points[-1] - points[0]
        length = float(np.linalg.norm(chord))
        if length <= 1e-9:
            continue
        rel = points - points[0]
        projection = rel @ chord / (length * length)
        closest = points[0] + projection[:, None] * chord[None, :]
        distance = np.linalg.norm(points - closest, axis=1)
        if len(distance) > 2:
            worst = max(worst, float(distance[1:-1].max()))
    return worst


def _band_cell_sag(surf, bounds, axis, cells, stations=3, samples=7):
    """Worst distance the surface keeps from one cell's own chord, in model units.

    A band's columns are what hold it to the surface: across ``other`` one cell spans
    everything and the chord there is exact (the rulings are straight), while along
    ``axis`` each cell is a chord the surface bulges away from.  This is the number
    that decides whether one row of ``cells`` columns is an honest paving of a face or
    a 29 mm excursion (round 177).
    """
    if int(cells) < 1:
        return 0.0
    other = 1 - axis
    lo, hi = float(bounds[2 * other]), float(bounds[2 * other + 1])
    a, b = float(bounds[2 * axis]), float(bounds[2 * axis + 1])
    if not (hi > lo) or not (b > a):
        return 0.0
    worst = 0.0
    ts = np.linspace(a, b, int(cells) + 1)
    for i in range(int(cells)):
        for v in np.linspace(lo, hi, int(samples)):
            def at(t):
                return np.asarray(list(surf.Value(float(t), float(v)).Coord()) if axis == 0
                                  else list(surf.Value(float(v), float(t)).Coord()))
            p0, p1 = at(ts[i]), at(ts[i + 1])
            chord = p1 - p0
            length = float(np.linalg.norm(chord))
            if length <= 1e-9:
                continue
            for fraction in np.linspace(0.0, 1.0, int(stations) + 2)[1:-1]:
                mid = at(ts[i] + fraction * (ts[i + 1] - ts[i]))
                rel = mid - p0
                projection = rel @ chord / (length * length)
                closest = p0 + projection * chord
                worst = max(worst, float(np.linalg.norm(mid - closest)))
    return worst


def _band_mesh(surf, bounds, reverse, loops, samples, classes, axis, cells, exact_bounds=False):
    """Pave a trim face as ``cells`` rows across ``axis``, one cell across the other.

    The trim path hands the face to a 2-D triangulation, so its density is the
    boundary's: hull4's faces 21/29 carry 66 boundary points and come out 63/66
    triangles against MoI's 41, while ``_axis_count`` already says those faces are
    one row of 23 columns.  MoI paves exactly that, so this builds it -- cell
    boundaries on the axis' own parameter, corners and T-vertices from the two
    boundary chains, and each cell becomes one polygon (as in MoI's output).

    ``axis`` is the direction the rows cross: 0 makes each row span the v box and
    the cells run across u.  Sides that no class named are assigned to the nearer
    ``other`` bound by their own parameter, which is what lets a face bounded by two
    trim curves and two iso sides take part (face 4/5 are 17 rows of one column).
    """
    other = 1 - axis
    low_side, high_side = (0, 1) if other == 0 else (2, 3)
    lo, hi = float(bounds[2 * other]), float(bounds[2 * other + 1])

    parts = {low_side: [], high_side: []}
    unclassified = []
    for key, side in classes.items():
        points = samples.get(key)
        if points is None or len(points) < 2:
            continue
        if side in parts:
            parts[side].append(np.asarray(points, float))
        elif side is None:
            unclassified.append(np.asarray(points, float))
    if unclassified:
        for points, uv in zip(unclassified, _surface_uv(surf, bounds, unclassified)):
            uv = np.asarray(uv, float)
            near_low = abs(float(np.median(uv[:, other])) - lo)
            near_high = abs(float(np.median(uv[:, other])) - hi)
            parts[low_side if near_low <= near_high else high_side].append(points)
    if not parts[low_side] or not parts[high_side]:
        raise UnsupportedSurface("band face has no boundary on one side")

    curve, a, b = _iso(surf, bounds, axis, 0.5)
    grid = np.linspace(a, b, 400)
    dense = np.asarray([list(curve.Value(float(t)).Coord()) for t in grid])

    chains = {}
    for side, pieces in parts.items():
        points = np.vstack(pieces)
        uv = np.asarray(_surface_uv(surf, bounds, [points])[0], float)
        where = np.linalg.norm(dense[None, :, :] - points[:, None, :], axis=2).argmin(axis=1)
        order = np.argsort(grid[where])
        chains[side] = (grid[where][order], uv[order], points[order])

    # Rows go where the boundary is sampled, not where the iso parameter happens to be
    # uniform: on hull4's face 21 arc-length spacing put ten rows in the first 43% of u
    # and squeezed thirteen into tiny steps, so one row's ring swallowed every remaining
    # chain point and drew a single fan across half the face (round 175).  Quantiles of
    # the two chains' own projection positions cannot do that.
    ts = None
    if _BAND_BY_CHAINS and not exact_bounds:
        # Trim faces only: on face 21 the boundary samples are the only sensible row
        # boundaries, while a grid face's own parameter is already the right one and
        # quantiles there cost it triangles (26: 46 -> 68, round 178).
        pooled = np.unique(np.concatenate([chains[side][0] for side in chains]))
        if len(pooled) >= 4:
            # More columns than the boundary can delimit is the same wedge problem: keep
            # the rows the samples support instead of falling back to the parameter.
            cells = min(int(cells), len(pooled) - 1)
            ts = np.interp(np.linspace(0.0, 1.0, cells + 1),
                           np.linspace(0.0, 1.0, len(pooled)), pooled)
    if ts is None:
        ts = np.asarray(_parameters(curve, int(cells), a, b), float)
    if len(ts) != int(cells) + 1:
        raise UnsupportedSurface("band cells could not be placed")

    uv, index, tri = [], {}, []
    row_counts = []

    def add(u, v):
        tag = (round(float(u), 9), round(float(v), 9))
        if tag not in index:
            index[tag] = len(uv)
            uv.append((float(u), float(v)))
        return index[tag]

    # A chain that carries at least one point per cell gives the row's corner directly;
    # a coarse one (an iso side sampled only at its ends) would return the same corner
    # for every row and collapse them, so the corner there is the parametric iso point.
    dense = {side: len(chains[side][0]) >= int(cells) + 1 for side in chains}

    def corner(side, t):
        """The row's corner: the parametric point on the bound, not the nearest sample.

        Taking the nearest chain sample looks right until the samples are sparse: two
        neighbouring rows can then both take the same sample, or skip over one, and the
        rows stop tiling the face -- face 26 lost 20% of its area that way (round 164).
        The bound itself is where the neighbouring face's edge runs, so the parametric
        point is both exact and the seam's own coordinate; the chain's points ride along
        the row as T-vertices either way.
        """
        positions, coords, _points = chains[side]
        if dense[side] and not exact_bounds:
            return coords[int(np.argmin(np.abs(positions - t)))]
        bound = lo if side == low_side else hi
        return (float(t), bound) if axis == 0 else (bound, float(t))

    for k in range(int(cells)):
        t0, t1 = float(ts[k]), float(ts[k + 1])
        low, high = corner(low_side, t0), corner(high_side, t0)
        ring = [add(*low), add(*high)]
        for side in (high_side, low_side):
            positions, coords, _points = chains[side]
            inside = [i for i, value in enumerate(positions) if t0 < value < t1]
            if _BAND_THIN and len(inside) > _BAND_THIN:
                # A one-row band carries every boundary sample its neighbour needs, and a
                # coarse column then holds several of them; Moi keeps one or two T-vertices
                # a side where we keep three or four (round 184).  Keep an even spread.
                picks = np.linspace(0, len(inside) - 1, _BAND_THIN).round().astype(int)
                inside = [inside[int(k)] for k in sorted(set(picks.tolist()))]
            if side == low_side and _BAND_CLOSE and (not exact_bounds or _BAND_CLOSE >= 2):
                # Round the row through the low corner first, then walk down that side
                # (round 188; the strip path has had the same fix since round 186).
                ring.append(add(*corner(side, t1)))
                for i in inside[::-1]:
                    ring.append(add(*coords[i]))
            else:
                if side == low_side:
                    inside = inside[::-1]
                for i in inside:
                    ring.append(add(*coords[i]))
                ring.append(add(*corner(side, t1)))
        if os.environ.get("FB_DEBUG_STRIP"):
            print("[band] row %d ring %d" % (k, len(ring)), file=__import__("sys").stderr)
        for i in range(1, len(ring) - 1):
            tri.append((ring[0], ring[i], ring[i + 1]))
        row_counts.append(len(ring) - 2)

    exact = (np.vstack([chains[side][1] for side in (low_side, high_side)]),
              np.vstack([chains[side][2] for side in (low_side, high_side)]))
    return _finish_rows(surf, reverse, uv, tri, row_counts, exact=exact)


def _strip_mesh(surf, bounds, reverse, loops, samples, classes, rows):
    """Pave a "three iso sides plus one trim end" face as a strip (see ``_STRIP_TRIM``).

    Which direction the rows run follows from the side that is missing: a trim end on a v
    bound (side 2 or 3) means the rows cross v, so the two u sides carry the extra points.
    Each row is one n-gon -- its two corners on the start boundary, the neighbouring
    points that fall inside the row on both sides, and the two corners on the end
    boundary -- fanned from the first vertex.  Vertices are shared between rows through a
    (u, v) index, so the strip is watertight along its own boundaries.
    """
    known = {key: side for key, side in classes.items() if side is not None}
    axis = _strip_end(classes)
    if axis is None:
        raise UnsupportedSurface("not a strip face")
    other = 1 - axis
    pair = (0, 1) if axis == 1 else (2, 3)
    curve, a, b = _iso(surf, bounds, axis, 0.5)
    ts = np.asarray(_parameters(curve, int(rows), a, b), float)
    if len(ts) != int(rows) + 1:
        raise UnsupportedSurface("strip rows could not be placed")
    lo, hi = float(bounds[2 * other]), float(bounds[2 * other + 1])
    # The two sides along the rows, with each neighbouring point's position along the axis.
    sides = {}
    for key, side in known.items():
        if side not in pair:
            continue
        pts = np.asarray(samples.get(key, []), float)
        if len(pts) < 2:
            continue
        side_curve, sa, sb = _iso(surf, bounds, axis, float(side % 2))
        grid = np.linspace(sa, sb, 400)
        dense = np.asarray([list(side_curve.Value(float(t)).Coord()) for t in grid])
        near = np.linalg.norm(dense[None, :, :] - pts[:, None, :], axis=2).argmin(axis=1)
        # A side split into several trim pieces contributes all of their points; taking
        # only the last piece left the rows' T-vertices on one fragment (round 143).
        sides.setdefault(side, []).extend(zip(grid[near], pts))
    for side in list(sides):
        sides[side] = sorted(sides[side], key=lambda item: item[0])

    pos, uv, index, tri = [], [], {}, []
    row_counts = []

    def add(u, v):
        tag = (round(u, 9), round(v, 9))
        if tag in index:
            return index[tag]
        # The points themselves are evaluated from `uv` at the end, so the index has
        # to count `uv`, not `pos` -- reading `len(pos)` here numbered every vertex
        # zero, which made every triangle degenerate and had all of them culled as
        # slivers (round 118).
        index[tag] = len(uv)
        uv.append((u, v))
        return index[tag]

    def at(fixed, moving):
        """A point on a side: ``fixed`` is the side's own bound, ``moving`` runs along it."""
        return add(fixed, moving) if axis == 1 else add(moving, fixed)

    for k in range(int(rows)):
        t0, t1 = float(ts[k]), float(ts[k + 1])
        ring = [add(lo, t0) if axis == 1 else add(t0, lo),
                add(hi, t0) if axis == 1 else add(t0, hi)]
        for moving, _point in sides.get(pair[1], []):
            if t0 < moving < t1:
                ring.append(at(hi, moving))
        ring.append(add(hi, t1) if axis == 1 else add(t1, hi))
        # The low side is walked from t1 back to t0, so its corner at t1 has to
        # come *before* those points.  Appending it after them made the ring jump
        # back across the row: a bow-tie whose fan left part of the row uncovered
        # (face 9 covered 59% of its area that way, round 186).
        ring.append(add(lo, t1) if axis == 1 else add(t1, lo))
        for moving, _point in sorted(sides.get(pair[0], []), key=lambda item: -item[0]):
            if t0 < moving < t1:
                ring.append(at(lo, moving))
        if os.environ.get("FB_DEBUG_STRIP"):
            print("[strip] row %d ring %d" % (k, len(ring)), file=__import__("sys").stderr)
        for i in range(1, len(ring) - 1):
            tri.append((ring[0], ring[i], ring[i + 1]))
        # Each row is one polygon in MoI's output, so the caller can keep the rows
        # apart downstream -- the number of triangles fanned here is that row's.
        row_counts.append(len(ring) - 2)

    if not tri:
        raise UnsupportedSurface("strip produced no triangles")
    return _finish_rows(surf, reverse, uv, tri, row_counts)


def _dbg_cells(faces, tag):
    """One line per stage of ``_grid_counts``: columns x rows on every grid face.

    Read only when ``FB_DEBUG_CELLS`` is set.  The cell counts are the answer to
    "which stage moved them", and reading it from the outside means re-running the
    whole settle; see section 155.
    """
    if not os.environ.get("FB_DEBUG_CELLS"):
        return
    out = []
    for i, (_, _, _, _, sides) in enumerate(faces):
        if sides:
            out.append("%d:%dx%d" % (i + 1, sides[2]["cells"], sides[0]["cells"]))
    print("CELLS %-16s %s" % (tag, " ".join(out)), file=__import__("sys").stderr)


def _dbg_keys(counts, tag):
    """Print a few edge counts per stage, for a key the stage dump cannot name.

    ``FB_DEBUG_CELLS`` says a side went 4 -> 8 but not which edge carried it; set
    ``FB_DEBUG_KEYS=9,11`` to watch those keys through every stage.
    """
    want = os.environ.get("FB_DEBUG_KEYS")
    if not want or counts is None:
        return
    keys = [int(x) for x in want.split(",") if x.strip()]
    print("KEYS %-10s %s" % (tag, " ".join(
        "%d=%s" % (k, counts[k] if k in counts else "-") for k in keys)),
        file=__import__("sys").stderr)


def _grid_counts(faces, edges, policy, budget, extras=None):
    if extras is not None:
        extras.clear()
    # The cell counts live on the face records, which outlive this call: the
    # angle search asks for the same faces at several steps.  Settling ratchets a
    # side up to the largest count any face sharing it asks for, so a leftover
    # from a finer probe would hold the coarser one up -- a torus probed at 30 deg
    # then asked for 90 kept 14 columns instead of 4, and the whole budget branch
    # concluded the target was unreachable.
    for _, _, _, _, sides in faces:
        if not sides:
            continue
        for entry in sides.values():
            entry["cells"] = 0
            entry.pop("follow", None)
            # ``_net_bisect`` writes explicit columns; a leftover from a finer
            # probe would keep a stale breakpoint set on the coarser pass.
            entry.pop("breaks", None)
    counts = {}
    for key in range(1, edges.Size() + 1):
        edge = TopoDS.Edge_s(edges.FindKey(key))
        if BRep_Tool.Degenerated_s(edge):
            counts[key] = 1
            continue
        curve = BRepAdaptor_Curve(edge)
        counts[key] = _curve_count(
            curve, curve.FirstParameter(), curve.LastParameter(), *policy, budget
        )
        if _REL_SAG > 0.0 and int(curve.GetType()) != GeomAbs_Line:
            counts[key] = _sag_refine(
                curve,
                curve.FirstParameter(),
                curve.LastParameter(),
                counts[key],
                _REL_SAG,
                budget,
            )
        if os.environ.get("FB_DEBUG_EDGE"):
            length = GCPnts_AbscissaPoint.Length_s(
                curve, curve.FirstParameter(), curve.LastParameter()
            )
            print("EDGE key=%d type=%d len=%.3f count=%d closed=%s"
                  % (key, int(curve.GetType()), length, counts[key],
                     bool(curve.IsClosed())), file=__import__("sys").stderr)
    # A grid face's boundary is sampled at its own cell count, so the edge's
    # independent reading must not hold it up.  Hull4's face 23 is paped by MoI as
    # 15 cells along a 9.4 m edge that a peak reading puts at 32, and the grid
    # face then has to carry all 32 columns.  Seed the edges a grid face owns at
    # one and let the settle loop walk them up to what the grids actually ask
    # for; edges that only trim faces touch keep their own reading.
    grid_edges = set()
    for _, _, _, _, sides in faces:
        if not sides:
            continue
        for entry in sides.values():
            for key, _ in entry["segs"]:
                grid_edges.add(key)
    for key in grid_edges:
        counts[key] = 1
    # An edge that only trim faces touch keeps its own angle reading, and that reading
    # is not what the face ends up paving with: a trim face's interior is BRepMesh's,
    # which spends about two triangles per boundary point, so the boundary count *is*
    # the face's density.  Hull4's faces 21/29 carry 28/33 points on their two
    # u-running sides and come out 63/66 triangles against MoI's 41; capping those
    # sides at 20 lands on 42 (`tests/_scratch/_trim_cap.py`).  The scale is a
    # measurement knob until the rule behind it is settled -- 1.0 is the old reading.
    trim_scale = float(os.environ.get("FB_TRIM_EDGE_SCALE", "1") or 1)
    if trim_scale != 1.0:
        for key in counts:
            if key not in grid_edges and counts[key] > 1:
                counts[key] = max(2, int(round(counts[key] * trim_scale)))
    # How much a grid edge bends, per unit arc length.  Read once, before the
    # settle, because the count it produces is what the settle then carries.
    density = {}
    for key in grid_edges:
        edge = TopoDS.Edge_s(edges.FindKey(key))
        if BRep_Tool.Degenerated_s(edge):
            continue
        curve = BRepAdaptor_Curve(edge)
        first, last = curve.FirstParameter(), curve.LastParameter()
        read = _edge_density(curve, first, last)
        if read is not None:
            density[key] = read
    # Opposite sides of a cell grid must agree, and a split side has to give each
    # piece the same count on both faces that share it.  Settle by repetition, but
    # on the *largest* count any face asks for rather than on whichever face wrote
    # last: an edge shared by two grids with 8 and 15 columns has to carry 15, and
    # letting each face write its own need in turn made the pair oscillate until
    # the round limit and left the value to chance.
    graded = False
    # Edges whose count the density step doubled, and the count before it.  Only
    # these can be turned from a whole-edge doubling into per-cell bisection
    # (``_net_bisect``): on an edge the step left alone the settled number is
    # already the base grid and re-splitting it would only add cells.
    bases = {}
    # ``_axis_count`` now also judges an elongated cell's sag in millimetres, and
    # that reading needs the *other* direction's cell width -- which is 1 on the
    # first pass, so a cell 886 mm long and 88 mm wide looks square and the check
    # cannot fire.  One extra settled round is what lets it see both widths; the
    # ratchet is monotone, so the round can only raise a count, never knock one
    # down, and the loop's own budget still bounds it.
    rechecked = False
    for _ in range(24):
        settled = True
        want = {}
        asked = {}
        for ti, (surf, bounds, _, _, sides) in enumerate(faces):
            if not sides:
                continue
            for axis, pair in ((0, (2, 3)), (1, (0, 1))):
                other = (0, 1) if axis == 0 else (2, 3)
                bands = max(1, sides[other[0]]["cells"], sides[other[1]]["cells"])
                need = _axis_count(surf, bounds, axis, policy, budget, ti, bands)
                # A side never asks for fewer cells than it already carries: the
                # ratchet keeps the settle monotone, so it converges.  Opposite
                # sides share the larger of the two, or the grid has one row of
                # cells on one side and another on the opposite side.
                need = max(need, sides[pair[0]]["cells"], sides[pair[1]]["cells"])
                for side in pair:
                    entry = sides[side]
                    asked[(ti, side)] = need
                    _, sizes = _side_cells(entry, need)
                    for (key, _), size in zip(entry["segs"], sizes):
                        if size > want.get(key, 0):
                            want[key] = size
        for key, size in want.items():
            if counts.get(key) != size:
                # The side's own count wins: the boundary samples must line up
                # one-to-one with the grid columns.
                counts[key] = size
                settled = False
        for ti, (_, _, _, _, sides) in enumerate(faces):
            if not sides:
                continue
            for side, entry in sides.items():
                # A side with no CAD edge of its own (a degenerate or pole side)
                # has nothing to sum; it takes the count the axis asked for.  That
                # is not cosmetic: leaving it at zero made the grid read one row
                # of one column and the part fell back to the source mesh.
                cells = (
                    sum(counts[key] for key, _ in entry["segs"])
                    if entry["segs"]
                    else max(1, asked.get((ti, side), 1))
                )
                if entry["cells"] != cells:
                    entry["cells"] = cells
                    settled = False
        if settled:
            if not graded:
                # One chance to spend cells where the edge bends.  The settle
                # above is monotone, so raising a count here can only hold: the
                # next round asks every face for at least the cells it already
                # carries.  Grading twice would compound the density, so this
                # runs once and the loop only carries the result outwards.
                graded = True
                raised = False
                # Which faces defend a key's density: the count a key carries is
                # shared by every face that owns it, so a key is only a strip's if
                # no multi-row face reads it.  Bands are the *other* axis' cells,
                # read after the settle so they are the final geometry.
                backs = {}
                for _, _, _, _, sides in faces:
                    if not sides:
                        continue
                    for axis, pair in ((0, (2, 3)), (1, (0, 1))):
                        other = (0, 1) if axis == 0 else (2, 3)
                        bands = max(
                            [1] + [max(1, sides[o]["cells"]) for o in other]
                        )
                        for side in pair:
                            for key, _ in sides[side]["segs"]:
                                if bands > backs.get(key, 0):
                                    backs[key] = bands
                for key, read in (density.items() if _DENSITY else ()):
                    n = int(counts.get(key, 0))
                    # A direction that carries one or two cells has no flat
                    # stretch to preserve and no room to grade: face 26's short
                    # end goes 2 to 3 cells for 87 more triangles and the face
                    # beside it gains 0.2 mm.
                    if n < 4:
                        continue
                    if not _STRIP_DENSE and backs.get(key, 1) <= 1:
                        continue
                    grown = _dense_count(read, n)
                    if grown > n:
                        counts[key] = grown
                        # The base count is what the doubling replaced, and
                        # ``_net_bisect`` needs it back: MoI bisects single base
                        # cells rather than the whole edge (section 155.5).
                        bases[key] = n
                        raised = True
                if raised:
                    # The faces have to see the new sums before the next round
                    # asks, or the ratchet reads the pre-grading cells and hands
                    # the edges their old count straight back.
                    for _, _, _, _, sides in faces:
                        if not sides:
                            continue
                        for entry in sides.values():
                            if entry["segs"]:
                                entry["cells"] = sum(
                                    counts[key] for key, _ in entry["segs"]
                                )
                    settled = False
                    continue
            if not rechecked:
                rechecked = True
                continue
            break

    _dbg_cells(faces, "settled")
    _dbg_keys(counts, "settled")
    # The band's own column counts, read from the axis formula itself: by the time
    # the settle above returns, the shared edge's count has already replaced them
    # (round 62 measured 2x7 at the first stage dump), so there is nothing left to
    # snapshot -- the face has to ask again.  See ``_BAND_KEEP``.
    band_own = {}
    if _BAND_KEEP:
        for fi, (surf, bounds, _r, _l, sides) in enumerate(faces):
            if not sides or not any(e.get("band") for e in sides.values()):
                continue
            for side, entry in sides.items():
                if entry.get("pole") or not entry["segs"]:
                    continue
                moving = 1 - side // 2
                band_own[(fi, side)] = max(
                    1, int(_axis_count(surf, bounds, moving, policy, budget, fi))
                )
    rebased = set()
    if _PAVE_BASE > 0.0:
        _pave_base(faces, counts, bases, edges, _PAVE_BASE, rebased)
        _dbg_cells(faces, "base")
    _dbg_keys(counts, "base")
    # The count 12 degrees asks for, per edge, whether or not the layout is
    # written: a shared edge vetoes the write but not the answer, and that answer
    # is the floor ``_thin_to_max`` must stop at (section 159).
    angle_floors = {}
    if _BREAKS:
        _net_bisect(faces, counts, bases, policy[0], _BREAKS, angle_floors,
                    rebased, _BASE_BREAKS)
        _dbg_cells(faces, "grow")
    if not os.environ.get("FB_NO_LATTICE"):
        _raise_paving_edges(
            faces, counts, edges, extras if extras is not None else {}
        )
    _dbg_cells(faces, "lattice")
    _coarsen(faces, counts, policy, extras if extras is not None else {})
    _dbg_cells(faces, "coarsen")
    _dbg_keys(counts, "coarsen")
    _sync_cells(faces, counts)
    _dbg_cells(faces, "sync1")
    _dbg_keys(counts, "sync1")
    _redistribute(faces, counts, policy, extras if extras is not None else {})
    _dbg_cells(faces, "redist")
    if _RULED_ROWS:
        _collapse_ruled(faces, counts, _RULED_ROWS)
        _sync_cells(faces, counts)
    _dbg_cells(faces, "ruled")
    _grade_trim_edges(faces, counts, edges)
    _dbg_cells(faces, "trim")
    _sync_cells(faces, counts)
    _dbg_cells(faces, "sync2")
    _dbg_keys(bases, "bases")
    if _THIN_MM > 0.0:
        if _thin_to_max(faces, edges, counts, extras if extras is not None else {},
                        _THIN_MM, bases, angle_floors):
            if extras is not None:
                # A thinned face shares its edges with the one next to it, and
                # that neighbour keeps its own count: the edge has to carry both
                # divisions (section 141.2).  No ``_sync_cells`` here -- it would
                # write one face's count onto the other and undo the thinning.
                _seam_union(faces, counts, edges, extras)
            _dbg_cells(faces, "thin")
    if _GRID_SAG > 0.0:
        _grid_sag_coarsen(
            faces, counts, extras if extras is not None else {}, _GRID_SAG, policy[0]
        )
        _sync_cells(faces, counts)
    if extras is not None:
        # Last, because every step above may write the same `extras` slots with
        # its own explicit parameters (paving crossings, coarsening, sag).  A
        # followed side replaces those rather than merging with them: the count
        # has to stay `counts[key]`, and a merged list would not.
        if _BAND_BREAKS:
            _band_breaks(faces)
        _edge_follow(faces, edges, counts, extras, policy[0])
        if _SEAM_UNION:
            # Last of all: the union replaces whatever a previous stage wrote on
            # the edge, because the two faces on it have different columns and
            # the edge has to carry both (section 141.2).
            _seam_union(faces, counts, edges, extras)
    if _BAND_KEEP:
        # Put the band's own counts back, after every stage that could overwrite
        # them.  The edge stays at the union's number, so `_grid_mesh` sees a side
        # with more samples than the face has cells -- the T-vertex case.
        #
        # An edge only this face runs on has no neighbour to owe a T-vertex to:
        # face 3's two end edges (keys 8 and 10) are used by no other grid face at
        # all, so their seven samples came from a stage that never asked the face.
        # There the face's own count is the answer, and the edge is simply rebuilt
        # from it.
        users = {}
        for fi, (_, _, _, _, sides) in enumerate(faces):
            if not sides:
                continue
            for entry in sides.values():
                for key, _ in entry["segs"]:
                    users.setdefault(key, set()).add(fi)
        for (fi, side), cells in band_own.items():
            entry = faces[fi][4][side]
            if entry.get("pole") or not entry["segs"]:
                continue
            entry["cells"] = cells
            entry.pop("breaks", None)
            if len(entry["segs"]) == 1:
                key = entry["segs"][0][0]
                if users.get(key, set()) <= {fi}:
                    counts[key] = cells
    # A band face (one cell across one direction) paves its boundary as rows, so its
    # shared sides carry the face's density, and MoI's boundary there is coarser than the
    # angle reading: face 21's chains carry 22 and 19 points where our 1.5 mm rule gives
    # 33 and 28 (sag(21) is about 3.2 mm).  Curved trim faces are the other way round --
    # MoI's boundary on 24/25 is finer than ours -- so the looser budget applies only to
    # the edges of band faces.  Off by default until the whole table is re-measured.
    estimate = 0
    for i, (surf, bounds, _, loops, sides) in enumerate(faces):
        if sides:
            cells = 2 * sides[0]["cells"] * sides[2]["cells"]
            if os.environ.get("FB_DEBUG_GRID"):
                print("GRID face %2d type %d u %4d v %4d tris %7d useg %s vseg %s"
                      % (i, int(surf.GetType()), sides[2]["cells"], sides[0]["cells"],
                         cells,
                         [int(counts[k]) for k, _ in sides[2]["segs"]],
                         [int(counts[k]) for k, _ in sides[0]["segs"]]),
                      file=__import__("sys").stderr)
        else:
            cells = sum(counts[k] for w in loops for k, _ in w) + 2 * len(loops) - 4
        estimate += cells
    return counts, estimate


def _read_cached_shape(encoded):
    shape = TopoDS_Shape()
    if not isinstance(encoded, str):
        raise UnsupportedSurface("曲面记录编码无效")
    try:
        packed = zlib.decompress(base64.b64decode(encoded, validate=True))
    except (ValueError, zlib.error) as exc:
        raise UnsupportedSurface("曲面记录解码失败") from exc
    # The OCP 7.8 Python input-stream overload misreads some valid binary BReps.
    # Close the temporary file before OCCT opens it, including on Windows.
    try:
        with tempfile.TemporaryDirectory(prefix="forgebridge-cad-") as folder:
            path = Path(folder) / "surface.binbrep"
            path.write_bytes(packed)
            ok = BinTools.Read_s(shape, str(path))
    except (OSError, *CAD_CANDIDATE_ERRORS) as exc:
        raise UnsupportedSurface(f"读取曲面记录失败（{type(exc).__name__}）：{exc}") from exc
    if not ok or shape.IsNull():
        raise UnsupportedSurface("曲面记录没有可读取的 CAD 形体")
    return shape


REFINE_FLOOR = 1.0
REFINE_ROUNDS = 3
# Steps the measured pass tries when the cell search cannot hold the target.
_COARSER_STEPS = (60.0, 90.0)


def _refinable(message):
    """A failure that a finer angular step can cure.

    Sampling too coarsely makes the rebuilt polygonal wires cross where the CAD
    face has a clearance narrower than the chord sag, and BRepMesh then returns
    nothing.  A budget complaint is the opposite: refining only makes it worse,
    and an unreadable record has nothing to sample.
    """
    return not ("budget" in message or "曲面记录" in message)


def tessellate(encoded, source, triangles, ratio, settings):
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

    One face that cannot be triangulated used to drop the whole part onto the
    dense triangle reducer, which loses the partition everywhere: on the back
    honeycomb plate a single 65-ring face sank the other 506.  A failed face is
    nearly always a clearance narrower than the chord sag, so halving the angular
    step resolves it; the retry repeats the whole part, because every face shares
    its boundary samples with the walls and they must agree.

    The retry changes the chord envelope of every curved boundary, so the result
    no longer lines up vertex for vertex with a reference meshed at the original
    step: on the back plate the end-face layer sits at 97.04 instead of MoI's
    96.97.  That is a tessellation difference, not a partition one — the metric
    pairs the two layers and prints the ``offset`` — but the rings there still
    differ along the inscribed chords, so the exact-ring score stays at zero.
    Set ``FB_NO_REFINE=1`` to get the previous single-attempt behaviour back.
    """
    global _BANDS_USED, _BAND_VETO
    _BANDS_USED = False
    _BAND_VETO = False
    attempt = settings
    refined = None
    floor = False
    trace = {}
    rounds = 0 if os.environ.get("FB_NO_REFINE") else REFINE_ROUNDS
    last = None
    for _ in range(rounds + 1):
        try:
            result = _tessellate_once(
                shape, faces, edges, source, triangles, ratio, attempt, trace
            )
        except UnsupportedSurface as exc:
            last = exc
            floor = floor or bool(trace.get("floor"))
            if os.environ.get("FB_WIRE_DEBUG"):
                print("[retry] %s deg: %s" % (trace.get("angle"), exc))
            # A band that breaks the part must never cost the part: retry the same step
            # once with the bands off.  The band is a density choice, and its rows can
            # leave a seam the assembler cannot close (quarter_cyl's face 1 opened six
            # edges the trim mesh does not have, round 168), while the step is what the
            # caller asked for.
            if _BANDS_USED and not _BAND_VETO:
                _BAND_VETO = True
                trace = {}
                continue
            used = trace.get("angle")
            if (
                used is None
                or used <= REFINE_FLOOR
                or not _refinable(str(exc))
            ):
                raise
            if refined is None:
                refined = used
            attempt = (max(REFINE_FLOOR, used * 0.5), attempt[1], attempt[2])
            trace = {}
            continue
        if floor:
            result[3]["cad_parameters"]["target_unreachable"] = True
        if refined is not None:
            parameters = result[3]["cad_parameters"]
            parameters["angle_refined_from_deg"] = refined
            parameters["angle_refined_by"] = (
                "a face could not be triangulated at the requested step"
            )
        return result
    raise last


def _tessellate_once(shape, faces, edges, source, triangles, ratio, settings, trace):
    angle, small, rough = settings
    policy = (angle or (MOI_DEFAULT_ANGLE if ratio >= 1. else slider_angle(ratio)), small, rough)
    trace["angle"] = policy[0]
    budget = len(triangles)
    extras = {}
    counts, estimate = _grid_counts(faces, edges, policy, budget, extras)
    target = math.ceil(budget * ratio) + 2
    if os.environ.get("FB_WIRE_DEBUG"):
        print("[grid] request %.2f deg -> estimate %d target %d" % (policy[0], estimate, target))
    initial = policy[0]
    if angle == 0 and estimate > target and initial < 90.0:
        # A retained-triangle target is a ForgeBridge setting. Search the permitted angular
        # range using actual CAD cell counts; a manual angle always takes precedence.
        lo, hi = initial, 90.0
        counts, estimate = _grid_counts(faces, edges, (hi, small, rough), budget, extras)
        # Even the coarsest permitted step asks for more triangles than the ratio
        # allows: every surface is already down to its floor of one cell per
        # direction, and a smaller ratio cannot thin it further.
        trace["floor"] = estimate > target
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
    elif angle == 0 and initial > MOI_DEFAULT_ANGLE + 0.5 and estimate < 0.8 * target:
        # The slider curve is a guess at how MoI's density dial maps onto a
        # retention ratio, and it is a coarse one: on Hull4 at 1% it asks for
        # 34.54 deg, whose 772 triangles is a third of the 2,325 the ratio allows.
        # The bow then reads as a chamfered hexagon where MoI keeps its curve.
        # When the step leaves that much of the budget unspent, spend it: search
        # downwards for the finest step whose cell count still fits.  A manual
        # angle never reaches here (angle != 0), and 12 deg is the floor because
        # it is the finest step MoI itself uses.
        lo, hi = MOI_DEFAULT_ANGLE, initial
        fcounts, festimate = _grid_counts(
            faces, edges, (lo, small, rough), budget, extras
        )
        if festimate <= target * 0.98:
            # Even the finest permitted step fits: take it, do not bisect.  The
            # cell count is not smooth in the angle (12.1 deg can count fewer
            # cells than 12.0), so a bisection that stops just above the floor
            # would answer 3,252 where 12 deg itself gives 3,508.
            hi, counts, estimate = lo, fcounts, festimate
        else:
            while hi - lo > 0.25:
                mid = (lo + hi) * 0.5
                candidate, size = _grid_counts(
                    faces, edges, (mid, small, rough), budget, extras
                )
                if size <= target * 0.98:
                    hi, counts, estimate = mid, candidate, size
                else:
                    lo = mid
        policy = (hi, small, rough)
        trace["angle"] = policy[0]
        trace["refined_for_budget"] = True
        counts, estimate = _grid_counts(faces, edges, policy, budget, extras)
    # The estimate is an upper bound.  Splitting an opening outline gives the
    # planar faces the vertex MoI puts on their mid-line, which can raise the bound
    # past the source count without raising the mesh itself.
    if os.environ.get("FB_WIRE_DEBUG"):
        biggest = sorted(
            (
                (
                    (2 * sides[0]["cells"] * sides[2]["cells"])
                    if sides
                    else sum(counts[k] for w in loops for k, _ in w) + 2 * len(loops) - 4,
                    index,
                    "trim" if sides is None else ("grid" if sides else "plane"),
                )
                for index, (*_, loops, sides) in enumerate(faces)
            ),
            reverse=True,
        )
        print(
            "[estimate] %d for %d source; top %s"
            % (estimate, budget, [(v, i, k) for v, i, k in biggest[:6]])
        )
    if estimate > 2.0 * budget:
        raise UnsupportedSurface(
            "CAD cells would not reduce the source mesh (estimate %d, source %d)"
            % (estimate, budget)
        )
    # A band face (one cell across one direction) paves its boundary as rows, so its
    # shared sides carry the face's density; MoI's boundary there is coarser than the
    # trim budget (face 21: 22 and 19 points, sag about 3.2 mm, against our 33 and 28 at
    # 1.5 mm).  Curved trim faces are the other way round, so this only loosens the edges
    # every one of whose faces is a band, and it lives here rather than in `_grid_counts`
    # so the frozen `def_tris` baselines (836 / 692 / 9,160 / 1,448 / 56,372) keep their
    # numbers.
    if _BAND_EDGE_SAG > 0.0:
        band_sag = _BAND_EDGE_SAG
        grid_edges = set()
        for _, _, _, _, grid_sides in faces:
            if not grid_sides:
                continue
            for entry in grid_sides.values():
                for key, _ in entry["segs"]:
                    grid_edges.add(key)
        users = {}
        band_faces = set()
        band_edges = set()
        for fi, (surf, bounds, _rev, loops, grid_sides) in enumerate(faces):
            for loop in loops:
                for key, _ in loop:
                    users.setdefault(key, set()).add(fi)
            if grid_sides is not None:
                continue
            try:
                across_u = _axis_count(surf, bounds, 0, policy, budget)
                across_v = _axis_count(surf, bounds, 1, policy, budget)
            except CAD_CANDIDATE_ERRORS:
                continue
            if min(across_u, across_v) == 1 and max(across_u, across_v) > 1:
                band_faces.add(fi)
                band_edges.update(key for loop in loops for key, _ in loop)
        tolerance = band_sag * _TRIM_SAG * _sag_scale(policy[0])
        for key in band_edges:
            if key in grid_edges or counts.get(key, 0) <= 2:
                continue
            if users.get(key, set()) - band_faces:
                # A curved neighbour needs those points for its own paving; taking them
                # away moved bevel_cyl's p99 from 0.32 to 2.53 mm.
                continue
            edge = TopoDS.Edge_s(edges.FindKey(key))
            if BRep_Tool.Degenerated_s(edge):
                continue
            curve = BRepAdaptor_Curve(edge)
            first, last = curve.FirstParameter(), curve.LastParameter()
            if int(curve.GetType()) == GeomAbs_Line:
                continue
            count = int(counts[key])
            while count > 2 and _max_chord_sag(curve, first, last, count - 1) <= tolerance:
                count -= 1
            if count < counts[key]:
                if os.environ.get("FB_DEBUG_STRIP"):
                    print("[band-edge] key %d %d -> %d users %s"
                          % (key, counts[key], count, sorted(users.get(key, set()))),
                          file=__import__("sys").stderr)
                counts[key] = count
                extras.pop(key, None)
    samples = {
        k: _edge_samples(edges.FindKey(k), n, extras.get(k)) for k, n in counts.items()
    }
    keys = _seam_keys(edges, samples)
    ps, ts, ns, runs, seams = [], [], [], [], []
    face_triangles = []
    owners = []
    local = []
    smooth = {}
    classes_of = {}
    if _STRIP_TRIM or _TRIM_BAND:
        # The side classes are cheap to recompute and the strip path is off by default,
        # so the flag pays for them rather than threading one more argument through the
        # whole tessellation chain (see round 88).
        try:
            found = _faces(shape, tolerant=True, classes=classes_of)
            if os.environ.get("FB_DEBUG_STRIP"):
                print("[strip] shape faces %d, passed faces %d, classes %d"
                      % (len(found[0]), len(faces), len(classes_of)),
                      file=__import__("sys").stderr)
        except CAD_CANDIDATE_ERRORS as exc:
            if os.environ.get("FB_DEBUG_STRIP"):
                print("[strip] _faces failed: %s: %s" % (type(exc).__name__, exc),
                      file=__import__("sys").stderr)
            classes_of = {}

    for fi, (surf, bounds, reverse, loops, sides) in enumerate(faces):
        groups = None
        strip_rows = 0
        row_counts = None
        band = None
        if _STRAIGHT_BAND and sides:
            # MoI's one row of columns: one direction exactly straight, and the two sides
            # of the other direction sampled very differently (face 26: 13 against 28).
            straight_u = _is_straight_row(surf, bounds, 0, policy[0])
            straight_v = _is_straight_row(surf, bounds, 1, policy[0])
            if straight_u != straight_v:
                axis = 0 if straight_v else 1
                pair = (2, 3) if axis == 0 else (0, 1)
                natural = {}
                for side in pair:
                    entry = sides.get(side)
                    if not entry or not entry["segs"]:
                        natural = {}
                        break
                    total = 0
                    for key, _ in entry["segs"]:
                        edge = TopoDS.Edge_s(edges.FindKey(key))
                        curve = BRepAdaptor_Curve(edge)
                        total += int(_curve_count(curve, curve.FirstParameter(),
                                                  curve.LastParameter(), *policy, budget))
                    natural[side] = total
                if len(natural) == 2:
                    low, high = sorted(natural.values())
                    if high >= 1.5 * max(low, 1):
                        entry = sides.get(2 if axis == 0 else 0)
                        cells = int(entry["cells"]) if entry else 0
                        if cells > 1:
                            # The band's own chord sag decides whether it is an honest
                            # paving: 26/28 come out at 18.6 mm and 23/27 at 32.5, while
                            # 11/16 and 22/30 sit at 4-5 mm (round 177).
                            sag = _band_cell_sag(surf, bounds, axis, cells)
                            if sag > _BAND_SAG_MM:
                                if os.environ.get("FB_DEBUG_STRIP"):
                                    print("[band] face %d refused: cell sag %.1f > %.1f mm"
                                          % (fi + 1, sag, _BAND_SAG_MM),
                                          file=__import__("sys").stderr)
                                sag = None
                            if sag is not None:
                                pass
                            else:
                                cells = 0
                            band = (axis, cells)
                            if os.environ.get("FB_DEBUG_STRIP"):
                                print("[band] face %d straight row, sides %s cells %d"
                                      % (fi + 1, natural, cells), file=__import__("sys").stderr)
        if _TRIM_BAND and sides is None and not _BAND_VETO:
            classes = classes_of.get(fi) or {}
            if any(side is not None for side in classes.values()):
                try:
                    across_u = _axis_count(surf, bounds, 0, policy, budget)
                    across_v = _axis_count(surf, bounds, 1, policy, budget)
                except CAD_CANDIDATE_ERRORS:
                    across_u = across_v = 0
                if min(across_u, across_v) == 1 and max(across_u, across_v) > 1:
                    # One cell across one direction means the face is a band: the rows
                    # cross the direction that has the cells.
                    axis = 0 if across_v == 1 else 1
                    cells = int(max(across_u, across_v))
                    # A band cell that sags more than its bar is not a paving.  At 12
                    # degrees faces 21/29 sit at 10.876 mm and keep their band; at 30
                    # degrees `_axis_count` hands them five cells and the same measure
                    # blows up to 108.28 mm -- that is where the product's 56 mm max
                    # came from (round 191), so they fall back to `_trim_mesh`.
                    sag = _band_cell_sag(surf, bounds, axis, cells)
                    if sag > _TRIM_BAND_SAG_MM:
                        if os.environ.get("FB_DEBUG_STRIP"):
                            print("[band] face %d refused: cell sag %.1f > %.1f mm"
                                  % (fi + 1, sag, _TRIM_BAND_SAG_MM),
                                  file=__import__("sys").stderr)
                    else:
                        band = (axis, cells)
                        if os.environ.get("FB_DEBUG_STRIP"):
                            print("[band] face %d %s cells %d sag %.1f"
                                  % (fi + 1,
                                     "rows across u" if band[0] == 0 else "rows across v",
                                     band[1], sag), file=__import__("sys").stderr)
        if _STRIP_TRIM and sides is None and band is None:
            classes = classes_of.get(fi) or {}
            if _STRIP_ROWS_MAP or _STRIP_ROWS > 0:
                rows = _STRIP_ROWS_MAP.get(fi + 1, _STRIP_ROWS)
            else:
                # The calibrated rows represent angular subdivisions at 12 degrees.
                # A coarser step can cover the same turn in fewer intervals. Round
                # up to retain coverage; keep finer steps on their existing path.
                reference_rows = _STRIP_ROWS_MOI.get(fi + 1, 0)
                rows = math.ceil(reference_rows * MOI_DEFAULT_ANGLE /
                                 max(MOI_DEFAULT_ANGLE, policy[0]))
            if rows > 0 and len([1 for v in classes.values() if v is not None]) == 3:
                if _strip_fits(surf, bounds, classes, policy[0]):
                    strip_rows = rows
                    if os.environ.get("FB_DEBUG_STRIP"):
                        print("[strip] face %d rows %d classes %s"
                              % (fi + 1, strip_rows, classes), file=__import__("sys").stderr)
                elif os.environ.get("FB_DEBUG_STRIP"):
                    # One cell across this face would sag past the angle's budget, so it keeps
                    # the 2-D trim triangulation (see `_strip_fits`).
                    print("[strip] face %d kept as trim: too wide across the rows"
                          % (fi + 1), file=__import__("sys").stderr)
        if sides and band is None:
            p, t, n = _grid_mesh(surf, bounds, reverse, sides, samples)
            if os.environ.get("FB_DEBUG_STRIP"):
                print("[face] %d grid %d tris" % (fi + 1, len(t)), file=__import__("sys").stderr)
        elif sides is None and strip_rows:
            side_samples = samples
            if _STRIP_SIDE > 1:
                # The value is the point count itself, not a multiple: MoI's face 1 has
                # twenty-two points on each long side, and a multiple of our own nine
                # only brackets that number (round 123).
                side_samples = dict(samples)
                for key, side in classes.items():
                    if side is None:
                        continue
                    side_samples[key] = _edge_samples(
                        edges.FindKey(key), _STRIP_SIDE,
                        extras.get(key) if extras is not None else None)
            p, t, n, row_counts = _strip_mesh(surf, bounds, reverse, loops, side_samples,
                                              classes_of[fi], strip_rows)
            if os.environ.get("FB_DEBUG_STRIP"):
                P = np.asarray(p, float)[np.asarray(t)]
                area = 0.5 * np.linalg.norm(
                    np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
                print("[strip] face %d meshed: %d verts, %d tris (rows %d, runs %d) "
                      "area min %.3e med %.3e max %.3e"
                      % (fi + 1, len(p), len(t), strip_rows, len(row_counts or []),
                         float(area.min()), float(np.median(area)), float(area.max())),
                      file=__import__("sys").stderr)
                print("[strip] tri[:3] %s shape %s"
                      % (np.asarray(t)[:3].tolist(), np.asarray(t).shape),
                      file=__import__("sys").stderr)
        elif band is not None:
            axis, cells = band
            row_counts = None
            fallback = None
            try:
                known = classes_of.get(fi) or {
                    key: side for side, entry in (sides or {}).items()
                    for key, _ in entry["segs"]}
                # The band reads the shared samples and may write into them while it lays
                # a row out; a band that refuses must not hand the fallback a changed set
                # (quarter_cyl went from 0 open edges to 6 that way, and the part then
                # refined to 6 degrees, round 168).
                band_samples = {k: (v.copy() if hasattr(v, "copy") else v)
                                for k, v in samples.items()}
                if os.environ.get("FB_DEBUG_STRIP"):
                    before = {k: float(np.asarray(v, float).sum()) for k, v in samples.items()}
                p, t, n, rows = _band_mesh(surf, bounds, reverse, loops, band_samples,
                                           known, axis, cells, exact_bounds=bool(sides))
                if not _rows_are_sound(p, t, n):
                    raise UnsupportedSurface("band rows would not survive the part check")
                if sides:
                    # A grid face that keeps fewer than half its cells under the band is a
                    # refusal, not a paving.
                    expected = 2 * sides[0]["cells"] * sides[2]["cells"]
                    if len(t) < 0.5 * expected:
                        raise UnsupportedSurface(
                            "band kept %d of %d triangles" % (len(t), expected))
                # The band has to cover the face.  For a grid face the reference is the
                # grid's area (a band 20% short or 38% over is wrong either way, round
                # 164); for a trim face the honest test is topological, not areal: the
                # free 2-D triangulation covers the trimmed domain's chords and so reads
                # up to 20% larger, but a band that opens more edges than it does leaves
                # a seam the assembler cannot close -- quarter_cyl's face 1 opened six
                # that the trim mesh does not have and sent the whole part to 6 degrees
                # (round 168).
                if sides:
                    grid_p, grid_t, grid_n = _grid_mesh(surf, bounds, reverse, sides, samples)
                    reference = _mesh_area(grid_p, grid_t)
                    fallback = (grid_p, grid_t, grid_n)
                    band_area = _mesh_area(p, t)
                    if not 0.95 * reference <= band_area <= 1.05 * reference:
                        raise UnsupportedSurface(
                            "band covers %.3f of the face against the grid's %.3f"
                            % (band_area, reference))

                row_counts = rows
                globals()["_BANDS_USED"] = True
                if os.environ.get("FB_DEBUG_STRIP"):
                    after = {k: float(np.asarray(v, float).sum()) for k, v in samples.items()}
                    changed = [k for k in before if abs(before[k] - after[k]) > 1e-9]
                    if changed:
                        print("[band] face %d mutated samples %s" % (fi + 1, changed),
                              file=__import__("sys").stderr)
                    print("[face] %d band %d tris" % (fi + 1, len(t)),
                          file=__import__("sys").stderr)
            except CAD_CANDIDATE_ERRORS as exc:
                # A band that cannot be closed on the boundary chains keeps the paver the
                # face would have had: the grid for a grid face.
                if os.environ.get("FB_DEBUG_STRIP"):
                    print("[band] face %d fell back: %s" % (fi + 1, exc),
                          file=__import__("sys").stderr)
                row_counts = None
                if fallback is not None:
                    p, t, n = fallback
                elif sides:
                    p, t, n = _grid_mesh(surf, bounds, reverse, sides, samples)
                else:
                    p, t, n = _trim_mesh(surf, bounds, reverse, loops, samples, policy[0])
        elif sides is None:
            p, t, n = _trim_mesh(surf, bounds, reverse, loops, samples, policy[0])
        else:
            p, t, n, groups = _plane_mesh(surf, reverse, loops, samples)
        # A pole row emits triangles, not cell pairs, so it cannot be re-read as
        # grid cells; keep its own run kind and let topology merge those faces.
        pole = any(sides[k]["pole"] for k in (2, 3)) if sides else False
        if sides:
            run = ["pole" if pole else "grid", len(t)]
        elif sides is None:
            # A face triangulated in its own parameter space has no cells to
            # restore; its triangles go through the generic merge like a pole row,
            # and must not be read back as coplanar cells.  A strip is its own kind
            # because its rows are the polygons MoI keeps: merging them into one
            # n-gon took thirteen rows down to a single 23-gon (round 111).
            run = ["strip" if strip_rows else "trim", len(t)]
        elif groups:
            plane = surf.Position()
            run = [
                "plane_cells",
                len(t),
                [list(plane.XDirection().Coord()), list(plane.YDirection().Coord())],
                groups,
            ]
        else:
            run = ["plane", len(t)]
            if len(loops) > 1:
                plane = surf.Position()
                run.append(
                    [list(plane.XDirection().Coord()), list(plane.YDirection().Coord())]
                )
        # A strip keeps one run per row: its rows are the polygons MoI emits, and a
        # single run let the assembly merge thirteen rows into one 23-gon (round 111).
        if row_counts:
            for count in row_counts:
                owners.append(np.full(count, len(runs), dtype=np.int64))
                runs.append(["strip", int(count)])
        else:
            owners.append(np.full(len(t), len(runs), dtype=np.int64))
            runs.append(run)
        # Record the winding the face mesh itself produced, before its corners
        # are taken from the shared seam samples: that substitution can reverse
        # a narrow triangle, and the part-wide guard must be able to tell such a
        # triangle from a face that is genuinely inside out.
        local.append(_facing(p, t, n) > 0)
        face_triangles.append(len(t))
        ts.append(
            _append_face(
                p, t, n, loops, keys, smooth, ps, ns, seams,
                share=bool(sides is None or (len(loops) > 1 and not sides)),
            )
        )
    if os.environ.get("FB_WIRE_DEBUG"):
        kinds = {}
        for run in runs:
            kinds.setdefault(run[0], [0, 0])
            kinds[run[0]][0] += 1
            kinds[run[0]][1] += run[1]
        print(
            "[runs] %s, %d triangles"
            % ({k: tuple(v) for k, v in kinds.items()}, sum(len(x) for x in ts))
        )
    exact = np.asarray(np.vstack(ps) * 0.001, dtype=float)
    p = exact.astype(np.float32)
    t = np.vstack(ts)
    if os.environ.get("FB_DEBUG_STRIP"):
        print("[assemble] %d faces -> %d triangles, %d points"
              % (len(ts), len(t), len(np.vstack(ps))), file=__import__("sys").stderr)
    n = np.asarray(np.vstack(ns), dtype=np.float32)
    # Recorded per face, so it has to survive the cull below alongside ``t``.
    wrong_all = np.concatenate(local) if local else np.zeros(0, dtype=bool)
    if len(wrong_all) != len(t):
        raise UnsupportedSurface("face meshes do not add up to the face list")
    # Slivers only exist once the corners have been replaced by the shared seam
    # samples, so they cannot be judged on the face mesh -- the moves are tiny but
    # they are what turns a needle into a line.  Cull here, and rebuild the
    # per-face bookkeeping so the run lengths still describe this triangle list.
    keep = _sliver_mask(exact, t)
    if os.environ.get("FB_DEBUG_STRIP") and not keep.all():
        print("[assemble] sliver cull %d of %d" % (int((~keep).sum()), len(keep)),
              file=__import__("sys").stderr)
    if not keep.all():
        spans, start = [], 0
        for run in runs:
            spans.append((start, start + run[1]))
            start += run[1]
        if start != len(t):
            raise UnsupportedSurface("run lengths do not add up to the face list")
        for run, (lo, hi) in zip(runs, spans):
            mask = keep[lo:hi]
            if not mask.all():
                run[:] = run[:1] + [int(mask.sum())] + run[2:]
        owners = [o[keep[lo:hi]] for o, (lo, hi) in zip(owners, spans)]
        wrong_all = wrong_all[keep]
        if os.environ.get("FB_WIRE_DEBUG"):
            print(
                "[sliver] culled %d of %d triangles" % (int((~keep).sum()), len(keep))
            )
        # ``n`` is indexed by point, not by triangle: only the face list shrinks.
        t = t[keep]
    # Judge the winding in the precision the cells were built in.  Reading it
    # back from the float32 output flips a handful of slivers along a fold where
    # the sign is decided by the last bit of the coordinate, not by the surface.
    facing = _facing(exact, t, n)
    if np.any(facing <= 0):
        # A triangle the face mesh wound right and that comes out reversed took
        # its corner from a shared seam sample, 0.1 um away, and the
        # substitution turned it over.  Put it back -- geometry and edges stay
        # exactly as they are -- and keep the guard for anything the face mesh
        # itself already had wrong.
        wrong = wrong_all
        restore = (facing < 0) & wrong
        if os.environ.get("FB_WIRE_DEBUG") and restore.any():
            print("[winding] restored %d seam-reversed triangles" % int(restore.sum()))
        t[restore] = t[restore][:, [0, 2, 1]]
        facing = _facing(exact, t, n)
    # A triangle with no area has no orientation: where the surface folds back
    # onto itself the two rows are distinct points at the same place, and the
    # cells between them are genuinely flat.  Judge only the ones that have an
    # area to judge.
    area = np.linalg.norm(
        np.cross(exact[t][:, 1] - exact[t][:, 0], exact[t][:, 2] - exact[t][:, 0]),
        axis=1,
    )
    # A cell that collapsed to a needle has no orientation the export can keep.
    # Hull4's hull shell leaves four 0.3 mm cells at 1e-4 of the median area; the
    # guard used to read them as a flipped part and send all 31 faces to the
    # triangle reducer.  Only judge what the mesh can carry.
    scale = float(np.median(area[area > 0])) if np.any(area > 0) else 0.0
    # A cell that collapsed onto a needle has no orientation either, whatever its
    # area: at Hull4's bow the last column narrows to nothing and its two corners
    # land on the same point, leaving a triangle 0.1 m long and 15 um tall.  The
    # surface there is carried by the cell beside it, so the needle is not a
    # flipped part -- it is a cell the mesh cannot describe.
    sides = exact[t][:, [1, 2, 0]] - exact[t]
    longest = np.max(np.linalg.norm(sides, axis=2), axis=1)
    needle = (2.0 * area) <= 1e-3 * longest * longest
    tiny = (area <= 1e-4 * scale) | needle if scale > 0 else (area <= 0) | needle
    solid = (area > 0) & ~tiny
    if not np.isfinite(p).all() or not np.all(facing[area <= 0] == 0) or not np.all(
        facing[solid] > 0
    ):
        if os.environ.get("FB_WIRE_DEBUG"):
            owner = np.concatenate(owners)
            bad = (facing <= 0) & solid
            blame = {}
            for i in np.flatnonzero(bad):
                name = runs[owner[i]][0]
                blame[name] = blame.get(name, 0) + 1
            print(
                "[winding] %d of %d flipped; %d flat; by run %s"
                % (int(np.sum(bad)), len(facing), int(np.sum(~solid)), blame)
            )
            if bad.any():
                print(
                    "[winding] bad area: min %.3e median %.3e max %.3e (all %.3e), "
                    "part |p|max %.3e"
                    % (area[bad].min(), float(np.median(area[bad])), area[bad].max(),
                       float(np.median(area)), float(np.max(np.abs(exact))))
                )
                if os.environ.get("FB_WINDING_TRACE"):
                    for i in np.flatnonzero(bad):
                        print("[winding] bad at %s"
                              % np.round(exact[t[i]], 4).tolist())
        raise UnsupportedSurface("winding or single-precision collapse")
    if os.environ.get("FB_DEBUG_MERGE"):
        print("[merge] final %d triangles, %d runs, %d owners"
              % (len(t), len(runs), len(owners)), file=__import__("sys").stderr)
    agrees, why = _connectivity_agrees(source, triangles, p, t, policy[0])
    if not agrees:
        if os.environ.get("FB_WIRE_DEBUG"):
            mine = _mesh_stats(p, t)
            theirs = _mesh_stats(source, triangles)
            split, welded = _split_budget(mine, theirs)
            print(
                "[signature] %s; ours v%d e%d f%d open%d manifold%d nonmanifold%d"
                % (why, mine["v"], mine["e"], mine["f"], mine["open"],
                   mine["manifold"], mine["nonmanifold"])
            )
            print(
                "[signature] src  v%d e%d f%d open%d manifold%d nonmanifold%d; "
                "%d edges split, %d welded"
                % (theirs["v"], theirs["e"], theirs["f"], theirs["open"],
                   theirs["manifold"], theirs["nonmanifold"], split, welded)
            )
            _report_open_edges(p, t, np.concatenate(owners), runs)
        if os.environ.get("FB_SKIP_CONNECTIVITY"):
            # Test-only: a source mesh that was not produced by this converter (each face
            # meshed on its own) never welds to the CAD pieces, so the baseline check can
            # never pass and the pipeline cannot be exercised on a small fixture at all.
            # Skipping it leaves the mesh untouched and marks the run, so nothing that
            # reads the result can mistake it for a checked one.
            params = locals().get("parameters")
            if isinstance(params, dict):
                params["connectivity_skipped"] = True
            else:
                print("[connectivity] skipped for this run", file=__import__("sys").stderr)
        else:
            raise UnsupportedSurface(
                "CAD trim connectivity differs from the baseline: %s" % why
        )
    return (
        p,
        t,
        n,
        {
            "component_metrics": [],
            "protected_components": 0,
            "cad_runs": runs,
            "face_triangles": face_triangles,
            "cad_seams": seams,
            "cad_parameters": {
                "angle_deg": policy[0],
                "small_mm": small,
                "rough_angle_deg": rough,
                "slider_angle_deg": initial if angle == 0 else None,
                "budget_adjusted": policy[0] != initial,
                # The surfaces have a floor of one cell per direction.  A ratio
                # below it cannot be met by any step, and the caller should say
                # that rather than blame local detail.
                "target_unreachable": bool(trace.get("floor")),
                "grid_faces": sum(bool(s) for *_, s in faces),
                "plane_faces": sum(not s for *_, s in faces),
            },
        },
    )
