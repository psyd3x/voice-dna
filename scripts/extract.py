#!/usr/bin/env python3
"""
voice-dna — Facebook voice extractor.

Stage 1 of the pipeline: parse a Facebook JSON export, run 14 voice analyses,
emit a markdown report. Stage 2 (voice_profile.py) synthesizes the report into
a Claude-ready voice profile.

Run: python3 scripts/extract.py --help
"""

import argparse
import concurrent.futures
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean, median
from typing import Optional

# ── Optional deps (graceful fallback) ────────────────────────────────────────
try:
    import textstat
    HAS_TEXTSTAT = True
except ImportError:
    HAS_TEXTSTAT = False

try:
    from lexicalrichness import LexicalRichness
    HAS_LEXRICH = True
except ImportError:
    HAS_LEXRICH = False

try:
    from fast_langdetect import detect as fl_detect
    HAS_FASTLANG = True
except ImportError:
    HAS_FASTLANG = False


# ── Universal constants (apply to every FB export) ───────────────────────────
POST_FILES_PATTERN = "your_posts__check_ins__photos_and_videos_*.json"

RESHARE_MARKERS = [
    'shared a link', 'shared a post', 'shared a memory', 'shared a photo',
    'shared a video', 'shared a reel', 'shared a live video',
    'shared an event', 'shared a group',
]

# Body-based reshare/copypasta signals — these are content patterns, not
# title metadata. Catch articles people paste rather than share via the FB UI.
COPYPASTA_BODY_MARKERS = [
    'podziel się', 'podziel sie', 'share this post', 'please share',
    'p.s. powyższy', 'p.s. powyzszy', 'show some love',
    'zapisz się na newsletter', 'zapisz sie na newsletter',
    'subscribe to my newsletter', 'follow me on',
    'odkpane z pocketa', 'wyciągnięte z', 'wyciagniete z',
    'forwarded from', 'cross-posted',
]
# Author-signature pattern: line like "By Firstname Lastname" near top of post.
COPYPASTA_AUTHOR_RE = re.compile(
    r'^\s*(?:by|autor[a-z]*:|written by|napisał[a-z]*)\s+[A-ZŁŹŻĆ][a-ząćęłńóśźż\']+\s+[A-ZŁŹŻĆ][a-ząćęłńóśźż\']+',
    re.MULTILINE | re.IGNORECASE,
)
DEDUP_PREFIX_CHARS = 300


# ── Defaults (override via CLI flags or voice-dna.config.json) ───────────────
DEFAULTS = {
    "name": "You",
    "archive_path": "./facebook-export",
    "archive_pattern": "facebook-*",
    "output_dir": "./output",
    "min_post_length": 20,
    "include_comments": True,
    "polish": False,
    "topics": {
        "tech/ai": ["ai", "agent", "automation", "code", "coding", "api", "server",
                    "deploy", "github", "docker", "python", "claude", "gpt", "openai",
                    "model", "llm", "chatgpt", "machine learning"],
        "crypto/finance": ["bitcoin", "btc", "eth", "crypto", "trading", "market",
                           "defi", "nft", "blockchain", "wallet", "token", "stocks",
                           "invest", "money", "income", "salary", "bank", "savings"],
        "fitness/health": ["gym", "workout", "weight", "diet", "protein", "supplement",
                           "training", "cardio", "muscle", "fat", "health", "lift",
                           "fast", "fasting", "calories", "running", "yoga"],
        "career/work": ["job", "career", "work", "company", "project", "team", "manager",
                        "interview", "engineer", "promotion", "linkedin", "startup"],
        "personal/life": ["family", "wife", "husband", "kid", "friend", "birthday",
                          "holiday", "travel", "home", "love", "hate"],
        "content/building": ["post", "content", "youtube", "video", "newsletter",
                             "podcast", "subscriber", "audience", "build in public"],
        "music/audio": ["music", "song", "track", "album", "mix", "dj", "beat",
                        "studio", "producer", "spotify"],
    },
    "ai_slop_phrases": [
        "excited to share", "thrilled to announce", "game-changer", "deep dive",
        "leverage synergies", "unlock potential", "in today's fast-paced",
        "cutting-edge", "thought leader", "paradigm shift", "move the needle",
        "circle back", "low-hanging fruit", "synergy", "holistic approach",
    ],
}


# ── Polish detection markers (only used when polish=True) ────────────────────
POLISH_MARKERS = {
    'nie', 'jest', 'się', 'ale', 'jak', 'tak', 'bardzo', 'już', 'tylko',
    'jestem', 'był', 'była', 'dobra', 'dzięki', 'może', 'kiedy',
    'gdzie', 'dlaczego', 'które', 'przez', 'będzie', 'tego', 'tutaj',
    'mam', 'mamy', 'jesteś', 'żeby', 'albo', 'więc', 'trochę', 'dużo',
    'muszę', 'chcę', 'wiem', 'myślę', 'wszystko', 'cześć', 'hej',
    'dobrze', 'teraz', 'który', 'która', 'ludzie', 'raz', 'jeszcze',
    'robię', 'robić',
}
POLISH_CHARS = set('ąćęłńóśźżĄĆĘŁŃÓŚŹŻ')
PROFANITY_EN = ['fuck', 'shit', 'damn', 'hell', 'ass', 'bullshit', 'crap', 'wtf', 'omg']
PROFANITY_PL = ['kurwa', 'kurde', 'cholera', 'pierdol', 'jasna', 'jezu',
                'jebać', 'jebac', 'spierdalaj', 'pierdole']


# ═══════════════════════════════════════════════════════════════════════════════
# CONFIG
# ═══════════════════════════════════════════════════════════════════════════════

def load_config(path: Path) -> dict:
    """Load voice-dna.config.json. Returns {} if missing (not an error)."""
    if not path.exists():
        return {}
    try:
        with open(path) as f:
            cfg = json.load(f)
    except json.JSONDecodeError as e:
        print(f"Warning: config file {path} has invalid JSON: {e}", file=sys.stderr)
        return {}
    known_keys = set(DEFAULTS.keys())
    unknown = set(cfg.keys()) - known_keys
    if unknown:
        print(f"Warning: unknown config keys ignored: {sorted(unknown)}", file=sys.stderr)
    return {k: v for k, v in cfg.items() if k in known_keys}


