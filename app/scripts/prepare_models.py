"""Get the four recognisers ready (run once).

  python scripts/prepare_models.py --ours ~/Downloads/whisper-small-hinglish-ct2.zip   # your fine-tuned model
  python scripts/prepare_models.py --trelis                                          # convert Trelis (~3 GB, 5-10 min)
  python scripts/prepare_models.py --base                                            # pre-download small + large-v3

whisper-small and whisper-large-v3 also download by themselves on first use.
"""
import argparse
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402


def install_ours(src):
    dst = Path(config.OURS_MODEL_DIR)
    src = Path(src).expanduser()
    with tempfile.TemporaryDirectory() as tmp:
        if src.suffix == ".zip":
            with zipfile.ZipFile(src) as z:
                z.extractall(tmp)
            root = Path(tmp)
        else:
            root = src
        found = [p.parent for p in root.rglob("model.bin")]
        if not found:
            sys.exit(f"No model.bin inside {src}: is this the faster-whisper (CTranslate2) export from Phase 1?")
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(found[0], dst)
    print(f"Your model is ready in {dst}")


def convert_trelis():
    import ctranslate2
    from huggingface_hub import list_repo_files
    dst = config.TRELIS_MODEL_DIR
    if os.path.exists(f"{dst}/model.bin"):
        print(f"Trelis already converted: {dst}")
        return
    copy = [f for f in ("tokenizer.json", "preprocessor_config.json") if f in set(list_repo_files(config.TRELIS_HF))]
    print("Converting Trelis/whisper-hinglish-preview to faster-whisper format (needs ~8 GB RAM, 5-10 min) ...")
    ctranslate2.converters.TransformersConverter(config.TRELIS_HF, copy_files=copy, load_as_float16=True,
                                                 low_cpu_mem_usage=True).convert(dst, quantization="float16", force=True)
    print(f"Trelis is ready in {dst}")


def download_base():
    from faster_whisper.utils import download_model
    for name in ("small", "large-v3"):
        print(f"Downloading whisper {name} ...")
        download_model(name)
    print("Done")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ours", help="whisper-small-hinglish-ct2.zip or its unzipped folder")
    ap.add_argument("--trelis", action="store_true")
    ap.add_argument("--base", action="store_true")
    a = ap.parse_args()
    if not (a.ours or a.trelis or a.base):
        ap.print_help()
    if a.ours:
        install_ours(a.ours)
    if a.trelis:
        convert_trelis()
    if a.base:
        download_base()
