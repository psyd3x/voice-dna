---
title: Claude Integration
description: How to drop voice-profile.md into Claude (web, Code, API) to generate LinkedIn, Facebook, and X posts that match your real voice — concrete prompts, troubleshooting, and per-topic voice-shifting patterns.
date: 2026-04-18
tags: [voice-dna, docs, claude, claude-code, prompts, linkedin, facebook]
---
<!-- vault: [[INSTALL]] [[USAGE]] [[OUTPUT]] -->

# Claude Integration

How to use `output/voice-profile.md` to make Claude write in your voice.

## The basic flow

1. Run `scripts/extract.py` and `scripts/voice_profile.py` (see [`USAGE.md`](USAGE.md))
2. Open `output/voice-profile.md`
3. Paste it into a Claude conversation as **system context** or as the **first message**
4. Ask for the post you want

That's it. No fine-tuning, no API keys, no embeddings. The voice profile *is* the prompt.

## Where to paste it

### Claude.ai (web/desktop)
- Start a new conversation
- Paste the entire `voice-profile.md` content as your first message
- Add: `"Use this voice profile for everything you write in this conversation."`
- Then ask for posts

### Claude Code
- Drop `voice-profile.md` into your project (e.g., `~/voice-profile.md`)
- Reference it from `CLAUDE.md`: `Voice profile: @~/voice-profile.md — apply when writing any social content`
- Now Claude Code has it loaded for every session

### Anthropic API (Python/TS)
- Read the file, send as `system` parameter:

```python
from anthropic import Anthropic

client = Anthropic()
voice_profile = open("output/voice-profile.md").read()

response = client.messages.create(
    model="claude-opus-4-7",
    max_tokens=1024,
    system=voice_profile,
    messages=[{"role": "user", "content": "Write a LinkedIn post about [TOPIC]."}],
)
print(response.content[0].text)
```

For repeated use, enable prompt caching on the `system` block — voice profiles are large (~30-50KB) and cache hits are essentially free.

## Concrete prompts that work

### LinkedIn

> Write a LinkedIn post about [TOPIC] in my voice. ~150 words. End with a question that invites real opinions. Match the formatting patterns (single-line vs multi-line) from my samples. No emojis unless the topic genuinely calls for one.

LinkedIn rewards:
- Punchy first line (matches your "Short punch" opener pattern)
- 1-2 sentence paragraphs (matches single-line ratio)
- Specific numbers (mirrors your data-driven sample posts)
- Question close (high engagement)

### Facebook

> Write a Facebook post about [TOPIC] in my voice. Length should match my median word count (see Identity section). Use my actual recurring phrases where they fit naturally. Don't sanitize — keep the profanity rate close to my profile's percentage.

Facebook rewards:
- More casual than LinkedIn
- Length matches your median (don't pad to LinkedIn length)
- Real personality (profanity, idiosyncratic phrasings)
- Stories, not announcements

### X (Twitter)

> Write a 5-tweet thread on [TOPIC] in my voice. First tweet must be a punchy hook (under 12 words). No threads about 'thought leadership'. No emojis unless they appear in my real samples. Each tweet stands alone — no "1/", "2/" markers; people scroll, threads must hook independently.

X rewards:
- Brevity-first
- Hook in tweet 1
- Concrete claims, not abstractions
- Quote-tweetable single lines

### Long-form newsletter / blog

> Write a 600-word newsletter post about [TOPIC] in my voice. Match my readability grade level (see Tone section). Use 2-3 of my recurring phrases naturally. Open with a declarative statement (matches my opener distribution). One specific number or metric per paragraph.

### Comment / reply (matching your *comment* voice, not post voice)

The voice profile distinguishes posts from comments (see "Posts vs Comments Behavior" section in `voice-analysis.md`). For replies/comments:

> Write a Facebook comment reply on [POST CONTEXT] in my voice. Use my comment-voice (shorter, more reactive — see Posts vs Comments table in my analysis). Drop into the conversation naturally, no preamble.

## Voice-shifting per topic

The "Topic-Specific Voice" section shows how your voice changes by subject. Use it explicitly:

> Write a post about [TOPIC]. This falls in my [topic_label] category. Match the topic-specific length and tone for [topic_label] (shorter + more profanity / longer + neutral / etc — see Topic-Specific Voice table).

Why this matters: you probably write 200-word essays about your professional work and 30-word jokes about your weekend. A naive voice profile averages those, gets the average wrong, sounds like neither. Topic-specific voice keeps them separate.

## Iterating on voice quality

If Claude's output feels off:

| Symptom | Fix |
|---|---|
| Too formal / sanitized | Explicitly tell Claude to match your profanity rate from the profile |
| Too long | "Match my median word count, not max" |
| Too short | "Match my voice samples in length" |
| AI slop creeping in | Quote the "Things You Never Say" section explicitly: "Do not use any phrase from this list: [...]" |
| Not your real phrasings | "Use at least 2 phrases from 'Things You Actually Say' naturally in this post" |
| Generic openings | "Open with a declarative statement (or short punch — see opener distribution). Never open with 'In today's world' or similar throat-clearing." |
| Wrong rhythm | Paste a real sample post from voice-profile.md as a one-shot example |

## When the profile feels wrong

Sometimes the profile genuinely doesn't sound like you. Common causes:

1. **Filters didn't catch enough copypasta**. Your "Real Voice Samples" section shows pasted articles, not your writing. Check `USAGE.md` filters; consider tightening `min_post_length` or adding markers to `COPYPASTA_BODY_MARKERS` in `extract.py`.
2. **Comments dominate**. Comments are shorter and more reactive than posts. If you want post-voice specifically, run with `--no-comments`.
3. **Period covered isn't representative**. If your FB export is 5 years old or partial, the voice may be your 2020 voice. Re-export and re-run.
4. **Topic mix is skewed**. Your voice in 2024 was 80% complaints because of one bad year. Filter the analysis by year (manual: edit posts list) or just retrain the profile on a specific date range (open issue if you want this as a flag).

## Combining with other voice resources

The profile sets the **how** (style). It doesn't tell Claude **what to say** (substance). For substance, supplement with:

- A topic brief or research dump
- Bullet points of the key claim you want to make
- A reference URL with the underlying facts

Voice profile + substance brief = posts that sound like you AND say what you mean. Either alone is half the picture.

## Privacy

Your `voice-profile.md` contains 5 of your longest real posts. Anything in those posts ends up in your Claude conversations. If you don't want certain content sent to Claude, redact it from the file before pasting.

For zero-trust setups, run Claude locally (e.g., via Ollama or LM Studio) — the voice profile format is model-agnostic. Same prompts work.