def parse_args(argv: Optional[list] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="voice-dna",
        description="Extract a data-backed voice profile from a Facebook JSON export.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--archive", type=Path, help="Path to unzipped FB export root")
    p.add_argument("--archive-pattern", help="Glob for archive subdirs (e.g. 'facebook-*')")
    p.add_argument("--output-dir", type=Path, help="Directory for output reports")
    p.add_argument("--name", help="Your name (used in report title)")
    p.add_argument("--config", type=Path, default=Path("./voice-dna.config.json"),
                   help="Path to config file (CLI flags override config values)")
    p.add_argument("--polish", action="store_true", default=None,
                   help="Enable Polish-language detection and bilingual analysis")
    p.add_argument("--min-post-length", type=int, help="Minimum post length in chars")
    p.add_argument("--no-comments", action="store_true",
                   help="Analyze posts only, skip comments")
    p.add_argument("--quiet", action="store_true", help="Suppress progress output")
    p.add_argument("--workers", type=int, default=0,
                   help="Parallel worker processes for analysis (0 = auto = cpu_count-1; 1 = serial)")
    return p.parse_args(argv)


def build_cfg(args: argparse.Namespace) -> dict:
    """Merge defaults + config file + CLI args (CLI wins)."""
    cfg = dict(DEFAULTS)
    cfg.update(load_config(args.config))
    # CLI overrides
    if args.archive is not None:
        cfg["archive_path"] = str(args.archive)
    if args.archive_pattern is not None:
        cfg["archive_pattern"] = args.archive_pattern
    if args.output_dir is not None:
        cfg["output_dir"] = str(args.output_dir)
    if args.name is not None:
        cfg["name"] = args.name
    if args.polish is not None:
        cfg["polish"] = args.polish
    if args.min_post_length is not None:
        cfg["min_post_length"] = args.min_post_length
    if args.no_comments:
        cfg["include_comments"] = False
    cfg["quiet"] = args.quiet
    cfg["workers"] = args.workers if args.workers > 0 else max(1, (os.cpu_count() or 2) - 1)
    # Resolve paths
    cfg["archive_path"] = Path(cfg["archive_path"]).expanduser().resolve()
    cfg["output_dir"] = Path(cfg["output_dir"]).expanduser().resolve()
    return cfg


# ═══════════════════════════════════════════════════════════════════════════════
# UTILITIES
# ═══════════════════════════════════════════════════════════════════════════════

def fix_fb_encoding(text: str) -> str:
    """Facebook exports encode Unicode as latin1-escaped UTF-8. Fix it."""
    try:
        return text.encode('latin1').decode('utf-8')
    except (UnicodeDecodeError, UnicodeEncodeError):
        return text


def strip_urls(text: str) -> str:
    return re.sub(r'https?://\S+', '', text).strip()


def detect_language(text: str, polish_enabled: bool = False) -> str:
    """Detect Polish vs English. If polish_enabled=False, always returns 'english'."""
    if not polish_enabled:
        return 'english'

    if HAS_FASTLANG:
        try:
            result = fl_detect(text)
            lang = result.get('lang', '') if isinstance(result, dict) else ''
            if lang == 'pl':
                return 'polish'
            if lang == 'en':
                return 'english'
        except Exception:
            pass

    words = set(re.findall(r'\b\w+\b', text.lower()))
    has_polish_chars = bool(POLISH_CHARS & set(text))
    polish_word_count = len(words & POLISH_MARKERS)

    if has_polish_chars and polish_word_count >= 2:
        return 'polish'
    if polish_word_count >= 4:
        return 'polish'

    no_diac_polish = {'nie', 'jest', 'jestem', 'byl', 'byla', 'moze', 'kiedy',
                      'mam', 'jestes', 'zeby', 'albo', 'wiec', 'troche', 'duzo',
                      'musze', 'chce', 'wiem', 'mysle', 'wszystko', 'czesc', 'hej',
                      'dobrze', 'teraz', 'ludzie', 'jeszcze', 'robie', 'robic'}
    if len(words & no_diac_polish) >= 3:
        return 'polish'

    return 'english'


def get_topic(text: str, topics: dict) -> Optional[str]:
    """Return first matching topic for a post, or None."""
    text_lower = text.lower()
    for topic, keywords in topics.items():
        if any(kw in text_lower for kw in keywords):
            return topic
    return None


# ═══════════════════════════════════════════════════════════════════════════════
# LOADERS
# ═══════════════════════════════════════════════════════════════════════════════

def load_posts(cfg: dict) -> list[dict]:
    """Load all posts from all archive parts."""
    posts = []
    base = cfg["archive_path"]
    pattern = cfg["archive_pattern"]
    min_len = cfg["min_post_length"]

    archive_dirs = sorted(base.glob(pattern))
    if not archive_dirs:
        # Maybe the user pointed --archive directly at an unzipped archive
        if (base / "your_facebook_activity").exists():
            archive_dirs = [base]

    for archive_dir in archive_dirs:
        posts_dir = archive_dir / "your_facebook_activity" / "posts"
        if not posts_dir.exists():
            continue
        for json_file in sorted(posts_dir.glob(POST_FILES_PATTERN)):
            with open(json_file) as f:
                data = json.load(f)
            for entry in data:
                timestamp = entry.get('timestamp', 0)
                dt = datetime.fromtimestamp(timestamp) if timestamp else None
                text = None
                for d in entry.get('data', []):
                    if 'post' in d:
                        text = fix_fb_encoding(d['post'])
                        break
                if text and len(text) >= min_len:
                    posts.append({
                        'text': text,
                        'timestamp': timestamp,
                        'date': dt,
                        'year': dt.year if dt else None,
                        'title': fix_fb_encoding(entry.get('title', '')),
                        'source': 'post',
                    })
    return sorted(posts, key=lambda p: p['timestamp'])


