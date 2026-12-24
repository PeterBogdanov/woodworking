import os
import json
import subprocess
import sys

import pytest

def test_trace_sample():
    # trace.py тянет cv2/shapely/pydantic — их нет в requirements.txt
    pytest.importorskip("cv2")
    pytest.importorskip("shapely")
    pytest.importorskip("pydantic")
    # Run the trace script on the provided sample image
    cmd = [sys.executable, "-m", "boardcam.trace", os.path.join("tests", "fixtures", "sketch.jpg"),
           "--size", "200x200", "--thickness", "22", "--pocket-depth", "12", "--rotate", "90", "--out", "out_test", "--debug"]
    result = subprocess.run(cmd, cwd=os.path.abspath(os.path.join(os.path.dirname(__file__), "..")), capture_output=True, text=True)
    assert result.returncode == 0, f"Trace script failed: {result.stderr}\n{result.stdout}"
    # Verify output files exist
    out_dir = os.path.join(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")), "out_test")
    assert os.path.isfile(os.path.join(out_dir, "board.scad"))
    assert os.path.isfile(os.path.join(out_dir, "trace.json"))
    # Load trace.json and check basic metrics
    with open(os.path.join(out_dir, "trace.json"), "r") as f:
        data = json.load(f)
    assert data.get("outline_pts"), "No outline points"
    # The hatched pocket is read whole and keeps its distance to the edge
    assert data["pocket_pts"] and data["metrics"]["pocket_area_cm2"] > 40
    assert data["metrics"]["measured_min_wall_mm"] >= 10
