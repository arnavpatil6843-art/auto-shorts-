import os, json, asyncio, subprocess, requests, feedparser, random
from datetime import datetime, timezone
from google import genai
import edge_tts
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# 1. Load skill, strategy & history
with open("skills/shorts.md", "r") as f:
    skill = f.read()
with open("strategy.json", "r") as f:
    strategy = json.load(f)
with open("history.json", "r") as f:
    history = json.load(f)

past_titles = [h["title"] for h in history[-25:]]

# 2. Fetch live US trends for high-RPM international reach
feed = feedparser.parse("https://trends.google.com/trending/rss?geo=US")
trends = [entry.title for entry in feed.entries[:10]]

# Rotate sub-angles so every 3-hour post feels fresh
angles = [
    "Secret Billion-Dollar Tech or AI Breakthrough",
    "Crazy Business, Money, or Startup Story",
    "Mind-Blowing Space, Physics, or Future Engineering Fact",
    "Hidden Tech Inside Everyday Life or Sports"
]
chosen_angle = random.choice(angles)
print("Chosen Angle:", chosen_angle)

# 3. Generate script with Gemini (with automatic model fallback)
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
prompt = f"""
Follow these rules strictly:
{skill}

Focus angle for this video: {chosen_angle}
Current winning strategy: {json.dumps(strategy)}
Live trending topics right now (use if it fits Tech/AI/Space/Money, otherwise pick a viral evergreen topic in the focus angle): {json.dumps(trends)}

Do NOT repeat these recent titles:
{json.dumps(past_titles)}
"""

resp = None
for model_name in ["gemini-3.8-flash", "gemini-2.5-flash", "gemini-2.5-flash-lite"]:
    try:
        print(f"Trying model: {model_name}...")
        resp = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config={"response_mime_type": "application/json"}
        )
        break
    except Exception as e:
        print(f"{model_name} busy ({e}), trying next model...")

if resp is None:
    raise RuntimeError("All Gemini models are currently busy.")

data = json.loads(resp.text)
print("Generated:", data["title"])

# 4. Generate fast voiceover + word timestamps for bold captions
async def make_voice_and_subs(text):
    comm = edge_tts.Communicate(text, voice="en-US-ChristopherNeural", rate="+12%")
    words = []
    with open("voice.mp3", "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 10_000_000
                end = (chunk["offset"] + chunk["duration"]) / 10_000_000
                words.append((start, end, chunk["text"]))
    return words

words = asyncio.run(make_voice_and_subs(data["script"]))

def fmt_ass_time(sec):
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int((sec - int(sec)) * 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

# Build .ass subtitle file (3 bold yellow words at a time in the center)
ass_header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,90,&H0000FFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,8,3,5,60,60,100,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

ass_lines = [ass_header]
chunk_size = 3
for i in range(0, len(words), chunk_size):
    group = words[i:i + chunk_size]
    if not group:
        continue
    start_t = fmt_ass_time(group[0][0])
    end_t = fmt_ass_time(group[-1][1] + 0.08)
    phrase = " ".join(w[2] for w in group).upper()
    ass_lines.append(f"Dialogue: 0,{start_t},{end_t},Default,,0,0,0,,{phrase}\n")

with open("subs.ass", "w", encoding="utf-8") as f:
    f.writelines(ass_lines)

# 5. Download & stitch 6 real-life stock clips (no cartoons, cuts every 4.5s)
queries = data.get("search_queries", ["technology", "city", "space", "finance", "science", "future"])
clip_files = []
for idx, q in enumerate(queries[:6]):
    px_url = f"https://pixabay.com/api/videos/?key={os.environ['PIXABAY_API_KEY']}&q={q}&video_type=film&per_page=5"
    hits = requests.get(px_url).json().get("hits", [])
    if not hits:
        hits = requests.get(f"https://pixabay.com/api/videos/?key={os.environ['PIXABAY_API_KEY']}&q=technology&video_type=film&per_page=5").json().get("hits", [])
    if not hits:
        continue
    vid_url = random.choice(hits)["videos"]["medium"]["url"]
    raw_name = f"raw_{idx}.mp4"
    norm_name = f"clip_{idx}.mp4"
    with open(raw_name, "wb") as f:
        f.write(requests.get(vid_url).content)
    # Trim to 4.5s, crop 9:16, darken slightly so captions pop
    subprocess.run([
        "ffmpeg", "-y", "-i", raw_name, "-t", "4.5",
        "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,eq=brightness=-0.08:contrast=1.08",
        "-r", "30", "-an", "-c:v", "libx264", "-preset", "fast", norm_name
    ], check=True)
    clip_files.append(norm_name)

with open("clips.txt", "w") as f:
    for cf in clip_files:
        f.write(f"file '{cf}'\n")

subprocess.run([
    "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "clips.txt",
    "-c", "copy", "bg_full.mp4"
], check=True)

# 6. Combine background + voiceover + burned-in bold captions
subprocess.run([
    "ffmpeg", "-y",
    "-stream_loop", "-1", "-i", "bg_full.mp4",
    "-i", "voice.mp3",
    "-vf", "ass=subs.ass",
    "-map", "0:v:0", "-map", "1:a:0",
    "-c:v", "libx264", "-preset", "fast", "-c:a", "aac",
    "-shortest", "final.mp4"
], check=True)

# 7. Upload to YouTube Shorts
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
