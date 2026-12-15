"""Streamlit front end: upload a tutorial, run the four recognisers, inspect transcripts, confidence,
screen text and summaries. It talks to the FastAPI backend (API_URL), which owns the GPU and the job queue.

Run:  streamlit run streamlit_app.py
"""
import html
import os
import time

import pandas as pd
import requests
import streamlit as st

API = os.environ.get("API_URL", "http://localhost:8000").rstrip("/")
DASHBOARD = os.environ.get("DASHBOARD_URL", f"{API}/dashboard/")

st.set_page_config(page_title="Hinglish tutorial summariser", page_icon="🎙️", layout="wide")
st.markdown("""<style>
.clip {border-bottom:1px solid #e6e6e6; padding:6px 0}
.u {background:#fde2e1; border-radius:3px; padding:0 2px}
.badge {font-size:11px; padding:1px 6px; border-radius:8px; margin-left:4px; white-space:nowrap}
.low {background:#fff1c2; color:#7a5b00} .loop {background:#fde2e1; color:#b42318}
.t {color:#6b6b6b; font-size:12px; font-variant-numeric: tabular-nums}
.sw {display:inline-block; width:10px; height:10px; border-radius:2px; margin-right:6px}
.cell {font-size:14px; line-height:1.55}
</style>""", unsafe_allow_html=True)


def api(method, path, **kw):
    try:
        r = requests.request(method, f"{API}{path}", timeout=kw.pop("timeout", 30), **kw)
    except requests.ConnectionError:
        st.error(f"The backend is not running at {API}. Start it with `uvicorn api:app --port 8000`.")
        st.stop()
    if r.status_code >= 400:
        st.error(f"{r.status_code}: {r.text[:300]}")
        st.stop()
    return r


info = api("GET", "/api/info").json()
MODELS = info["models"]

# ------------------------------------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("🎙️ Hinglish summariser")
    st.caption(f"Device: **{info['device']}** · Summariser: {info['summariser_label']}"
               + (" · **FAKE MODE**" if info["fake"] else ""))
    st.link_button("📊 Open the comparison dashboard", DASHBOARD, use_container_width=True)
    page = st.radio("Page", ["New job", "Results"], index=1 if st.session_state.get("job") else 0)
    jobs = api("GET", "/api/jobs").json()
    if jobs:
        labels = {j["id"]: f"{j['file_name']} · {j['state']}" for j in jobs}
        ids = list(labels)
        cur = st.session_state.get("job", ids[0])
        st.session_state["job"] = st.selectbox("Job", ids, index=ids.index(cur) if cur in ids else 0,
                                               format_func=labels.get)

# ------------------------------------------------------------------------------------------- new job
if page == "New job":
    st.title("New job")
    st.write("Upload a Hinglish tutorial **video** (for screen text) or **audio** file. Short tutorials (5–10 min) "
             "work best; on a T4 GPU all four recognisers take about 1–2 minutes per minute of audio.")
    up = st.file_uploader("Tutorial file", type=["mp4", "mkv", "webm", "mov", "avi", "ogv", "wav", "mp3", "m4a", "ogg", "flac"])
    avail = [k for k, m in MODELS.items() if m["available"]]
    chosen = st.multiselect("Recognisers", list(MODELS), default=avail, format_func=lambda k: f"{MODELS[k]['label']} ({MODELS[k]['params']})")
    for k in chosen:
        if not MODELS[k]["available"]:
            st.warning(f"{MODELS[k]['label']}: {MODELS[k]['why']}")
    c1, c2 = st.columns(2)
    with c1:
        ocr_on = st.checkbox("Read screen text (OCR, videos only)", value=True)
    with c2:
        modes = info["screen_modes"]
        screen_mode = st.selectbox("Use screen text in summaries", list(modes), index=list(modes).index("auto"),
                                   format_func=modes.get, disabled=not ocr_on)
    with st.expander("Optional: human transcript (gives WER / snWER for each recogniser)"):
        ref_file = st.file_uploader("Transcript .txt", type=["txt"], key="ref")
        ref = st.text_area("…or paste it", height=120)
        if ref_file is not None:
            ref = ref_file.read().decode("utf-8", errors="ignore")
    if st.button("▶️ Run", type="primary", disabled=not (up and chosen)):
        r = api("POST", "/api/jobs", files={"file": (up.name, up.getvalue())}, timeout=600,
                data={"models": ",".join(chosen), "ocr": str(ocr_on).lower(), "screen_mode": screen_mode,
                      "reference": ref or ""})
        st.session_state["job"] = r.json()["id"]
        st.success("Job queued. Opening its results page …")
        time.sleep(0.8)
        st.rerun()
    st.stop()

# ------------------------------------------------------------------------------------------- results
if not st.session_state.get("job"):
    st.info("No jobs yet: start one on the **New job** page.")
    st.stop()
