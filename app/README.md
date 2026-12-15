# Hinglish tutorial summariser

Upload a Hinglish tutorial video (or audio). The app transcribes it with **four recognisers**, reads the **screen text**, writes **English summaries** with the paper's summariser, and shows how the results differ.

| Part | What you use it for | Address (local) |
|---|---|---|
| **Streamlit app** | Upload, run, read transcripts clip by clip, confidence, screen text, summaries, downloads | http://localhost:8501 |
| **Comparison dashboard** | Summaries side by side, which terms reach which summary, how screen text changed them, and the paper's benchmark | http://localhost:8000/dashboard/ |
| **Backend (FastAPI)** | Job queue, models, files; used by both front ends | http://localhost:8000/docs |

## What it does

1. **Audio**: ffmpeg → 16 kHz mono; Silero voice-activity clips of at most 15 s (paper pipeline). All recognisers get the *same* clips, so their transcripts line up row by row.
2. **Recognisers** (faster-whisper, beam 5, temperature 0, language `hi`):
   - whisper-small (base)
   - **whisper-small fine-tuned by you** (Phase 1)
   - whisper-large-v3
   - Trelis whisper-hinglish-preview (large-v3 fine-tuned for Hinglish)
3. **Confidence**: per clip average log-probability (low below −1.0) and repetition loops (compression ratio above 2.4): Whisper's own thresholds.
4. **Screen text** (videos): one frame every 2 s, Tesseract OCR, the paper's frozen cleaning rules, then the Phase 3 novelty filter (drops lines the speaker already said, including cross-script matches like *click* = क्लिक).
5. **Summaries**: Qwen2.5-7B-Instruct, 4-bit, greedy, the paper's exact prompt. Screen-text options:
   - *Auto* (default): add only the screen lines the speaker did not already say, and only when the recogniser
     falls into repetition loops or its confidence is low. In Phase 3 this kept the gain for a weak recogniser
     (whisper-small +0.05) while keeping good recognisers near zero loss (ours −0.01, large-v3 +0.02).
     These are trends: not significant after correction, one judging pass.
   - *Always new lines*, *Always cleaned* (the paper's original setting), or *Off*.
   OCR runs for every video, so the screen text is always shown in its own tab.
6. **Comparisons**: words that only one recogniser produced, script mix, disagreement between recognisers (snWER), WER/snWER against a human transcript if you paste one, term coverage and similarity between summaries.
7. **Downloads**: zip with transcripts (.txt and .srt subtitles per recogniser), summaries (.md), clip table (.csv), screen text and the full JSON.

## Run on Colab (demo)

1. Upload `hinglish_app.zip` to `MyDrive/`.
2. Open `colab/Hinglish_App_Colab.ipynb` in Colab with a **T4 GPU** and run the cells.
3. The last cell prints two public links (app and dashboard).

It uses your Phase 1 model straight from Drive (`MyDrive/hinglish_whisper/whisper-small-hinglish-ct2`) and converts Trelis once into `MyDrive/hinglish_whisper/trelis-ct2`.

## Run locally

Needs Python 3.10+, **ffmpeg** and **tesseract** (`sudo apt install ffmpeg tesseract-ocr`, or `brew install ffmpeg tesseract` on macOS; Windows: install both and add them to PATH).

```bash
cd hinglish_app
python -m venv .venv && source .venv/bin/activate       # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# try the interface with fake models first (1 minute, no downloads)
APP_FAKE=1 ./run_local.sh                               # Windows: set APP_FAKE=1 && run_local.bat
```

Then get the real models once:

```bash
# 1. your fine-tuned model: download whisper-small-hinglish-ct2.zip from
#    Google Drive → hinglish_whisper/  (made by Phase 1, Stage 3)
python scripts/prepare_models.py --ours ~/Downloads/whisper-small-hinglish-ct2.zip
# 2. Trelis (needs ~8 GB RAM, 5-10 min)
python scripts/prepare_models.py --trelis
# 3. optional: pre-download whisper-small and large-v3 (they also download on first use)
python scripts/prepare_models.py --base

./run_local.sh
```

**With an NVIDIA GPU** (8 GB+): everything runs as in the paper.
**Without a GPU**: the recognisers run on the CPU (int8). whisper-small is fine; large-v3 and Trelis take several minutes per minute of audio, so pick fewer recognisers for long videos. Qwen needs a GPU, so the app uses an API summariser instead:

```bash
export SUMMARISER=api SUMMARY_API_KEY=<your Groq key>     # default model openai/gpt-oss-20b on Groq
```

API summaries are for the demo only: they are **not** the paper's summariser, so do not compare them with the paper's numbers.

## Settings (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `OURS_MODEL_DIR` | `models/whisper-small-hinglish-ct2` | your fine-tuned model (folder with `model.bin`) |
| `TRELIS_MODEL_DIR` | `models/trelis-ct2` | converted Trelis model |
| `JOBS_DIR` | `jobs/` | uploads and results |
| `DEVICE` | `auto` | `cuda` or `cpu` |
| `SUMMARISER` | `qwen` with a GPU, else `api` | `qwen`, `api` or `fake` |
| `SUMMARY_API_BASE`, `SUMMARY_API_MODEL`, `SUMMARY_API_KEY` | Groq, `openai/gpt-oss-20b` | for `SUMMARISER=api` |
| `APP_FAKE` | `0` | `1` = no models, fake output, to try the interface |
| `API_URL` | `http://localhost:8000` | where Streamlit finds the backend |

## Test videos

Use **Hindi** tutorials from the Spoken Tutorial project (same source as MUCS 2021, licence CC BY-SA): https://spoken-tutorial.org/tutorial-search/ → choose a FOSS (C and Cpp, Linux, LibreOffice, Thunderbird, …) and **Language: Hindi** → open a tutorial → Download. Tutorials that are among your 25 benchmark windows will look better than new ones, because your model was trained on MUCS speech from the same site.

## Limits to keep in mind

- Fact recall, not WER, is what matters for the summary, but the app cannot measure fact recall without reference facts; it shows agreement and differences instead.
- The *Auto* screen setting is supported by Phase 3 trends, not significant results. In Phase 3 the gate opened only for repetition loops, never for low confidence.
- OCR is English-only; Hindi text on screen is not read.
- One job runs at a time (one GPU). Others wait in the queue.

## Files

```
api.py              FastAPI backend (job queue, files, serves the dashboard)
streamlit_app.py    Streamlit app
dashboard/          comparison dashboard (plain HTML/JS, no build step)
core/asr.py         VAD clips + the four recognisers
core/ocr.py         frame sampling, Tesseract, paper cleaning rules, novelty filter
core/summarise.py   paper prompt; Qwen / API / fake backends
core/compare.py     comparisons
core/metrics.py     WER, CER, snWER (copied from the Phase 1 notebook)
core/pipeline.py    one job from upload to downloads
scripts/prepare_models.py
colab/Hinglish_App_Colab.ipynb
tests/test_app.py   end-to-end test in fake mode
```
