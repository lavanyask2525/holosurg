import time
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(tmp_path_factory, monkeypatch_module=None):
    import os
    d = tmp_path_factory.mktemp("store")
    os.environ["HOLOSURG_STORAGE"] = str(d)
    os.environ["HOLOSURG_DB"] = str(d / "t.db")
    from app.main import app
    return TestClient(app)


def wait_ready(client, sid, timeout=180):
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = client.get(f"/api/studies/{sid}").json()
        if s["status"] in ("ready", "failed"):
            return s
        time.sleep(0.5)
    raise TimeoutError


def test_demo_pipeline(client):
    sid = client.post("/api/demo").json()["id"]
    s = wait_ready(client, sid)
    assert s["status"] == "ready", s["message"]
    keys = {x["key"] for x in s["meta"]["structures"]}
    assert {"skin", "bone", "lesion"} <= keys
    lesion = next(x for x in s["meta"]["structures"] if x["key"] == "lesion")
    assert 8 < lesion["volume_ml"] < 30  # phantom tumour ~16.9 ml

    glb = client.get(f"/api/studies/{sid}/model.glb")
    assert glb.status_code == 200 and glb.content[:4] == b"glTF"

    png = client.get(f"/api/studies/{sid}/slice/axial/40.png")
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"
    assert client.get(f"/api/studies/{sid}/slice/coronal/90.png").status_code == 200

    audit = client.get(f"/api/studies/{sid}/audit").json()
    assert audit["clean"], audit
    assert all(n.startswith("ANON-") for n in audit["patient_names"])
    assert "Doe" not in str(s)


def test_rejects_garbage(client):
    r = client.post("/api/studies", files=[("files", ("a.dcm", b"not dicom" * 10))])
    s = wait_ready(client, r.json()["id"])
    assert s["status"] == "failed"


def test_bad_id(client):
    assert client.get("/api/studies/not-a-uuid").status_code == 400
    assert client.get("/api/studies/00000000-0000-0000-0000-000000000000").status_code == 404
    r = client.get("/..%2f..%2fbackend%2fapp%2fconfig.py")
    assert b"MAX_UPLOAD_BYTES" not in r.content
