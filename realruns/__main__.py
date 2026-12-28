"""python -m realruns estimate | dry | run | report"""

import sys

from .driver import main
from .run import SPEC

sys.exit(main(SPEC))
