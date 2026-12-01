import sys
sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import arc_recursion as ar, cut_model as cm, replay as rp
region = ar.load(288)
regs = [region]
for u in [u for u, _, _ in cm.VERTICALS]:
    rp.apply_line(regs, u, "V")
print("after 12 verticals: %d regions" % len(regs))
for r in sorted(regs, key=lambda q: rp.box(q)[0]):
    b = rp.box(r)
    print("  u %6.1f..%6.1f v %5.1f..%5.1f rings %d  %s"
          % (b + (len(r), [len(x['pts']) for x in r])))