job_id = st.session_state["job"]
j = api("GET", f"/api/jobs/{job_id}").json()
meta, status, res = j["meta"], j["status"], j["result"] or {}
st.title(meta["file_name"])
running = status.get("state") in ("queued", "running")
if running:
    q = status.get("queue_position") or 0
    st.progress(float(status.get("progress") or 0), text=(f"Queued (position {q}) · " if q else "") + status.get("step", ""))
elif status.get("state") == "error":
    st.error(f"Failed: {status.get('error')}")
    with st.expander("Details"):
        st.code(status.get("trace", ""))
else:
    st.caption(f"Finished · {res.get('duration_sec', 0) / 60:.1f} min of audio · {len(res.get('clips', []))} clips · "
               f"summariser: {res.get('summariser')}")

models = {k: v for k, v in (res.get("models") or {}).items()}
okm = {k: v for k, v in models.items() if "error" not in v}
for k, v in models.items():
    if "error" in v:
        st.warning(f"{v['label']} failed: {v['error']}")

tabs = st.tabs(["📝 Transcripts", "📈 Quality", "🧾 Summaries", "🖥️ Screen text", "⬇️ Downloads"])

with tabs[0]:
    if not okm:
        st.info("Transcripts appear here as each recogniser finishes.")
    else:
        if st.toggle("Load the audio player", value=False):
            st.audio(api("GET", f"/api/jobs/{job_id}/file/audio", timeout=120).content, format="audio/wav")
        st.caption("Every recogniser transcribes the same voice-activity clips, so rows line up. "
                   "<span class='u'>Pink</span> = a word no other recogniser produced in that clip (cross-script spellings "
                   "count as the same word). Badges: low confidence (avg log-prob < −1.0), repetition loop "
                   "(compression ratio > 2.4).", unsafe_allow_html=True)
        clips = res["clips"]
        n = len(clips)
        lo, hi = st.slider("Clips", 0, max(0, n - 1), (0, min(n - 1, 19))) if n > 1 else (0, 0)
        uniq = {u["clip"]: u["models"] for u in (res.get("compare") or {}).get("unique_words", [])}
        keys = list(okm)
        head = st.columns([1] + [3] * len(keys))
        head[0].markdown("**Time**")
        for c, k in zip(head[1:], keys):
            c.markdown(f"<span class='sw' style='background:{okm[k]['colour']}'></span>**{okm[k]['label']}**",
                       unsafe_allow_html=True)
        for i in range(lo, hi + 1):
            cols = st.columns([1] + [3] * len(keys))
            cols[0].markdown(f"<span class='t'>{clips[i]['start']:.0f}–{clips[i]['end']:.0f} s</span>", unsafe_allow_html=True)
            for c, k in zip(cols[1:], keys):
                row = okm[k]["rows"][i]
                words = uniq.get(i, {}).get(k)
                body = " ".join(f"<span class='u'>{html.escape(w)}</span>" if u else html.escape(w) for w, u in words) \
                    if words is not None else html.escape(row["text"])
                badges = ("<span class='badge low'>low conf</span>" if row["low_confidence"] else "") + \
                         ("<span class='badge loop'>loop</span>" if row["loop"] else "")
                c.markdown(f"<div class='cell'>{body or '<i>(nothing)</i>'}{badges}</div>", unsafe_allow_html=True)

with tabs[1]:
    if okm:
        rows = []
        for k, v in okm.items():
            s, m = v["stats"], v["script_mix"]
            rows.append({"recogniser": v["label"], "words": m["words"], "Devanagari words": m["devanagari"],
                         "Latin words": m["latin"], "mean log-prob": s["mean_avg_logprob"],
                         "low-conf clips": s["low_conf_clips"], "loop clips": s["loop_clips"],
                         "screen gate": "open" if s["gate_open"] else "closed", "runtime (s)": s["runtime_sec"]})
        st.subheader("Recogniser behaviour")
        st.dataframe(pd.DataFrame(rows).style.format({"Devanagari words": "{:.0%}", "Latin words": "{:.0%}",
                                                       "mean log-prob": "{:.2f}", "runtime (s)": "{:.1f}"}, na_rep="–"), hide_index=True,
                     use_container_width=True)
        rm = (res.get("compare") or {}).get("reference_metrics")
        if rm:
            st.subheader("Against your human transcript")
            st.dataframe(pd.DataFrame(rm).T.rename(index=lambda k: okm[k]["label"]).style.format(
                {"WER": "{:.3f}", "CER": "{:.3f}", "snWER": "{:.3f}"}), use_container_width=True)
            st.caption("snWER forgives a word written in the other script with the same consonant skeleton "
                       "(click = क्लिक). In the paper's benchmark, neither WER nor snWER predicted summary quality well.")
        dis = (res.get("compare") or {}).get("disagreement")
        if dis:
            st.subheader("How much the recognisers disagree (snWER of column vs row)")
            st.dataframe(pd.DataFrame(dis).T.rename(index=lambda k: okm[k]["label"], columns=lambda k: okm[k]["label"])
                         .style.format("{:.2f}").background_gradient(cmap="Reds", vmin=0, vmax=1), use_container_width=True)
            st.caption("Without a human transcript this shows agreement, not accuracy.")
        st.subheader("Confidence per clip (average log-probability; below −1.0 = low)")
        conf = pd.DataFrame({okm[k]["label"]: [r["avg_logprob"] for r in okm[k]["rows"]] for k in okm})
        st.line_chart(conf, color=[okm[k]["colour"] for k in okm])

