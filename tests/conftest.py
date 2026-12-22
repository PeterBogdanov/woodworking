"""Keep tests out of the real user job directory (~/boardcam-data/jobs)."""
import os
import tempfile

_USER_JOBS = tempfile.TemporaryDirectory(prefix="boardcam-test-jobs-")
os.environ["BOARDCAM_JOBS_DIR"] = _USER_JOBS.name
