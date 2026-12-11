"""Generate the interviewer's question audio locally with Kokoro."""

from pathlib import Path
import wave

DEFAULT_VOICE = "af_heart"
DEFAULT_SPEED = 0.95
PREVIEW_TEXT = "Think about a recent conversation. What is one detail you remember clearly?"


class Narrator:
    def __init__(self, model_directory: Path, voice: str):
        model = model_directory / "kokoro-v1.0.onnx"
        voices = model_directory / "voices-v1.0.bin"
        if not model.is_file() or not voices.is_file():
            raise ValueError(f"Kokoro model files are missing in {model_directory}. See the README.")
        try:
            from kokoro_onnx import Kokoro
        except ImportError as error:
            raise ValueError("Install the narration group with uv sync --group narration.") from error
        self.engine = Kokoro(str(model), str(voices))
        if voice not in self.engine.get_voices():
            raise ValueError(f"Unknown Kokoro voice: {voice}")
        self.voice = voice

    def render(self, text: str, destination: Path) -> None:
        samples, rate = self.engine.create(
            text, voice=self.voice, speed=DEFAULT_SPEED, lang="en-us"
        )
        pcm = (samples.clip(-1, 1) * 32767).astype("<i2")
        with wave.open(str(destination), "wb") as audio:
            audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
            audio.writeframes(pcm.tobytes())