def load_comments(cfg: dict) -> list[dict]:
    """Load all comments from all archive parts."""
    comments = []
    base = cfg["archive_path"]
    pattern = cfg["archive_pattern"]
    min_len = cfg["min_post_length"]

    archive_dirs = sorted(base.glob(pattern))
    if not archive_dirs and (base / "your_facebook_activity").exists():
        archive_dirs = [base]

    for archive_dir in archive_dirs:
        comments_file = (archive_dir / "your_facebook_activity" /
                         "comments_and_reactions" / "comments.json")
        if not comments_file.exists():
            continue
        with open(comments_file) as f:
            data = json.load(f)
        for entry in data.get('comments_v2', []):
            timestamp = entry.get('timestamp', 0)
            dt = datetime.fromtimestamp(timestamp) if timestamp else None
            text = None
            for d in entry.get('data', []):
                if 'comment' in d and isinstance(d['comment'], dict):
                    raw = d['comment'].get('comment', '')
                    if raw:
                        text = fix_fb_encoding(strip_urls(raw))
                    break
            if text and len(text) >= min_len:
                comments.append({
                    'text': text,
                    'timestamp': timestamp,
                    'date': dt,
                    'year': dt.year if dt else None,
                    'title': fix_fb_encoding(entry.get('title', '')),
                    'source': 'comment',
                })
    return sorted(comments, key=lambda p: p['timestamp'])


# ═══════════════════════════════════════════════════════════════════════════════
# FILTERS
# ═══════════════════════════════════════════════════════════════════════════════

def filter_reshares(posts: list[dict]) -> tuple[list[dict], int]:
    filtered = []
    removed = 0
    for p in posts:
        title_lower = p['title'].lower()
        if any(marker in title_lower for marker in RESHARE_MARKERS):
            removed += 1
        else:
            filtered.append(p)
    return filtered, removed


def filter_product_listings(posts: list[dict]) -> tuple[list[dict], int]:
    """Remove Adverts.ie-style product listings (multi-price + specs blocks)."""
    filtered = []
    removed = 0
    for p in posts:
        text = p['text']
        has_prices = text.count('💰') >= 2 or text.count('€') >= 3 or text.count('$') >= 3
        has_specs = 'Specs:' in text or 'specs:' in text or 'Dimensions:' in text
        if has_prices and has_specs:
            removed += 1
        else:
            filtered.append(p)
    return filtered, removed


def filter_copypasta(posts: list[dict]) -> tuple[list[dict], int]:
    """Remove posts that are pasted articles/copypasta (not the user's own writing)."""
    filtered = []
    removed = 0
    for p in posts:
        text = p['text']
        text_lower = text.lower()
        # Only consider longer posts as copypasta candidates (real posts <200 chars are typically own writing)
        if len(text) < 200:
            filtered.append(p)
            continue
        body_marker_hit = any(m in text_lower for m in COPYPASTA_BODY_MARKERS)
        author_hit = bool(COPYPASTA_AUTHOR_RE.search(text[:500]))  # only check top of post
        if body_marker_hit or author_hit:
            removed += 1
        else:
            filtered.append(p)
    return filtered, removed


def dedupe_posts(posts: list[dict]) -> tuple[list[dict], int]:
    """Remove near-duplicate posts based on normalized first-N-chars prefix.

    Keeps the earliest occurrence (posts are timestamp-sorted before this is called).
    """
    seen = set()
    filtered = []
    removed = 0
    for p in posts:
        # Normalize: lowercase, collapse whitespace, take first N chars
        prefix = re.sub(r'\s+', ' ', p['text'].lower()).strip()[:DEDUP_PREFIX_CHARS]
        if len(prefix) < 50:  # too short to dedup safely
            filtered.append(p)
            continue
        if prefix in seen:
            removed += 1
        else:
            seen.add(prefix)
            filtered.append(p)
    return filtered, removed


# ═══════════════════════════════════════════════════════════════════════════════
# ANALYSIS FUNCTIONS
# ═══════════════════════════════════════════════════════════════════════════════

def analyze_sentence_patterns(posts: list[dict]) -> dict:
    sentence_lengths = []
    exclamation_count = 0
    question_count = 0
    ellipsis_count = 0
    starts_with_i = 0
    total_sentences = 0

    for p in posts:
        sentences = re.split(r'[.!?]+', p['text'])
        for s in sentences:
            s = s.strip()
            if len(s) < 3:
                continue
            total_sentences += 1
            words = s.split()
            sentence_lengths.append(len(words))
            if s[0].lower() == 'i' and (len(s) < 2 or s[1] in " '"):
                starts_with_i += 1
        exclamation_count += p['text'].count('!')
        question_count += p['text'].count('?')
        ellipsis_count += p['text'].count('...')

    return {
        'avg_sentence_length': round(mean(sentence_lengths), 1) if sentence_lengths else 0,
        'median_sentence_length': median(sentence_lengths) if sentence_lengths else 0,
        'total_sentences': total_sentences,
        'exclamation_rate': round(exclamation_count / max(len(posts), 1), 2),
        'question_rate': round(question_count / max(len(posts), 1), 2),
        'ellipsis_rate': round(ellipsis_count / max(len(posts), 1), 2),
        'first_person_rate': round(starts_with_i / max(total_sentences, 1) * 100, 1),
    }


def extract_recurring_phrases(posts: list[dict], mentioned_names: set[str],
                               min_count: int = 3) -> list[tuple[str, int]]:
    phrase_counts = Counter()
    stop_phrases = {'i am', 'it is', 'i have', 'in the', 'of the', 'to the',
                    'and the', 'for the', 'on the', 'at the', 'is a', 'is the',
                    'that i', 'this is', 'i was', 'i m', 'it s', 'don t',
                    'i think', 'i don', 'i don t', 'i just', 'of a', 'a lot',
                    'going to', 'have a', 'have to', 'want to', 'need to',
                    'it was', 'there is', 'has been', 'do you', 'you can',
                    'to be', 'with the', 'from the', 'in a', 'if you'}

    name_words = set()
    for name in mentioned_names:
        for word in name.lower().split():
            if len(word) > 2:
                name_words.add(word)

    for p in posts:
        text = strip_urls(p['text']).lower()
        words = re.findall(r'\b\w+\b', text)
        for n in range(2, 5):
            for i in range(len(words) - n + 1):
                phrase = ' '.join(words[i:i+n])
                if phrase in stop_phrases:
                    continue
                phrase_words = set(phrase.split())
                if len(phrase_words & name_words) >= len(phrase_words) * 0.5:
                    continue
                phrase_counts[phrase] += 1

    return [(p, c) for p, c in phrase_counts.most_common(100) if c >= min_count]