with tabs[2]:
    summ = res.get("summaries") or []
    if not summ:
        st.info("Summaries appear after transcription" + (" and OCR." if meta.get("ocr") else "."))
    else:
        st.link_button("Compare summaries in the dashboard →", f"{DASHBOARD}#{job_id}")
        by_src = {}
        for s in summ:
            by_src.setdefault(s["source"], []).append(s)
        cols = st.columns(len(by_src))
        for c, (src, items) in zip(cols, by_src.items()):
            colour = okm.get(src, {}).get("colour", "#8a8a8a")
            c.markdown(f"<span class='sw' style='background:{colour}'></span>**{html.escape(items[0]['source_label'])}**",
                       unsafe_allow_html=True)
            for s in items:
                label = {"none": "Transcript only", "cleaned": "+ cleaned screen text", "novel": "+ new screen text",
                         "skipped": "Screen text"}[s["screen"]]
                c.markdown(f"*{label}*" + (f" · {s['words']} words" if s.get("text") else ""))
                if s.get("text"):
                    c.write(s["text"])
                else:
                    c.caption(s.get("error") or s.get("screen_reason", ""))
                if s["screen"] not in ("none", "skipped") and s.get("screen_reason"):
                    c.caption(s["screen_reason"])

with tabs[3]:
    scr = res.get("screen")
    if not meta.get("ocr"):
        st.info("OCR was off or the file is audio only.")
    elif not scr:
        st.info("Screen text appears after OCR runs.")
    elif "error" in scr:
        st.error(scr["error"])
    else:
        st.write(f"OCR read **{scr['raw_lines']}** lines; the paper's cleaning rules kept **{scr['cleaned_lines']}**.")
        st.dataframe(pd.DataFrame([scr["decisions"]]), hide_index=True)
        c1, c2 = st.columns(2)
        c1.text_area("Cleaned screen text", scr["cleaned"], height=300)
        c2.text_area("Raw OCR text", scr["raw"], height=300)
        st.subheader("New screen text per transcript (lines the speaker did not already say)")
        for k, novel in scr["novel"].items():
            name = okm.get(k, {}).get("label", "Reference transcript")
            with st.expander(f"{name}: {len(novel.splitlines()) if novel else 0} new lines, "
                             f"{len(scr['dropped'].get(k, []))} dropped"):
                st.text(novel or "(none)")
                if scr["dropped"].get(k):
                    st.caption("Dropped (already in the transcript):")
                    st.text("\n".join(scr["dropped"][k]))

with tabs[4]:
    if status.get("state") != "done":
        st.info("Downloads are ready when the job finishes.")
    else:
        st.download_button("⬇️ Everything (zip)", api("GET", f"/api/jobs/{job_id}/file/zip", timeout=120).content,
                           file_name=f"{job_id}_results.zip", type="primary")
        c = st.columns(3)
        c[0].download_button("Summaries (.md)", api("GET", f"/api/jobs/{job_id}/file/summaries.md").content,
                             file_name=f"{job_id}_summaries.md")
        c[1].download_button("Clip table (.csv)", api("GET", f"/api/jobs/{job_id}/file/clips.csv").content,
                             file_name=f"{job_id}_clips.csv")
        c[2].download_button("All results (.json)", api("GET", f"/api/jobs/{job_id}/file/result.json").content,
                             file_name=f"{job_id}_result.json")
        for k, v in okm.items():
            a, b = st.columns(2)
            a.download_button(f"{v['label']} transcript (.txt)", api("GET", f"/api/jobs/{job_id}/file/transcript_{k}.txt").content,
                              file_name=f"{job_id}_{k}.txt", key=f"t{k}")
            b.download_button(f"{v['label']} subtitles (.srt)", api("GET", f"/api/jobs/{job_id}/file/transcript_{k}.srt").content,
                              file_name=f"{job_id}_{k}.srt", key=f"s{k}")
    if st.button("🗑️ Delete this job"):
        api("DELETE", f"/api/jobs/{job_id}")
        st.session_state.pop("job", None)
        st.rerun()

if running:
    time.sleep(3)
    st.rerun()
