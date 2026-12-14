import copy
import json
import os
from pathlib import Path
import random
import subprocess
import time
import urllib.request
import uuid

COMFY_URL = os.getenv("COMFY_URL", "http://127.0.0.1:8188")
REPO_DIR = Path(__file__).resolve().parent
BUILD_DIR = REPO_DIR / "build"
BUILD_DIR.mkdir(parents=True, exist_ok=True)
WORKFLOW_PATH = REPO_DIR / "Workflow.json"

CHARACTER_IMAGES = {
    "dan": "Dan.png",
    "dan_alt": "Also Dan.png",
    "girlfriend": "Dan's Girlfriend.png",
}


def get_media_duration(media_path: Path, fallback: float = 5.0) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    try:
        val = float(out)
        return val if val > 0 else fallback
    except ValueError:
        return fallback


def queue_comfy_prompt(workflow: dict) -> str:
    client_id = str(uuid.uuid4())
    payload = json.dumps({"prompt": workflow, "client_id": client_id}).encode("utf-8")
    req = urllib.request.Request(
        f"{COMFY_URL}/prompt",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"ComfyUI rejected prompt: {body}") from e
    return data["prompt_id"]


def wait_for_comfy_output(prompt_id: str, poll_sec: float = 3.0) -> dict:
    while True:
        with urllib.request.urlopen(f"{COMFY_URL}/history/{prompt_id}", timeout=60) as resp:
            history = json.loads(resp.read().decode("utf-8"))
        if prompt_id in history:
            return history[prompt_id]
        time.sleep(poll_sec)


def find_output_video(history_entry: dict, comfy_root: Path) -> Path:
    outputs = history_entry.get("outputs", {})
    for node_out in outputs.values():
        for key in ("videos", "gifs", "images"):
            for item in node_out.get(key, []):
                filename = item.get("filename")
                subfolder = item.get("subfolder", "")
                if filename:
                    candidate = comfy_root / "output" / subfolder / filename
                    if candidate.exists():
                        return candidate
    raise FileNotFoundError("Could not find rendered clip in ComfyUI output.")


def prepare_scene_clip(raw_clip: Path, out_clip: Path, target_sec: float, fps: int = 30) -> None:
    vf = (
        f"scale=1080:1920:flags=lanczos,"
        f"zoompan=z='min(zoom+0.0007,1.08)':d=1:s=1080x1920:fps={fps},"
        f"setsar=1,format=yuv420p"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-stream_loop",
        "-1",
        "-i",
        str(raw_clip),
        "-t",
        f"{target_sec:.3f}",
        "-vf",
        vf,
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
        str(out_clip),
    ]
    subprocess.run(cmd, check=True)


def concat_scenes_with_xfade(scene_files: list[Path], out_video: Path, fade_sec: float = 0.25) -> None:
    if not scene_files:
        raise ValueError("No scene clips to concatenate.")
    if len(scene_files) == 1:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(scene_files[0]), "-c", "copy", str(out_video)],
            check=True,
        )
        return

    inputs: list[str] = []
    for f in scene_files:
        inputs.extend(["-i", str(f)])

    durations = [get_media_duration(f, fallback=3.0) for f in scene_files]
    filter_parts: list[str] = []
    current_label = "[0:v]"
    running_offset = 0.0

    for idx in range(1, len(scene_files)):
        running_offset += max(0.5, durations[idx - 1] - fade_sec)
        out_label = "[vout]" if idx == len(scene_files) - 1 else f"[vx{idx}]"
        filter_parts.append(
            f"{current_label}[{idx}:v]xfade=transition=fade:duration={fade_sec}:offset={running_offset:.3f}{out_label}"
        )
        current_label = out_label

    cmd = [
        "ffmpeg",
        "-y",
        *inputs,
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        "[vout]",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        str(out_video),
    ]
    subprocess.run(cmd, check=True)


def build_ass_filter(ass_path: Path, cwd: Path) -> str:
    # Prefer relative path from working dir to avoid Windows drive-letter escaping issues in libass
    try:
        rel = ass_path.resolve().relative_to(cwd.resolve()).as_posix()
        escaped = rel.replace("'", r"\'")
        return f"ass='{escaped}'"
    except ValueError:
        posix_abs = ass_path.resolve().as_posix()
        # In FFmpeg filter args, escape '\' and ':' properly
        escaped_abs = posix_abs.replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
        return f"ass='{escaped_abs}'"


def main() -> None:
    comfy_root_env = os.getenv("COMFY_ROOT")
    if comfy_root_env:
        comfy_root = Path(comfy_root_env)
    else:
        comfy_root = Path.home() / "Desktop" / "ComfyUI_windows_portable" / "ComfyUI"

    plan = json.loads((BUILD_DIR / "current_plan.json").read_text(encoding="utf-8"))
    base_wf = json.loads(WORKFLOW_PATH.read_text(encoding="utf-8"))
    voice_mp3 = BUILD_DIR / "voiceover.mp3"
    ass_file = BUILD_DIR / "captions.ass"

    scenes = plan.get("scenes", [])
    voice_sec = get_media_duration(voice_mp3, fallback=10.0)
    total_sec = voice_sec + 0.5
    per_scene_sec = total_sec / max(1, len(scenes))

    prepared_clips: list[Path] = []
    for idx, scene in enumerate(scenes):
        print(f"Rendering scene {idx + 1}/{len(scenes)}...")
        wf = copy.deepcopy(base_wf)
        char_key = scene.get("character", "dan")
        wf["97"]["inputs"]["image"] = CHARACTER_IMAGES.get(char_key, "Dan.png")
        wf["171"]["inputs"]["text"] = scene.get(
            "visual_prompt", "Stylized 3D character reacting naturally."
        )
        if "181" in wf and "noise_seed" in wf["181"]["inputs"]:
            wf["181"]["inputs"]["noise_seed"] = random.randint(1, 2**50)

        prompt_id = queue_comfy_prompt(wf)
        hist = wait_for_comfy_output(prompt_id)
        raw_clip = find_output_video(hist, comfy_root)

        out_clip = BUILD_DIR / f"scene_{idx:02d}.mp4"
        prepare_scene_clip(raw_clip, out_clip, target_sec=per_scene_sec)
        prepared_clips.append(out_clip)

    stitched_video = BUILD_DIR / "stitched_no_subs.mp4"
    concat_scenes_with_xfade(prepared_clips, stitched_video)

    final_video = BUILD_DIR / "final_short.mp4"
    ass_filter = build_ass_filter(ass_file, REPO_DIR)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-stream_loop",
            "-1",
            "-i",
            str(stitched_video),
            "-i",
            str(voice_mp3),
            "-vf",
            ass_filter,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-t",
            f"{voice_sec:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "19",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(final_video),
        ],
        check=True,
    )
    print(f"Final Short rendered at: {final_video}")


if __name__ == "__main__":
    main()
