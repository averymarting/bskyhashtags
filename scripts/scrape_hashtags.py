#!/usr/bin/env python3
"""
Bluesky Hashtag Set Scraper
Collects unique co-occurring hashtag sets from posts matching seed hashtags.
"""

import os
import re
import json
import time
from collections import defaultdict
from atproto import Client

# ---------- Config from environment ----------
HANDLE = os.environ["BSKY_HANDLE"]
PASSWORD = os.environ["BSKY_APP_PASSWORD"]
SEED_RAW = os.environ["SEED_HASHTAGS"]
TARGET_SETS = int(os.environ.get("TARGET_SETS", "10"))
MIN_LIKES = int(os.environ.get("MIN_LIKES", "2"))
MAX_POSTS_PER_SEED = int(os.environ.get("MAX_POSTS_PER_SEED", "50"))
SORT = os.environ.get("SORT", "latest")  # latest | top

HASHTAG_RE = re.compile(r"#(\w+)", re.UNICODE)

def extract_hashtags(text: str) -> set[str]:
    """Return lower-cased hashtags found in text (without #)."""
    return {m.group(1).lower() for m in HASHTAG_RE.finditer(text or "")}

def main():
    seeds = [s.strip().lstrip("#").lower() for s in SEED_RAW.split(",") if s.strip()]
    if not seeds:
        raise SystemExit("No seed hashtags provided")

    print(f"Seeds          : {seeds}")
    print(f"Target sets    : {TARGET_SETS}")
    print(f"Min likes      : {MIN_LIKES}")
    print(f"Max posts/seed : {MAX_POSTS_PER_SEED}")
    print(f"Sort           : {SORT}")
    print("-" * 50)

    client = Client()
    client.login(HANDLE, PASSWORD)
    print(f"Logged in as {HANDLE}")

    # unique frozensets of hashtags that co-occurred
    collected_sets: set[frozenset[str]] = set()
    # extra stats
    posts_examined = 0
    posts_kept = 0
    hashtag_freq = defaultdict(int)

    for seed in seeds:
        if len(collected_sets) >= TARGET_SETS:
            break

        print(f"\n=== Fetching posts for #{seed} ===")
        cursor = None
        fetched_for_seed = 0

        while fetched_for_seed < MAX_POSTS_PER_SEED and len(collected_sets) < TARGET_SETS:
            limit = min(100, MAX_POSTS_PER_SEED - fetched_for_seed)

            params = {
                "q": f"#{seed}",          # search by hashtag text
                "limit": limit,
                "sort": SORT,
            }
            if cursor:
                params["cursor"] = cursor

            try:
                resp = client.app.bsky.feed.search_posts(params)
            except Exception as e:
                print(f"  API error: {e}")
                break

            if not resp.posts:
                print("  No more posts")
                break

            for post_view in resp.posts:
                posts_examined += 1
                like_count = post_view.like_count or 0

                if like_count < MIN_LIKES:
                    continue

                text = post_view.record.text if post_view.record else ""
                tags = extract_hashtags(text)

                if len(tags) < 1:
                    continue

                # keep only sets that actually contain the seed (optional safety)
                if seed not in tags:
                    tags.add(seed)

                tag_set = frozenset(tags)
                if tag_set not in collected_sets:
                    collected_sets.add(tag_set)
                    posts_kept += 1
                    for t in tags:
                        hashtag_freq[t] += 1

                    print(f"  + set ({len(collected_sets)}/{TARGET_SETS}): {' '.join('#'+t for t in sorted(tags))}  [likes={like_count}]")

                    if len(collected_sets) >= TARGET_SETS:
                        break

            fetched_for_seed += len(resp.posts)
            cursor = resp.cursor
            if not cursor:
                break

            time.sleep(0.8)  # polite rate-limit

        print(f"  Finished #{seed}: examined {fetched_for_seed} posts")

    # ---------- Output ----------
    result = {
        "meta": {
            "seeds": seeds,
            "target_sets": TARGET_SETS,
            "min_likes": MIN_LIKES,
            "max_posts_per_seed": MAX_POSTS_PER_SEED,
            "sort": SORT,
            "posts_examined": posts_examined,
            "posts_kept": posts_kept,
            "sets_collected": len(collected_sets),
        },
        "hashtag_sets": [sorted(list(s)) for s in collected_sets],
        "hashtag_frequency": dict(sorted(hashtag_freq.items(), key=lambda x: -x[1])),
    }

    with open("hashtag_sets.json", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    summary_lines = [
        f"Collected {len(collected_sets)} unique hashtag sets",
        f"Posts examined : {posts_examined}",
        f"Posts kept     : {posts_kept}",
        "",
        "Top hashtags by frequency:",
    ]
    for tag, cnt in list(hashtag_freq.items())[:20]:
        summary_lines.append(f"  #{tag}: {cnt}")

    summary = "\n".join(summary_lines)
    with open("summary.txt", "w", encoding="utf-8") as f:
        f.write(summary)

    print("\n" + "=" * 50)
    print(summary)
    print("\nResults saved to hashtag_sets.json and summary.txt")

if __name__ == "__main__":
    main()
