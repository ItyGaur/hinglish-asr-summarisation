"""Builds Hinglish_App_Colab.ipynb (run: python colab/build_colab.py)."""
import nbformat as nbf
from pathlib import Path

cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip("\n")))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip("\n")))

md(r"""
# Hinglish tutorial summariser: demo on Colab

Runs the app on a free T4 GPU and gives you **two public links**:
- **App** (Streamlit): upload a tutorial, run the four recognisers, read transcripts, confidence, screen text, summaries, downloads
- **Dashboard**: compare the summaries side by side, plus your paper's benchmark results

**Before you start**
1. Runtime → Change runtime type → **T4 GPU**.
2. Put `hinglish_app.zip` (the app I sent) in your Google Drive, in `MyDrive/`.
3. Your Phase 1 folder `MyDrive/hinglish_whisper/` must contain `whisper-small-hinglish-ct2/` (your fine-tuned model).

Run the cells in order. The first run takes ~15 min (installs + converting Trelis once); later sessions ~5 min.
""")

code(r"""
!nvidia-smi --query-gpu=name,memory.total --format=csv || echo "⚠️ No GPU: Runtime → Change runtime type → T4 GPU"
from google.colab import drive
drive.mount('/content/drive')
""")

md("### Settings")
code(r"""
import os
APP_ZIP   = "/content/drive/MyDrive/hinglish_app.zip"
P1_DIR    = "/content/drive/MyDrive/hinglish_whisper"
APP_DIR   = "/content/hinglish_app"
ENV = {
    "OURS_MODEL_DIR":   f"{P1_DIR}/whisper-small-hinglish-ct2",
    "TRELIS_MODEL_DIR": f"{P1_DIR}/trelis-ct2",        # converted once, then kept on Drive (~3 GB)
    "JOBS_DIR":         f"{P1_DIR}/app_jobs",          # your jobs survive the session
    "SUMMARISER":       "qwen",                         # the paper's Qwen2.5-7B, 4-bit
    "DEVICE":           "cuda",
    "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True",
}
# APP_FAKE = "1" tries the interface with fake models in 1 minute (no GPU needed)
ENV["APP_FAKE"] = "0"
os.environ.update(ENV)
assert os.path.exists(APP_ZIP), f"Upload hinglish_app.zip to {APP_ZIP}"
assert os.path.exists(f"{ENV['OURS_MODEL_DIR']}/model.bin") or ENV["APP_FAKE"] == "1", \
    f"Your fine-tuned model is not at {ENV['OURS_MODEL_DIR']} (it is made by Phase 1, Stage 3)"
print("✅ Settings OK")
""")

md("### Install (~3 min)")
code(r"""
!rm -rf {APP_DIR} && mkdir -p /content/_app && unzip -q -o "{APP_ZIP}" -d /content/_app && mv /content/_app/hinglish_app {APP_DIR}
!apt-get -qq install -y tesseract-ocr > /dev/null
!pip install -q faster-whisper==1.2.1 av==16.0.1 ctranslate2 bitsandbytes accelerate "transformers>=4.57" pytesseract imagehash wordfreq jiwer fastapi uvicorn python-multipart streamlit openai
print("✅ Installed")
""")

md("### Convert Trelis to faster-whisper format (first time only, ~5–10 min)")
code(r"""
if os.environ["APP_FAKE"] != "1" and not os.path.exists(f"{ENV['TRELIS_MODEL_DIR']}/model.bin"):
    !cd {APP_DIR} && python scripts/prepare_models.py --trelis
else:
    print("✅ Trelis already converted (or fake mode)")
""")

md(r"""
### Start the backend
Starts the FastAPI backend (models, job queue) once. Re-running this cell leaves a running backend alone.
""")
code(r"""
import subprocess, time, re, requests, os
os.makedirs("/content/logs", exist_ok=True)
if not os.path.exists("/content/cloudflared"):
    !wget -q -O /content/cloudflared https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 && chmod +x /content/cloudflared

def start(cmd, log):
    return subprocess.Popen(cmd, shell=True, cwd=APP_DIR, stdout=open(log, "w"), stderr=subprocess.STDOUT, env=os.environ.copy())

def up(url):
    try:
        return requests.get(url, timeout=2).ok
    except Exception:
        return False

if not up("http://localhost:8000/api/info"):
    subprocess.run(["pkill", "-f", "uvicorn api:app"])
    start("uvicorn api:app --host 0.0.0.0 --port 8000", "/content/logs/api.log")
    for _ in range(90):
        if up("http://localhost:8000/api/info"):
            break
        time.sleep(1)
print("✅ Backend running" if up("http://localhost:8000/api/info") else "❌ Backend did not start: run the log cell below")
""")

