import copy
import glob
import json
import math
import os
import random
import subprocess
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path
import imageio_ffmpeg
import numpy as np

COMFY_URL = os.environ.get("COMFY_URL", "http://127.0.0.1:8188")
WORKFLOW_PATH = Path("Workflow.json")
COMFY_OUTPUT_DIR = Path(
    os.environ.get(
        "COMFY_OUTPUT_DIR",
        r"C:\Users\zar\Desktop\ComfyUI_windows_portable\ComfyUI\output",
    )
)

BUILD_DIR = Path("build")
PLAN_FILE = BUILD_DIR / "current_plan.json"
VOICE_FILE = BUILD_DIR / "voiceover.mp3"
SRT_FILE = BUILD_DIR / "captions.srt"
FINAL_VIDEO = BUILD_DIR / "final_short.mp4"


def get_ffmpeg() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


def get_audio_duration(audio_path: Path) -> float:
    ffmpeg = get_ffmpeg()
    proc = subprocess.run(
        [ffmpeg, "-i", str(audio_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    for line in proc.stderr.splitlines():
        if "Duration:" in line:
            raw = line.split("Duration:")[1].split(",")[0].strip()
            h, m, s = raw.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    return 25.0


def ensure_default_audio_assets() -> tuple[Path, Path]:
    assets_dir = Path("assets")
    assets_dir.mkdir(exist_ok=True)
    bg_path = assets_dir / "bg_music.wav"
    pop_path = assets_dir / "pop.wav"

    custom_bg = assets_dir / "bg_music.mp3"
    custom_pop = assets_dir / "pop.mp3"

    sr = 44100
    if not custom_bg.exists() and not bg_path.exists():
        # Soft lo-fi chord pulse (4s loopable)
        t = np.linspace(0, 4.0, sr * 4, endpoint=False)
        chords = [
            (261.63, 329.63, 392.00, 493.88),
            (220.00, 261.63, 329.63, 392.00),
            (174.61, 220.00, 261.63, 349.23),
            (196.00, 246.94, 293.66, 392.00),
        ]
        wave_data = np.zeros_like(t)
        for idx, freqs in enumerate(chords):
            mask = (t >= idx) & (t < idx + 1)
            local_t = t[mask] - idx
            env = np.sin(np.pi * local_t) ** 0.5
            chord_sig = sum(np.sin(2 * np.pi * f * local_t) for f in freqs) / len(freqs)
            wave_data[mask] = chord_sig * env * 0.18
        pcm = (np.clip(wave_data, -1.0, 1.0) * 32767).astype(np.int16)
        with wave.open(str(bg_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(pcm.tobytes())

    if not custom_pop.exists() and not pop_path.exists():
        # Subtle comedic pop transition (0.14s)
        t = np.linspace(0, 0.14, int(sr * 0.14), endpoint=False)
        freq = 320 + 520 * (t / 0.14)
        env = np.exp(-t * 28)
        sig = np.sin(2 * np.pi * freq * t) * env * 0.45
        pcm = (np.clip(sig, -1.0, 1.0) * 32767).astype(np.int16)
        with wave.open(str(pop_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(pcm.tobytes())

    return (custom_bg if custom_bg.exists() else bg_path, custom_pop if custom_pop.exists() else pop_path)


def queue_comfy_clip(prompt_text: str, duration_sec: int = 2) -> Path:
    base_wf = json.loads(WORKFLOW_PATH.read_text(encoding="utf-8"))
    wf = copy.deepcopy(base_wf)
    wf["171"]["inputs"]["text"] = prompt_text
    wf["192"]["inputs"]["value"] = int(duration_sec)
    wf["181"]["inputs"]["noise_seed"] = random.randint(1, 2**48 - 1)

    before_files = set(glob.glob(str(COMFY_OUTPUT_DIR / "**" / "*.mp4"), recursive=True))

    payload = json.dumps({"prompt": wf}).encode("utf-8")
    req = urllib.request.Request(
        f"{COMFY_URL}/prompt",
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            prompt_id = json.loads(resp.read().decode("utf-8"))["prompt_id"]
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"ComfyUI rejected prompt: {e.read().decode('utf-8', errors='replace')}") from e

    print(f"Queued ComfyUI job: {prompt_id}")
    while True:
        time.sleep(5)
        with urllib.request.urlopen(f"{COMFY_URL}/history/{prompt_id}", timeout=30) as resp:
            hist = json.loads(resp.read().decode("utf-8"))
        if prompt_id in hist:
            status = hist[prompt_id].get("status", {})
            if status.get("status_str") == "error":
                raise RuntimeError(f"ComfyUI execution failed: {status}")
            break

    time.sleep(1.5)
    after_files = set(glob.glob(str(COMFY_OUTPUT_DIR / "**" / "*.mp4"), recursive=True))
    new_files = list(after_files - before_files)
    if new_files:
        return Path(max(new_files, key=os.path.getmtime))

    all_mp4s = glob.glob(str(COMFY_OUTPUT_DIR / "**" / "*.mp4"), recursive=True)
    if not all_mp4s:
        raise FileNotFoundError(f"No .mp4 outputs found in {COMFY_OUTPUT_DIR}")
    return Path(max(all_mp4s, key=os.path.getmtime))


def fit_clip_to_duration(src_clip: Path, target_sec: float, out_clip: Path) -> None:
    ffmpeg = get_ffmpeg()
    # Ping-pong loop + smooth 30fps upscale to 1080x1920 Shorts resolution
    vf = (
        "scale=1080:1920:flags=lanczos,"
        "fps=30,"
        "split[a][b];[b]reverse[r];[a][r]concat=n=2:v=1:a=0"
    )
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-stream_loop",
            "-1",
            "-i",
            str(src_clip),
            "-vf",
            vf,
            "-t",
            f"{target_sec:.3f}",
            "-an",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "fast",
            str(out_clip),
        ],
        check=True,
    )


def render_short() -> Path:
    plan = json.loads(PLAN_FILE.read_text(encoding="utf-8"))
    scenes = plan["scenes"]
    total_audio_sec = get_audio_duration(VOICE_FILE) + 0.6
    per_scene_sec = max(2.5, total_audio_sec / len(scenes))

    fitted_clips: list[Path] = []
    for idx, scene in enumerate(scenes, start=1):
        print(f"Rendering scene {idx}/{len(scenes)}...")
        raw_clip = queue_comfy_clip(scene["visual_prompt"], duration_sec=2)
        fitted_path = BUILD_DIR / f"scene_{idx:02d}.mp4"
        fit_clip_to_duration(raw_clip, per_scene_sec, fitted_path)
        fitted_clips.append(fitted_path)

    concat_list = BUILD_DIR / "concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in fitted_clips),
        encoding="utf-8",
    )

    ffmpeg = get_ffmpeg()
    merged_video = BUILD_DIR / "merged_silent.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c",
            "copy",
            str(merged_video),
        ],
        check=True,
    )

    bg_music, pop_sfx = ensure_default_audio_assets()
    srt_escaped = SRT_FILE.resolve().as_posix().replace(":", "\\:")

    # Mix voiceover (100%) + looped background music (14%) + transition pop SFX at scene cuts, and burn captions
    filter_complex = (
        f"[0:v]subtitles='{srt_escaped}':force_style="
        "'FontName=Arial,FontSize=18,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
        "BorderStyle=1,Outline=3,Shadow=1,Alignment=2,MarginV=130'[v];"
        "[1:a]volume=1.0[vo];"
        "[2:a]volume=0.14[bg];"
        "[3:a]volume=0.35,adelay=150|150[sfx];"
        "[vo][bg][sfx]amix=inputs=3:duration=first:dropout_transition=2[a]"
    )

    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(merged_video),
            "-i",
            str(VOICE_FILE),
            "-stream_loop",
            "-1",
            "-i",
            str(bg_music),
            "-i",
            str(pop_sfx),
            "-filter_complex",
            filter_complex,
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            str(FINAL_VIDEO),
        ],
        check=True,
    )

    print(f"Final Short rendered at: {FINAL_VIDEO}")
    return FINAL_VIDEO


if __name__ == "__main__":
    render_short()
