"""Standalone macOS interview runner for externally recorded pilot sessions."""

import argparse
from collections import deque
from math import isfinite
import json
import random
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from ..algorithms.behavioral_deviation import CONFIG
from .end_of_answer import EndOfAnswer
from .narration import DEFAULT_SPEED, DEFAULT_VOICE, PREVIEW_TEXT, Narrator

QUESTION_BANK_VERSION = "everyday-v2"

CATEGORIES = {
    "facts": (
        "What did you last eat?",
        "What are you wearing on your feet right now?",
        "How many lights are on in the room right now?",
        "What did you last drink?",
        "What color is the top you are wearing?",
        "Which hand do you usually write with?",
        "Are you sitting or standing right now?",
        "Is it light or dark outside right now?",
        "What is directly in front of you right now?",
        "What day of the week is it today?",
        "What kind of device are you using for this interview?",
        "What color is the wall or surface nearest to you?",
        "What room are you in?",
        "Are you wearing headphones right now?",
        "What is one object you can see to your left?",
        "What month is it right now?",
        "How did you get to where you are sitting or standing?",
        "What is one sound you can hear right now?",
        "Is the room warmer or cooler than you would like?",
    ),
    "preferences": (
        "Would you rather have a sweet snack or a salty snack?",
        "What is one meal you would happily eat again?",
        "What drink would you choose right now if you could have anything?",
        "Do you prefer cool weather or warm weather?",
        "Would you rather spend free time indoors or outdoors?",
        "Do you prefer bright lighting or dim lighting when relaxing?",
        "What type of music do you like, if any?",
        "Do you prefer cooking at home or getting food elsewhere?",
        "What is one color you would choose for a shirt?",
        "Do you prefer mornings or evenings?",
        "Would you rather watch something funny or something dramatic?",
        "Do you like a quiet room or some background sound?",
        "What is a snack you would choose at a store?",
        "Do you prefer showers that are hot or just warm?",
        "Would you rather take a walk or sit somewhere comfortable?",
        "Which season do you enjoy most?",
        "What style of shoes do you find most comfortable?",
        "Would you rather listen to an audiobook or read the same book?",
        "What is one topping you like or would leave off a pizza?",
    ),
    "memories": (
        "What is the most recent thing you did before sitting down for this interview?",
        "Where were you when you last had something to eat?",
        "What is one thing you remember seeing when you woke up today?",
        "What is the last room you were in before this one?",
        "Describe one thing you did to get ready today.",
        "What is one thing you remember doing yesterday?",
        "Describe the last thing you remember picking up.",
        "What is one sound you remember hearing earlier today?",
        "What were you doing the last time you checked the time?",
        "What is one thing you remember seeing on a screen today?",
        "Describe the last time you went from one room to another.",
        "What do you remember about your last drink of water?",
        "What is the last item of clothing you put on?",
        "Describe something you remember looking at just before this interview.",
        "What do you remember doing the last time you were in the kitchen?",
        "What is one thing you can recall about your last meal?",
        "What is one thing you remember touching this morning?",
        "What do you remember doing the last time you opened a door?",
        "Describe what you did to settle into your current spot.",
    ),
    "engagement": (
        "What is one small thing that usually makes your day better?",
        "What is something you usually look forward to after a busy day?",
        "Name one activity you find relaxing.",
        "What is one food you find comforting?",
        "What kind of weather tends to put you in a good mood?",
        "What is one thing you like about where you are right now?",
        "What is something you enjoy doing when you have a few minutes free?",
        "What is a sound you enjoy hearing?",
        "What is one thing you are looking forward to today or tomorrow?",
        "What is one familiar place where you feel comfortable?",
        "Name one simple thing that makes a room feel welcoming to you.",
        "What is one small task that feels satisfying when you finish it?",
        "What is a kind of joke or funny situation you tend to enjoy?",
        "What is a smell you like?",
        "What is something you would enjoy doing on a day off?",
        "What is one ordinary object you would miss if it were gone?",
        "What is something that helps you unwind?",
        "What is one thing you like about a meal you eat regularly?",
        "What is one kind of scenery you enjoy looking at?",
    ),
}
COGNITIVE = (
    lambda rng: f"What is {rng.randrange(14, 39)} plus {rng.randrange(13, 39)}?",
    lambda rng: f"Spell {rng.choice(('garden', 'market', 'pencil', 'planet', 'silver'))} backwards.",
    lambda rng: "Repeat these numbers in reverse order: " + ", ".join(
        str(n) for n in rng.sample(range(1, 10), 4)),
    lambda rng: f"How many days are there in {rng.randrange(2, 9)} weeks?",
    lambda rng: f"Name three kinds of {rng.choice(('fruit', 'tree', 'bird', 'fish', 'flower'))}.",
    lambda rng: f"How many {rng.choice(('centimeters are in', 'millimeters are in'))}"
                f" {rng.randrange(2, 10)} meters?",
    lambda rng: f"If you must {rng.choice(('unlock a door', 'open a box', 'unwrap a gift'))}"
                " before taking an object out, which action comes first?",
    lambda rng: f"Which is larger: {rng.randrange(30, 60)} plus twelve, "
                f"or {rng.randrange(40, 75)} minus four?",
)


