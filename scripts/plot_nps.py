#!/usr/bin/env python3
"""Graph average NPS per engine as a function of game ply.

Usage:
    plot_nps.py --event 526                 # exact event id, i.e. pgn/526
    plot_nps.py --event 'Semifinals'        # regex on event name, like audit.py
    plot_nps.py --event path/to/pgn_dir     # or any directory / single pgn file

PGNs are the ones audit.py --pgn downloads into pgn/<event id>/ (looked up in
./pgn and in pgn/ next to this script). One png is written per matching event.

Plies are bucketed (10 at a time by default; everything above ply 250 is
folded into a single '251+' bucket, see --max-ply). Lines show the mean NPS of each
engine in each bucket; grey bars show the sample size (number of games that
reached the bucket) on a secondary axis, so thin tail buckets are obviously
outliers.
"""

import argparse
import glob
import itertools
import os
import re
import sys
from collections import defaultdict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.style.use("dark_background")

# Hard-coded engine colours.
ENGINE_COLORS = {
    "torch": "#ff8c1a",  # orange
    "stockfish": "#4aa3ff",  # blue
}

# Everyone else cycles through these, which deliberately avoid orange and blue
# so the hard-coded engines always stand out.
OTHER_COLORS = [
    "#7be06a",  # green
    "#d28cff",  # purple
    "#ff5c7a",  # red/pink
    "#f2e55c",  # yellow
    "#4de0c4",  # aqua
    "#e6e6e6",  # white
    "#b5a642",  # olive
    "#ff9ecb",  # light pink
    "#ff4fd8",  # magenta
    "#b8ff3d",  # lime
    "#8c8c8c",  # grey
    "#c8a97e",  # tan
]

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

TAG_RE = re.compile(r'^\[(\w+) "(.*)"\]\s*$', re.M)
COMMENT_RE = re.compile(r"\{([^}]*)\}")
NPS_RE = re.compile(r"\bnps=(\d+)")


def first_event_name(files):
    """Event tag of the first game in the first pgn that has one."""
    for f in files:
        with open(f, errors="replace") as fh:
            m = re.search(r'^\[Event "(.*)"\]', fh.read(4096), re.M)
        if m:
            return m.group(1)
    return ""


def find_events(arg):
    """Return [(event_id, event_name, files)] for --event.

    Like audit.py, --event is a regex matched against the event name. It also
    accepts an exact event id (pgn/<id>), a directory, or a single pgn file.
    PGN dirs are looked up in ./pgn and in pgn/ next to this script.
    """
    if os.path.isfile(arg):
        return [(os.path.basename(arg), first_event_name([arg]), [arg])]
    if os.path.isdir(arg):
        files = sorted(glob.glob(os.path.join(arg, "*.pgn")))
        if files:
            return [(os.path.basename(os.path.normpath(arg)), first_event_name(files), files)]

    try:
        pattern = re.compile(arg)
    except re.error as e:
        sys.exit(f"error: invalid --event regex: {e}")

    roots = []
    for r in (os.path.join(os.getcwd(), "pgn"), os.path.join(SCRIPT_DIR, "pgn")):
        r = os.path.realpath(r)
        if os.path.isdir(r) and r not in roots:
            roots.append(r)

    found, seen = [], set()
    for root in roots:
        for d in sorted(os.listdir(root)):
            path = os.path.join(root, d)
            files = sorted(glob.glob(os.path.join(path, "*.pgn")))
            if not files or d in seen:
                continue
            name = first_event_name(files)
            if d == arg or pattern.search(name):
                seen.add(d)
                found.append((d, name, files))

    if not found:
        searched = ", ".join(roots) or "(no pgn directories found)"
        sys.exit(f"error: no PGNs found for event '{arg}' (searched {searched})")
    found.sort(key=lambda x: (int(x[0]) if x[0].isdigit() else 0, x[0]))
    return found


def split_games(text):
    """Split a pgn blob into (tags, movetext) pairs."""
    games = []
    # A game starts at the first tag line following non-tag content (or at BOF).
    chunks = re.split(r"(?m)^(?=\[Event )", text)
    for chunk in chunks:
        if not chunk.strip():
            continue
        tags = dict(TAG_RE.findall(chunk))
        movetext = TAG_RE.sub("", chunk)
        games.append((tags, movetext))
    return games


