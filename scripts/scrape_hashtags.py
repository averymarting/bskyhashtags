#!/usr/bin/env python3
"""
Bluesky Hashtag Set Scraper
Outputs CSV + XLSX with hashtag sets written inline as:
#python #ai #programming
"""

import os
import re
import time
from collections import defaultdict

import pandas as pd
from atproto import Client

# ---------- Config from environment ----------
HANDLE = os.environ.get("BSKY_HANDLE", "").strip().lstrip("@")
PASSWORD = os.environ.get("BSKY_APP_PASSWORD", "").strip()
SEED_RAW = os.environ.get("SEED_HASHTAGS", "")
TARGET_SETS = int(os.environ.get("TARGET_SETS", "10") or "10")
MIN_LIKES = int(os.environ.get("MIN_LIKES", "2") or "2")
MAX_POSTS_PER_SEED = int(os.environ.get("MAX_POSTS_PER_SEED", "50") or "50")
SORT = os.environ.get("SORT", "latest") or "latest"

HASHTAG_RE = re.compile(r"#(\w+)", re.UNICODE)


def extract_hashtags(text: str) -> set[str]:
    """Return lower-cased hashtags found in text (without #)."""
    return {m.group(1).lower() for m in HASHTAG_RE.finditer(text or "")}


def login() -> Client:
    if not HANDLE or not PASSWORD:
        raise SystemExit(
            "BSKY_HANDLE or BSKY_APP_PASSWORD is empty.\n"
            "Add them under Settings -> Secrets and variables -> Actions -> "
            "Repository secrets (names must match exactly)."
        )

    client = Client()
    try:
        client.login(HANDLE, PASSWORD)
    except Exception as e:
        raise SystemExit(
            f"Login failed for handle '{HANDLE}' (password length {len(PASSWORD)}): {e}\n"
            "Check: handle has no '@' (e.g. name.bsky.social), and the password is an "
            "App Password (xxxx-xxxx-xxxx-xxxx, 19 chars), not your main password.\n"
            "Bluesky allows only ~10 failed logins per 24h, so don't re-run repeatedly."
        )
    print(f"Logged in as {HANDLE}")
    return client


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

    client = login()

    # unique frozensets of hashtags that co-occurred
    collected_sets: set[frozenset[str]] = set()
    rows = []
    posts_examined = 0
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
                "q": f"#{seed}",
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

                text = getattr(post_view.record, "text", "") if post_view.record else ""
                tags = extract_hashtags(text)

                if not tags:
                    continue

                # ensure the seed is present
                tags.add(seed)

                tag_set = frozenset(tags)
                if tag_set in collected_sets:
                    continue
                collected_sets.add(tag_set)

                # format exactly as requested: #python #ai #programming
                inline = " ".join(f"#{t}" for t in sorted(tags))

                rows.append({
                    "set_number": len(collected_sets),
                    "hashtags": inline,
                    "count": len(tags),
                    "likes": like_count,
                    "seed": f"#{seed}",
                })

                for t in tags:
                    hashtag_freq[t] += 1

                print(f"  + set {len(collected_sets)}/{TARGET_SETS}: {inline}  [likes={like_count}]")

                if len(collected_sets) >= TARGET_SETS:
                    break

            fetched_for_seed += len(resp.posts)
            cursor = resp.cursor
            if not cursor:
                break

            time.sleep(0.8)

        print(f"  Finished #{seed}: examined {fetched_for_seed} posts")

    # ---------- Create DataFrame ----------
    columns = ["set_number", "hashtags", "count", "likes", "seed"]
    df = pd.DataFrame(rows, columns=columns)

    # CSV
    df.to_csv("hashtag_sets.csv", index=False, encoding="utf-8-sig")

    # XLSX with a frequency sheet
    freq_df = pd.DataFrame(
        [
            {"hashtag": f"#{k}", "frequency": v}
            for k, v in sorted(hashtag_freq.items(), key=lambda x: -x[1])
        ],
        columns=["hashtag", "frequency"],
    )
    with pd.ExcelWriter("hashtag_sets.xlsx", engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Hashtag Sets", index=False)
        freq_df.to_excel(writer, sheet_name="Hashtag Frequency", index=False)

    # Summary text
    summary_lines = [
        f"Collected {len(collected_sets)} unique hashtag sets",
        f"Posts examined : {posts_examined}",
        f"Sets kept      : {len(rows)}",
        "",
        "Top hashtags by frequency:",
    ]
    for tag, cnt in sorted(hashtag_freq.items(), key=lambda x: -x[1])[:25]:
        summary_lines.append(f"  #{tag}: {cnt}")

    summary = "\n".join(summary_lines)
    with open("summary.txt", "w", encoding="utf-8") as f:
        f.write(summary)

    print("\n" + "=" * 50)
    print(summary)
    print("\nFiles created:")
    print("  - hashtag_sets.csv")
    print("  - hashtag_sets.xlsx  (two sheets)")
    print("  - summary.txt")


if __name__ == "__main__":
    main()