def analyze_emoji_usage(posts: list[dict]) -> dict:
    emoji_pattern = re.compile(
        "[\U0001F600-\U0001F64F\U0001F300-\U0001F5FF\U0001F680-\U0001F6FF"
        "\U0001F1E0-\U0001F1FF\U00002702-\U000027B0\U000024C2-\U0001F251]+",
        flags=re.UNICODE,
    )
    emoji_counts = Counter()
    posts_with_emoji = 0
    emoticon_counts = Counter()
    emoticon_patterns = [':)', ':(', ':D', ':P', ';)', ':/', 'xD', 'XD', '<3', ':*', '^^']

    for p in posts:
        emojis = emoji_pattern.findall(p['text'])
        if emojis:
            posts_with_emoji += 1
            for e in emojis:
                for char in e:
                    emoji_counts[char] += 1
        for emo in emoticon_patterns:
            c = p['text'].count(emo)
            if c:
                emoticon_counts[emo] += c

    return {
        'emoji_rate': round(posts_with_emoji / max(len(posts), 1) * 100, 1),
        'top_emojis': emoji_counts.most_common(15),
        'top_emoticons': emoticon_counts.most_common(10),
    }


def analyze_profanity(posts: list[dict], cfg: dict) -> dict:
    pl_enabled = cfg.get('polish', False)
    en_counts = Counter()
    pl_counts = Counter()
    posts_with_profanity = 0

    for p in posts:
        text_lower = p['text'].lower()
        found = False
        for word in PROFANITY_EN:
            c = len(re.findall(r'\b' + word + r'\w*\b', text_lower))
            if c:
                en_counts[word] += c
                found = True
        if pl_enabled:
            for word in PROFANITY_PL:
                c = len(re.findall(r'\b' + word + r'\w*\b', text_lower))
                if c:
                    pl_counts[word] += c
                    found = True
        if found:
            posts_with_profanity += 1

    return {
        'profanity_rate': round(posts_with_profanity / max(len(posts), 1) * 100, 1),
        'en_profanity': en_counts.most_common(10),
        'pl_profanity': pl_counts.most_common(10) if pl_enabled else [],
    }


def analyze_topics(posts: list[dict], cfg: dict) -> dict:
    topics = cfg["topics"]
    topic_counts = Counter()
    topic_posts = defaultdict(list)
    for p in posts:
        topic = get_topic(p['text'], topics)
        if topic:
            topic_counts[topic] += 1
            if len(topic_posts[topic]) < 5:
                topic_posts[topic].append(p)
    return {'topic_distribution': topic_counts.most_common(), 'sample_posts': topic_posts}


def analyze_topic_voice(posts: list[dict], cfg: dict) -> dict:
    topics = cfg["topics"]
    pl_enabled = cfg.get('polish', False)
    topic_data = defaultdict(list)
    for p in posts:
        topic = get_topic(p['text'], topics)
        if topic:
            topic_data[topic].append(p)

    results = {}
    for topic, tposts in topic_data.items():
        word_counts = [len(p['text'].split()) for p in tposts]
        profanity_count = 0
        emoji_count = 0
        pl_count = 0
        prof_pattern = r'\b(fuck|shit|damn|kurwa|pierdol|jebac)\w*\b' if pl_enabled \
            else r'\b(fuck|shit|damn)\w*\b'
        for p in tposts:
            text_lower = p['text'].lower()
            if re.search(prof_pattern, text_lower):
                profanity_count += 1
            if re.search(r'[\U0001F600-\U0001F64F\U0001F300-\U0001F5FF]', p['text']):
                emoji_count += 1
            lang = p.get('_lang') or detect_language(p['text'], pl_enabled)
            if lang == 'polish':
                pl_count += 1

        results[topic] = {
            'count': len(tposts),
            'avg_length': round(mean(word_counts), 1),
            'median_length': round(median(word_counts), 1),
            'profanity_pct': round(profanity_count / len(tposts) * 100, 1),
            'emoji_pct': round(emoji_count / len(tposts) * 100, 1),
            'polish_pct': round(pl_count / len(tposts) * 100, 1),
        }
    return results


def analyze_evolution(posts: list[dict], cfg: dict) -> dict:
    pl_enabled = cfg.get('polish', False)
    yearly = defaultdict(list)
    for p in posts:
        if p['year']:
            yearly[p['year']].append(p)

    def _lang(p: dict) -> str:
        return p.get('_lang') or detect_language(p['text'], pl_enabled)

    evolution = {}
    for year in sorted(yearly.keys()):
        year_posts = yearly[year]
        en_posts = [p for p in year_posts if _lang(p) == 'english']
        pl_posts = [p for p in year_posts if _lang(p) == 'polish']
        word_counts = [len(p['text'].split()) for p in year_posts]
        evolution[year] = {
            'total_posts': len(year_posts),
            'english': len(en_posts),
            'polish': len(pl_posts),
            'avg_length': round(mean(word_counts), 1) if word_counts else 0,
            'median_length': round(median(word_counts), 1) if word_counts else 0,
        }
    return evolution


def find_longest_posts(posts: list[dict], n: int = 20) -> list[dict]:
    original = [p for p in posts if p.get('source') == 'post']
    return sorted(original, key=lambda p: len(p['text']), reverse=True)[:n]


