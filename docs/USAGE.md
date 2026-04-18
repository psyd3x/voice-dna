---
title: Usage
description: CLI reference and config-file format for voice-dna's two-stage pipeline (extract.py and voice_profile.py) — flags, common patterns, and performance notes.
date: 2026-04-18
tags: [voice-dna, docs, usage, cli, config]
---
<!-- vault: [[INSTALL]] [[OUTPUT]] [[CLAUDE-INTEGRATION]] -->

# Usage

Two scripts, run in sequence. Stage 1 produces a raw analysis report. Stage 2 synthesizes that report into a Claude-ready voice profile.

```
extract.py  →  output/voice-analysis.md  →  voice_profile.py  →  output/voice-profile.md
```

## Stage 1 — `scripts/extract.py`

Parses your Facebook export, runs 14 analyses in parallel, writes a markdown report.

### CLI flags

```
python3 scripts/extract.py [OPTIONS]
```

| Flag | Type | Default | What it does |
|------|------|---------|--------------|
| `--archive PATH` | path | `./facebook-export` | Root of your unzipped FB export. Either contains `facebook-*` subdirs OR is itself an unzipped archive (with `your_facebook_activity/` inside). |
| `--archive-pattern GLOB` | str | `facebook-*` | Glob for archive subdirs. FB exports with multiple parts have user-specific names like `facebook-yourname-2026-...-AbCd/`. The default catches any `facebook-*`. |
| `--output-dir PATH` | path | `./output` | Where to write `voice-analysis.md` |
| `--name STR` | str | `"You"` | Name used in the report title |
| `--config PATH` | path | `./voice-dna.config.json` | Path to JSON config file. CLI flags override config values. |
| `--polish` | bool | `False` | Enable Polish detection + bilingual analysis (profanity, vocabulary, topic-voice) |
| `--min-post-length N` | int | `20` | Minimum chars for a post/comment to be analyzed |
| `--no-comments` | bool | `False` | Skip comments, posts only |
| `--workers N` | int | `0` (auto) | Parallel worker processes. `0` = `cpu_count() - 1`. Set `1` to disable parallelism (debug/serial). |
| `--quiet` | bool | `False` | Suppress progress output |
| `--help` | bool | — | Show full help |

### Common patterns

**Analyze your archive (English-only, defaults):**
```bash
python3 scripts/extract.py --archive ~/Downloads/my-fb-export
```

**Analyze with bilingual EN+PL support:**
```bash
python3 scripts/extract.py --archive ~/Downloads/my-fb-export --polish --name "Your Name"
```

**Posts only, skip comments:**
```bash
python3 scripts/extract.py --archive ~/Downloads/my-fb-export --no-comments
```

**Use a config file:**
```bash
cp voice-dna.config.example.json voice-dna.config.json
# edit it
python3 scripts/extract.py --archive ~/Downloads/my-fb-export
# CLI flags still override config values
```

**Force serial execution (for debugging):**
```bash
python3 scripts/extract.py --archive ~/Downloads/my-fb-export --workers 1
```

## Stage 2 — `scripts/voice_profile.py`

Reads the analysis report and synthesizes a Claude-ready profile.

```
python3 scripts/voice_profile.py [OPTIONS]
```

| Flag | Type | Default | What it does |
|------|------|---------|--------------|
| `--analysis PATH` | path | `./output/voice-analysis.md` | Input analysis report (from extract.py) |
| `--output PATH` | path | `./output/voice-profile.md` | Output voice profile |
| `--quiet` | bool | `False` | Suppress progress |

Typical use:
```bash
python3 scripts/voice_profile.py
# →  output/voice-profile.md
```

## Config file

`voice-dna.config.json` (create from `voice-dna.config.example.json`). All keys optional — defaults are used for anything you omit. CLI flags override config values.

```json
{
  "name": "Your Name",
  "archive_path": "./facebook-export",
  "archive_pattern": "facebook-*",
  "output_dir": "./output",
  "min_post_length": 20,
  "include_comments": true,
  "polish": false,
  "topics": {
    "tech/ai": ["ai", "agent", "code", "claude", "llm", "python"],
    "fitness": ["gym", "workout", "weight", "running", "diet"],
    "career": ["job", "work", "team", "manager", "interview"],
    "personal": ["family", "friend", "birthday", "travel"]
  },
  "ai_slop_phrases": [
    "excited to share",
    "thrilled to announce",
    "game-changer"
  ]
}
```

### `topics` — your custom topic categories

Each key is a topic label, each value is a list of trigger keywords. A post is assigned to the first topic whose keyword matches anywhere in the text. Ordering matters (first match wins). Use these to shape what categories show up in the topic distribution and topic-specific voice analysis.

### `ai_slop_phrases` — phrases the AI Slop Check will look for

If any of these phrases appear in your data, the analysis flags them. The voice profile uses your AI-slop-clean status as evidence to tell Claude "never use these phrases".

## Performance notes

- Parallel processing dispatches the 14 analyses across `cpu_count() - 1` workers by default.
- For ~10K entries on an M2 MacBook: ~3-4 seconds total.
- For ~50K entries: ~10-15 seconds.
- Memory: each worker gets a copy of the posts list. ~30MB per worker for 22K posts.
- If memory is tight, set `--workers 2` or `--workers 1`.

## Re-running

The `output/` directory is overwritten on each run. If you want to keep a snapshot, copy `voice-analysis.md` and `voice-profile.md` somewhere else before re-running.

If you regenerate from a fresh FB export (e.g. monthly), you'll see voice drift. That's the signal — your style has changed. Update your Claude prompts accordingly.
