"""End-to-end test in fake mode (no models): python tests/test_app.py"""
import os, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["APP_FAKE"] = "1"
os.environ["JOBS_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from fastapi.testclient import TestClient
import api
from core import summarise

# the app's prompt must be the paper's (Phase 2 notebook) prompt
p2 = Path("/home/claude/Phase2_Summary_Benchmark.ipynb")
if p2.exists():
    import ast, nbformat
    src = [c.source for c in nbformat.read(str(p2), 4).cells if "SUM_TEMPLATE_EN = (" in c.source][0]
    node = [n for n in ast.parse(src).body if isinstance(n, ast.Assign) and n.targets[0].id in ("SUM_TEMPLATE_EN", "SUM_SYSTEM")]
    ns = {}
    for n in node:
        exec(ast.get_source_segment(src, n), ns)
    assert ns["SUM_TEMPLATE_EN"] == summarise.SUM_TEMPLATE_EN and ns["SUM_SYSTEM"] == summarise.SUM_SYSTEM, "prompt differs"

tmp = Path(tempfile.mkdtemp())
video = tmp / "demo.mp4"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=5", "-f", "lavfi",
                "-i", "sine=frequency=300", "-t", "40", "-pix_fmt", "yuv420p", "-shortest", str(video)], check=True)
audio = tmp / "demo.mp3"
subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-vn", str(audio)], check=True)

with TestClient(api.app) as c:
    info = c.get("/api/info").json()
    assert info["fake"] and set(info["models"]) == {"whisper-small", "ours", "large-v3", "trelis"}
    assert c.get("/dashboard/").status_code == 200
    r = c.post("/api/jobs", files={"file": ("demo.txt", b"x")})
    assert r.status_code == 400
    ref = "नमस्ते इस tutorial में हम terminal में gcc command के बारे में सीखेंगे सबसे पहले terminal open करें"
    j1 = c.post("/api/jobs", files={"file": ("demo.mp4", video.read_bytes())},
                data={"models": "whisper-small,ours,large-v3,trelis", "ocr": "true", "screen_mode": "auto",
                      "reference": ref}).json()["id"]
    j2 = c.post("/api/jobs", files={"file": ("demo.mp3", audio.read_bytes())},
                data={"models": "ours,trelis", "ocr": "true", "screen_mode": "novel"}).json()["id"]
    for jid in (j1, j2):
        for _ in range(120):
            st = c.get(f"/api/jobs/{jid}").json()["status"]
            if st["state"] in ("done", "error"):
                break
            time.sleep(0.5)
        assert st["state"] == "done", st
    res = c.get(f"/api/jobs/{j1}").json()["result"]
    assert len(res["models"]) == 4 and len(res["clips"]) == 5
    assert res["models"]["whisper-small"]["stats"]["gate_open"] and not res["models"]["trelis"]["stats"]["gate_open"]
    kinds = {(s["source"], s["screen"]) for s in res["summaries"]}
    assert ("whisper-small", "novel") in kinds and ("trelis", "skipped") in kinds and ("reference", "skipped") in kinds
    assert res["screen"]["cleaned_lines"] >= 2 and "gcc" in res["screen"]["cleaned"]
    assert res["compare"]["reference_metrics"]["trelis"]["WER"] < res["compare"]["reference_metrics"]["whisper-small"]["WER"]
    assert res["compare"]["terms"]["terms"] and res["compare"]["similarity"]
    res2 = c.get(f"/api/jobs/{j2}").json()["result"]
    assert res2["kind"] == "audio" and res2["screen"] is None and all(s["screen"] == "none" for s in res2["summaries"])
    for f in ["zip", "audio", "summaries.md", "clips.csv", "result.json", "transcript_ours.srt"]:
        assert c.get(f"/api/jobs/{j1}/file/{f}").status_code == 200, f
    assert c.get(f"/api/jobs/{j1}/file/../../etc/passwd").status_code == 404
    assert len(c.get("/api/jobs").json()) == 2
    print("job dir:", os.environ["JOBS_DIR"], j1)
print("ALL APP TESTS PASSED")
