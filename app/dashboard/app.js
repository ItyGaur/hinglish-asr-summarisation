// Summary comparison dashboard. Plain JavaScript, no build step.
// Talks to the FastAPI backend on the same origin, or to ?api=<url>.
const API = (new URLSearchParams(location.search).get("api") || location.origin).replace(/\/$/, "");
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const GREY = "#8a8a8a";
let state = { jobs: [], job: null, variant: "none" };

async function get(path) {
  const r = await fetch(API + path);
  if (!r.ok) throw new Error(r.status + " " + path);
  return r.json();
}

// ------------------------------------------------------------------ tabs
document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === b));
  $("#view-job").classList.toggle("hidden", b.dataset.view !== "job");
  $("#view-bench").classList.toggle("hidden", b.dataset.view !== "bench");
  if (b.dataset.view === "bench") drawBench();
}));
document.querySelectorAll("#variant button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("#variant button").forEach((x) => x.classList.toggle("on", x === b));
  state.variant = b.dataset.v;
  if (state.job) renderJob(state.job);
}));

// ------------------------------------------------------------------ tooltip
const tip = $("#tip");
function showTip(e, html) { tip.innerHTML = html; tip.classList.remove("hidden"); tip.style.left = (e.clientX + 12) + "px"; tip.style.top = (e.clientY + 12) + "px"; }
function hideTip() { tip.classList.add("hidden"); }

// ------------------------------------------------------------------ jobs
async function loadJobs() {
  try {
    const jobs = (await get("/api/jobs")).filter((j) => j.state === "done");
    $("#conn").textContent = "backend connected"; $("#conn").className = "conn ok";
    const sel = $("#job-select");
    const changed = JSON.stringify(jobs.map((j) => j.id)) !== JSON.stringify(state.jobs.map((j) => j.id));
    state.jobs = jobs;
    $("#empty").classList.toggle("hidden", jobs.length > 0);
    $("#job-body").classList.toggle("hidden", jobs.length === 0);
    if (!changed) return;
    const want = location.hash.slice(1) || sel.value || (jobs[0] && jobs[0].id);
    sel.innerHTML = jobs.map((j) => `<option value="${esc(j.id)}">${esc(j.file_name)} · ${esc(j.created)}</option>`).join("");
    if (jobs.some((j) => j.id === want)) sel.value = want;
    if (sel.value) openJob(sel.value);
  } catch (e) {
    $("#conn").textContent = "backend not reachable"; $("#conn").className = "conn err";
  }
}
$("#job-select").addEventListener("change", (e) => openJob(e.target.value));
window.addEventListener("hashchange", () => { const id = location.hash.slice(1); if (id && state.jobs.some((j) => j.id === id)) { $("#job-select").value = id; openJob(id); } });

async function openJob(id) {
  const j = await get("/api/jobs/" + encodeURIComponent(id));
  state.job = j.result;
  if (location.hash.slice(1) !== id) history.replaceState(null, "", "#" + id);
  renderJob(state.job);
}

function sourceInfo(res, src) {
  const m = res.models[src];
  return m ? { label: m.label, short: m.short || m.label, colour: m.colour, model: m } : { label: "Reference transcript", short: "Reference", colour: GREY, model: null };
}

function highlight(text, uniqueTerms) {
  let out = esc(text);
  const terms = [...uniqueTerms].sort((a, b) => b.length - a.length).slice(0, 25);
  for (const t of terms) {
    const re = new RegExp("(^|[^A-Za-z0-9])(" + t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")(?![A-Za-z0-9])", "gi");
    out = out.replace(re, (m, a, b) => `${a}<mark class="uniq" title="only this summary mentions this">${b}</mark>`);
  }
  return out;
}