def analyze_opening_patterns(posts: list[dict]) -> Counter:
    openers = Counter()
    for p in posts:
        first_line = p['text'].split('\n')[0].strip()
        if first_line.startswith(('I ', "I'")):
            openers['First person (I...)'] += 1
        elif first_line.startswith(('So ', 'So,')):
            openers['Conversational (So...)'] += 1
        elif first_line.endswith('?'):
            openers['Question'] += 1
        elif first_line.endswith('!'):
            openers['Exclamation'] += 1
        elif first_line.startswith(('OK', 'Ok', 'ok')):
            openers['OK/Casual'] += 1
        elif any(first_line.lower().startswith(w) for w in ['just', 'today', 'yesterday', 'this']):
            openers['Temporal/Action'] += 1
        elif len(first_line.split()) <= 5:
            openers['Short punch (<6 words)'] += 1
        else:
            openers['Declarative statement'] += 1
    return openers


def analyze_readability(posts: list[dict], cfg: dict) -> dict:
    if not HAS_TEXTSTAT:
        return {'available': False}
    pl_enabled = cfg.get('polish', False)
    en_posts = [p for p in posts
                if (p.get('_lang') or detect_language(p['text'], pl_enabled)) == 'english'
                and len(p['text'].split()) >= 10]
    if not en_posts:
        return {'available': True, 'no_data': True}

    fk_grades, cl_indices, reading_ease = [], [], []
    for p in en_posts:
        text = strip_urls(p['text'])
        if len(text.split()) < 10:
            continue
        try:
            fk_grades.append(textstat.flesch_kincaid_grade(text))
            cl_indices.append(textstat.coleman_liau_index(text))
            reading_ease.append(textstat.flesch_reading_ease(text))
        except Exception:
            continue

    return {
        'available': True,
        'flesch_kincaid_grade': round(mean(fk_grades), 1) if fk_grades else 0,
        'coleman_liau_index': round(mean(cl_indices), 1) if cl_indices else 0,
        'flesch_reading_ease': round(mean(reading_ease), 1) if reading_ease else 0,
        'sample_size': len(fk_grades),
    }


def analyze_vocabulary(posts: list[dict], cfg: dict) -> dict:
    if not HAS_LEXRICH:
        return {'available': False}
    pl_enabled = cfg.get('polish', False)

    def _lang(p: dict) -> str:
        return p.get('_lang') or detect_language(p['text'], pl_enabled)

    en_texts = ' '.join(strip_urls(p['text']) for p in posts if _lang(p) == 'english')
    pl_texts = ' '.join(strip_urls(p['text']) for p in posts if _lang(p) == 'polish')

    results = {'available': True}
    pairs = [('english', en_texts)]
    if pl_enabled:
        pairs.append(('polish', pl_texts))

    for label, text in pairs:
        if len(text.split()) < 100:
            continue
        try:
            lr = LexicalRichness(text)
            results[label] = {
                'unique_words': lr.words,
                'ttr': round(lr.ttr, 4),
                'rttr': round(lr.rttr, 2),
                'mtld': round(lr.mtld(), 1) if lr.words > 50 else 0,
            }
        except Exception:
            continue
    return results


def analyze_temporal(posts: list[dict]) -> dict:
    hour_counts = Counter()
    dow_counts = Counter()
    dow_names = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
    for p in posts:
        if p['date']:
            hour_counts[p['date'].hour] += 1
            dow_counts[p['date'].weekday()] += 1
    return {
        'by_hour': dict(sorted(hour_counts.items())),
        'by_dow': {dow_names[k]: v for k, v in sorted(dow_counts.items())},
        'peak_hour': hour_counts.most_common(1)[0] if hour_counts else (0, 0),
        'peak_day': dow_names[dow_counts.most_common(1)[0][0]] if dow_counts else 'N/A',
    }


def analyze_hashtags(posts: list[dict]) -> Counter:
    counts = Counter()
    for p in posts:
        for tag in re.findall(r'#(\w+)', p['text']):
            counts[tag.lower()] += 1
    return counts


def analyze_mentions(posts: list[dict]) -> tuple[Counter, set[str]]:
    name_counts = Counter()
    all_names = set()
    patterns = [
        r"commented on (.+?)(?:'s|'s) (?:post|photo|video|link|status)",
        r"replied to (.+?)(?:'s|'s) comment",
        r"tagged (.+?) in",
    ]
    for p in posts:
        title = p['title']
        for pattern in patterns:
            for name in re.findall(pattern, title, re.IGNORECASE):
                name = name.strip()
                if name and len(name) > 2:
                    name_counts[name] += 1
                    all_names.add(name)
        for m in re.findall(r'@(\w+)', p['text']):
            name_counts[f"@{m}"] += 1
    return name_counts, all_names


def analyze_formatting(posts: list[dict]) -> dict:
    line_break_counts = []
    arrow_count = 0
    caps_words_total = 0
    multi_punct_count = 0
    single_line_posts = 0
    multi_line_posts = 0

    for p in posts:
        text = p['text']
        lines = text.split('\n')
        line_count = len([l for l in lines if l.strip()])
        line_break_counts.append(line_count)
        if line_count == 1:
            single_line_posts += 1
        else:
            multi_line_posts += 1
        arrow_count += text.count('→')
        caps_words_total += len(re.findall(r'\b[A-Z]{3,}\b', text))
        multi_punct_count += len(re.findall(r'[!?]{2,}', text))

    return {
        'avg_lines': round(mean(line_break_counts), 1) if line_break_counts else 0,
        'median_lines': round(median(line_break_counts), 1) if line_break_counts else 0,
        'single_line_pct': round(single_line_posts / max(len(posts), 1) * 100, 1),
        'multi_line_pct': round(multi_line_posts / max(len(posts), 1) * 100, 1),
        'arrow_usage': arrow_count,
        'caps_words_per_post': round(caps_words_total / max(len(posts), 1), 2),
        'multi_punct_per_post': round(multi_punct_count / max(len(posts), 1), 2),
    }


