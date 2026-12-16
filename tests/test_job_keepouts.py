# -*- coding: utf-8 -*-
from boardcam.jobs.jobfile import JobError, validate_job
import pytest

def _job(kos):
    return {"schema": 1, "name": "t", "shape": "tray", "options": {"keepouts": kos}}

def test_valid_keepouts():
    kos = [
        {"id":"a","kind":"rect","x0":0,"y0":0,"x1":20,"y1":15,"z":10},
        {"id":"b","kind":"circle","cx":50,"cy":50,"r":5},
        {"id":"c","kind":"polygon","points":[[0,0],[10,0],[10,10]],"z":0}
    ]
    result = validate_job(_job(kos))
    assert len(result["options"]["keepouts"]) == 3

def test_kind_defaults_to_rect():
    kos = [{"x0":0,"y0":0,"x1":1,"y1":1}]
    result = validate_job(_job(kos))
    assert len(result["options"]["keepouts"]) == 1

def test_no_keepouts_key():
    job = {"schema": 1, "name": "t", "shape": "tray"}
    result = validate_job(job)
    assert "keepouts" not in result["options"]

@pytest.mark.parametrize("kos,expected_code,expected_params", [
    ("notalist", "errors.job.keepouts", None),
    ([5], "errors.job.keepout", {"n": 1, "why": "object"}),
    ([{"id": "", "x0":0,"y0":0,"x1":1,"y1":1}], "errors.job.keepout", {"n": 1, "why": "id"}),
    ([{"id":"a","x0":0,"y0":0,"x1":1,"y1":1},{"id":"a","x0":0,"y0":0,"x1":1,"y1":1}], "errors.job.keepout", {"n": 2, "why": "id"}),
    ([{"kind":"star"}], "errors.job.keepout", {"n": 1, "why": "kind"}),
    ([{"x0":0,"y0":0,"x1":"1","y1":1}], "errors.job.keepout", {"n": 1, "why": "rect"}),
    ([{"x0":5,"y0":0,"x1":1,"y1":1}], "errors.job.keepout", {"n": 1, "why": "rect"}),
    ([{"x0":0,"y0":0,"x1":True,"y1":1}], "errors.job.keepout", {"n": 1, "why": "rect"}),
    ([{"x0":0,"y0":0,"x1":float("nan"),"y1":1}], "errors.job.keepout", {"n": 1, "why": "rect"}),
    ([{"kind":"circle","cx":0,"cy":0,"r":0}], "errors.job.keepout", {"n": 1, "why": "circle"}),
    ([{"kind":"polygon","points":[[0,0],[1,1]]}], "errors.job.keepout", {"n": 1, "why": "polygon"}),
    ([{"kind":"polygon","points":[[0,0],[1,1],[2]]}], "errors.job.keepout", {"n": 1, "why": "polygon"}),
    ([{"x0":0,"y0":0,"x1":1,"y1":1,"z":-1}], "errors.job.keepout", {"n": 1, "why": "z"}),
])
def test_invalid_keepouts(kos, expected_code, expected_params):
    with pytest.raises(JobError) as exc_info:
        validate_job(_job(kos))
    assert exc_info.value.code == expected_code
    assert exc_info.value.params == expected_params