function renderJob(res) {
  const opts = res.options || {};
  $("#job-meta").textContent = `${(res.duration_sec / 60).toFixed(1)} min · ${Object.keys(res.models).length} recognisers · ${res.summariser}`;
  const bySrc = {};
  for (const s of res.summaries) (bySrc[s.source] ||= {})[s.screen === "none" ? "none" : "screen"] = s;
  const terms = res.compare.terms;
  const cards = Object.entries(bySrc).map(([src, v]) => {
    const info = sourceInfo(res, src);
    const s = state.variant === "screen" ? (v.screen || v.none) : v.none;
    const st = info.model && info.model.stats;
    const chips = [];
    if (st) {
      chips.push(`<span class="chip">log-prob ${st.mean_avg_logprob == null ? "–" : st.mean_avg_logprob.toFixed(2)}</span>`);
      if (st.loop_clips) chips.push(`<span class="chip warn">${st.loop_clips} loop clips</span>`);
      if (st.low_conf_clips) chips.push(`<span class="chip warn">${st.low_conf_clips} low-conf clips</span>`);
      if (opts.screen_mode === "auto") chips.push(`<span class="chip gate">gate ${st.gate_open ? "open" : "closed"}</span>`);
    }
    if (s && s.words) chips.push(`<span class="chip">${s.words} words</span>`);
    if (state.variant === "screen") {
      const why = v.screen ? v.screen.screen_reason : (opts.ocr ? "screen text not used" : "no OCR for this job");
      chips.push(`<span class="chip">${esc(why)}</span>`);
    }
    const uniq = new Set(state.variant === "none" && terms ? (terms.unique[src] || []) : []);
    const body = s && s.text ? `<p class="sum">${highlight(s.text, uniq)}</p>`
      : `<p class="sum none">${esc((s && (s.error || s.screen_reason)) || "no summary")}</p>`;
    return `<div class="card" style="--c:${info.colour}"><h4>${esc(info.label)}</h4><div class="chips">${chips.join("")}</div>${body}</div>`;
  });
  $("#cards").innerHTML = cards.join("");
  renderTerms(res);
  renderSim(res);
  renderScreen(res, bySrc);
}

function renderTerms(res) {
  const t = res.compare.terms;
  if (!t) { $("#terms").innerHTML = `<p class="muted">Needs at least two summaries.</p>`; return; }
  const srcs = Object.keys(t.present);
  const head = srcs.map((s) => { const i = sourceInfo(res, s); return `<th class="c" title="${esc(i.label)}"><span class="sw" style="background:${i.colour}"></span>${esc(i.short)}</th>`; }).join("");
  const rows = t.terms.map((term, k) => {
    const n = srcs.filter((s) => t.present[s][k]).length;
    const cells = srcs.map((s) => { const i = sourceInfo(res, s); return `<td class="c">${t.present[s][k] ? `<span class="dot" style="background:${i.colour}"></span>` : `<span class="dot off"></span>`}</td>`; }).join("");
    return `<tr><td>${esc(term)}</td>${cells}<td class="num muted">${n}/${srcs.length}</td></tr>`;
  }).join("");
  $("#terms").innerHTML = `<table><thead><tr><th>Term</th>${head}<th class="num">in</th></tr></thead><tbody>${rows}</tbody></table>`;
}

function heatColour(v) { // white -> deep green, sequential, one hue
  const a = Math.max(0, Math.min(1, v));
  const c0 = [255, 255, 255], c1 = [47, 93, 80];
  const c = c0.map((x, i) => Math.round(x + (c1[i] - x) * a));
  return `rgb(${c.join(",")})`;
}

