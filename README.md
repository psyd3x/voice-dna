# voice-dna

> Extract a data-backed voice profile from your Facebook posts. Drop it into Claude (or any LLM) and write posts that actually sound like you.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org)

## The problem

Hand-written voice guides ("be confident, use short sentences, avoid jargon") are vibes. They miss what you actually do. With a decade or two of Facebook posts you have enough data to extract real patterns — sentence length distribution, emoji rate, opening style, profanity rate, recurring phrases, topic-specific tone shifts — and turn them into instructions a model can follow.

This repo does that. Two scripts, no LLM calls, no telemetry. Pure stdlib + a few optional deps.

## What you get

A two-stage pipeline:

```
Facebook JSON export
        │
        ▼  scripts/extract.py   (parallel, 14 analyses)
output/voice-analysis.md       ← raw data report (~75KB, human-readable)
        │
        ▼  scripts/voice_profile.py
output/voice-profile.md        ← Claude-ready voice profile (~30KB)
        │
        ▼  paste into Claude
A LinkedIn / Facebook / X post that sounds like you
```

## Quick start

```bash
# 1. Download your FB export (JSON, low quality media): https://accountscenter.facebook.com/info_and_permissions/dyi
# 2. Unzip it somewhere (we'll point at it next)
git clone https://github.com/YOUR-FORK/voice-dna.git
cd voice-dna

# 3. Optional: stronger analysis (works without these too)
pip install textstat lexicalrichness fast-langdetect

# 4. Run stage 1 — analysis (parallel across cores)
python3 scripts/extract.py --archive /path/to/your-fb-export --name "Your Name"

# 5. Run stage 2 — synthesize the Claude-ready profile
python3 scripts/voice_profile.py

# 6. Paste output/voice-profile.md into Claude with:
#    "Write a LinkedIn post about [topic] in my voice."
```

That's it. See [`docs/CLAUDE-INTEGRATION.md`](docs/CLAUDE-INTEGRATION.md) for the prompt patterns.

## Why this exists

Hand-written voice profiles are wrong, even when written by you. People are not great at describing how they actually write. They write what they wish they sounded like. A voice profile pulled from 20,000 real posts is a mirror — and once a model sees the mirror, it can match.

## Documentation

- [`docs/INSTALL.md`](docs/INSTALL.md) — Python setup, optional deps, FB export walkthrough
- [`docs/USAGE.md`](docs/USAGE.md) — CLI reference, config file format, common patterns
- [`docs/OUTPUT.md`](docs/OUTPUT.md) — what every analysis section means
- [`docs/CLAUDE-INTEGRATION.md`](docs/CLAUDE-INTEGRATION.md) — concrete prompts for FB / LinkedIn / X
- [`examples/`](examples/) — example output and a hand-written founder template (Eric Siu inspired)

## What's analyzed

14 independent analyses, run in parallel across CPU cores:

| Analysis | What it captures |
|---|---|
| Sentence patterns | Length distribution, exclamation/question/ellipsis rates |
| Recurring phrases | 2-4 grams that appear repeatedly (names + URLs filtered) |
| Emoji & emoticons | Modern emoji vs old-school `:)` style |
| Profanity | Rate and frequency by language |
| Topics | Keyword-clustered topic distribution |
| Topic-specific voice | How length / profanity / emoji rate shifts per topic |
| Evolution by year | How style changed over time |
| Longest posts | Top N as ground-truth voice samples |
| Opening patterns | First-line classification (declarative, question, short punch, etc.) |
| Readability | Flesch-Kincaid, Coleman-Liau (English) |
| Vocabulary richness | TTR, MTLD lexical diversity scores |
| Temporal | Hour-of-day and day-of-week posting rhythm |
| Hashtags | Top hashtags |
| Mentions | Social graph from `@` and tag patterns |
| Formatting | Single vs multi-line, arrow usage, ALL CAPS rate, multi-punct |
| Posts vs comments | Behavior split (you write differently in each) |
| AI slop check | Does corporate AI slop ("excited to share", "deep dive") naturally appear in your data? |

## Filters

Three filters strip noise before analysis (so your voice profile reflects YOUR writing, not pasted articles):

1. **FB-tagged reshares** — anything FB marked as "shared a link/post/photo"
2. **Body-based copypasta** — author signatures (`By Firstname Lastname`), share-prompts (`Please share`, `subscribe to my newsletter`), forwarded markers
3. **Product listings** — multi-price + spec blocks (Adverts.ie / Marketplace style)
4. **Deduplication** — near-duplicate prefix detection (catches reposts of the same article)

## Limitations

- **Facebook only**. No Twitter/X, Mastodon, Bluesky support. Adding another source = new loader function.
- **Heuristic, not ML**. Topic clustering is keyword-based. Polish detection is a heuristic + optional `fast-langdetect`. By design — the output is deterministic and free.
- **English + Polish bilingual**. Polish detection is opt-in (`--polish`). Other languages would need adding markers + profanity lists.
- **Local-only**. No telemetry, no API calls, your data never leaves your machine.

## Related

An MCP-server variant of this idea (TypeScript, exposes voice analysis as tools to MCP-compatible LLMs) lives in the [houtini](https://github.com/) project ecosystem. This repo is the standalone Python version.

## License

[MIT](LICENSE) — fork it, ship it, modify it. If you build something cool with it, let me know.
