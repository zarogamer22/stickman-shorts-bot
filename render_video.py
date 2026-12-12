import json
import math
import textwrap
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from moviepy import VideoClip, AudioClip, CompositeAudioClip, concatenate_videoclips

W, H = 1080, 1920
FPS = 30

def draw_scene_bg(draw, scene):
    bg_colors = {
        "couch": (244, 241, 234),
        "car": (228, 235, 242),
        "bed": (238, 234, 245),
        "kitchen": (245, 242, 235),
        "table": (242, 236, 228),
    }
    draw.rectangle([0, 0, W, H], fill=bg_colors.get(scene, (244, 241, 234)))
    draw.rectangle([0, 1380, W, H], fill=(215, 210, 200))
    draw.line([(0, 1380), (W, 1380)], fill=(40, 40, 40), width=6)

    if scene == "couch":
        draw.rounded_rectangle([140, 1120, 940, 1380], radius=35, fill=(110, 130, 155), outline=(30, 30, 30), width=7)
        draw.rounded_rectangle([110, 1230, 970, 1380], radius=25, fill=(95, 115, 140), outline=(30, 30, 30), width=7)
    elif scene in ("table", "kitchen"):
        draw.rectangle([280, 1200, 800, 1235], fill=(185, 145, 105), outline=(30, 30, 30), width=6)
        draw.rectangle([330, 1235, 360, 1380], fill=(140, 105, 75), outline=(30, 30, 30), width=6)
        draw.rectangle([720, 1235, 750, 1380], fill=(140, 105, 75), outline=(30, 30, 30), width=6)
    elif scene == "bed":
        draw.rounded_rectangle([150, 1220, 930, 1380], radius=25, fill=(130, 165, 195), outline=(30, 30, 30), width=7)
        draw.rounded_rectangle([180, 1160, 400, 1230], radius=20, fill=(255, 255, 255), outline=(30, 30, 30), width=6)
    elif scene == "car":
        draw.arc([80, 780, 1000, 1750], start=180, end=360, fill=(50, 55, 65), width=16)

def draw_face(draw, cx, cy, face, is_gf=False):
    if face == "shocked":
        draw.ellipse([cx - 38, cy - 22, cx - 10, cy + 6], fill=(255, 255, 255), outline=(20, 20, 20), width=4)
        draw.ellipse([cx + 10, cy - 22, cx + 38, cy + 6], fill=(255, 255, 255), outline=(20, 20, 20), width=4)
        draw.ellipse([cx - 27, cy - 11, cx - 20, cy - 4], fill=(20, 20, 20))
        draw.ellipse([cx + 20, cy - 11, cx + 27, cy - 4], fill=(20, 20, 20))
        draw.ellipse([cx - 12, cy + 16, cx + 12, cy + 42], fill=(40, 40, 40))
    elif face == "side_eye":
        draw.ellipse([cx - 34, cy - 14, cx - 14, cy + 2], fill=(255, 255, 255), outline=(20, 20, 20), width=3)
        draw.ellipse([cx + 14, cy - 14, cx + 34, cy + 2], fill=(255, 255, 255), outline=(20, 20, 20), width=3)
        draw.ellipse([cx - 20, cy - 9, cx - 14, cy - 3], fill=(20, 20, 20))
        draw.ellipse([cx + 28, cy - 9, cx + 34, cy - 3], fill=(20, 20, 20))
        draw.line([(cx - 18, cy + 24), (cx + 18, cy + 24)], fill=(20, 20, 20), width=5)
    elif face == "angry":
        draw.line([(cx - 38, cy - 24), (cx - 12, cy - 12)], fill=(20, 20, 20), width=6)
        draw.line([(cx + 38, cy - 24), (cx + 12, cy - 12)], fill=(20, 20, 20), width=6)
        draw.ellipse([cx - 28, cy - 10, cx - 16, cy + 2], fill=(20, 20, 20))
        draw.ellipse([cx + 16, cy - 10, cx + 28, cy + 2], fill=(20, 20, 20))
        draw.arc([cx - 20, cy + 18, cx + 20, cy + 38], start=180, end=360, fill=(20, 20, 20), width=5)
    elif face in ("smug", "happy", "innocent"):
        draw.ellipse([cx - 28, cy - 14, cx - 16, cy - 2], fill=(20, 20, 20))
        draw.ellipse([cx + 16, cy - 14, cx + 28, cy - 2], fill=(20, 20, 20))
        draw.arc([cx - 22, cy + 8, cx + 22, cy + 32], start=0, end=180, fill=(20, 20, 20), width=5)
    else:
        draw.ellipse([cx - 28, cy - 12, cx - 16, cy], fill=(20, 20, 20))
        draw.ellipse([cx + 16, cy - 12, cx + 28, cy], fill=(20, 20, 20))
        draw.line([(cx - 16, cy + 22), (cx + 16, cy + 22)], fill=(20, 20, 20), width=5)
        if face == "sweat":
            draw.ellipse([cx + 46, cy - 35, cx + 58, cy - 15], fill=(90, 185, 255), outline=(20, 20, 20), width=3)

