---
title: voice-dna — Project Guide for Claude Code
description: Architecture, pipeline, key functions, and known data-source quirks for the voice-dna repo. Read this first when working on extract.py or voice_profile.py.
date: 2026-04-18
tags: [voice-dna, claude-code, project-guide, architecture]
---
<!-- vault: [[README]] [[docs/INSTALL]] [[docs/USAGE]] -->

# CLAUDE.md

This file provides guidance to Claude Code when working in this repository.

## Project

`voice-dna` — data-driven voice profile extraction from a Facebook JSON export. Two-stage pipeline: `scripts/extract.py` produces a raw analysis report, `scripts/voice_profile.py` synthesizes that report into a Claude-ready voice profile.

User-facing docs are in `README.md` and `docs/`. This file is for engineers/Claude working on the code.

## Commands

```bash
# Stage 1: analyze (parallel, ~3-4s for 10K entries on M2)
python3 scripts/extract.py --archive PATH --name "Name" [--polish] [--workers N]

# Stage 2: synthesize Claude-ready profile
python3 scripts/voice_profile.py [--analysis PATH] [--output PATH]

# Help
python3 scripts/extract.py --help
python3 scripts/voice_profile.py --help
```

## Architecture

### Stage 1 — `scripts/extract.py`

Single-file Python script (~800 lines, stdlib + 3 optional deps). Three responsibilities:

1. **Load**: walk all archive parts → extract posts + comments → fix Facebook's latin1-escaped UTF-8 → filter posts shorter than `min_post_length`
2. **Filter**: 4 filter passes — FB-tagged reshares, body-based copypasta (author signatures + share-prompts), product listings, prefix-hash dedup
3. **Analyze + report**: 14 independent analyses, dispatched in parallel via `ProcessPoolExecutor` → `generate_report()` assembles into markdown

### Stage 2 — `scripts/voice_profile.py`

Reads the markdown analysis report, parses sections via regex, synthesizes a structured voice profile suitable for pasting into Claude/LLM as voice instructions.

### Data flow

```
{archive_path}/{archive_pattern}/             ← user's unzipped FB export
  └── your_facebook_activity/
      ├── posts/your_posts__check_ins__photos_and_videos_*.json
      └── comments_and_reactions/comments.json
              ↓ load_posts(cfg) + load_comments(cfg)
        list[dict] (text, timestamp, date, year, title, source)
              ↓ filter_reshares + filter_copypasta + filter_product_listings + dedupe_posts
        filtered list[dict]
              ↓ generate_report(posts, cfg) — parallel via ProcessPoolExecutor
        output/voice-analysis.md
              ↓ scripts/voice_profile.py — synthesize_profile()
        output/voice-profile.md (Claude-ready)
```

## Key functions

### `extract.py`

| Function | What it does |
|----------|-------------|
| `load_config(path)` | Read voice-dna.config.json. Returns `{}` if missing. Warns on unknown keys. |
| `parse_args(argv)` | argparse setup. All flags optional; defaults from `DEFAULTS` dict. |
| `build_cfg(args)` | Merge `DEFAULTS` ← config file ← CLI args (CLI wins). Resolves paths. |
| `load_posts(cfg)` | Walk `cfg["archive_path"]` subdirs matching `cfg["archive_pattern"]`, extract post text. |
| `load_comments(cfg)` | Same, for `comments.json`. URL-stripped at load. |
| `fix_fb_encoding(text)` | Fixes Facebook's latin1→UTF-8 mangling. |
| `filter_reshares(posts)` | Drops posts whose `title` field matches FB share markers. |
| `filter_copypasta(posts)` | Drops posts with author signatures or share-prompts in body. |
| `filter_product_listings(posts)` | Drops Adverts.ie-style listings (multi-price + specs). |
| `dedupe_posts(posts)` | First-N-chars hash dedup. Keeps earliest occurrence. |
| `_tag_languages(posts, pl_enabled)` | Mutates posts to cache `_lang` (avoids redundant calls in analyses). |
| `_run_analyses_parallel(...)` | Dispatches 15 analyses across `cfg['workers']` processes. Falls back to serial if workers=1. |
| `generate_report(posts, cfg)` | Calls all the above, assembles markdown. |

### `voice_profile.py`

