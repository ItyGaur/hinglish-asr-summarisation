# ASR Error Propagation and On-Screen Text Trade-Offs in LLM Summarization of Hinglish Tutorial Videos

Code, data, results and app for our IEEE conference paper (`paper/paper.pdf`, LaTeX source `paper/main.tex`).

**Authors:** Gauri Dhingra, Ity Gaur, Nischhal Garg, Mahima Bhat, Preeti Singh, Dr. Sapna Juneja
Dept. of CSE (AI&ML), Krishna Institute of Engineering & Technology (KIET), Ghaziabad, India

## Question

When Hindi-English (Hinglish) tutorial speech is transcribed by ASR and then summarised by an LLM,
how much of the lesson is lost, does word error rate (WER) predict that loss, does fine-tuning a small
recogniser on Hinglish fix it, and can text shown on screen (read by OCR) make up for recognition errors?

## Setup

- **Data:** MUCS 2021 Hindi-English (Spoken Tutorial lectures). 25 windows of 5-10 min (126.3 min) from the
  test set; 3,136 test segments (5.18 h) for segment-level scoring.
- **Recognisers (2x2 design of size and Hinglish fine-tuning):** whisper-small, **whisper-small fine-tuned by us**
  (81.99 h of MUCS training speech after removing every utterance that overlaps a test sentence),
  whisper-large-v3, Trelis whisper-hinglish-preview. Decoding: faster-whisper, beam 5, temperature 0, language `hi`,
  Silero VAD clips of at most 15 s.
- **Fine-tuning:** 4,000 steps, batch 16, learning rate 1e-5, 500 warm-up steps, linear decay, SpecAugment time masking 0.05,
  fp16 on one T4 GPU, no timestamp tokens.
- **Summariser:** Qwen2.5-7B-Instruct, 4-bit NF4, greedy, one fixed prompt, 120-180-word English summaries.
- **Evaluation:** language-tagged atomic facts (Gemini, human-checked), blind LLM judge (Claude Sonnet 5.5 for the main study;
  gpt-oss-120b via the Groq API for the four-recogniser benchmark and Phase 3), validated against a native Hindi speaker.
  Fact recall overall, per language and for on-screen vs speech-only facts; WER, CER, script-normalised WER (snWER), ROUGE, BERTScore;
  paired Wilcoxon tests with Holm correction and 2,000-resample bootstrap CIs.
- **Screen text:** frames every 2 s, Tesseract OCR, raw and rule-cleaned text; Phase 3 adds a novelty filter (keep only lines the
  speaker did not say) and a confidence gate (add screen text only when Whisper loops or is unsure).

## Main findings

- A generic small recogniser (whisper-small, WER 0.70) cuts fact recall from **0.47 to 0.21**; the Hinglish-tuned Trelis model
  (WER 0.28) causes no significant loss.
- **WER overstates the damage:** much of the English "error" is English written in Devanagari, which the summariser handles
  without loss (script-shift 0.47 -> 0.48, p = 0.88). Across window-recogniser pairs, recall loss correlates only weakly with WER (rho = 0.28).
- **Fine-tuning whisper-small raises recall from 0.24 to 0.48**, the oracle level, at a sixth of the size of whisper-large-v3;
  the recogniser with the lowest WER (Trelis) does not give the best summaries.
- **Screen text is a fallback, not a free addition:** it restores on-screen facts when recognition is weak (0.18 -> 0.30) but
  displaces spoken content when the transcript is good (oracle 0.51 -> 0.39). Cleaning halves the loss; the novelty filter and
  gate reduce it further (trends, not significant after Holm correction).

## Repository structure

```
paper/                      final 6-page IEEE paper: paper.pdf, main.tex, figures/
notebooks/                  pipeline, in order
  01-07                     main study: ASR -> summaries/references -> follow-ups -> video OCR -> cleaned screen text
  08_phase1_finetune_whisper_small.ipynb      fine-tuning + segment-level scores of the four recognisers (Table V)
  09_phase2_four_recogniser_benchmark.ipynb   25-window benchmark with the API judge (Table VI, Fig. 6)
  10_phase3_screen_gating.ipynb               novelty filter + confidence gate (Table VII)
scripts/                    analysis scripts for the main study
data/hinglish_asr_sum/      main study: ASR outputs, windows, silver references/facts, all conditions and summaries,
                            prompts and run configs, raw model responses (cache/)
data/video/, data/video_clean/   alignment, raw and cleaned screen text, screen summaries
data/phase1_manifests/      training/dev/test lists after test-overlap removal (stats.json has the counts)
judging/                    main-study judging passes 1-6 (packets, raw replies, blind mappings) + judge protocol
human_spotcheck/            human labels vs judge, reference-fact and tag accuracy
results/
  final/, video/, ...       main-study results (Tables II-IV, Figs. 2-5)
  phase1_finetune/          training log, per-segment hypotheses of all four recognisers, metrics, snWER, 2x2 table,
                            100-pair re-scripting audit, HTML reports
  phase2_benchmark/         window transcripts, facts, references, summaries, API-judge decisions (+ raw answers),
                            recall table, paired tests, WER-vs-recall points, human check
  phase3_screen_gating/     screen inputs, gate decisions, 375 summaries, judge decisions (+ raw answers), results table
app/                        the demo app (see below)
```

## The app

`app/` turns the pipeline into a tool: upload a tutorial video or audio file, run the four recognisers on the same
speech clips, read the screen, write summaries, and compare everything side by side.

- **FastAPI backend** (`api.py`, `core/`): job queue, one GPU job at a time; ASR, OCR, summaries, comparisons, downloads.
- **Streamlit app** (`streamlit_app.py`): upload, transcripts with highlighted disagreements and warning badges, quality,
  summaries, screen text, downloads.
- **Dashboard** (`dashboard/`, served at `/dashboard/`): summary cards, term coverage, similarity heatmap, screen-text
  differences, and the paper's benchmark results.
- **Run on Colab (T4):** open `app/colab/Hinglish_App_Colab.ipynb`; it prints public links.
  **Run locally:** `pip install -r app/requirements.txt` then `app/run_local.sh` (or `run_local.bat`).
  `APP_FAKE=1` runs the whole interface with fake models in a minute.

See `app/README.md` for settings and details.

## Reproduce

- Main-study analysis: see `scripts/final_analysis.py` and the notebooks 01-07 (Python 3.10+, `pandas numpy scipy rouge-score==0.1.2`).
- Fine-tuning, benchmark and Phase 3: run notebooks 08, 09 and 10 on a free Colab T4. Each notebook is staged and resumable
  and saves everything to Google Drive. API keys (Gemini, Groq) are read from Colab secrets and are never stored in the notebooks.
- The MUCS audio is downloaded by the notebooks from OpenSLR 104 and is not stored here. Model weights are not stored here.

## Known limitations

Silver (LLM-written) references; 25 windows from one domain (software tutorials); only 28 English-tagged facts; one summariser;
the main-study judge was used through a chat interface (moderate test-retest agreement), the benchmark judge through an API;
our fine-tuned model was trained on the same tutorial domain (test sentences removed, speaker overlap not checked);
Trelis differs from our model in data and training as well as size; OCR is English-only and 8 of 25 video alignments were weak;
Phase 3 was judged once and its effects are trends.

## Licence

Code: MIT (`LICENSE`). Data and results: CC BY-SA 4.0, derived from MUCS 2021 / OpenSLR 104 (`DATA_LICENSE.md`).
Model-generated text was produced with Gemini (references, facts, lexicon), Qwen2.5-7B-Instruct (summaries),
Claude Sonnet 5.5 and gpt-oss-120b (fact judgements).
