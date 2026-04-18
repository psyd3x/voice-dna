---
title: Output
description: Walkthrough of every section in voice-analysis.md and voice-profile.md — what each metric measures, how to read it, and when to regenerate the report.
date: 2026-04-18
tags: [voice-dna, docs, output, analysis, voice-profile]
---
<!-- vault: [[INSTALL]] [[USAGE]] [[CLAUDE-INTEGRATION]] -->

# Output

Two output files. The first is raw data (~75KB markdown for ~10K posts). The second is a synthesis you paste into Claude.

## `output/voice-analysis.md` — raw analysis report

Sections, top to bottom:

### Header
- Generated timestamp
- Source counts (posts + comments)
- Date range covered
- Which language detector ran (`fast-langdetect` or heuristic fallback)

### Overview
Total entries, language split (English/Polish if enabled), avg + median word counts, longest entry.

### Posts vs Comments Behavior
You write differently in posts vs comments. This table shows the differences: count, length, language mix, profanity rate, emoji rate per source. Useful because comments tend to be shorter, more reactive, more emotional than posts.

### Readability
*(Only if `textstat` installed)*. Three readability scores on English posts of 10+ words:
- **Flesch-Kincaid Grade** — US school grade level required to read your text. ~7-9 = accessible. >12 = academic.
- **Coleman-Liau Index** — similar but counts characters not syllables. More robust for casual text.
- **Flesch Reading Ease** — 0-100. Higher = easier. 60+ = plain English. <30 = academic.

### Vocabulary Richness
*(Only if `lexicalrichness` installed)*. Three lexical diversity metrics:
- **Type-Token Ratio (TTR)** — unique words / total words. 0-1. Higher = more diverse vocab.
- **Root TTR** — TTR normalized by sqrt of total words. Less length-biased.
- **MTLD** — Measure of Textual Lexical Diversity. Length-independent. Higher = richer vocab. ~70-100 = average. >120 = unusually rich.

### Posting Rhythm
- Peak hour (when you post most)
- Peak day of week
- Hour-by-hour bar chart
- Day-by-day bar chart

These reveal the *rhythm* of your communication. If you mostly post 9pm Sundays, that's part of your voice — Claude can match cadence.

### Formatting Habits
- Single-line vs multi-line post percentage
- Average lines per post
- Arrow (→) usage count
- ALL CAPS words per post
- Multiple punctuation per post (`!!`, `??`, `?!`)

### Language Evolution by Year
Year-over-year table: posts/year, EN/PL split if bilingual, avg + median word counts. Watch for big shifts — they reflect life changes.

### Sentence Patterns (English)
Average + median sentence length, exclamation/question/ellipsis rates, % of sentences starting with "I". Hard data for telling Claude "match my sentence rhythm."

### How Posts Open
First-line classification across 8 categories:
- First person (`I ...`)
- Conversational (`So ...`)
- Question
- Exclamation
- OK/Casual
- Temporal/Action (`Today ...`, `Just ...`)
- Short punch (under 6 words)
- Declarative statement

If 80%+ of your posts open with declarative statements, that's a strong signal — Claude shouldn't be writing question-led hooks.

### Topic Distribution
Each topic and how many posts touched it. Driven by `config.topics` — keyword-clustered.

### Topic-Specific Voice
The interesting one. Shows how your voice **shifts per topic**:

| Topic | Count | Avg Len | Med Len | Profanity % | Emoji % | Polish % |
|---|---|---|---|---|---|---|

Example: you might be 80-word + 0% profanity in `career/work` posts but 20-word + 40% profanity in `crypto/finance` posts. Claude should respect this — different voice per topic.

### Hashtags (top 30)
Top hashtags. Useful for understanding what categories you actively brand yourself with.

### Social Graph (top 20 mentioned)
Names you mention or tag most. Filtered out of n-gram analysis to avoid contamination.

### Recurring Phrases (top 40, names filtered)
2-4-grams that appear 3+ times. URLs and names stripped first. These are your **actual habitual phrasings** — Claude should use them naturally.

### Emoji & Emoticon Usage
- % of posts with emoji
- Top 10 emoji (with counts)
- Top emoticons (`:)`, `:D`, etc — old-school style)

### Profanity Patterns
Rate, English breakdown, Polish breakdown (if `--polish`).

### Top 20 Longest Original Posts (Voice Samples)
The longest filtered, deduped posts that survived all filters. These are **ground truth** — your real voice at length. Claude reads these as samples.

### AI Slop Check
Lists each phrase from `ai_slop_phrases` and reports if it appeared in your data and how often. Almost always: clean. The rare hit is interesting (you might use a phrase ironically that triggers).

---

## `output/voice-profile.md` — Claude-ready synthesis

Smaller (~30-50KB), structured for paste-into-Claude.

Sections:

### Identity
Period, volume, language mix, length stats. The "who am I" header for Claude.

### Sentence Rhythm
The numbers Claude needs to match your sentence-level cadence.

### Formatting
Single vs multi-line ratio, arrow usage, CAPS rate. Claude uses this to format output.

### Tone
Emoji rate, profanity rate, readability grade. The dial Claude sets.

### How You Open Posts
Lifted from analysis — Claude knows whether you open with declarative statements vs questions vs first person.

### What You Write About
Topic distribution. Helps Claude know what topics fit your wheelhouse.

### Topic-Specific Voice
The full per-topic table. Critical for tone-shifting per topic.

### Things You Actually Say
Your top 25 recurring phrases, formatted as a clean bullet list.

### Things You Never Say
If your AI Slop Check came back clean, this lists corporate/AI slop you should never use. Claude treats this as anti-patterns.

### Real Voice Samples
5 of your longest original posts. Ground truth. Claude reads these to match energy.

### Instructions for Claude
Hard rules + concrete prompts you can use as-is for LinkedIn, Facebook, X.

---

## How to read the output

1. Skim `voice-analysis.md` once. Look for surprises — patterns you didn't know you had. ("I use ellipsis 3x more than I thought.")
2. Skim `voice-profile.md`. Make sure the samples really sound like you.
3. If samples feel off (e.g., they're reshares the filters missed), check the filter section in [`USAGE.md`](USAGE.md) and consider tightening config.
4. Paste `voice-profile.md` into Claude. See [`CLAUDE-INTEGRATION.md`](CLAUDE-INTEGRATION.md) for prompts.

## When to regenerate

- Your style noticeably changes (new job, new platform, new life phase)
- Your FB activity shifts dramatically (more or fewer posts)
- You want to track voice drift over time (snapshot every 6 months)

The pipeline is fast and free — re-run anytime.