def question_sets(seed: int) -> list[list[dict]]:
    """Draw 35 questions per session, with one recurring item per personal category."""
    rng = random.Random(seed)
    sessions = [[] for _ in range(CONFIG["sessions"])]
    count = CONFIG["questions_per_category"]
    for category, prompts in CATEGORIES.items():
        bank = list(prompts)
        repeated = bank.pop(0)
        rng.shuffle(bank)
        for session in sessions:
            selected = [repeated] + [bank.pop() for _ in range(count - 1)]
            session.extend({"category": category, "text": text} for text in selected)
    seen = set()
    for session in sessions:
        for make in rng.sample(COGNITIVE, count):
            question = make(rng)
            while question in seen:
                question = make(rng)
            seen.add(question)
            session.append({"category": "cognitive_load", "text": question})
        rng.shuffle(session)
        for index, row in enumerate(session, 1):
            row["id"] = f"q{index:02d}"
    return sessions


def run(root: Path, session_number: int, seed: int, voice: str, *,
        rehearsal: bool = False, model_directory: Path | None = None, endpoint: EndOfAnswer | None = None) -> None:
    session_id = f"session_{session_number:03d}"
    directory = root / "sessions" / session_id
    if (directory / "protocol").exists():
        raise ValueError(f"{session_id} already has a protocol. Use another session or rehearsal folder.")
    questions = question_sets(seed)[session_number - 1]
    if rehearsal:
        questions = questions[:3]
    settings = {"engine": "macos_say", "voice": voice}
    if model_directory is None:
        commands = [["say", "-v", voice, question["text"]] for question in questions]
        play_session(directory, seed, questions, commands, settings, endpoint)
        return

    settings = {"engine": "kokoro-v1.0", "voice": voice, "speed": DEFAULT_SPEED,
                "language": "en-us"}
    narrator = Narrator(model_directory, voice)
    with TemporaryDirectory(prefix="bsa-interview-audio-") as temporary:
        commands = []
        print(f"Preparing audio for {len(questions)} questions…", flush=True)
        for question in questions:
            clip = Path(temporary) / (question["id"] + ".wav")
            narrator.render(question["text"], clip)
            commands.append(["afplay", str(clip)])
        play_session(directory, seed, questions, commands, settings, endpoint)