def analyze_by_source(posts: list[dict], cfg: dict) -> dict:
    pl_enabled = cfg.get('polish', False)
    source_data = defaultdict(list)
    for p in posts:
        source_data[p.get('source', 'unknown')].append(p)

    results = {}
    for source, items in source_data.items():
        word_counts = [len(p['text'].split()) for p in items]
        pl_count = sum(1 for p in items
                       if (p.get('_lang') or detect_language(p['text'], pl_enabled)) == 'polish')
        prof_pattern = r'\b(fuck|shit|damn|kurwa|pierdol|jebac)\w*\b' if pl_enabled \
            else r'\b(fuck|shit|damn)\w*\b'
        profanity_count = sum(1 for p in items
                              if re.search(prof_pattern, p['text'].lower()))
        emoji_count = sum(1 for p in items
                          if re.search(r'[\U0001F600-\U0001F64F\U0001F300-\U0001F5FF]', p['text']))
        results[source] = {
            'count': len(items),
            'avg_length': round(mean(word_counts), 1),
            'median_length': round(median(word_counts), 1),
            'polish_pct': round(pl_count / len(items) * 100, 1),
            'profanity_pct': round(profanity_count / len(items) * 100, 1),
            'emoji_pct': round(emoji_count / len(items) * 100, 1),
        }
    return results


# ═══════════════════════════════════════════════════════════════════════════════
# REPORT GENERATION
# ═══════════════════════════════════════════════════════════════════════════════

def _tag_languages(posts: list[dict], pl_enabled: bool) -> None:
    """Compute language once per post and cache as p['_lang']. Mutates posts in place."""
    for p in posts:
        if '_lang' not in p:
            p['_lang'] = detect_language(p['text'], pl_enabled)


def _run_analyses_parallel(posts: list[dict], cfg: dict, mentioned_names: set,
                            workers: int, log) -> dict:
    """Dispatch independent analyses in parallel. Returns dict keyed by analysis name."""
    pl_enabled = cfg.get('polish', False)
    en_posts = [p for p in posts if p.get('_lang') == 'english']

    # (key, fn, args) — must be top-level callables for ProcessPoolExecutor pickling
    jobs = [
        ('sentence_stats', analyze_sentence_patterns, (en_posts,)),
        ('recurring', extract_recurring_phrases, (posts, mentioned_names)),
        ('emoji_data', analyze_emoji_usage, (posts,)),
        ('profanity', analyze_profanity, (posts, cfg)),
        ('topics', analyze_topics, (posts, cfg)),
        ('topic_voice', analyze_topic_voice, (posts, cfg)),
        ('evolution', analyze_evolution, (posts, cfg)),
        ('longest', find_longest_posts, (posts, 20)),
        ('openers', analyze_opening_patterns, (posts,)),
        ('readability', analyze_readability, (posts, cfg)),
        ('vocabulary', analyze_vocabulary, (posts, cfg)),
        ('temporal', analyze_temporal, (posts,)),
        ('hashtags', analyze_hashtags, (posts,)),
        ('formatting', analyze_formatting, (posts,)),
        ('source_split', analyze_by_source, (posts, cfg)),
    ]
    results: dict = {}
    if workers <= 1:
        log(f"  Running {len(jobs)} analyses sequentially (workers=1)")
        for key, fn, args in jobs:
            results[key] = fn(*args)
        return results

    log(f"  Dispatching {len(jobs)} analyses across {workers} workers...")
    with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as ex:
        future_map = {ex.submit(fn, *args): key for key, fn, args in jobs}
        for fut in concurrent.futures.as_completed(future_map):
            key = future_map[fut]
            try:
                results[key] = fut.result()
            except Exception as e:
                log(f"  WARN: analysis '{key}' failed: {e}")
                results[key] = None
    return results


