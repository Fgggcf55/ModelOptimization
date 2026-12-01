import sys
sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import arc_recursion as ar, line_class as lc
region = ar.load(288)
boxes = lc.openings(region)
ref_short = {194.5, 304.5}
print(" ring   u0..u1            v0..v1        uc     vc    band")
for o in sorted(boxes, key=lambda o: (o["u0"], o["v0"])):
    band = "lower" if o["v1"] < 30 else ("upper" if o["v0"] > 45 else "both")
    print("  %-4d %6.1f..%6.1f  %5.1f..%5.1f  %6.1f %6.1f  %s"
          % (o["ring"], o["u0"], o["u1"], o["v0"], o["v1"], o["uc"],
             0.5*(o["v0"]+o["v1"]), band))
print("\n  24 openings: lower %d, upper %d, both %d" % (
    sum(1 for o in boxes if o["v1"] < 30), sum(1 for o in boxes if o["v0"] > 45),
    sum(1 for o in boxes if not (o["v1"] < 30 or o["v0"] > 45))))