md(r"""
### Get the links
Asks Cloudflare for two free public links. Cloudflare sometimes refuses with **status 429** (too many requests from Colab's shared machines): this cell then waits and retries. If it still fails, it gives you **Colab's private links** instead (they open only in this browser, signed in to this Google account), so the demo still works.

You can re-run **only this cell** at any time: the backend and your jobs are not touched.
""")
code(r"""
from google.colab.output import eval_js
TUNNELS = globals().get("TUNNELS", {})

def colab_link(port):
    return eval_js(f"google.colab.kernel.proxyPort({port})").rstrip("/")

def tunnel(port, log, tries=5):
    old = TUNNELS.pop(port, None)
    if old:
        old.kill()
    for i in range(tries):
        p = subprocess.Popen(f"/content/cloudflared tunnel --no-autoupdate --url http://localhost:{port}", shell=True,
                             stdout=open(log, "w"), stderr=subprocess.STDOUT)
        for _ in range(40):
            time.sleep(1)
            text = open(log).read()
            m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", text)
            if m:
                TUNNELS[port] = p
                return m.group(0)
            if "provisioning failed" in text or p.poll() is not None:
                break
        p.kill()
        if i < tries - 1:
            wait = 20 * (i + 1)
            print(f"   ⏳ Cloudflare busy for port {port} (try {i + 1}/{tries}), retrying in {wait} s ...")
            time.sleep(wait)
    return None

assert up("http://localhost:8000/api/info"), "Backend is not running: run the cell above first"
API_URL = tunnel(8000, "/content/logs/tunnel_api.log")
DASH_URL = f"{API_URL}/dashboard/" if API_URL else f"{colab_link(8000)}/dashboard/"
os.environ["DASHBOARD_URL"] = DASH_URL

subprocess.run(["pkill", "-f", "streamlit run"])
time.sleep(1)
start("streamlit run streamlit_app.py --server.port 8501 --server.headless true "
      "--server.enableCORS false --server.enableXsrfProtection false", "/content/logs/streamlit.log")
for _ in range(60):
    if up("http://localhost:8501"):
        break
    time.sleep(1)
UI_URL = tunnel(8501, "/content/logs/tunnel_ui.log") or colab_link(8501)

if API_URL and "trycloudflare" in UI_URL:
    print("🌍 Public links (work on any device):")
else:
    print("🔒 Cloudflare is refusing free links right now, so some links below are Colab's private links:")
    print("   they open only in THIS browser, signed in to this Google account. Re-run this cell later for public links.")
print("🎙️ App (Streamlit):      ", UI_URL)
print("📊 Comparison dashboard: ", DASH_URL)
if API_URL:
    print("🔧 API docs:             ", f"{API_URL}/docs")
print("\nKeep this notebook open while you use the app. Jobs are saved in", ENV["JOBS_DIR"])
""")

md(r"""
### If something does not work
Run this cell to see the last lines of each log.
- A link that shows *"Bad gateway"* usually means the server is still starting: wait 30 s and reload.
- `status 429` in **tunnel_api** or **tunnel_ui**: Cloudflare's free-link limit. Wait a few minutes and re-run **Get the links** only, or use the private links it prints.
- Colab disconnected? Run all cells again; finished jobs are kept on Drive.
""")
code(r"""
for f in ["api", "streamlit", "tunnel_api", "tunnel_ui"]:
    print(f"===== {f} =====")
    !tail -n 15 /content/logs/{f}.log
""")

md(r"""
### Test videos
Use **Hindi** tutorials from the Spoken Tutorial project (the same source as MUCS 2021, licence CC BY-SA):
1. Open https://spoken-tutorial.org/tutorial-search/
2. Choose a FOSS (for example *C and Cpp*, *Linux*, *LibreOffice Writer*, *Thunderbird*) and **Language: Hindi**
3. Open a tutorial. The **Download** button now needs a free login. Without logging in: press **Ctrl+U** on the tutorial page, search for `.webm`, and put `https://spoken-tutorial.org` in front of the `/media/videos/...` link you find. Then download it here:
   `!wget -O /content/tutorial1.webm "https://spoken-tutorial.org/media/videos/.../Name-Hindi.webm"`
4. Other options: record your own 5-minute Hinglish screen tutorial (Win+Alt+R on Windows, Cmd+Shift+5 on Mac), or upload a MUCS test recording (audio only, so the screen-text step is skipped).

For a fair test, prefer tutorials that are **not** among your 25 benchmark windows, or note that they are.
""")

nb = nbf.v4.new_notebook()
nb.cells = cells
nb.metadata["accelerator"] = "GPU"
nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3"}
out = Path(__file__).with_name("Hinglish_App_Colab.ipynb")
nbf.write(nb, out)
print("wrote", out)