def generate_report(posts: list[dict], cfg: dict) -> str:
    name = cfg["name"]
    pl_enabled = cfg.get('polish', False)
    workers = cfg.get('workers', 1)
    quiet = cfg.get('quiet', False)

    def log(msg: str) -> None:
        if not quiet:
            print(msg)

    log("  Tagging languages...")
    _tag_languages(posts, pl_enabled)
    en_posts = [p for p in posts if p['_lang'] == 'english']
    pl_posts = [p for p in posts if p['_lang'] == 'polish']

    log("  Running mentions (sequential, feeds n-gram filter)...")
    mention_counts, mentioned_names = analyze_mentions(posts)

    results = _run_analyses_parallel(posts, cfg, mentioned_names, workers, log)
    sentence_stats = results['sentence_stats']
    recurring = results['recurring']
    emoji_data = results['emoji_data']
    profanity = results['profanity']
    topics = results['topics']
    topic_voice = results['topic_voice']
    evolution = results['evolution']
    longest = results['longest']
    openers = results['openers']
    readability = results['readability']
    vocabulary = results['vocabulary']
    temporal = results['temporal']
    hashtags = results['hashtags']
    formatting = results['formatting']
    source_split = results['source_split']

    word_counts = [len(p['text'].split()) for p in posts]
    post_count = sum(1 for p in posts if p.get('source') == 'post')
    comment_count = sum(1 for p in posts if p.get('source') == 'comment')

    lines = []
    lines.append(f"# Voice Analysis — {name}")
    lines.append(f"\n**Generated**: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lines.append(f"**Source**: {len(posts)} text entries ({post_count} posts + {comment_count} comments)")
    lines.append(f"**Date range**: {posts[0]['date'].strftime('%Y-%m-%d') if posts[0]['date'] else '?'} → {posts[-1]['date'].strftime('%Y-%m-%d') if posts[-1]['date'] else '?'}")
    lines.append(f"**Language detection**: {'fast-langdetect' if HAS_FASTLANG else 'heuristic fallback'} (polish={'on' if pl_enabled else 'off'})")

    lines.append("\n## Overview")
    lines.append(f"\n- **Total text entries**: {len(posts)} ({post_count} posts + {comment_count} comments)")
    lines.append(f"- **English**: {len(en_posts)} ({round(len(en_posts)/len(posts)*100, 1)}%)")
    if pl_enabled:
        lines.append(f"- **Polish**: {len(pl_posts)} ({round(len(pl_posts)/len(posts)*100, 1)}%)")
    lines.append(f"- **Avg length**: {round(mean(word_counts), 1)} words")
    lines.append(f"- **Median length**: {round(median(word_counts), 1)} words")
    lines.append(f"- **Longest entry**: {max(word_counts)} words")

    lines.append("\n## Posts vs Comments Behavior")
    lines.append("\n| Metric | Posts | Comments |")
    lines.append("|--------|-------|----------|")
    if 'post' in source_split and 'comment' in source_split:
        sp, sc = source_split['post'], source_split['comment']
        lines.append(f"| Count | {sp['count']} | {sc['count']} |")
        lines.append(f"| Avg length | {sp['avg_length']} words | {sc['avg_length']} words |")
        lines.append(f"| Median length | {sp['median_length']} words | {sc['median_length']} words |")
        if pl_enabled:
            lines.append(f"| Polish % | {sp['polish_pct']}% | {sc['polish_pct']}% |")
        lines.append(f"| Profanity % | {sp['profanity_pct']}% | {sc['profanity_pct']}% |")
        lines.append(f"| Emoji % | {sp['emoji_pct']}% | {sc['emoji_pct']}% |")

    if readability.get('available') and not readability.get('no_data'):
        lines.append("\n## Readability (English posts, 10+ words)")
        lines.append(f"\n- **Flesch-Kincaid Grade**: {readability['flesch_kincaid_grade']} (school grade level)")
        lines.append(f"- **Coleman-Liau Index**: {readability['coleman_liau_index']}")
        lines.append(f"- **Flesch Reading Ease**: {readability['flesch_reading_ease']} (higher = easier)")
        lines.append(f"- **Sample size**: {readability['sample_size']} posts")

    if vocabulary.get('available'):
        lines.append("\n## Vocabulary Richness")
        for lang_label in ['english', 'polish']:
            if lang_label in vocabulary:
                v = vocabulary[lang_label]
                lines.append(f"\n### {lang_label.title()}")
                lines.append(f"- **Total words analyzed**: {v['unique_words']}")
                lines.append(f"- **Type-Token Ratio (TTR)**: {v['ttr']} (higher = more diverse)")
                lines.append(f"- **Root TTR**: {v['rttr']}")
                if v.get('mtld'):
                    lines.append(f"- **MTLD**: {v['mtld']} (lexical diversity; higher = richer)")

    lines.append("\n## Posting Rhythm")
    lines.append(f"\n**Peak hour**: {temporal['peak_hour'][0]}:00 ({temporal['peak_hour'][1]} posts)")
    lines.append(f"**Peak day**: {temporal['peak_day']}")
    lines.append("\n### By Hour")
    lines.append("```")
    max_hour_count = max(temporal['by_hour'].values()) if temporal['by_hour'] else 1
    for hour in range(24):
        count = temporal['by_hour'].get(hour, 0)
        bar = '█' * int(count / max_hour_count * 40) if max_hour_count else ''
        lines.append(f"{hour:02d}:00  {bar} {count}")
    lines.append("```")
    lines.append("\n### By Day of Week")
    lines.append("```")
    max_dow_count = max(temporal['by_dow'].values()) if temporal['by_dow'] else 1
    for day, count in temporal['by_dow'].items():
        bar = '█' * int(count / max_dow_count * 40) if max_dow_count else ''
        lines.append(f"{day}  {bar} {count}")
    lines.append("```")

    lines.append("\n## Formatting Habits")
    lines.append(f"\n- **Single-line posts**: {formatting['single_line_pct']}%")
    lines.append(f"- **Multi-line posts**: {formatting['multi_line_pct']}%")
    lines.append(f"- **Avg lines per post**: {formatting['avg_lines']}")
    lines.append(f"- **Arrow (→) usage**: {formatting['arrow_usage']} total")
    lines.append(f"- **ALL CAPS words per post**: {formatting['caps_words_per_post']}")
    lines.append(f"- **Multiple punctuation (!! / ??) per post**: {formatting['multi_punct_per_post']}")

    lines.append("\n## Language Evolution by Year")
    if pl_enabled:
        lines.append("\n| Year | Posts | EN | PL | Avg Words | Med Words |")
        lines.append("|------|-------|-----|-----|-----------|-----------|")
        for year in sorted(evolution.keys()):
            e = evolution[year]
            lines.append(f"| {year} | {e['total_posts']} | {e['english']} | {e['polish']} | {e['avg_length']} | {e['median_length']} |")
    else:
        lines.append("\n| Year | Posts | Avg Words | Med Words |")
        lines.append("|------|-------|-----------|-----------|")
        for year in sorted(evolution.keys()):
            e = evolution[year]
            lines.append(f"| {year} | {e['total_posts']} | {e['avg_length']} | {e['median_length']} |")

    lines.append("\n## Sentence Patterns (English)")
    lines.append(f"\n- **Avg sentence length**: {sentence_stats['avg_sentence_length']} words")
    lines.append(f"- **Median sentence length**: {sentence_stats['median_sentence_length']} words")
    lines.append(f"- **Exclamation marks per post**: {sentence_stats['exclamation_rate']}")
    lines.append(f"- **Question marks per post**: {sentence_stats['question_rate']}")
    lines.append(f"- **Ellipsis (...) per post**: {sentence_stats['ellipsis_rate']}")
    lines.append(f"- **Sentences starting with 'I'**: {sentence_stats['first_person_rate']}%")

    lines.append("\n## How Posts Open")
    lines.append("")
    for opener, count in openers.most_common():
        pct = round(count / len(posts) * 100, 1)
        lines.append(f"- **{opener}**: {count} ({pct}%)")

    lines.append("\n## Topic Distribution")
    lines.append("")
    for topic, count in topics['topic_distribution']:
        pct = round(count / len(posts) * 100, 1)
        lines.append(f"- **{topic}**: {count} ({pct}%)")

    if topic_voice:
        lines.append("\n## Topic-Specific Voice")
        header = "\n| Topic | Count | Avg Len | Med Len | Profanity % | Emoji % |"
        sep = "|-------|-------|---------|---------|-------------|---------|"
        if pl_enabled:
            header = header[:-1] + " Polish % |"
            sep = sep[:-1] + "----------|"
        lines.append(header)
        lines.append(sep)
        for topic in sorted(topic_voice.keys(), key=lambda t: topic_voice[t]['count'], reverse=True):
            tv = topic_voice[topic]
            row = f"| {topic} | {tv['count']} | {tv['avg_length']} | {tv['median_length']} | {tv['profanity_pct']}% | {tv['emoji_pct']}% |"
            if pl_enabled:
                row = row[:-1] + f" {tv['polish_pct']}% |"
            lines.append(row)

    top_hashtags = hashtags.most_common(30)
    if top_hashtags:
        lines.append("\n## Hashtags (top 30)")
        lines.append("")
        for tag, count in top_hashtags:
            lines.append(f"- #{tag} — {count}x")

    top_mentions = mention_counts.most_common(20)
    if top_mentions:
        lines.append("\n## Social Graph (top 20 mentioned)")
        lines.append("")
        for nm, count in top_mentions:
            lines.append(f"- **{nm}** — {count}x")

    lines.append("\n## Recurring Phrases (top 40, names filtered)")
    lines.append("")
    for phrase, count in recurring[:40]:
        lines.append(f"- \"{phrase}\" — {count}x")

    lines.append("\n## Emoji & Emoticon Usage")
    lines.append(f"\n- **Posts with emoji**: {emoji_data['emoji_rate']}%")
    if emoji_data['top_emojis']:
        lines.append("- **Top emojis**: " + ", ".join(f"{e} ({c}x)" for e, c in emoji_data['top_emojis'][:10]))
    if emoji_data['top_emoticons']:
        lines.append("- **Top emoticons**: " + ", ".join(f"`{e}` ({c}x)" for e, c in emoji_data['top_emoticons']))

    lines.append("\n## Profanity Patterns")
    lines.append(f"\n- **Posts with profanity**: {profanity['profanity_rate']}%")
    if profanity['en_profanity']:
        lines.append("- **English**: " + ", ".join(f"{w} ({c}x)" for w, c in profanity['en_profanity']))
    if pl_enabled and profanity['pl_profanity']:
        lines.append("- **Polish**: " + ", ".join(f"{w} ({c}x)" for w, c in profanity['pl_profanity']))

    lines.append("\n## Top 20 Longest Original Posts (Voice Samples)")
    lines.append("\nReshares and product listings filtered out.")
    for i, p in enumerate(longest, 1):
        date_str = p['date'].strftime('%Y-%m-%d') if p['date'] else 'unknown'
        lang = detect_language(p['text'], pl_enabled)
        word_count = len(p['text'].split())
        lines.append(f"\n### Post {i} — {date_str} ({lang}, {word_count} words)")
        lines.append(f"```\n{p['text']}\n```")

    lines.append("\n## AI Slop Check")
    lines.append("\nChecking if any corporate/AI phrases appear naturally in your writing:")
    found_slop = False
    for phrase in cfg["ai_slop_phrases"]:
        count = sum(1 for p in posts if phrase.lower() in p['text'].lower())
        if count:
            lines.append(f"- \"{phrase}\": found {count}x")
            found_slop = True
    if not found_slop:
        lines.append("- None found. You naturally avoid AI slop — confirmed by data.")

    return '\n'.join(lines)


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════════════

def main(argv: Optional[list] = None) -> int:
    args = parse_args(argv)
    cfg = build_cfg(args)
    quiet = cfg["quiet"]

    def log(msg: str) -> None:
        if not quiet:
            print(msg)

    log(f"Loading Facebook posts from {cfg['archive_path']}...")
    posts = load_posts(cfg)
    log(f"  {len(posts)} text posts (>= {cfg['min_post_length']} chars)")

    if cfg["include_comments"]:
        log("Loading Facebook comments...")
        comments = load_comments(cfg)
        log(f"  {len(comments)} text comments")
    else:
        comments = []
        log("Skipping comments (--no-comments)")

    all_entries = sorted(posts + comments, key=lambda p: p['timestamp'])

    if not all_entries:
        print(f"ERROR: No data found at {cfg['archive_path']} "
              f"(pattern: {cfg['archive_pattern']}).", file=sys.stderr)
        print("Hint: --archive should point to the dir containing 'facebook-*' subdirs,",
              file=sys.stderr)
        print("or directly at an unzipped archive (with 'your_facebook_activity/' inside).",
              file=sys.stderr)
        return 1

    log("Filtering reshares (FB-tagged)...")
    all_entries, reshare_removed = filter_reshares(all_entries)
    log(f"  Removed {reshare_removed} reshares")

    log("Filtering copypasta (body-based: author signatures, copypasta markers)...")
    all_entries, copypasta_removed = filter_copypasta(all_entries)
    log(f"  Removed {copypasta_removed} copypasta posts")

    log("Filtering product listings...")
    all_entries, listing_removed = filter_product_listings(all_entries)
    log(f"  Removed {listing_removed} product listings")

    log("Deduplicating posts (prefix hash)...")
    all_entries, dup_removed = dedupe_posts(all_entries)
    log(f"  Removed {dup_removed} duplicates")

    log(f"\nTotal after filtering: {len(all_entries)} entries")
    log(f"Date range: {all_entries[0]['date']} → {all_entries[-1]['date']}")
    log(f"\nTools: textstat={'yes' if HAS_TEXTSTAT else 'NO'}, "
        f"lexicalrichness={'yes' if HAS_LEXRICH else 'NO'}, "
        f"fast-langdetect={'yes' if HAS_FASTLANG else 'NO'}")

    log("\nAnalyzing voice patterns...")
    report = generate_report(all_entries, cfg)

    cfg["output_dir"].mkdir(parents=True, exist_ok=True)
    output_file = cfg["output_dir"] / "voice-analysis.md"
    output_file.write_text(report)
    log(f"\nReport written to: {output_file}")
    log(f"Report size: {len(report)} chars")
    return 0


if __name__ == '__main__':
    sys.exit(main())
