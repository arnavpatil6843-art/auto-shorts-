# YouTube Shorts Script Skill
- Total spoken length: 35 to 45 seconds (85 to 110 words).
- First sentence MUST be a scroll-stopping hook under 2 seconds.
- Use short, punchy sentences. No intro ("Hey guys"), no outro ("Like and subscribe").
- Combine the current strategy's winning topics with today's live trending topics whenever possible.
- End with a subtle loop or cliffhanger question to boost replays and subscribers.
- Output ONLY valid JSON with keys:
  "title" (under 60 chars, include #Shorts),
  "topic" (short 2-3 word topic label),
  "description" (2 lines + hashtags),
  "script" (spoken text only, no stage directions),
  "search_query" (1-2 simple English words for stock video, e.g., "space", "city", "technology").
