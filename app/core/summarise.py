"""English summaries with the paper's prompt.

Backends:
  qwen  Qwen2.5-7B-Instruct, 4-bit NF4, greedy, 320 new tokens: the paper's exact setting (needs a CUDA GPU)
  api   any OpenAI-compatible endpoint (Groq by default), for laptops without a GPU. Not the paper's model,
        so its summaries are for the demo only, not for comparison with the paper's numbers.
  fake  first sentences of the input (APP_FAKE=1)
"""
import config

SUM_SYSTEM = "You are a helpful assistant that summarises lecture transcripts."
SUM_TEMPLATE_EN = (
    "The following is an automatic transcript of part of a recorded computer-software tutorial. The speaker mixes Hindi "
    "and English (Hinglish); Hindi may be written in Devanagari and English in Latin script, and words of either language "
    "may appear in either script.\n\nWrite a summary in English of 120-180 words covering the main steps, concepts and "
    "facts taught. Write plain prose: no bullet points, no title.\n\nTranscript:\n<<<\n{transcript}\n>>>")
_head, _tail = SUM_TEMPLATE_EN.split("\n\nTranscript:\n")
SCREEN_HEAD = (_head + "\n\nAfter the transcript you also get the text visible on screen in the tutorial video, read "
               "by OCR in time order; it may contain menu names, commands and recognition errors.\n\nTranscript:\n<<<\n")


def build_prompt(transcript, screen=None):
    if screen:
        return SCREEN_HEAD + transcript + "\n>>>\n\nScreen text:\n<<<\n" + screen + "\n>>>"
    return _head + "\n\nTranscript:\n<<<\n" + transcript + "\n>>>"


assert build_prompt("X") == SUM_TEMPLATE_EN.replace("{transcript}", "X")

_qwen = {}


def _load_qwen():
    if _qwen:
        return _qwen
    import torch
    from transformers import AutoTokenizer, AutoModelForCausalLM, BitsAndBytesConfig
    tok = AutoTokenizer.from_pretrained(config.QWEN_MODEL, revision=config.QWEN_REVISION)
    model = AutoModelForCausalLM.from_pretrained(
        config.QWEN_MODEL, revision=config.QWEN_REVISION, device_map="auto",
        quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                               bnb_4bit_compute_dtype=torch.float16))
    model.eval()
    _qwen.update(tok=tok, model=model)
    return _qwen


def _qwen_generate(prompt):
    import torch
    q = _load_qwen()
    tok, model = q["tok"], q["model"]
    text = tok.apply_chat_template([{"role": "system", "content": SUM_SYSTEM}, {"role": "user", "content": prompt}],
                                   tokenize=False, add_generation_prompt=True)
    enc = tok([text], return_tensors="pt").to(model.device)
    with torch.no_grad():
        out = model.generate(**enc, max_new_tokens=config.QWEN_MAX_NEW_TOKENS, do_sample=False, temperature=None,
                             top_p=None, top_k=None, pad_token_id=tok.pad_token_id or tok.eos_token_id)
    return tok.decode(out[0, enc["input_ids"].shape[1]:], skip_special_tokens=True).strip()


def _api_generate(prompt):
    from openai import OpenAI
    if not config.SUMMARY_API_KEY:
        raise RuntimeError("SUMMARISER=api needs a key: set SUMMARY_API_KEY (or GROQ_API_KEY).")
    client = OpenAI(base_url=config.SUMMARY_API_BASE, api_key=config.SUMMARY_API_KEY)
    r = client.chat.completions.create(model=config.SUMMARY_API_MODEL, temperature=0, max_tokens=1500,
                                       messages=[{"role": "system", "content": SUM_SYSTEM},
                                                 {"role": "user", "content": prompt}])
    return (r.choices[0].message.content or "").strip()


def summarise(transcript, screen=None, backend=None):
    backend = backend or config.SUMMARISER
    prompt = build_prompt(transcript, screen)
    if backend == "fake":
        from core import fake
        return fake.summary(transcript, screen)
    if backend == "qwen":
        return _qwen_generate(prompt)
    if backend == "api":
        return _api_generate(prompt)
    raise ValueError(f"unknown summariser {backend!r}")


def backend_label(backend=None):
    backend = backend or config.SUMMARISER
    return {"qwen": "Qwen2.5-7B-Instruct, 4-bit, greedy (paper setting)",
            "api": f"{config.SUMMARY_API_MODEL} via API (demo; not the paper's summariser)",
            "fake": "fake summariser (APP_FAKE=1)"}[backend]
