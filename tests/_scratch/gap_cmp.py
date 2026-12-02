import sys
sys.path.insert(0, "tests/_scratch")
from gap_check import check
for name in sys.argv[1:]:
    check(name)
