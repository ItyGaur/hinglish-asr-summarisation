from faster_whisper import WhisperModel


class ASREngine:
    # Load once, then call transcribe() for each audio file.

    def __init__(self, model_dir, device="cuda", compute_type="float16"):
        self.model = WhisperModel(model_dir, device=device, compute_type=compute_type)

    def transcribe(self, audio_path, language="hi"):
        segments, info = self.model.transcribe(
            audio_path, language=language, beam_size=5, temperature=0.0,
            condition_on_previous_text=False, vad_filter=True,
            vad_parameters={"max_speech_duration_s": 15}, word_timestamps=True,
        )
        out = []
        for s in segments:
            out.append({
                "start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(),
                "avg_logprob": s.avg_logprob, "compression_ratio": s.compression_ratio,
                "no_speech_prob": s.no_speech_prob, "likely_loop": s.compression_ratio > 2.4,
                "words": [{"word": w.word, "start": w.start, "end": w.end, "prob": w.probability}
                          for w in (s.words or [])],
            })
        return {"language": info.language, "duration": info.duration, "segments": out}
