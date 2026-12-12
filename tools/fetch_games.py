#!/usr/bin/env python3
"""Fetch filtered chess games from Lichess for a list of players."""

import argparse
import datetime
import io
import os
import re
import sys

import berserk
import chess.pgn


EXCLUDED_SPEEDS = {"bullet", "blitz", "ultrabullet"}

# Lichess perf types to request. Restricting to the standard-chess speed
# categories excludes bullet/blitz and all variants (Chess960, Crazyhouse,
# etc.) on the server side, since variants have their own perf types.
ALLOWED_PERF_TYPES = "rapid,classical,correspondence"

# Lichess classifies speed by estimated game duration:
# base seconds + 40 * increment seconds. Below 480s is blitz or faster.
MIN_ESTIMATED_SECONDS = 480


def parse_date(s):
    return datetime.datetime.strptime(s, "%Y-%m-%d")


def parse_args():
    parser = argparse.ArgumentParser(
        description="Fetch filtered Lichess games for a list of players."
    )
    parser.add_argument(
        "handles_file",
        help="File containing player handles, one per line",
    )
    parser.add_argument(
        "start_date",
        type=parse_date,
        help="Start date (YYYY-MM-DD)",
    )
    parser.add_argument(
        "end_date",
        type=parse_date,
        help="End date (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--min-elo",
        type=int,
        default=2500,
        help="Minimum opponent ELO rating (default: 2500)",
    )
    return parser.parse_args()


def read_handles(path):
    with open(path) as f:
        return [line.strip() for line in f if line.strip()]


def opponent_elo(game, username):
    white = game.headers.get("White", "")
    black = game.headers.get("Black", "")
    if white.lower() == username.lower():
        return int(game.headers.get("BlackElo", "0"))
    elif black.lower() == username.lower():
        return int(game.headers.get("WhiteElo", "0"))
    return 0


def fetch_games(client, username, since_ms, until_ms):
    return client.games.export_by_player(
        username,
        as_pgn=True,
        since=since_ms,
        until=until_ms,
        perf_type=ALLOWED_PERF_TYPES,
        moves=True,
        tags=True,
        clocks=False,
        evals=False,
        opening=True,
    )


def is_excluded_speed(game):
    """Return True if the game is bullet, blitz or ultrabullet."""
    event_lower = game.headers.get("Event", "").lower()
    if any(speed in event_lower for speed in EXCLUDED_SPEEDS):
        return True
    # Event names of arenas/swisses need not mention the speed, so also
    # classify by the TimeControl header ("base+inc" in seconds, or "-"
    # for correspondence/unlimited).
    tc = game.headers.get("TimeControl", "-")
    if tc in ("-", "?", ""):
        return False
    m = re.fullmatch(r"(\d+)(?:\+(\d+))?", tc)
    if not m:
        return False
    base = int(m.group(1))
    inc = int(m.group(2) or 0)
    return base + 40 * inc < MIN_ESTIMATED_SECONDS


def is_nonstandard_variant(game):
    """Return True for games not starting from the standard position
    (Chess960, From Position, etc.): Lichess adds a FEN header for these."""
    return "FEN" in game.headers


def main():
    args = parse_args()
    handles = read_handles(args.handles_file)
    since_ms = int(args.start_date.timestamp() * 1000)
    until_ms = int(args.end_date.timestamp() * 1000)

    # Anonymous requests to the game export endpoint get 404 responses,
    # so authenticate with a personal API token (no scopes needed), created
    # at https://lichess.org/account/oauth/token
    token = os.environ.get("LICHESS_TOKEN")
    if not token:
        sys.exit("Error: set the LICHESS_TOKEN environment variable to a "
                 "Lichess personal API token "
                 "(https://lichess.org/account/oauth/token)")
    client = berserk.Client(session=berserk.TokenSession(token))

    for username in handles:
        print(f"Fetching games for {username} ...", file=sys.stderr)
        try:
            games_iter = fetch_games(client, username, since_ms, until_ms)
        except berserk.exceptions.ResponseError as e:
            print(f"Warning: error fetching games for {username}: {e}",
                  file=sys.stderr)
            continue
        try:
            games = list(games_iter)
        except berserk.exceptions.ResponseError as e:
            print(f"Warning: player not found or API error for {username}: {e}",
                  file=sys.stderr)
            continue
        for pgn_text in games:
            game = chess.pgn.read_game(io.StringIO(pgn_text))
            if game is None:
                continue

            if is_excluded_speed(game):
                continue

            if is_nonstandard_variant(game):
                continue

            termination = game.headers.get("Termination", "")
            if termination != "Normal":
                continue

            opp_elo = opponent_elo(game, username)
            if opp_elo < args.min_elo:
                continue

            exporter = chess.pgn.StringExporter(
                headers=True, variations=False, comments=False
            )
            print(game.accept(exporter), end="\n\n")

    print(f"Done. Processed {len(handles)} player(s).", file=sys.stderr)


if __name__ == "__main__":
    main()
