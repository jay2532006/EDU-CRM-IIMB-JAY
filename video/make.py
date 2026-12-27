"""Makes the three-minute video from the running demo: python video/make.py

Speaks the script with a Windows voice, films the real app with Playwright, and joins both with ffmpeg.
Needs demo.ps1 running and ffmpeg on the PATH. The result goes to submission/.
"""

import json
import os
import shutil
import subprocess
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK, OUT = ROOT / ".local" / "video", ROOT / "submission"
VOICE, FPS, GAP = "Heera", 30, 0.35
sys.path.insert(0, str(ROOT / "backend"))

from educrm import cost, gemini, settings  # noqa: E402

BY_RULES = "The brief shows what the student wants and was promised. Here, simple rules wrote it."
BY_GEMINI = "Gemini writes the brief from redacted text, and every point links to the message it came from."


def script(ai_works: bool) -> dict[str, list[str]]:
    price = cost.per_seat({k: i.default for k, i in cost.ASSUMPTIONS.items()}, "medium")["total"]
    return {
        "title": ["Every admission starts with a counsellor.",
                  "But student numbers end up on personal phones, and enquiries get forgotten.",
                  "EduCRM protects the student and rescues the admission."],
        "enquiry": ["A student scans a code and asks a question. There is no app to install.",
                    "Seconds later the enquiry is with Priya, a counsellor, and EduCRM says why.",
                    "Priya has room, handles this course and speaks Hindi."],
        "call": ["Priya replies in the chat, then starts a video call.",
                 "The student joins in the phone's browser. These are test pictures instead of faces.",
                 "Priya sees only the last four digits. No staff screen ever gets the full number."],
        "channels": ["Every channel, from WhatsApp to a campus visit, lands on one timeline.",
                     "WhatsApp, SMS and phone calls are simulated in this demo, and the screen says so.",
                     "When a student withdraws consent, EduCRM blocks that channel."],
        "recover": ["Today shows the admissions about to be lost, worst first, with the reasons.",
                    "Recover now opens the student, with the best channel chosen and a draft ready to edit.",
                    BY_GEMINI if ai_works else BY_RULES,
                    "Nothing is sent without a click. Once it is sent, the lead leaves the list.",
                    "And a promise to call tomorrow at five becomes a task at the right time."],
        "refused": ["This browser has no office certificate, so it gets nowhere.",
                    "Exports are refused for everyone.",
                    "The manager sees both at once.",
                    "Two tries on other counsellors' students lock the session, until a manager reviews it."],
        "log": ["What if a database administrator secretly changes the log?",
                "Verify log finds the change and names the row."],
        "team": ["Team leads see who is busy, which students have nobody, and what is late."],
        "architecture": ["Contacts sit in an encrypted vault that only one small service can open.",
                         "This page also shows what leaves the office, such as call media and redacted text."],
        "cost": [f"At medium use, it costs about ₹{price:.0f} per counsellor seat per month, before GST.",
                 "Every assumption is on the page and can be changed."],
        "end": ["EduCRM. Protect the student. Rescue the admission."],
    }


def spoken(text: str) -> str:
    import re
    return re.sub(r"₹(\d+)", r"\1 rupees", text).replace("EduCRM", "Edu C R M").replace("SMS", "S M S").replace("GST", "G S T")


def gemini_works() -> bool:
    config = settings.load("api")
    if config.get("AI_MODE") != "gemini" or not config.get("GEMINI_API_KEY"):
        return False
    try:
        gemini.ask(config, "Answer yes.", "Hello", {"type": "object", "properties": {"yes": {"type": "boolean"}}, "required": ["yes"]})
        return True
    except Exception:
        return False


def run(*command, **more) -> None:
    subprocess.run([str(c) for c in command], check=True, **more)


def ffmpeg(*arguments) -> None:
    run("ffmpeg", "-y", "-loglevel", "error", *arguments)


