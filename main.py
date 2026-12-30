import os, json, asyncio, subprocess, requests, feedparser, random, urllib.parse, time
from datetime import datetime, timezone
from google import genai
from google.genai import types
import edge_tts
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from sound_engine import generate_soundtrack

# 1. Load skill, strategy & history
with open("skills/shorts.md", "r") as f:
    skill = f.read()
with open("strategy.json", "r") as f:
    strategy = json.load(f)
with open("history.json", "r") as f:
    history = json.load(f)

past_titles = [h["title"] for h in history[-25:]]

# 2. Fetch live US trends + rotate high-RPM angles
feed = feedparser.parse("https://trends.google.com/trending/rss?geo=US")
trends = [entry.title for entry in feed.entries[:10]]

angles = [
    "Secret Billion-Dollar Tech or AI Infrastructure",
    "Hidden Business, Finance, or Startup Leverage",
    "Extreme Aerospace, Physics, or Deep-Space Engineering",
    "Classified-Level Engineering Inside Everyday Systems"
]
chosen_angle = random.choice(angles)
print("Chosen Angle:", chosen_angle)

# 3. Generate script + 6 custom cinematic image prompts with Gemini
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
prompt = f"""
Follow these rules strictly:
{skill}

Focus angle: {chosen_angle}
Current winning strategy: {json.dumps(strategy)}
Live US trends (use only if it fits Tech/AI/Space/Money, otherwise pick a viral evergreen topic): {json.dumps(trends)}

Do NOT repeat these recent titles:
{json.dumps(past_titles)}
"""

resp = None
for model_name in ["gemini-3.8-flash", "gemini-2.5-flash", "gemini-2.5-flash-lite"]:
    try:
        print(f"Trying script model: {model_name}...")
        resp = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config={"response_mime_type": "application/json"}
        )
        break
    except Exception as e:
        print(f"{model_name} busy ({e}), trying next...")

if resp is None:
    raise RuntimeError("All Gemini script models are busy.")

data = json.loads(resp.text)
print("Generated:", data["title"])

# 4. Generate crisp voiceover + guaranteed word timestamps
async def make_voice_and_words(text):
    comm = edge_tts.Communicate(
        text,
        voice="en-US-ChristopherNeural",
        rate="+10%",
        boundary="WordBoundary"
    )
    words = []
    with open("voice_raw.mp3", "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 10_000_000
                end = (chunk["offset"] + chunk["duration"]) / 10_000_000
                words.append((start, end, chunk["text"]))
    return words

words = asyncio.run(make_voice_and_words(data["script"]))

# Add 0.6s clean silence pad at the end so narration never clips mid-sentence
subprocess.run([
    "ffmpeg", "-y", "-i", "voice_raw.mp3",
    "-af", "apad=pad_dur=0.6",
    "-c:a", "libmp3lame", "-b:a", "192k", "voice.mp3"
], check=True)

# Get exact audio duration
dur_out = subprocess.check_output([
    "ffprobe", "-v", "error", "-show_entries", "format=duration",
    "-of", "default=noprint_wrappers=1:nokey=1", "voice.mp3"
]).decode().strip()
audio_duration = float(dur_out)
print(f"Audio duration: {audio_duration:.2f}s | Word timings found: {len(words)}")

# Fallback: if edge-tts returned 0 word boundaries, estimate timings proportionally
if not words:
    raw_words = data["script"].split()
    speak_dur = max(audio_duration - 0.6, 1.0)
    total_chars = sum(len(w) for w in raw_words) or 1
    cur = 0.0
    for w in raw_words:
        w_dur = (len(w) / total_chars) * speak_dur
        words.append((cur, cur + w_dur, w))
        cur += w_dur

# 5. Download modern bold font (Montserrat ExtraBold) for crisp 2026 captions
font_file = "Montserrat-ExtraBold.ttf"
font_name = "Montserrat ExtraBold"
if not os.path.exists(font_file):
    try:
        r = requests.get(
            "https://github.com/JulietaUla/Montserrat/raw/master/fonts/ttf/Montserrat-ExtraBold.ttf",
            timeout=15
        )
        if r.status_code == 200 and len(r.content) > 20000:
            with open(font_file, "wb") as f:
                f.write(r.content)
        else:
            font_name = "DejaVu Sans"
    except Exception:
        font_name = "DejaVu Sans"

def fmt_ass_time(sec):
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int((sec - int(sec)) * 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

# Build kinetic 2-word captions with active-word yellow highlight
ass_header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},96,&H00FFFFFF,&H0000D7FF,&H00000000,&H90000000,-1,0,0,0,100,100,1,0,1,9,4,5,70,70,120,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

ass_lines = [ass_header]
chunk_size = 2
for i in range(0, len(words), chunk_size):
    group = words[i:i + chunk_size]
    if not group:
        continue
    for idx_in_group, active_word in enumerate(group):
        start_t = fmt_ass_time(active_word[0])
        end_t = fmt_ass_time(active_word[1] + 0.04)
        styled_words = []
        for j, w in enumerate(group):
            clean_w = w[2].upper().replace("{", "").replace("}", "")
            if j == idx_in_group:
                styled_words.append(r"{\c&H0000D7FF&}" + clean_w + r"{\c&H00FFFFFF&}")
            else:
                styled_words.append(clean_w)
        ass_lines.append(f"Dialogue: 0,{start_t},{end_t},Default,,0,0,0,,{' '.join(styled_words)}\n")

with open("subs.ass", "w", encoding="utf-8") as f:
    f.writelines(ass_lines)

# 6. Generate 6 custom 9:16 dark cinematic images (Gemini Image -> $0 Pollinations fallback)
style_lock = (
    ", ultra-realistic 8k documentary cinematography, dark matte obsidian atmosphere, "
    "dramatic moody rim lighting, subtle film grain, vertical 9:16 framing, no text, no logos, no watermark"
)
image_prompts = data.get("image_prompts", [
    "Massive dark obsidian AI data center monolith in a foggy desert at night",
    "Close up of glowing amber microchips inside a matte black quantum server",
    "Aerospace engineers observing glowing telemetry screens in a dark mission control",
    "Sleek stealth satellite orbiting Earth in deep pitch black space",
    "Futuristic dark server hallway with subtle tungsten floor lighting",
    "Abstract dark metallic geometric structure with dramatic shadows"
])[:6]

scene_dur = max(audio_duration / len(image_prompts), 3.0)
cut_times = [round(scene_dur * i, 2) for i in range(1, len(image_prompts))]
clip_files = []

def generate_scene_image(scene_prompt, out_path, seed):
    full_prompt = scene_prompt + style_lock
    # Try Gemini Image first (works if key has paid tier)
    try:
        img_resp = client.models.generate_content(
            model="gemini-3.1-flash-lite-image",
            contents=full_prompt,
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"],
                image_config=types.ImageConfig(aspect_ratio="9:16")
            )
        )
        for part in img_resp.candidates[0].content.parts:
            if getattr(part, "inline_data", None) and part.inline_data.data:
                with open(out_path, "wb") as f:
                    f.write(part.inline_data.data)
                return True
    except Exception as e:
        print(f"Gemini image skipped ({e}), using $0 Pollinations fallback...")

    # Free no-key fallback (Pollinations)
    encoded = urllib.parse.quote(full_prompt)
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=576&height=1024&seed={seed}&nologo=true"
    for attempt in range(2):
        try:
            r = requests.get(url, timeout=60)
            if r.status_code == 200 and len(r.content) > 10000:
                with open(out_path, "wb") as f:
                    f.write(r.content)
                return True
        except Exception:
            pass
        time.sleep(5)
    return False

