"""Standalone macOS interview runner for externally recorded pilot sessions."""

import argparse
import json
import random
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from ..algorithms.behavioral_deviation import CONFIG
from .narration import DEFAULT_SPEED, DEFAULT_VOICE, PREVIEW_TEXT, Narrator

CATEGORIES = {
    "facts": ("bag", "desk", "kitchen", "coat", "phone", "shoes", "bicycle", "bookshelf"),
    "preferences": ("meal", "music", "season", "sport", "movie", "game", "dessert", "weather"),
    "memories": ("walk", "meal", "class", "trip", "game", "conversation", "book", "project"),
    "engagement": ("hobby", "skill", "gift", "goal", "story", "song", "achievement", "tradition"),
}
FRAMES = {
    "facts": ("When did you last use your {}?", "What color do you associate with your {}?",
              "Where do you usually keep items associated with your {}?"),
    "preferences": ("Describe one quality you look for in a favorite {}.",
                    "What is an example of a {} you would choose?",
                    "What is something you dislike about one type of {}?"),
    "memories": ("Describe a recent {} you remember.", "Recall a detail from a past {}.",
                 "Describe how a memorable {} began."),
    "engagement": ("Describe a {} that made you proud or happy.",
                   "Describe a positive surprise involving a {}.",
                   "What makes a {} personally meaningful to you?"),
}
COGNITIVE = (
    lambda rng: f"What is {rng.randrange(14, 39)} plus {rng.randrange(13, 39)}?",
    lambda rng: f"Spell {rng.choice(('garden', 'market', 'pencil', 'planet', 'silver'))} backwards.",
    lambda rng: "Repeat these numbers in reverse order: " + ", ".join(
        str(n) for n in rng.sample(range(1, 10), 4)),
    lambda rng: f"Name the capital of {rng.choice(('France', 'Italy', 'Spain', 'Greece', 'Japan'))}.",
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
    for category, subjects in CATEGORIES.items():
        bank = [template.format(subject) for template in FRAMES[category] for subject in subjects]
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
        rehearsal: bool = False, model_directory: Path | None = None) -> None:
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
        play_session(directory, seed, questions, commands, settings)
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
        play_session(directory, seed, questions, commands, settings)


def play_session(directory, seed, questions, commands, settings) -> None:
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

    def ask():
        question = questions[question_index]
        label.config(text="Listen")
        log("question_audio_start", question_id=question["id"])

        def respond():
            nonlocal phase, accepting_at
            log("question_audio_end", question_id=question["id"])
            phase = "response"
            accepting_at = time.monotonic() + 0.4
            label.config(text="Respond, then press Space or Enter")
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
            {"seed": seed, "voice": settings["voice"], "narration": settings, "questions": questions}, indent=2), encoding="utf-8")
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

    def advance(event):
        nonlocal phase, question_index
        if event.keysym in held:
            return
        held.add(event.keysym)
        if phase == "ready":
            phase = "waiting"
            begin()
        elif phase == "response" and time.monotonic() >= accepting_at:
            phase = "waiting"
            log("advance_key", key=event.keysym, question_id=questions[question_index]["id"])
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

    for key in ("space", "Return"):
        window.bind(f"<KeyPress-{key}>", advance)
        window.bind(f"<KeyRelease-{key}>", lambda event: held.discard(event.keysym))
    window.mainloop()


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
    args = parser.parse_args()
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
                model_directory=None if args.macos_voice else args.model_dir)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