function renderSim(res) {
  const sim = res.compare.similarity || {};
  const ks = Object.keys(sim);
  if (ks.length < 2) { $("#sim").innerHTML = `<p class="muted">Needs at least two summaries.</p>`; }
  else {
    const lab = (k) => sourceInfo(res, k).short;
    const rows = ks.map((a) => `<tr><th>${esc(lab(a))}</th>${ks.map((b) => {
      const v = sim[a][b]; const dark = v > 0.55;
      return `<td class="num" style="background:${heatColour(v)};color:${dark ? "#fff" : "#1f1f1f"}">${a === b ? "–" : v.toFixed(2)}</td>`; }).join("")}</tr>`).join("");
    $("#sim").innerHTML = `<table class="heat"><thead><tr><th></th>${ks.map((k) => `<th class="num">${esc(lab(k))}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table>`;
  }
  const rm = res.compare.reference_metrics;
  $("#refm").innerHTML = rm ? `<h3 style="margin-top:18px">Against the human transcript</h3><table><thead><tr><th>Recogniser</th><th class="num">WER</th><th class="num">snWER</th><th class="num">CER</th></tr></thead><tbody>${
    Object.entries(rm).map(([k, m]) => `<tr><td><span class="sw" style="background:${res.models[k].colour}"></span>${esc(res.models[k].label)}</td><td class="num">${m.WER.toFixed(3)}</td><td class="num">${m.snWER.toFixed(3)}</td><td class="num">${m.CER.toFixed(3)}</td></tr>`).join("")}</tbody></table>` : "";
}

function termsOf(text) {
  const out = new Set();
  for (const m of (text || "").matchAll(/[A-Za-z][A-Za-z0-9+#.\-]*[A-Za-z0-9+#]/g)) {
    const w = m[0].toLowerCase().replace(/\.$/, "");
    if (w.length >= 4 && !STOP.has(w)) out.add(w);
  }
  return out;
}
const STOP = new Set("about above after again also another because been before being below between both could does doing down during each from further have having here into itself just more most only other over same should some such than that their them then there these they this those through under until very were what when where which while will with would your yours tutorial summary speaker explains shows covers using used user users learn demonstrates describes discusses process steps step video first next finally including include includes various different well like make makes made need needs screen".split(" "));

function renderScreen(res, bySrc) {
  const opts = res.options || {};
  if (!opts.ocr) { $("#screen-panel").classList.add("hidden"); return; }
  $("#screen-panel").classList.remove("hidden");
  const rows = Object.entries(bySrc).map(([src, v]) => {
    const info = sourceInfo(res, src);
    if (!v.screen) return "";
    if (!v.screen.text) return `<div class="diff"><div><span class="sw" style="background:${info.colour}"></span>${esc(info.label)}</div><div class="muted" style="grid-column: span 2">${esc(v.screen.screen_reason || v.screen.error || "")}</div></div>`;
    const a = termsOf(v.none && v.none.text), b = termsOf(v.screen.text);
    const plus = [...b].filter((t) => !a.has(t)).sort(), minus = [...a].filter((t) => !b.has(t)).sort();
    return `<div class="diff"><div><span class="sw" style="background:${info.colour}"></span>${esc(info.label)}<div class="muted">${esc(v.screen.screen_reason)}</div></div>
      <div><b class="plus">+ gained (${plus.length})</b><br>${plus.map((t) => `<span class="tag plus">${esc(t)}</span>`).join("") || "<span class='muted'>none</span>"}</div>
      <div><b class="minus">− lost (${minus.length})</b><br>${minus.map((t) => `<span class="tag minus">${esc(t)}</span>`).join("") || "<span class='muted'>none</span>"}</div></div>`;
  }).join("");
  $("#screen-diff").innerHTML = rows || `<p class="muted">No screen-text summaries for this job (screen mode: ${esc(opts.screen_mode)}).</p>`;
}

// ------------------------------------------------------------------ research benchmark (paper, Phase 2)
const BENCH = [
  { name: "Human transcript (oracle)", c: GREY, wer: null, snwer: null, r: 0.480, lo: 0.400, hi: 0.565, hi_f: 0.505, mx: 0.446, en: 0.311, loops: "–" },
  { name: "whisper-small", c: "#DD8452", wer: 0.723, snwer: 0.620, r: 0.240, lo: 0.177, hi: 0.309, hi_f: 0.295, mx: 0.172, en: 0.021, loops: "25/25" },
  { name: "whisper-small fine-tuned (ours)", c: "#55A868", wer: 0.459, snwer: 0.387, r: 0.476, lo: 0.412, hi: 0.546, hi_f: 0.494, mx: 0.426, en: 0.449, loops: "5/25" },
  { name: "whisper-large-v3", c: "#8172B3", wer: 0.342, snwer: 0.222, r: 0.482, lo: 0.411, hi: 0.555, hi_f: 0.536, mx: 0.481, en: 0.265, loops: "16/25" },
  { name: "Trelis (large-v3 Hinglish)", c: "#4C72B0", wer: 0.235, snwer: 0.173, r: 0.399, lo: 0.334, hi: 0.470, hi_f: 0.436, mx: 0.350, en: 0.288, loops: "0/25" },
];
let benchDrawn = false;
function drawBench() {
  if (benchDrawn) return; benchDrawn = true;
  const W = 760, H = 360, m = { l: 56, r: 24, t: 16, b: 46 };
  const x = (v) => m.l + (v - 0.15) / (0.8 - 0.15) * (W - m.l - m.r);
  const y = (v) => H - m.b - (v - 0.1) / (0.6 - 0.1) * (H - m.t - m.b);
  const o = BENCH[0];
  let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" style="max-width:${W}px">`;
  for (let v = 0.1; v <= 0.6001; v += 0.1) s += `<line x1="${m.l}" x2="${W - m.r}" y1="${y(v)}" y2="${y(v)}" stroke="#eee"/><text x="${m.l - 8}" y="${y(v) + 4}" text-anchor="end" font-size="11" fill="#5c5c5c">${v.toFixed(1)}</text>`;
  for (let v = 0.2; v <= 0.8001; v += 0.1) s += `<text x="${x(v)}" y="${H - m.b + 18}" text-anchor="middle" font-size="11" fill="#5c5c5c">${v.toFixed(1)}</text>`;
  s += `<rect x="${m.l}" width="${W - m.l - m.r}" y="${y(o.hi)}" height="${y(o.lo) - y(o.hi)}" fill="#8a8a8a" opacity="0.16"/>`;
  s += `<line x1="${m.l}" x2="${W - m.r}" y1="${y(o.r)}" y2="${y(o.r)}" stroke="#5c5c5c" stroke-dasharray="5 4"/>`;
  s += `<text x="${W - m.r - 4}" y="${y(o.r) - 6}" text-anchor="end" font-size="11.5" fill="#1f1f1f">human transcript 0.48</text>`;
  s += `<text x="${(m.l + W - m.r) / 2}" y="${H - 6}" text-anchor="middle" font-size="12" fill="#1f1f1f">Word error rate of the transcript (lower = better)</text>`;
  s += `<text transform="translate(14 ${(m.t + H - m.b) / 2}) rotate(-90)" text-anchor="middle" font-size="12" fill="#1f1f1f">Share of facts in the summary</text>`;
  const off = { 1: [-52, 4], 2: [92, 28], 3: [0, -44], 4: [0, 52] };
  BENCH.slice(1).forEach((d, i) => {
    const cx = x(d.wer), cy = y(d.r);
    s += `<g class="pt" data-i="${i + 1}"><line x1="${cx}" x2="${cx}" y1="${y(d.hi)}" y2="${y(d.lo)}" stroke="${d.c}" stroke-width="2"/>
      <circle cx="${cx}" cy="${cy}" r="14" fill="transparent"/><circle cx="${cx}" cy="${cy}" r="6.5" fill="${d.c}" stroke="#fff" stroke-width="2"/>
      <text x="${cx + off[i + 1][0]}" y="${cy + off[i + 1][1]}" text-anchor="middle" font-size="11.5" fill="#1f1f1f">${esc(d.name)}</text></g>`;
  });
  s += `</svg>`;
  $("#bench-scatter").innerHTML = s;
  document.querySelectorAll("#bench-scatter .pt").forEach((g) => {
    const d = BENCH[+g.dataset.i];
    g.addEventListener("mousemove", (e) => showTip(e, `<b>${esc(d.name)}</b><br>WER ${d.wer.toFixed(3)} · snWER ${d.snwer.toFixed(3)}<br>fact recall ${d.r.toFixed(3)} [${d.lo.toFixed(2)}, ${d.hi.toFixed(2)}]`));
    g.addEventListener("mouseleave", hideTip);
  });
  // grouped bars by tag
  const tags = [["hi_f", "Hindi facts (171)"], ["mx", "Mixed facts (63)"], ["en", "English facts (28)"]];
  const BW = 760, BH = 250, bm = { l: 44, r: 10, t: 10, b: 40 };
  const gw = (BW - bm.l - bm.r) / tags.length, bw = gw / (BENCH.length + 1.5);
  const by = (v) => BH - bm.b - v / 0.6 * (BH - bm.t - bm.b);
  let b = `<svg viewBox="0 0 ${BW} ${BH}" width="100%">`;
  for (let v = 0; v <= 0.6001; v += 0.2) b += `<line x1="${bm.l}" x2="${BW - bm.r}" y1="${by(v)}" y2="${by(v)}" stroke="#eee"/><text x="${bm.l - 6}" y="${by(v) + 4}" text-anchor="end" font-size="11" fill="#5c5c5c">${v.toFixed(1)}</text>`;
  tags.forEach(([k, lab], ti) => {
    BENCH.forEach((d, i) => {
      const x0 = bm.l + ti * gw + (i + 0.75) * bw, v = d[k];
      b += `<rect class="bar" data-t="${esc(d.name)}: ${v.toFixed(3)}" x="${x0}" y="${by(v)}" width="${bw - 2}" height="${by(0) - by(v)}" rx="3" fill="${d.c}"/>`;
    });
    b += `<text x="${bm.l + ti * gw + gw / 2}" y="${BH - 14}" text-anchor="middle" font-size="12" fill="#1f1f1f">${lab}</text>`;
  });
  b += `</svg><div class="chips" style="margin-top:6px">${BENCH.map((d) => `<span class="chip"><span class="sw" style="background:${d.c}"></span>${esc(d.name)}</span>`).join("")}</div>`;
  $("#bench-tags").innerHTML = b;
  document.querySelectorAll("#bench-tags .bar").forEach((r) => { r.addEventListener("mousemove", (e) => showTip(e, esc(r.dataset.t))); r.addEventListener("mouseleave", hideTip); });
  const P3 = [
    { name: "Human transcript (oracle)", c: GREY, gate: "never", none: 0.471, cleaned: -0.083, novel: -0.031, gated: null },
    { name: "whisper-small", c: "#DD8452", gate: "25/25", none: 0.237, cleaned: 0.032, novel: 0.052, gated: 0.052 },
    { name: "whisper-small fine-tuned (ours)", c: "#55A868", gate: "5/25", none: 0.417, cleaned: -0.080, novel: -0.081, gated: -0.010 },
    { name: "whisper-large-v3", c: "#8172B3", gate: "16/25", none: 0.442, cleaned: -0.041, novel: -0.002, gated: 0.020 },
    { name: "Trelis (large-v3 Hinglish)", c: "#4C72B0", gate: "0/25", none: 0.375, cleaned: 0.034, novel: 0.006, gated: 0.0 },
  ];
  const dcell = (v) => v == null ? `<td class="num muted">–</td>` :
    `<td class="num" style="color:${v > 0.0049 ? "var(--good)" : v < -0.0049 ? "var(--bad)" : "var(--ink2)"};font-weight:600">${Math.abs(v) < 0.005 ? "0.00" : (v > 0 ? "+" : "") + v.toFixed(2)}</td>`;
  $("#bench-screen").innerHTML = `<table><thead><tr><th>Transcript</th><th class="num">Gate opened</th><th class="num">Recall, no screen</th><th class="num">+ all cleaned text</th><th class="num">+ new lines only</th><th class="num">Gated (Auto)</th></tr></thead><tbody>${
    P3.map((d) => `<tr><td><span class="sw" style="background:${d.c}"></span>${esc(d.name)}</td><td class="num">${d.gate}</td><td class="num">${d.none.toFixed(3)}</td>${dcell(d.cleaned)}${dcell(d.novel)}${dcell(d.gated)}</tr>`).join("")}</tbody></table>
    <p class="muted" style="margin-top:10px">Adding only new lines cut the human transcript's loss from −0.08 to −0.03. Gating kept the fine-tuned model near zero (−0.01 instead of −0.08) while whisper-small still gained (+0.05). The gate opened only for repetition loops. No difference is significant after correction, so these are trends.</p>`;
  $("#bench-table").innerHTML = `<table><thead><tr><th>Input</th><th class="num">WER</th><th class="num">snWER</th><th class="num">Loop windows</th><th class="num">Recall</th></tr></thead><tbody>${
    BENCH.map((d) => `<tr><td><span class="sw" style="background:${d.c}"></span>${esc(d.name)}</td><td class="num">${d.wer == null ? "–" : d.wer.toFixed(3)}</td><td class="num">${d.snwer == null ? "–" : d.snwer.toFixed(3)}</td><td class="num">${d.loops}</td><td class="num">${d.r.toFixed(3)}</td></tr>`).join("")}</tbody></table>
    <p class="muted" style="margin-top:10px">Fine-tuning whisper-small raised recall from 0.24 to 0.48 (+0.24, Holm p &lt; 0.001). Trelis has the lowest WER but lower recall than large-v3 (−0.08, not significant after correction). English facts: only 28, so read that group with care.</p>`;
}

loadJobs();
setInterval(loadJobs, 5000);