def speak(scenes: dict[str, list[str]]) -> dict:
    """When each sentence starts inside its scene, and how long the scene has to be."""
    folder = WORK / "voice"
    folder.mkdir(parents=True)
    lines = [text for texts in scenes.values() for text in texts]
    (WORK / "lines.json").write_text(json.dumps([spoken(t) for t in lines]), "utf-8")
    run("powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ROOT / "video" / "speak.ps1", "-Lines", WORK / "lines.json", "-Folder", folder, "-Voice", VOICE)
    plan, n = {}, 0
    for name, texts in scenes.items():
        at, said = 0.3, []
        for text in texts:
            with wave.open(str(folder / f"{n:03}.wav")) as wav:
                seconds = wav.getnframes() / wav.getframerate()
            said.append({"text": text, "wav": f"{n:03}.wav", "at": at, "seconds": seconds})
            at, n = at + seconds + GAP, n + 1
        plan[name] = {"said": said, "seconds": at}
    return plan


def camera(name: str, text: str, colour: str) -> None:
    """A moving test picture, so that nobody's face is needed."""
    ffmpeg("-f", "lavfi", "-i", f"color=c={colour}:s=640x480:r=15:d=8", "-f", "lavfi", "-i", "color=c=white@0.5:s=60x8:r=15:d=8", "-filter_complex",
           f"[0]drawtext=fontfile='C\\:/Windows/Fonts/segoeui.ttf':text='{text}':fontsize=34:fontcolor=white:x=(w-tw)/2:y=200,drawtext=fontfile='C\\:/Windows/Fonts/segoeui.ttf':text='test picture':fontsize=24:fontcolor=white:x=(w-tw)/2:y=250[b];"
           "[b][1]overlay=x='290+110*sin(2*PI*t/4)':y=310", "-pix_fmt", "yuv420p", WORK / f"{name}.y4m")


def film_strip(page: str) -> tuple[Path, float]:
    """One video per filmed window, from pictures that were taken only when something changed."""
    pictures = sorted((WORK / "frames" / page).glob("*.jpg"))
    times = [float(p.stem) for p in pictures]
    lines = ["ffconcat version 1.0"]
    for p, t, after in zip(pictures, times, times[1:] + [times[-1] + 60]):
        lines += [f"file 'frames/{page}/{p.name}'", f"duration {max(after - t, 0.001):.4f}"]
    lines.append(f"file 'frames/{page}/{pictures[-1].name}'")  # Or ffmpeg skips how long the last one lasts.
    (WORK / f"{page}.txt").write_text("\n".join(lines), "utf-8")
    ffmpeg("-f", "concat", "-i", WORK / f"{page}.txt", "-vf", f"fps={FPS},scale=trunc(iw/2)*2:trunc(ih/2)*2:in_range=pc:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "10", WORK / f"{page}.mp4")
    return WORK / f"{page}.mp4", times[0]


BACK = "0xefeadf"


def join(plan: dict, shots: list[dict]) -> None:
    strips = {page: film_strip(page) for page in {p for s in shots for p in s["pages"]}}
    pieces, starts, frame = [], {}, 0
    for n, shot in enumerate(shots):
        starts.setdefault(shot["scene"], frame / FPS)
        frames = max(1, round((shot["to"] - shot["from"]) * FPS))
        inputs = [a for p in shot["pages"] for a in ("-ss", f"{max(0, shot['from'] - strips[p][1]):.3f}", "-i", strips[p][0])]
        if len(shot["pages"]) == 2:  # The office screen and a phone.
            picture = (f"color=c={BACK}:s=1920x1080:r={FPS}[b];[0]scale=1424:-2[o];[1]scale=-2:936[p];[b][o]overlay=24:92:eof_action=repeat[x];[x][p]overlay=1920-24-w:24:eof_action=repeat")
        else:
            picture = f"color=c={BACK}:s=1920x1080:r={FPS}[b];[0]scale=-2:976[o];[b][o]overlay=(W-w)/2:0:eof_action=repeat"
        ffmpeg(*inputs, "-filter_complex", picture, "-frames:v", frames, "-r", FPS, "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", WORK / f"piece{n:03}.mp4")
        pieces.append(f"file 'piece{n:03}.mp4'")
        frame += frames
    (WORK / "pieces.txt").write_text("\n".join(pieces), "utf-8")

    said = [(starts[name] + s["at"], s) for name, scene in plan.items() for s in scene["said"]]
    with wave.open(str(WORK / "voice" / said[0][1]["wav"])) as wav:
        shape = wav.getparams()
    size = shape.sampwidth * shape.nchannels
    sound = bytearray(round(frame / FPS * shape.framerate) * size)
    stamp = lambda t, dot: f"{int(t // 3600):0{2 if dot == ',' else 1}}:{int(t % 3600 // 60):02}:{int(t % 60):02}{dot}{int(t % 1 * (1000 if dot == ',' else 100)):0{3 if dot == ',' else 2}}"
    srt, ass = [], [(WORK.parent.parent / "video" / "captions.ass").read_text("utf-8").rstrip()]
    for n, (at, s) in enumerate(said, 1):
        with wave.open(str(WORK / "voice" / s["wav"])) as wav:
            data = wav.readframes(wav.getnframes())
        begin = round(at * shape.framerate) * size
        sound[begin:begin + len(data)] = data[:max(0, len(sound) - begin)]
        end = at + s["seconds"] + 0.15
        srt.append(f"{n}\n{stamp(at, ',')} --> {stamp(end, ',')}\n{s['text']}\n")
        ass.append(f"Dialogue: 0,{stamp(at, '.')},{stamp(end, '.')},Say,,0,0,0,,{s['text']}")
    with wave.open(str(WORK / "voice.wav"), "wb") as wav:
        wav.setparams(shape)
        wav.writeframes(bytes(sound))
    (WORK / "captions.ass").write_text("\n".join(ass) + "\n", "utf-8")
    OUT.mkdir(exist_ok=True)
    (OUT / "EduCRM-video.srt").write_text("\n".join(srt), "utf-8")
    ffmpeg("-f", "concat", "-i", WORK / "pieces.txt", "-i", WORK / "voice.wav", "-vf", "subtitles=.local/video/captions.ass", "-af", "loudnorm=I=-16:TP=-1.5", "-ar", "48000",
           "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", OUT / "EduCRM-video.mp4")
    print(f"{OUT / 'EduCRM-video.mp4'}: {frame / FPS:.0f} seconds")


if __name__ == "__main__":
    os.chdir(ROOT)
    if sys.argv[1:] != ["join"]:  # "join" puts the last filming together again.
        shutil.rmtree(WORK, ignore_errors=True)
        WORK.mkdir(parents=True)
        ai = gemini_works()
        plan = speak(script(ai))
        (WORK / "plan.json").write_text(json.dumps({"ai": ai, "scenes": plan}), "utf-8")
        camera("counsellor", "Counsellor", "0x1c5a3f")
        camera("student", "Student", "0x5d594f")
        print(f"Spoken: {sum(s['seconds'] for s in plan.values()):.0f} seconds. The brief is by {'Gemini' if ai else 'rules'}. Filming now.")
        run(shutil.which("npx"), "playwright", "test", "video.spec.ts", "--workers=1", "--reporter=line", cwd=ROOT / "e2e", env=os.environ | {"VIDEO": "1"})
    join(json.loads((WORK / "plan.json").read_text("utf-8"))["scenes"], json.loads((WORK / "shots.json").read_text("utf-8")))
