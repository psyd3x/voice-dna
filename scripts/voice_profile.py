#!/usr/bin/env python3
"""
voice-dna stage 2 — Synthesize voice-analysis.md into a Claude-ready voice profile.

Reads the analysis report produced by extract.py and produces a structured
voice-profile.md that you can paste directly into Claude (or any LLM) to make
it write in your voice.

Run: python3 scripts/voice_profile.py --help
"""

import argparse
import re
import sys
from pathlib import Path
from typing import Optional


def parse_args(argv: Optional[list] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="voice-profile",
        description="Synthesize voice-analysis.md into a Claude-ready voice profile.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--analysis", type=Path,
                   default=Path("./output/voice-analysis.md"),
                   help="Input analysis report (from extract.py)")
    p.add_argument("--output", type=Path,
                   default=Path("./output/voice-profile.md"),
                   help="Output voice profile (Claude-ready)")
    p.add_argument("--quiet", action="store_true", help="Suppress progress output")
    return p.parse_args(argv)


# ── Section parsers ──────────────────────────────────────────────────────────

def _section(text: str, heading: str) -> str:
    """Extract a markdown section by heading. Returns body (without heading)."""
    pattern = rf"^##\s+{re.escape(heading)}\s*$"
    match = re.search(pattern, text, flags=re.MULTILINE)
    if not match:
        return ""
    start = match.end()
    next_section = re.search(r"^##\s+", text[start:], flags=re.MULTILINE)
    end = start + next_section.start() if next_section else len(text)
    return text[start:end].strip()


def _extract_meta(text: str) -> dict:
    """Pull title, generated date, source counts from the report header."""
    title_match = re.search(r"^#\s+Voice Analysis\s+—\s+(.+?)\s*$", text, flags=re.MULTILINE)
    name = title_match.group(1).strip() if title_match else "You"

    date_range = re.search(r"\*\*Date range\*\*:\s*(\S+)\s*→\s*(\S+)", text)
    period = f"{date_range.group(1)} → {date_range.group(2)}" if date_range else "?"

    source = re.search(r"\*\*Source\*\*:\s*(.+?)$", text, flags=re.MULTILINE)
    source_str = source.group(1).strip() if source else "?"

    return {"name": name, "period": period, "source": source_str}


def _extract_kv(section: str, label: str) -> Optional[str]:
    """Extract a value from a `- **Label**: value` line."""
    m = re.search(rf"-\s+\*\*{re.escape(label)}\*\*:\s*(.+?)$", section, flags=re.MULTILINE)
    return m.group(1).strip() if m else None


def _extract_bullet_list(section: str, max_items: int = 30) -> list[str]:
    """Extract `- item` bullet lines."""
    return re.findall(r"^-\s+(.+?)$", section, flags=re.MULTILINE)[:max_items]


def _extract_phrases(section: str, max_items: int = 30) -> list[tuple[str, int]]:
    """Extract `- "phrase" — N x` lines from recurring phrases section."""
    pairs = []
    for m in re.finditer(r'^-\s+"(.+?)"\s+—\s+(\d+)x', section, flags=re.MULTILINE):
        pairs.append((m.group(1), int(m.group(2))))
        if len(pairs) >= max_items:
            break
    return pairs


def _extract_longest_posts(section: str, max_items: int = 5) -> list[dict]:
    """Extract top-N longest original posts with date, language, body."""
    pattern = re.compile(
        r"###\s+Post\s+\d+\s+—\s+(\S+)\s+\((\w+),\s+(\d+)\s+words\)\s*\n```\n(.*?)\n```",
        re.DOTALL,
    )
    posts = []
    for m in pattern.finditer(section):
        posts.append({
            "date": m.group(1),
            "lang": m.group(2),
            "words": int(m.group(3)),
            "text": m.group(4).strip(),
        })
        if len(posts) >= max_items:
            break
    return posts


def _extract_ai_slop_status(section: str) -> str:
    """Return 'clean' or list of slop phrases that DID appear."""
    if "None found" in section:
        return "clean"
    found = re.findall(r'-\s+"(.+?)":\s+found\s+\d+x', section)
    return "; ".join(found) if found else "unclear"


# ── Profile generator ────────────────────────────────────────────────────────

