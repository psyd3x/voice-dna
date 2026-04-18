---
title: Install
description: Step-by-step setup for voice-dna — Python 3.9+, optional analysis packages (textstat, lexicalrichness, fast-langdetect), Facebook export download walkthrough, and a verification run.
date: 2026-04-18
tags: [voice-dna, docs, install, setup]
---
<!-- vault: [[USAGE]] [[OUTPUT]] [[CLAUDE-INTEGRATION]] -->

# Install

## Requirements

- **Python 3.9+** (uses standard library `concurrent.futures` and modern type hints)
- **Your Facebook export** (JSON format)
- **~5 minutes**

That's it. The script runs on stdlib alone. Three optional packages unlock richer analysis.

## Step 1 — Clone

```bash
git clone https://github.com/YOUR-FORK/voice-dna.git
cd voice-dna
```

## Step 2 — (Optional) Install richer-analysis packages

These three packages are detected at runtime and used if available. Without them you get a working baseline; with them you get readability scores, lexical diversity, and faster/more accurate language detection.

```bash
pip install textstat lexicalrichness fast-langdetect
```

Or with `uv` / `pipx`, your call. The script reports at startup which optional deps it found:

```
Tools: textstat=yes, lexicalrichness=yes, fast-langdetect=yes
```

| Package | What it adds | Required? |
|---|---|---|
| `textstat` | Flesch-Kincaid, Coleman-Liau, Flesch reading ease | No |
| `lexicalrichness` | Type-Token Ratio, MTLD lexical diversity scores | No |
| `fast-langdetect` | Faster, more accurate Polish/English detection (vs the built-in heuristic fallback) | No (only if you use `--polish`) |

## Step 3 — Download your Facebook export

1. Go to **[accountscenter.facebook.com/info_and_permissions/dyi](https://accountscenter.facebook.com/info_and_permissions/dyi)** (Download Your Information).
2. Click **Request a download**.
3. Settings that matter:
   - **Format**: **JSON** (the script does not parse HTML)
   - **Media quality**: **Low** (we don't use media — saves time + bandwidth)
   - **Date range**: **All time** (or whatever range you want analyzed)
   - **Information categories**: at minimum, **Posts** and **Comments and reactions**. The rest is up to you.
4. Submit the request. Facebook emails you when it's ready (can take minutes to hours depending on archive size).
5. Download all parts of the export.
6. **Unzip** them into a single directory. Each part unzips to a folder like `facebook-yourusername-2026-04-05-AbCdEfGh/`.

You should end up with a directory tree like:

```
my-fb-export/
├── facebook-yourusername-2026-04-05-AbCdEfGh/
│   └── your_facebook_activity/
│       ├── posts/
│       │   ├── your_posts__check_ins__photos_and_videos_1.json
│       │   ├── your_posts__check_ins__photos_and_videos_2.json
│       │   └── ...
│       └── comments_and_reactions/
│           └── comments.json
└── facebook-yourusername-2026-04-05-XyZ12345/  ← additional parts if export was split
    └── your_facebook_activity/
        └── ...
```

`my-fb-export/` is the path you'll pass to `--archive`.

## Step 4 — Verify it runs

```bash
python3 scripts/extract.py --help
```

You should see the CLI flags. Then a real run:

```bash
python3 scripts/extract.py --archive /path/to/my-fb-export --name "Your Name"
```

If it works, you'll see something like:

```
Loading Facebook posts from /path/to/my-fb-export...
  3954 text posts (>= 20 chars)
Loading Facebook comments...
  6954 text comments
Filtering reshares (FB-tagged)...
  Removed 1680 reshares
Filtering copypasta (body-based: author signatures, copypasta markers)...
  Removed 5 copypasta posts
Filtering product listings...
  Removed 2 product listings
Deduplicating posts (prefix hash)...
  Removed 32 duplicates

Total after filtering: 9189 entries
Date range: 2021-07-31 → 2026-04-04

Tools: textstat=yes, lexicalrichness=yes, fast-langdetect=yes

Analyzing voice patterns...
  Tagging languages...
  Running mentions (sequential, feeds n-gram filter)...
  Dispatching 15 analyses across 9 workers...

Report written to: ./output/voice-analysis.md
```

If it can't find any data, the error message tells you what to check.

## Troubleshooting

**`No data found at ...`** — your `--archive` path is wrong, or you didn't unzip the export. The script expects to find a `your_facebook_activity/` directory inside.

**`UnicodeDecodeError` while loading JSON** — uncommon but happens with old exports. Open an issue with the file path.

**Pip can't install `fast-langdetect`** — it requires a wheel for your platform. Skip it: the heuristic fallback is decent.

**Python 3.8 or older** — the script uses `list[dict]` PEP 585 syntax. Either upgrade Python (recommended) or replace `list[dict]` with `List[Dict]` and add `from typing import List, Dict`.

## Next

- [`USAGE.md`](USAGE.md) — CLI reference, config file, common patterns
- [`OUTPUT.md`](OUTPUT.md) — what every analysis section means
