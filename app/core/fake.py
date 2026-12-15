"""Fake recognisers, OCR and summariser for APP_FAKE=1: try the whole interface on a laptop with no models.
The text is invented demo content, not real model output."""
import random

import pandas as pd

SCRIPT = [
    "नमस्ते इस tutorial में हम terminal में gcc command के बारे में सीखेंगे",
    "सबसे पहले terminal open करें और ctrl alt t दबाएं",
    "अब gedit text editor में एक नई file बनाइए जिसका नाम hello dot c है",
    "इस file में main function लिखें और printf statement type करें",
    "file को save करें और terminal पर वापस जाएं",
    "अब gcc hello dot c minus o hello type करें और enter दबाएं",
    "program चलाने के लिए dot slash hello type करें",
    "output में hello world दिखाई देगा इस तरह program compile होता है",
    "अगर कोई error आता है तो semicolon और brackets check करें",
    "assignment के रूप में अपना नाम print करने वाला program लिखें",
]
EN2DEVA = {"tutorial": "ट्यूटोरियल", "terminal": "टर्मिनल", "command": "कमांड", "file": "फाइल", "open": "ओपन",
           "save": "सेव", "type": "टाइप", "program": "प्रोग्राम", "error": "एरर", "editor": "एडिटर",
           "function": "फंक्शन", "output": "आउटपुट", "compile": "कंपाइल", "check": "चेक"}
PROFILE = {"whisper-small": (0.45, False, -1.15), "ours": (0.12, True, -0.45),
           "large-v3": (0.10, False, -0.35), "trelis": (0.06, True, -0.30)}


def transcribe(key, audio, clips):
    p, deva, lp = PROFILE.get(key, (0.2, False, -0.6))
    rows = []
    for i, (s, e) in enumerate(clips):
        R = random.Random(f"{key}-{i}")
        words = []
        for w in SCRIPT[i % len(SCRIPT)].split():
            if deva and w in EN2DEVA and R.random() < 0.6:
                words.append(EN2DEVA[w])
            elif R.random() < p:
                words.append(R.choice(["है", "the", "करें", w[::-1]]) if R.random() < 0.7 else "")
            else:
                words.append(w)
        text = " ".join(w for w in words if w)
        loop = key == "whisper-small" and i % 4 == 2
        if loop:
            text += (" " + " ".join(text.split()[-3:])) * 6
        rows.append({"clip": i, "start": round(s / 16000, 2), "end": round(e / 16000, 2), "text": text,
                     "avg_logprob": lp + R.uniform(-0.25, 0.25), "compression_ratio": 3.1 if loop else 1.4 + R.random() * 0.5,
                     "no_speech_prob": 0.02})
    return rows


def ocr_lines():
    lines = ["File Edit View Search Terminal Help", "$ gcc hello.c -o hello", "#include <stdio.h>",
             "printf(\"Hello World\\n\");", "Hello World", "Compiling a C program with gcc in the terminal",
             "Spoken Tutorial Project IIT Bombay"]
    return pd.DataFrame({"t": [2.0 * i for i in range(len(lines))], "text": lines, "conf": [80.0] * len(lines)})


def summary(transcript, screen=None):
    words = transcript.split()
    base = "Demo summary (fake model). The tutorial says: " + " ".join(words[:45])
    if screen:
        base += " On screen: " + " ".join(screen.split()[:20])
    return base