def synthesize_profile(analysis_text: str) -> str:
    meta = _extract_meta(analysis_text)
    overview = _section(analysis_text, "Overview")
    sentence = _section(analysis_text, "Sentence Patterns (English)")
    formatting = _section(analysis_text, "Formatting Habits")
    openers = _section(analysis_text, "How Posts Open")
    topics = _section(analysis_text, "Topic Distribution")
    topic_voice = _section(analysis_text, "Topic-Specific Voice")
    emoji = _section(analysis_text, "Emoji & Emoticon Usage")
    profanity = _section(analysis_text, "Profanity Patterns")
    readability = _section(analysis_text, "Readability (English posts, 10+ words)")
    vocabulary = _section(analysis_text, "Vocabulary Richness")
    recurring = _section(analysis_text, "Recurring Phrases (top 40, names filtered)")
    longest = _section(analysis_text, "Top 20 Longest Original Posts (Voice Samples)")
    slop = _section(analysis_text, "AI Slop Check")

    avg_words = _extract_kv(overview, "Avg length") or "?"
    median_words = _extract_kv(overview, "Median length") or "?"
    longest_entry = _extract_kv(overview, "Longest entry") or "?"
    en_share = _extract_kv(overview, "English") or "?"

    avg_sent = _extract_kv(sentence, "Avg sentence length") or "?"
    median_sent = _extract_kv(sentence, "Median sentence length") or "?"
    excl = _extract_kv(sentence, "Exclamation marks per post") or "?"
    qmark = _extract_kv(sentence, "Question marks per post") or "?"
    ellipsis = _extract_kv(sentence, "Ellipsis (...) per post") or "?"
    first_person = _extract_kv(sentence, "Sentences starting with 'I'") or "?"

    single_line = _extract_kv(formatting, "Single-line posts") or "?"
    multi_line = _extract_kv(formatting, "Multi-line posts") or "?"
    arrows_raw = _extract_kv(formatting, "Arrow (→) usage") or "0"
    # Strip trailing " total" if present (analysis report adds it)
    arrows = re.sub(r'\s+total\s*$', '', arrows_raw)
    caps = _extract_kv(formatting, "ALL CAPS words per post") or "0"

    emoji_rate = _extract_kv(emoji, "Posts with emoji") or "?"
    profanity_rate = _extract_kv(profanity, "Posts with profanity") or "?"

    fk_grade = _extract_kv(readability, "Flesch-Kincaid Grade") or "?"
    flesch_ease = _extract_kv(readability, "Flesch Reading Ease") or "?"

    opener_lines = _extract_bullet_list(openers, max_items=8)
    topic_lines = _extract_bullet_list(topics, max_items=10)
    recurring_phrases = _extract_phrases(recurring, max_items=25)
    sample_posts = _extract_longest_posts(longest, max_items=5)
    slop_status = _extract_ai_slop_status(slop)

    out = []
    out.append(f"# Voice Profile — {meta['name']}")
    out.append("")
    out.append(f"_Synthesized from {meta['source']} covering {meta['period']}._")
    out.append("")
    out.append("Drop this file into Claude (or any LLM) as voice instructions. "
               "Concrete prompts at the bottom.")
    out.append("")

    # ── Identity ──
    out.append("## Identity")
    out.append("")
    out.append(f"- Period analyzed: **{meta['period']}**")
    out.append(f"- Volume: **{meta['source']}**")
    out.append(f"- Language mix: **{en_share} English** (set `--polish` for bilingual analysis)")
    out.append(f"- Average post length: **{avg_words}** (median {median_words})")
    out.append(f"- Longest single post: **{longest_entry}**")
    out.append("")

    # ── Sentence rhythm ──
    out.append("## Sentence Rhythm")
    out.append("")
    out.append(f"- Average sentence: **{avg_sent}** (median {median_sent})")
    out.append(f"- Exclamations per post: **{excl}**")
    out.append(f"- Questions per post: **{qmark}**")
    out.append(f"- Ellipses per post: **{ellipsis}**")
    out.append(f"- Sentences starting with 'I': **{first_person}**")
    out.append("")

    # ── Formatting ──
    out.append("## Formatting")
    out.append("")
    out.append(f"- Single-line posts: **{single_line}** | Multi-line: **{multi_line}**")
    out.append(f"- Arrow (→) usage: **{arrows}** total occurrences")
    out.append(f"- ALL CAPS words per post: **{caps}**")
    out.append("")

    # ── Tone signals ──
    out.append("## Tone")
    out.append("")
    out.append(f"- Emoji rate: **{emoji_rate}** of posts contain emoji")
    out.append(f"- Profanity rate: **{profanity_rate}** of posts contain profanity")
    if fk_grade != "?":
        out.append(f"- Reading grade level (Flesch-Kincaid): **{fk_grade}**")
    if flesch_ease != "?":
        out.append(f"- Reading ease (Flesch): **{flesch_ease}** (60+ = plain English)")
    out.append("")

    # ── Openers ──
    if opener_lines:
        out.append("## How You Open Posts")
        out.append("")
        for line in opener_lines:
            out.append(f"- {line}")
        out.append("")

    # ── Topics you write about ──
    if topic_lines:
        out.append("## What You Write About")
        out.append("")
        for line in topic_lines:
            out.append(f"- {line}")
        out.append("")

    # ── Per-topic voice differences ──
    if topic_voice:
        out.append("## Topic-Specific Voice")
        out.append("")
        out.append("How your voice shifts by topic (length, profanity, emoji):")
        out.append("")
        out.append(topic_voice)
        out.append("")

    # ── Things you actually say ──
    if recurring_phrases:
        out.append("## Things You Actually Say")
        out.append("")
        out.append("Phrases that appear repeatedly in your real writing — use these naturally:")
        out.append("")
        for phrase, count in recurring_phrases:
            out.append(f"- \"{phrase}\" ({count}x)")
        out.append("")

    # ── Things you never say (anti-patterns) ──
    out.append("## Things You Never Say")
    out.append("")
    if slop_status == "clean":
        out.append("Your data confirms you naturally avoid AI/corporate slop. Never use:")
        out.append("")
        out.append("- \"excited to share\" / \"thrilled to announce\"")
        out.append("- \"game-changer\" / \"paradigm shift\" / \"move the needle\"")
        out.append("- \"leverage synergies\" / \"holistic approach\" / \"deep dive\"")
        out.append("- \"in today's fast-paced [anything]\"")
        out.append("- \"thought leader\" / \"cutting-edge\"")
    elif slop_status == "unclear":
        out.append("(Couldn't parse AI slop section — review your analysis report.)")
    else:
        out.append(f"Phrases that DID appear in your data and may need pruning: {slop_status}")
    out.append("")

    # ── Sample posts (ground truth) ──
    if sample_posts:
        out.append("## Real Voice Samples")
        out.append("")
        out.append("These are real posts you wrote. They are the ground truth — "
                   "match this energy:")
        out.append("")
        for i, post in enumerate(sample_posts, 1):
            out.append(f"### Sample {i} — {post['date']} ({post['words']} words, {post['lang']})")
            out.append("")
            out.append("```")
            out.append(post['text'])
            out.append("```")
            out.append("")

    # ── Instructions for Claude ──
    out.append("## Instructions for Claude")
    out.append("")
    out.append(f"You are writing as {meta['name']}. Match the voice profile above. Hard rules:")
    out.append("")
    out.append("1. **Sentence length**: target the averages above. No 40-word sentences.")
    out.append("2. **No AI slop**: never use the phrases in 'Things You Never Say'.")
    out.append("3. **Use real phrases**: prefer phrases from 'Things You Actually Say' "
               "when they fit naturally.")
    out.append("4. **Match formatting**: respect the single-line vs multi-line ratio. "
               "Use line breaks the way the samples do.")
    out.append("5. **Match tone signals**: profanity rate, emoji rate, formality — "
               "calibrate to the percentages above.")
    out.append("6. **Topic voice**: if the post is about a topic in 'Topic-Specific Voice', "
               "use that topic's specific tone (e.g. shorter + more profanity in some, "
               "longer + neutral in others).")
    out.append("7. **No throat-clearing**: no 'I just wanted to share...', "
               "'Here's the thing...', no preamble.")
    out.append("")
    out.append("### Concrete Prompts")
    out.append("")
    out.append("**LinkedIn post:**")
    out.append("> Write a LinkedIn post about [TOPIC] in my voice. ~150 words. "
               "End with a question that invites real opinions. Match the formatting "
               "patterns (single-line vs multi-line) from my samples. No emojis "
               "unless the topic genuinely calls for one.")
    out.append("")
    out.append("**Facebook post:**")
    out.append("> Write a Facebook post about [TOPIC] in my voice. Length should match "
               "my median (see Identity). Use my actual recurring phrases where they "
               "fit. Don't sanitize — keep the profanity rate close to the profile.")
    out.append("")
    out.append("**X/Twitter thread:**")
    out.append("> Write a 5-tweet thread on [TOPIC] in my voice. First tweet must be "
               "a punchy hook (under 12 words). No threads about 'thought leadership'. "
               "No emojis unless they appear in my real samples.")
    out.append("")

    return "\n".join(out)


def main(argv: Optional[list] = None) -> int:
    args = parse_args(argv)
    quiet = args.quiet

    def log(msg: str) -> None:
        if not quiet:
            print(msg)

    if not args.analysis.exists():
        print(f"ERROR: analysis file not found: {args.analysis}", file=sys.stderr)
        print("Run scripts/extract.py first to generate it.", file=sys.stderr)
        return 1

    log(f"Reading {args.analysis}...")
    analysis_text = args.analysis.read_text()

    log("Synthesizing voice profile...")
    profile = synthesize_profile(analysis_text)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(profile)
    log(f"Voice profile written to: {args.output}")
    log(f"Profile size: {len(profile)} chars")
    log("")
    log("Next: paste this file into Claude with a prompt like:")
    log('  "Use this voice profile to write a LinkedIn post about [TOPIC]"')
    return 0


if __name__ == "__main__":
    sys.exit(main())
