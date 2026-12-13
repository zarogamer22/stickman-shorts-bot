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


def get_audio_duration(mp3_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(mp3_path),
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    return max(5.0, float(out))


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
    raise FileNotFoundError("Could not find rendered clip in Com
