#!/usr/bin/env python3

# Filter an opening book by engine evaluation.
#
#   filter_book.py --engine wrappers/reckless.sh books/UHO_CCC_95_105.pgn
#
# Writes <book>.filtered in the same format as the book, containing only the
# entries whose position was searched to the last depth of LEVELS without
# leaving any level's bounds, and landed inside FILTER_BOUNDS. Entries are
# copied verbatim, and are written as workers finish them, so order is not the
# book's order.
#
# The book may be a PGN (each game's final position is used) or a text file
# with one FEN/EPD per line.

import argparse
import io
import os
import re
import subprocess
import sys
import threading
import time

import chess
import chess.pgn

HASH_MB    = 128
MATE_SCORE = 32000

# Search hierarchy: (depth, (low, high) in cp). A single search runs to the last
# depth, and is stopped as soon as the absolute value of the score reported at
# a level's depth falls outside that level's bounds. The last level has no
# bounds, as there is nothing to proceed to. A search is also stopped after
# --timeout seconds, in which case the position only passes if it had already
# reached the last depth.
LEVELS = [
    (10, (40, 160)),
    (15, (60, 140)),
    (20, (80, 120)),
    (25, (90, 110)),
    (30, None),
]

FINAL_DEPTH = LEVELS[-1][0]
BOUNDS      = dict(LEVELS)

# Positions that reach the last depth with a score inside these bounds are the
# ones kept in the .filtered file, and are what the stats count.
FILTER_BOUNDS = (95, 105)

INFO_PATTERN = re.compile(r'^info .*?\bdepth (\d+) .*?\bscore (cp|mate) (-?\d+)( lowerbound| upperbound)?')

def parse_info(line):
    # Returns (depth, absolute score), for exact scores only
    match = INFO_PATTERN.match(line)
    if not match:
        return None

    depth, kind, value, bound = match.groups()
    if bound:
        return None

    return int(depth), MATE_SCORE if kind == 'mate' else abs(int(value))

class Engine:
    def __init__(self, command, hash_mb, timeout):
        self.timeout = timeout
        self.lock    = threading.Lock()
        self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, bufsize=1)
        self.send('uci')
        self.wait_for('uciok')
        self.send(f'setoption name Hash value {hash_mb}')
        self.ready()

    def send(self, line):
        with self.lock:
            self.proc.stdin.write(line + '\n')
            self.proc.stdin.flush()

    def lines(self):
        for line in self.proc.stdout:
            yield line
        raise RuntimeError('engine terminated unexpectedly')

    def wait_for(self, prefix):
        for line in self.lines():
            if line.startswith(prefix):
                return

    def ready(self):
        self.send('isready')
        self.wait_for('readyok')

    def analyse(self, fen):
        # Returns (depth, score, timed out) of the latest exact score we looked
        # at. The search is stopped early if the score falls outside the bounds
        # of its depth, or if it runs for longer than the timeout
        self.send('ucinewgame')
        self.ready()
        self.send(f'position fen {fen}')

        timed_out = threading.Event()
        timer     = threading.Timer(self.timeout, lambda: (timed_out.set(), self.send('stop')))
        timer.start()

        try:
            self.send(f'go depth {FINAL_DEPTH}')
            latest  = (0, 0)
            stopped = False

            for line in self.lines():
                if line.startswith('bestmove'):
                    break

                info = parse_info(line)
                if stopped or info is None:
                    continue

                latest       = info
                depth, score = info
                bounds       = BOUNDS.get(depth)

                if bounds and not bounds[0] <= score <= bounds[1]:
                    self.send('stop')
                    stopped = True
        finally:
            timer.cancel()

        return *latest, timed_out.is_set()

    def close(self):
        try:
            self.send('quit')
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()

def split_pgn(text):
    # Yields the verbatim text of each game, ending in a single blank line. A
    # game ends where the next header begins after some movetext has been seen
    game, has_moves = [], False

    for line in text.splitlines():
        if line.startswith('[') and has_moves:
            yield '\n'.join(game).strip('\n') + '\n\n'
            game, has_moves = [], False

        game.append(line)
        has_moves = has_moves or bool(line.strip() and not line.startswith('['))

    if has_moves:
        yield '\n'.join(game).strip('\n') + '\n\n'