def collect(files, bucket, max_ply):
    """Return (samples, games_in_bucket, event_names).

    samples[engine][bucket_idx] -> list of NPS values
    games_in_bucket[bucket_idx] -> number of games that reached the bucket

    Every ply above max_ply is folded into one final overflow bucket.
    """
    overflow = max_ply // bucket
    samples = defaultdict(lambda: defaultdict(list))
    games_in_bucket = defaultdict(int)
    events = set()
    mismatches = 0
    total_games = 0

    for f in files:
        with open(f, errors="replace") as fh:
            text = fh.read()
        for tags, movetext in split_games(text):
            if "White" not in tags or "Black" not in tags:
                continue
            total_games += 1
            events.add(tags.get("Event", "?"))
            comments = COMMENT_RE.findall(movetext)

            # Every ply (book moves included) carries one comment; the last
            # one may be a result adjudication but is still attached to a move.
            plycount = tags.get("PlyCount")
            if plycount and int(plycount) != len(comments):
                mismatches += 1

            for i, c in enumerate(comments):
                ply = i + 1
                m = NPS_RE.search(c)
                if not m:
                    continue  # book move or otherwise no engine data
                engine = tags["White"] if ply % 2 == 1 else tags["Black"]
                samples[engine][min((ply - 1) // bucket, overflow)].append(int(m.group(1)))

            if comments:
                for b in range(min((len(comments) - 1) // bucket, overflow) + 1):
                    games_in_bucket[b] += 1

    if mismatches:
        print(
            f"warning: {mismatches}/{total_games} games had a comment count "
            "different from PlyCount; ply attribution may be off for those",
            file=sys.stderr,
        )
    return samples, games_in_bucket, events, total_games


def plot_event(event_id, files, out, args):
    samples, games_in_bucket, events, total_games = collect(files, args.bucket, args.max_ply)
    if not samples:
        print(f"skipping {event_id}: no NPS data found", file=sys.stderr)
        return

    nb = max(games_in_bucket) + 1
    xs = list(range(nb))
    overflow = args.max_ply // args.bucket
    labels = [
        f"{args.max_ply + 1}+" if b == overflow else f"{b * args.bucket + 1}-{(b + 1) * args.bucket}"
        for b in xs
    ]

    # Order engines by overall mean NPS so the legend reads top to bottom.
    def overall(e):
        vals = [v for lst in samples[e].values() for v in lst]
        return sum(vals) / len(vals)

    engines = sorted(samples, key=overall, reverse=True)

    fig, ax = plt.subplots(figsize=(max(8, nb * 0.36), 6))
    ax_n = ax.twinx()

    # Sample-size bars sit behind the lines.
    ax_n.bar(xs, [games_in_bucket[b] for b in xs], width=0.96, color="#3a3d42", alpha=0.8, zorder=0)
    ax_n.set_ylabel("Sample size (games reaching bucket)", color="#8a8d92")
    ax_n.tick_params(axis="y", colors="#8a8d92")
    ax.set_zorder(ax_n.get_zorder() + 1)
    ax.patch.set_visible(False)

    colors, others = {}, itertools.cycle(OTHER_COLORS)
    for eng in engines:
        colors[eng] = ENGINE_COLORS.get(eng.lower()) or next(others)

    for eng in engines:
        bx = [b for b in xs if samples[eng].get(b)]
        by = [sum(samples[eng][b]) / len(samples[eng][b]) / 1e6 for b in bx]
        ax.plot(bx, by, marker="o", markersize=3.5, linewidth=1.6, color=colors[eng], label=eng)

    ax.set_xticks(xs)
    ax.set_xticklabels(labels, rotation=60, ha="right", fontsize=8)
    ax.set_xlabel(f"Game ply ({args.bucket}-ply buckets)")
    ax.set_ylabel("Average NPS (millions)")
    ax.grid(True, alpha=0.2)
    ax.set_xlim(-0.6, nb - 0.4)
    ax.set_ylim(bottom=0)

    title_event = ", ".join(sorted(events))
    ax.set_title(f"Average NPS by game ply - {title_event} ({total_games} games)")
    legend = ax.legend(loc="upper left", bbox_to_anchor=(1.13, 1), fontsize=8, frameon=False)
    for text, eng in zip(legend.get_texts(), engines):
        text.set_color(colors[eng])

    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"wrote {out} ({total_games} games, {len(engines)} engines, {nb} buckets)")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-e", "--event", required=True, help="regex matched against event name (as audit.py), or an event id / pgn dir / pgn file")
    ap.add_argument("-o", "--output", help="output png (default: nps_<event id>.png; only valid if one event matches)")
    ap.add_argument("-b", "--bucket", type=int, default=10, help="plies per bucket (default 10)")
    ap.add_argument("-m", "--max-ply", type=int, default=250, help="fold all plies above this into one final bucket (default 250)")
    args = ap.parse_args()
    if args.max_ply % args.bucket:
        sys.exit("error: --max-ply must be a multiple of --bucket")

    matches = find_events(args.event)
    print("Matching events:")
    for event_id, name, files in matches:
        print(f"{event_id}: {name} ({len(files)} pgns)")
    if args.output and len(matches) > 1:
        sys.exit("error: -o/--output can only be used when exactly one event matches")

    for event_id, name, files in matches:
        out = args.output or f"nps_{event_id.replace('.pgn', '')}.png"
        plot_event(event_id, files, out, args)


if __name__ == "__main__":
    main()