| Function | What it does |
|----------|-------------|
| `_section(text, heading)` | Extract a `## Heading` section body from the analysis markdown. |
| `_extract_meta(text)` | Pull title (name), date range, source counts from header. |
| `_extract_kv(section, label)` | Extract value from `- **Label**: value` lines. |
| `_extract_phrases(section, max)` | Extract `- "phrase" — Nx` items from recurring phrases section. |
| `_extract_longest_posts(section, max)` | Extract sample post bodies + metadata. |
| `synthesize_profile(analysis_text)` | Build the final Claude-ready profile. |

## Configuration

Defaults live in the `DEFAULTS` dict at the top of `extract.py`. Users override via:
1. `voice-dna.config.json` (project root) — see `voice-dna.config.example.json`
2. CLI flags (override config values)

Three things are universal constants (not configurable):
- `POST_FILES_PATTERN` — FB's standard filename glob, doesn't change
- `RESHARE_MARKERS` — FB's title vocabulary, doesn't change
- `COPYPASTA_BODY_MARKERS` / `COPYPASTA_AUTHOR_RE` — language-agnostic enough to leave hard-coded

## Parallel processing

`generate_report()` dispatches 15 analyses across `cfg['workers']` worker processes via `ProcessPoolExecutor`. Default workers = `cpu_count() - 1`. To debug serially, run with `--workers 1`.

Pickling cost: each worker gets a copy of the `posts` list. For 22K entries, ~30MB per worker. If memory is tight, set `--workers 2`.

`analyze_mentions()` runs sequentially before the parallel batch because `extract_recurring_phrases()` depends on its `mentioned_names` output (used to filter name fragments from n-grams).

## Filters explained

The 4 filters are layered to remove noise that would distort voice analysis:

1. **`filter_reshares`** — Catches FB-tagged reshares via `title` field (`shared a link`, `shared a post`, etc). Cheap. Catches most reshares.
2. **`filter_copypasta`** — Catches manually pasted articles (which `filter_reshares` misses). Heuristics: author signatures (`By Firstname Lastname`), share prompts (`Please share`, `subscribe to my newsletter`), forwarded markers. Only applied to posts >= 200 chars.
3. **`filter_product_listings`** — Drops Adverts.ie / Marketplace listings (multi-currency + spec block).
4. **`dedupe_posts`** — Prefix-hash dedup. Catches reposts of the same article across different timestamps.

If a copypasta sneaks through, add markers to `COPYPASTA_BODY_MARKERS` in `extract.py` and re-run.

## Optional dependencies

| Package | Used by | Effect when missing |
|---|---|---|
| `textstat` | `analyze_readability()` | Section omitted from report |
| `lexicalrichness` | `analyze_vocabulary()` | Section omitted from report |
| `fast-langdetect` | `detect_language()` | Falls back to heuristic (Polish marker words + diacritical chars) |

Install all three: `pip install textstat lexicalrichness fast-langdetect`.

## Adding a new analysis

1. Write a function `analyze_X(posts: list[dict], cfg: dict) -> dict`. Must be at module level (picklable for ProcessPoolExecutor).
2. Add to the `jobs` list in `_run_analyses_parallel()`.
3. Pull its result in `generate_report()`.
4. Add a section to the markdown output.
5. If you want it surfaced in the synthesis, update `voice_profile.py:synthesize_profile()` to extract it.

## Known issues / things to watch

- **Polish detection is heuristic without `fast-langdetect`** — short Polish posts that lack diacriticals or marker words get classified as English. Install `fast-langdetect` if you care about EN/PL split accuracy.
- **Filter heuristics are conservative** — they err on keeping borderline posts. If the voice profile shows samples that aren't yours, tighten `COPYPASTA_BODY_MARKERS`.
- **Topic clustering is keyword-based** — first matching topic wins. Order matters in `cfg["topics"]`. Consider this when adding overlapping topics.
- **Memory scales with workers × posts** — each worker pickles a copy of the posts list. For very large archives (>100K entries), reduce workers.

## Testing changes

The repo doesn't currently have unit tests (single-script tool, hard to mock FB JSON cleanly). Acceptance test:

```bash
# Should produce a report with all sections present
python3 scripts/extract.py --archive /path/to/test-export --output-dir /tmp/test-out
python3 scripts/voice_profile.py --analysis /tmp/test-out/voice-analysis.md --output /tmp/test-out/voice-profile.md

# Profile should have these sections (grep them):
grep -E "^## (Identity|Sentence Rhythm|Tone|Real Voice Samples|Instructions for Claude)" /tmp/test-out/voice-profile.md
```

If you add a new section, update this acceptance check.