def draw_character(draw, x, y, pose, face, is_gf=False):
    lean = 22 if pose in ("lean_in", "pointing") else (-20 if pose == "shocked_back" else 0)
    hx, hy = x + lean, y - 240

    draw.line([(x - 22, y - 80), (x - 32, y)], fill=(25, 25, 25), width=12)
    draw.line([(x + 22, y - 80), (x + 32, y)], fill=(25, 25, 25), width=12)

    shirt_color = (155, 105, 210) if is_gf else (255, 115, 35)
    draw.rounded_rectangle([x - 48 + lean // 2, y - 185, x + 48 + lean // 2, y - 75],
                           radius=24, fill=shirt_color, outline=(25, 25, 25), width=7)

    if pose == "hands_up":
        draw.line([(x - 45, y - 165), (x - 95, y - 245)], fill=(25, 25, 25), width=11)
        draw.line([(x + 45, y - 165), (x + 95, y - 245)], fill=(25, 25, 25), width=11)
    elif pose == "facepalm":
        draw.line([(x - 45, y - 165), (hx - 15, hy + 10)], fill=(25, 25, 25), width=11)
        draw.line([(x + 45, y - 165), (x + 65, y - 95)], fill=(25, 25, 25), width=11)
    elif pose == "pointing":
        draw.line([(x - 45, y - 165), (x - 135, y - 175)], fill=(25, 25, 25), width=11)
        draw.line([(x + 45, y - 165), (x + 60, y - 95)], fill=(25, 25, 25), width=11)
    elif pose == "arms_crossed":
        draw.line([(x - 48, y - 150), (x + 48, y - 135)], fill=(25, 25, 25), width=11)
    else:
        draw.line([(x - 45, y - 165), (x - 65, y - 90)], fill=(25, 25, 25), width=11)
        draw.line([(x + 45, y - 165), (x + 65, y - 90)], fill=(25, 25, 25), width=11)

    if is_gf:
        draw.ellipse([hx + 45, hy - 35, hx + 95, hy + 25], fill=(45, 35, 35), outline=(25, 25, 25), width=6)

    draw.ellipse([hx - 68, hy - 68, hx + 68, hy + 68], fill=(255, 255, 255), outline=(25, 25, 25), width=8)
    draw_face(draw, hx, hy, face, is_gf=is_gf)

def draw_caption(draw, text):
    if not text:
        return
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 64)
    except Exception:
        font = ImageFont.load_default()

    lines = textwrap.wrap(text, width=22)
    y = 330
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        tw = bbox[2] - bbox[0]
        x = (W - tw) // 2
        draw.text((x, y), line, font=font, fill=(255, 255, 255), stroke_width=8, stroke_fill=(20, 20, 20))
        y += 82

def render_base_image(beat):
    img = Image.new("RGB", (W, H), (244, 241, 234))
    draw = ImageDraw.Draw(img)
    draw_scene_bg(draw, beat.get("scene", "couch"))

    if beat.get("gf_present", True):
        draw_character(draw, 380, 1380, beat.get("bob_pose", "neutral"), beat.get("bob_face", "blank"), is_gf=False)
        draw_character(draw, 700, 1380, beat.get("gf_pose", "neutral"), beat.get("gf_face", "blank"), is_gf=True)
    else:
        draw_character(draw, 540, 1380, beat.get("bob_pose", "neutral"), beat.get("bob_face", "blank"), is_gf=False)

    draw_caption(draw, beat.get("caption", ""))
    return img

def make_sfx_clip(sfx_type, start_t):
    if sfx_type == "pop":
        def fn(t):
            env = np.exp(-t * 35)
            freq = 320 + 650 * t
            val = 0.35 * env * np.sin(2 * np.pi * freq * t)
            return np.column_stack([val, val])
        return AudioClip(fn, duration=0.18, fps=44100).with_start(start_t)
    elif sfx_type == "boom":
        def fn(t):
            env = np.exp(-t * 4.5)
            freq = 110 * np.exp(-t * 2.2) + 38
            val = 0.55 * env * np.sin(2 * np.pi * freq * t)
            return np.column_stack([val, val])
        return AudioClip(fn, duration=0.85, fps=44100).with_start(start_t)
    return None

def main():
    with open("current_script.json", "r", encoding="utf-8") as f:
        script = json.load(f)

    clips = []
    audio_tracks = []
    current_t = 0.0

    for beat in script["beats"]:
        dur = float(beat.get("duration", 2.3))
        zoom_mode = beat.get("zoom", "none")
        base_pil = render_base_image(beat)

        def make_frame_fn(pil_img, z_mode):
            def frame_fn(t):
                scale = 1.0
                dx = 0
                if z_mode == "punch_in":
                    scale = 1.0 + 0.12 * min(1.0, t / 0.22)
                elif z_mode == "shake" and t < 0.35:
                    dx = int(14 * math.sin(t * 75) * (1 - t / 0.35))

                if scale == 1.0 and dx == 0:
                    return np.array(pil_img)

                nw, nh = int(W * scale), int(H * scale)
                resized = pil_img.resize((nw, nh), Image.Resampling.BILINEAR)
                left = max(0, min(nw - W, (nw - W) // 2 + dx))
                top = (nh - H) // 2
                cropped = resized.crop((left, top, left + W, top + H))
                return np.array(cropped)
            return frame_fn

        clip = VideoClip(make_frame_fn(base_pil, zoom_mode), duration=dur)
        clips.append(clip)

        sfx = make_sfx_clip(beat.get("sfx", "none"), current_t)
        if sfx:
            audio_tracks.append(sfx)
        current_t += dur

    def bgm_fn(t):
        beat_pos = (t * 2.2) % 1.0
        t_arr = np.asarray(t, dtype=float)
        note = np.where((t_arr * 2.2).astype(int) % 2 == 0, 196.0, 246.94)
        env = np.exp(-beat_pos * 9.0) * 0.06
        val = env * np.sin(2 * np.pi * note * t)
        return np.column_stack([val, val])

    audio_tracks.insert(0, AudioClip(bgm_fn, duration=current_t, fps=44100))

    final_video = concatenate_videoclips(clips, method="compose")
    final_video = final_video.with_audio(CompositeAudioClip(audio_tracks))
    final_video.write_videofile("output.mp4", fps=FPS, codec="libx264", audio_codec="aac", logger="bar")
    print("Rendered output.mp4 successfully.")

if __name__ == "__main__":
    main()