for idx, p in enumerate(image_prompts):
    img_path = f"scene_{idx}.jpg"
    clip_path = f"clip_{idx}.mp4"
    print(f"Generating scene {idx + 1}/{len(image_prompts)}...")
    ok = generate_scene_image(p, img_path, random.randint(1, 99999))
    if not ok:
        subprocess.run([
            "ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=#0a0a0c:s=1080x1920:d={scene_dur}",
            "-r", "30", "-c:v", "libx264", "-preset", "fast", clip_path
        ], check=True)
        clip_files.append(clip_path)
        continue

    # Smooth Ken Burns zoom-in / zoom-out alternating per scene + dark vignette
    frames = int(scene_dur * 30)
    if idx % 2 == 0:
        zp = f"zoompan=z='min(zoom+0.0008,1.15)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
    else:
        zp = f"zoompan=z='max(1.15-0.0008*on,1.0)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"

    subprocess.run([
        "ffmpeg", "-y", "-loop", "1", "-i", img_path,
        "-vf", f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,{zp},vignette=PI/4,eq=brightness=-0.06:contrast=1.1",
        "-t", f"{scene_dur:.2f}", "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p", clip_path
    ], check=True)
    clip_files.append(clip_path)

with open("clips.txt", "w") as f:
    for cf in clip_files:
        f.write(f"file '{cf}'\n")

subprocess.run([
    "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "clips.txt",
    "-c", "copy", "bg_full.mp4"
], check=True)

# 7. Generate custom cinematic soundtrack & mix under voiceover
print("Synthesizing cinematic soundtrack + scene whooshes...")
generate_soundtrack(audio_duration, cut_times, out_path="soundtrack.wav")

subprocess.run([
    "ffmpeg", "-y",
    "-i", "voice.mp3",
    "-i", "soundtrack.wav",
    "-filter_complex", "[1:a]volume=0.22[bg];[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2[aout]",
    "-map", "[aout]", "-c:a", "aac", "-b:a", "192k", "audio_final.m4a"
], check=True)

# 8. Burn kinetic captions onto final video
subprocess.run([
    "ffmpeg", "-y",
    "-i", "bg_full.mp4",
    "-i", "audio_final.m4a",
    "-vf", "ass=subs.ass:fontsdir=.",
    "-map", "0:v:0", "-map", "1:a:0",
    "-c:v", "libx264", "-preset", "fast", "-c:a", "copy",
    "-shortest", "final.mp4"
], check=True)

# 9. Upload to YouTube Shorts
creds = Credentials(
    token=None,
    refresh_token=os.environ["YT_REFRESH_TOKEN"],
    token_uri="https://oauth2.googleapis.com/token",
    client_id=os.environ["YT_CLIENT_ID"],
    client_secret=os.environ["YT_CLIENT_SECRET"]
)
youtube = build("youtube", "v3", credentials=creds)

req = youtube.videos().insert(
    part="snippet,status",
    body={
        "snippet": {
            "title": data["title"][:100],
            "description": data["description"] + "\n\n#Shorts",
            "categoryId": "28"
        },
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False}
    },
    media_body=MediaFileUpload("final.mp4", chunksize=-1, resumable=True)
)
res = req.execute()
video_id = res["id"]
print("Uploaded! Video ID:", video_id)