def play_session(directory, seed, questions, commands, settings, endpoint) -> None:
    import tkinter as tk

    session_id = directory.name
    protocol = directory / "protocol"
    window = tk.Tk()
    window.title("Interview session")
    label = tk.Label(window, text="Press Space or Enter to begin", padx=64, pady=48)
    label.pack()
    phase = "ready"
    held = set()
    question_index = 0
    accepting_at = 0.0
    start = time.monotonic()
    levels = deque(maxlen=100)
    microphone = None

    def log(event, **fields):
        with (protocol / "events.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"event": event, "elapsed": time.monotonic() - start,
                                     "utc_ns": time.time_ns(), **fields}) + "\n")

    def audio(command, done):
        process = subprocess.Popen(command)

        def poll():
            result = process.poll()
            if result is None:
                window.after(15, poll)
            elif result == 0:
                done()
            else:
                log("audio_failure", status=result)
                label.config(text="Audio playback failed. Close this session.")
        poll()

    def tone(name, done):
        log("tone_start", tone=name)
        def finished():
            log("tone_end", tone=name)
            done()
        sound = "Glass" if name == "start" else "Ping"
        audio(["afplay", f"/System/Library/Sounds/{sound}.aiff"], finished)

    def start_microphone():
        nonlocal microphone
        if endpoint is None:
            return
        try:
            import sounddevice as sd
            import numpy as np

            rate = int(sd.query_devices(kind="input")["default_samplerate"])

            def measure(samples, frames, _timing, status):
                if not status:
                    rms = float(np.sqrt(np.mean(samples * samples)))
                    levels.append((rms, frames / rate))

            microphone = sd.InputStream(
                channels=1, samplerate=rate, blocksize=max(1, rate // 20),
                dtype="float32", callback=measure,
            )
            microphone.start()
        except (ImportError, OSError, ValueError, RuntimeError) as error:
            if microphone is not None:
                microphone.close()
            microphone = None
            print(f"Microphone unavailable: {error}. Use Space or Enter.", flush=True)

    def poll_microphone():
        if phase == "response" and time.monotonic() >= accepting_at and microphone is not None:
            while levels:
                rms, duration = levels.popleft()
                if endpoint.observe(rms, duration):
                    finish_response()
                    break
        else:
            levels.clear()
        window.after(50, poll_microphone)

    def ask():
        question = questions[question_index]
        label.config(text="Listen")
        log("question_audio_start", question_id=question["id"])

        def respond():
            nonlocal phase, accepting_at
            log("question_audio_end", question_id=question["id"])
            phase = "response"
            accepting_at = time.monotonic() + 0.4
            if endpoint is not None:
                endpoint.reset()
                levels.clear()
            label.config(text="Respond aloud, or press Space or Enter"
                         if microphone is not None else "Respond, then press Space or Enter")
        audio(commands[question_index], respond)

    def begin():
        nonlocal start
        try:
            protocol.mkdir(parents=True, exist_ok=False)
        except FileExistsError:
            label.config(text="This session already has a protocol. Select a new session.")
            return
        start = time.monotonic()
        for folder in ("media", "annotations", "analysis"):
            (directory / folder).mkdir(exist_ok=True)
        (protocol / "questions.json").write_text(json.dumps(
            {"seed": seed, "voice": settings["voice"], "narration": settings,
             "question_bank_version": QUESTION_BANK_VERSION, "questions": questions,
             "automatic_advance": {"silence_seconds": endpoint.pause_seconds,
                                   "threshold_dbfs": endpoint.threshold_dbfs}
             if microphone is not None else None}, indent=2), encoding="utf-8")
        annotations = [
            {"response_id": f"{session_id}:{row['id']}", "intent": None, "accuracy": None,
             "transcript": None, "truthful_answer": None, "usable": None,
             "verification": "self_reported"} for row in questions
        ]
        with (directory / "annotations" / "response_labels.json").open("x", encoding="utf-8") as stream:
            json.dump({"followed_session_condition": None, "responses": annotations}, stream, indent=2)
        log("session_start", session_id=session_id)

        def baseline():
            log("baseline_start")
            label.config(text="Remain still")
            def end():
                log("baseline_end")
                ask()
            window.after(CONFIG["baseline_seconds"] * 1000, end)
        tone("start", baseline)

    def finish_response(key=None):
        nonlocal phase, question_index
        phase = "waiting"
        question_id = questions[question_index]["id"]
        if key is None:
            log("advance_silence", question_id=question_id)
        else:
            log("advance_key", key=key, question_id=question_id)
        question_index += 1
        if question_index == len(questions):
            def complete():
                log("session_complete")
                label.config(text="Session complete")
            tone("end", complete)
        else:
            log("recovery_start")
            label.config(text="Wait")
            def recover():
                log("recovery_end")
                ask()
            window.after(CONFIG["recovery_seconds"] * 1000, recover)

    def advance(event):
        nonlocal phase
        if event.keysym in held:
            return
        held.add(event.keysym)
        if phase == "ready":
            phase = "waiting"
            begin()
        elif phase == "response" and time.monotonic() >= accepting_at:
            finish_response(event.keysym)

    for key in ("space", "Return"):
        window.bind(f"<KeyPress-{key}>", advance)
        window.bind(f"<KeyRelease-{key}>", lambda event: held.discard(event.keysym))
    start_microphone()
    if microphone is not None:
        window.after(50, poll_microphone)
    try:
        window.mainloop()
    finally:
        if microphone is not None:
            microphone.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?")
    parser.add_argument("session", type=int, nargs="?", choices=range(1, CONFIG["sessions"] + 1))
    parser.add_argument("--seed", type=int)
    parser.add_argument("--voice", help="Kokoro voice ID, or an installed voice with --macos-voice.")
    parser.add_argument("--macos-voice", action="store_true", help="Use macOS speech synthesis.")
    parser.add_argument("--preview-voice", action="store_true", help="Play a sample without opening a session.")
    parser.add_argument("--model-dir", type=Path, default=Path("data/models/kokoro"))
    parser.add_argument("--rehearsal", action="store_true",
                        help="Use only three questions in a disposable session directory.")
    parser.add_argument("--manual-advance", action="store_true", help="Use keys only; do not open the mic.")
    parser.add_argument("--silence-seconds", type=float, default=3.0)
    parser.add_argument("--voice-threshold-dbfs", type=float, default=-38.0)
    args = parser.parse_args()
    if not isfinite(args.silence_seconds) or args.silence_seconds < 1:
        parser.error("--silence-seconds must be finite and at least 1.")
    if not -100 <= args.voice_threshold_dbfs <= 0:
        parser.error("--voice-threshold-dbfs must be between -100 and 0.")
    endpoint = None if args.manual_advance else EndOfAnswer(
        args.silence_seconds, args.voice_threshold_dbfs
    )
    voice = args.voice or ("Samantha" if args.macos_voice else DEFAULT_VOICE)
    try:
        if args.preview_voice:
            if args.macos_voice:
                subprocess.run(["say", "-v", voice, PREVIEW_TEXT], check=True)
            else:
                with TemporaryDirectory(prefix="bsa-voice-preview-") as temporary:
                    clip = Path(temporary) / "preview.wav"
                    Narrator(args.model_dir, voice).render(PREVIEW_TEXT, clip)
                    subprocess.run(["afplay", str(clip)], check=True)
        else:
            if args.root is None or args.session is None or args.seed is None:
                parser.error("Specify a session root, session number, and --seed.")
            run(args.root, args.session, args.seed, voice, rehearsal=args.rehearsal,
                model_directory=None if args.macos_voice else args.model_dir, endpoint=endpoint)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
