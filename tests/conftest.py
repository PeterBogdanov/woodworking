"""Keep tests out of the real user job directory (~/boardcam-data/jobs) and out of each other's way."""
import os
import sys
import tempfile

_USER_JOBS = tempfile.TemporaryDirectory(prefix="boardcam-test-jobs-")
os.environ["BOARDCAM_JOBS_DIR"] = _USER_JOBS.name

# The program loads scad.text late, and it keeps the OpenScad it finds then. Loaded here, it cannot keep
# the replacement of a test for all tests after it.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import boardcam.scad.text  # noqa: E402,F401
