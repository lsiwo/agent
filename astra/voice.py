"""Local push-to-talk. Neither audio nor transcripts are written to disk."""
import json
from pathlib import Path
import sys
import time


class Dictation:
    model = None

    def listen(self, stop, update):
        root = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
        folder = root / "models" / "vosk-ru"
        if not (folder / "am" / "final.mdl").is_file():
            raise RuntimeError("Распакуйте русскую модель Vosk в models/vosk-ru. Инструкция в README.")
        import sounddevice as sd
        import vosk
        if self.model is None:
            self.model = vosk.Model(str(folder))
        rate = int(sd.query_devices(kind="input")["default_samplerate"])
        recognizer = vosk.KaldiRecognizer(self.model, rate)
        parts = []
        if stop.is_set():
            return ""
        with sd.RawInputStream(samplerate=rate, dtype="int16", channels=1) as stream:
            deadline = time.monotonic() + 40
            update("Говорите… Нажмите ещё раз для завершения")
            while not stop.is_set() and time.monotonic() < deadline:
                chunk, _ = stream.read(rate // 8)
                if recognizer.AcceptWaveform(bytes(chunk)):
                    parts.append(json.loads(recognizer.Result())["text"])
                    partial = ""
                else:
                    partial = json.loads(recognizer.PartialResult())["partial"]
                if partial or parts:
                    update(" ".join(parts + [partial]).strip())
        parts.append(json.loads(recognizer.FinalResult())["text"])
        return " ".join(parts).strip()
