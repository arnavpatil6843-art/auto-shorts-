import os, json, asyncio, subprocess, requests, feedparser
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

past_titles = [h["title"] for h in history[-20:]]

# 2. Fetch live trending topics from Google Trends RSS (Free, no key needed)
feed = feedparser.parse("https://trends.google.com/trending/rss?geo=US")
trends = [entry.title for entry in feed.entries[:10]]

# 3. Generate script with Gemini (with automatic fallback if a model is busy)
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
prompt = f"""
Follow these rules strictly:
{skill}

Current winning strategy:
{json.dumps(strategy)}

Live trending topics right now:
{json.dumps(trends)}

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
    raise RuntimeError("All Gemini models are currently busy. Will retry on next schedule.")

data = json.loads(resp.text)
print("Generated:", data["title"])

# 4. Generate free voiceover with edge-tts
async def make_voice():
    comm = edge_tts.Communicate(data["script"], voice="en-US-ChristopherNeural", rate="+5%")
    await comm.save("voice.mp3")

asyncio.run(make_voice())

# 5. Download free stock video from Pixabay
px_url = f"https://pixabay.com/api/videos/?key={os.environ['PIXABAY_API_KEY']}&q={data['search_query']}&per_page=5"
hits = requests.get(px_url).json().get("hits", [])
if not hits:
    hits = requests.get(f"https://pixabay.com/api/videos/?key={os.environ['PIXABAY_API_KEY']}&q=abstract&per_page=5").json()["hits"]

video_url = hits[0]["videos"]["medium"]["url"]
with open("bg.mp4", "wb") as f:
    f.write(requests.get(video_url).content)

# 6. Render 9:16 vertical Short with FFmpeg
subprocess.run([
    "ffmpeg", "-y",
    "-stream_loop", "-1", "-i", "bg.mp4",
    "-i", "voice.mp3",
    "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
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

# 8. Save to history.json
history.append({
    "id": video_id,
    "title": data["title"],
    "topic": data.get("topic", data["search_query"]),
    "uploaded_at": datetime.now(timezone.utc).isoformat()
})
with open("history.json", "w") as f:
    json.dump(history, f, indent=2)