def load_entries(path):
    # Returns a list of (fen, verbatim text) per book entry
    with open(path, 'r', errors='replace') as f:
        text = f.read()

    if text.lstrip().startswith('['):
        games = split_pgn(text)
        return [(chess.pgn.read_game(io.StringIO(game)).end().board().fen(), game)
                for game in games]

    # EPD has 4 fields, a FEN has 6; python-chess accepts both
    lines = [line for line in text.splitlines() if line.strip()]
    return [(chess.Board(line.split(';')[0].strip()).fen(), line + '\n') for line in lines]

class Results:
    # Shared by all workers: counts every entry, and writes the passing ones
    def __init__(self, total, out):
        self.total = total
        self.out   = out
        self.lock  = threading.Lock()
        self.start = time.time()
        self.done  = self.final = self.passed = self.timeouts = 0

    def record(self, entry, depth, score, timed_out):
        with self.lock:
            self.done     += 1
            self.timeouts += timed_out
            if depth != FINAL_DEPTH:
                return

            self.final += 1
            if FILTER_BOUNDS[0] <= score <= FILTER_BOUNDS[1]:
                self.passed += 1
                self.out.write(entry)
                self.out.flush()

    def report(self):
        with self.lock:
            elapsed = max(time.time() - self.start, 1e-9)
            rate    = self.done / elapsed
            eta     = (self.total - self.done) / rate / 3600 if self.done else float('inf')
            done    = max(self.done, 1)
            depth   = FINAL_DEPTH
            low, high = (bound / 100 for bound in FILTER_BOUNDS)

            return (f'[{elapsed:7.0f}s] {self.done}/{self.total} '
                    f'({rate:.2f} pos/s, {rate * 60:.0f}/min, ETA {eta:.1f}h) | '
                    f'reached d{depth}: {100 * self.final / done:.1f}% | '
                    f'd{depth} and {low:.2f}..{high:.2f}: {100 * self.passed / done:.1f}% | '
                    f'timeouts: {100 * self.timeouts / done:.1f}%')

def worker(command, hash_mb, timeout, entries, results, stop):
    engine = Engine(command, hash_mb, timeout)
    try:
        for fen, entry in entries:
            if stop.is_set():
                break
            results.record(entry, *engine.analyse(fen))
    except Exception as error:
        print(f'worker failed: {error}', file=sys.stderr)
        stop.set()
    finally:
        engine.close()

def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('book', help='PGN, or file of FEN/EPD lines')
    parser.add_argument('--engine', required=True,
                        help='UCI engine command, e.g. wrappers/reckless.sh')
    parser.add_argument('--threads', type=int, default=max(1, (os.cpu_count() or 2) - 1),
                        help='worker count (default: nproc-1)')
    parser.add_argument('--hash', type=int, default=HASH_MB,
                        help=f'hash in MB (default: {HASH_MB})')
    parser.add_argument('--timeout', type=float, default=120.0,
                        help='max seconds per position before its search is stopped')
    parser.add_argument('--stats-interval', type=float, default=10.0,
                        help='seconds between stats lines')
    args = parser.parse_args()

    entries   = load_entries(args.book)
    total     = len(entries)
    if not total:
        sys.exit('no positions found in book')

    threads   = max(1, min(args.threads, total))
    chunk     = -(-total // threads)
    print(f'{total} positions, {threads} workers, hash {args.hash}MB')

    filtered_path = args.book + '.filtered'
    stop          = threading.Event()

    with open(filtered_path, 'w') as out:
        results = Results(total, out)
        workers = [threading.Thread(target=worker, daemon=True,
                                    args=(args.engine.split(), args.hash, args.timeout,
                                          entries[i:i + chunk], results, stop))
                   for i in range(0, total, chunk)]

        for w in workers:
            w.start()

        try:
            while any(w.is_alive() for w in workers):
                time.sleep(args.stats_interval)
                print(results.report(), flush=True)
        except KeyboardInterrupt:
            print('interrupted, stopping workers...', file=sys.stderr)
            stop.set()
            for w in workers:
                w.join()

    print(results.report())
    print(f'wrote {filtered_path} ({results.passed}/{total} kept)')

    if results.done < total:
        print(f'incomplete: only {results.done}/{total} analysed', file=sys.stderr)
        sys.exit(1)

if __name__ == '__main__':
    main()
