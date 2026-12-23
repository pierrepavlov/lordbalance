# This is a plugin created by iouonegirl(@gmail.com)
# Copyright (c) 2016 iouonegirl
# https://github.com/dsverdlo/minqlx-plugins
#
# You are free to modify this plugin to your custom,
# except for the version command related code.
#
# Thanks to Bus Station, Minkyn, Melodeiro, BarelyMiSSeD,
# TNT and Shin0 for their input on this plugin.
#
# Its purpose is to balance the games on a server out.
# Some features of this plugin include:
# - setting up an ELO limit (minimum and maximum values)
# - kicking players outside this limit
# - - prevent players from getting kicked with !nokick
# - allowing players outside the limit to only spec
# - blocking players outside the limit from connecting
# - - block players, but normal kick those who are close_enough
# - Uneven teams action: spec, slay, ignore
# - Display ready-up interval reminders during a long warmup
# - Optional autoshuffle before a match (disables shuffle callvotes), where auto-balance is not used
# - CTF and TDM: a player who makes the teams uneven by joining is held in place
#   until the uneven-teams check (with !last spec)
#
#
# Uses:
# - set qlx_elo_limit_min "0"
# - set qlx_elo_limit_max "1600"
# - set qlx_elo_games_needed "10"
#
# - set qlx_mybalance_perm_allowed "2"
#       ^ (players with this perm-level will always be allowed)
#
# - set qlx_mybalance_autoshuffle "0"
#       ^ (set "1" if you want an automatic shuffle before every match. Only where
#          auto-balance is not used: qlx_mybalance_autobalance "0", or another gametype)
#
# - set qlx_mybalance_exclude "0"
#       ^ (set "1" if you want to kick players without enough info/games)
#
# - set qlx_elo_kick "1"
#       ^ ("1": players outside the limit are kicked shortly after they join.
#          "0": they may stay, but only as spectators)
#
# - set qlx_elo_block_connecters "0"
#       ^ (set "1" to block players from connecting)
#
# - set qlx_elo_close_enough "20"
#       ^ (if blocking is on, and a player's glicko is at most N from the limit,
#          let them join for a normal kick (giving a chance to !nokick))
#         (set this to 0 to disable this feature)
#
# - set qlx_mybalance_warmup_seconds "300"
#       ^ (how many seconds of warmup before readyup messages come. Set to -1 to disable)
#
# - set qlx_mybalance_warmup_interval "60"
#       ^ (interval in seconds for readyup messages)
#
# - set qlx_mybalance_uneven_time "10"
#       ^ (for CTF and TDM: how many seconds uneven teams get after a team switch
#          before they are balanced. After a disconnect they are balanced at once)
#
# - set qlx_mybalance_elo_bump_regs "[]"
#       ^ (Add a little bump to the boundary for regulars.
#           A list of [games_needed, elo_bump] pairs.
#           E.g. "[ [25,100],  [50,200],  [75,400],  [100,800] ]"
#           --> if a player has played 60 games on our server -> he reaches [50,200] and the upper elo limit adds 200)
#
# - set qlx_balanceApi "elo"
#       ^ (the qlstats ratings to use: "elo" (A) or "elo_b" (B). Switch with !elotype)
#
# ---------------------------------------------------------------------------
# AUTO-BALANCE (added; not part of iouonegirl's original plugin)
# Works in CA, CTF, DOM, FT and TDM.
#
# Match start. Once, during the countdown, the teams are rebuilt on rating:
#   * equal numbers on both teams; with an odd number the player who joined
#     last waits in spec
#   * the two highest rated players never share a team, the top four split 2-2
#   * aim for an average rating gap of 5 or less, using a bounded search above 20 players
#   * of the splits that pass, the one with the most even levels wins: best vs
#     best, second vs second and so on down the list
#   * the previous match picks among the splits that are equally good:
#       even match       -> the split closest to the current teams, and nothing
#                           is touched if the teams are already even enough
#       one-sided match  -> the old teams are mixed as much as possible
#       anything else    -> rating only, one of them at random (a result in
#                           between, mostly new players, no previous match)
# If qlstats does not answer in time the teams are built anyway, on the ratings that
# are known; a player without one counts as qlx_mybalance_default_rating. If nobody
# has a rating the teams are not rebuilt: only uneven numbers are evened, by moving
# those who joined the larger team last.
#
# Countdown. For the rest of that countdown the teams are locked: nobody can
# switch between red and blue, and a spectator who wants to play goes through
# the waiting line below. If a player leaves or a spot is filled, the teams are
# adjusted again with the smallest change that works, right up to the start. A
# countdown that is called off and starts again leaves balanced teams alone, or
# makes the smallest change that works if players came or went in between.
#
# Waiting line (during the match, and during the countdown once the teams are
# built; in warmup everyone joins freely). While the teams are even nobody joins
# alone: a spectator who presses join waits for a second one in line (the chat
# hears that he waits, and !teams shows the line), then one goes to each team. If a spot opens first, the one who has waited longest takes
# it. A player the plugin had to put in spec is first in line. Only someone who
# asked within qlx_mybalance_join_window seconds is put in automatically; after
# that he is asked to press join again. Players who only watch are never touched:
# going to spec on his own takes a player out of the line.
#
# During the match. The teams stay locked: nobody can switch between red and
# blue, but a player can go to spec and join again through the waiting line.
# The plugin itself moves nobody unless a player leaves or joins. Then the
# last player to join the larger team during the match sits out before anyone
# who started the match, regardless of score or how many rounds have passed.
# With !last spec nobody who started the match sits out while a newcomer plays
# on: if only the smaller team has newcomers, its last one sits out and one
# player is moved across.
# Uneven teams are evened in CA and FT just before a round starts, in CTF and TDM
# qlx_mybalance_uneven_time seconds after a team switch (at once after a
# disconnect), and in DOM not at all: there only the waiting line evens them.
# If both teams have newcomers a rating swap keeps at least one on each team.
# If evening the numbers leaves the average ratings more than
# qlx_mybalance_swap_gap apart, two players swap teams at the next round start
# (CA and FT only). The choices that have to be made then (which team a new
# player gets, who is moved or sits out when the numbers are uneven) go in
# favour of the team that is behind.
# !teams is answered by this plugin instead of the standard balance plugin: the
# average ratings, and whether the next round start will make a swap (not which
# one: that is settled at the round start); with uneven numbers, whether they are
# evened first (with !last slay or ignore they are not, and no swap comes). It
# only shows what the plugin does anyway; it never makes a swap of its own.
# !balance only gets a line that the teams are built at the match start, and
# !ratings lists the ratings auto-balance goes by (the default for a player
# without one). A shuffle vote is only allowed in warmup (the teams are built
# again at the match start anyway): one still open when the countdown starts is
# cancelled, and the balance plugin's own balance after a passed one is not
# used. With auto-balance off the balance plugin answers, and its suggestion is
# dropped whenever the teams change or auto-balance is turned on, so a swap
# worked out for other teams, or on other ratings, is never carried out.
#
# Joined last. This means: went from spec into a team last. Switching between
# red and blue does not count. The order is kept across "!reload mybalance". For
# players who were already in when the plugin was first loaded the order is
# unknown; then nobody is picked for his place in a list (the choice is made on
# ratings).
#
# Chat. Kept short: one line when the teams are built; before a round one line
# when something will happen, and one when it happens unless that line already
# said just that (CTF and TDM: one when the teams become uneven, one when something
# is done); one line when a !teams suggestion is dropped or something failed.
#

# - set qlx_mybalance_autobalance "1"
#       ^ (master switch. "0" gives the old behaviour, including autoshuffle)
# - set qlx_mybalance_default_rating "500"
#       ^ (rating used for players qlstats has no rating for, or who are untracked, and
#          for players whose rating is not known because qlstats does not answer)
# - set qlx_mybalance_keep_gap "20"
#       ^ (after an even match the teams are left alone if their average ratings
#          differ by less than this)
# - set qlx_mybalance_even_margin "3"
#       ^ (previous match counts as even if it was decided by at most this many rounds)
# - set qlx_mybalance_blowout_margin "5"
#       ^ (previous match counts as one-sided from this many rounds)
#         (both margins are for CA and FT. The other gametypes use 20% and 33% of
#          the total score instead)
# - set qlx_mybalance_last_pool "3"
#       ^ (when no mid-match joiner sits out: choose among this many of the
#          lowest scoring players on the bigger team. "1" = always the lowest score)
# - set qlx_mybalance_swap_gap "30"
#       ^ (mid-match, after a player has left or joined: if the numbers are even but
#          the average ratings differ by more than this, two players swap teams at
#          the next round start, if a swap brings the averages at least 10 closer.
#          CA and FT only. One swap per change, and never a player who was already
#          moved across during the match. "0" = never swap)
# - set qlx_mybalance_join_window "300"
#       ^ (seconds. A player who has to wait for a spot is put in automatically only
#          if he asked to join, or was put in spec by the plugin, within this time.
#          After that he gets a private "press join" message instead, so nobody who
#          has left his keyboard is put into a match)
# - set qlx_mybalance_log "1"
#       ^ (store one entry per match that ends or is aborted in Redis, in the list
#          "minqlx:mybalance:matches": newest last, the latest 2000 are kept.
#          Export with: redis-cli lrange minqlx:mybalance:matches 0 -1 > matches.jsonl)
#
# Admin command: !autobalance [on|off|now]   ("now" runs it at once, e.g. in warmup)
# ---------------------------------------------------------------------------
#
from __future__ import annotations

import collections
import itertools
import json
import locale
import os
import random
import threading
import time
from typing import TypedDict

import minqlx
import requests

from .iouonegirl import iouonegirlPlugin

VERSION = "v0.56.5"

# The cvars of this plugin and their defaults; the top of this file says what they do.
# EDIT THEM IN SERVER.CFG, not here: a default only applies to a cvar that is not set.
CVAR_DEFAULTS = {
    "qlx_elo_limit_min": "0",
    "qlx_elo_limit_max": "1600",
    "qlx_elo_games_needed": "10",
    "qlx_balanceApi": "elo",
    "qlx_elo_kick": "1",
    "qlx_elo_block_connecters": "0",
    "qlx_mybalance_warmup_seconds": "300",
    "qlx_mybalance_warmup_interval": "60",
    "qlx_mybalance_autoshuffle": "0",
    "qlx_mybalance_perm_allowed": "2",
    "qlx_mybalance_exclude": "0",
    "qlx_mybalance_uneven_time": "10",
    "qlx_mybalance_elo_bump_regs": "[]",
    "qlx_elo_close_enough": "20",
    # auto-balance
    "qlx_mybalance_autobalance": "1",
    "qlx_mybalance_default_rating": "500",
    "qlx_mybalance_keep_gap": "20",
    "qlx_mybalance_even_margin": "3",
    "qlx_mybalance_blowout_margin": "5",
    "qlx_mybalance_last_pool": "3",
    "qlx_mybalance_log": "1",
    "qlx_mybalance_swap_gap": "30",
    "qlx_mybalance_join_window": "300",
}

# What happens to the odd player when the teams are uneven mid-match: "spec", "slay"
# or "ignore". "spec" keeps the teams equal in numbers; change it with !last
DEFAULT_LAST_ACTION = "spec"

TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
EXCEPTIONS_FILE = "exceptions.txt"   # in fs_homepath, one "<steam_id> <name>" per line
EXCEPTIONS_ENCODING = locale.getpreferredencoding(False)   # match existing files on this server
KICKED_MAX = 15          # entries kept for !elokicked

# Redis keys
PLAYER_KEY = "minqlx:players:{}"
COMPLETED_KEY = PLAYER_KEY + ":games_completed"
LEFT_KEY = PLAYER_KEY + ":games_left"
# 0 == steam_id, 1 == short gametype. A rating set with !setrating (the standard
# balance plugin uses the same key); it comes before the one from qlstats.
RATING_KEY = "minqlx:players:{0}:ratings:{1}"
MATCH_LOG_KEY = "minqlx:mybalance:matches"      # list, one JSON entry per match
MATCH_LOG_MAX = 2000     # older entries are dropped

# qlstats lookups
RATING_GAMETYPES = ("ca", "ctf", "dom", "ft", "tdm", "duel", "ffa")   # !elo knows these
MAX_ATTEMPTS = 3
REQUEST_TIMEOUT = 10     # seconds; without one a lookup thread can hang forever
CACHE_EXPIRE = 60 * 30   # seconds a fetched rating counts as fresh
LOOKUP_ERRORS = (requests.RequestException, ValueError, TypeError, KeyError)   # no answer, or not a usable one

# Gametypes
AB_GAMETYPES = ("ca", "ctf", "dom", "ft", "tdm")   # auto-balance works in these
# Round based: the margin cvars count rounds here, and only these get mid-match swaps.
ROUND_GAMETYPES = ("ca", "ft")
# No round starts to act at: uneven teams are dealt with a short while after they arise.
UNEVEN_TIMER_GAMETYPES = ("ctf", "tdm")
SCORE_LIMITS = {"ca": "roundlimit", "tdm": "fraglimit", "ctf": "capturelimit"}   # Game attribute per gametype

# Auto-balance
MAX_AVG_GAP = 5          # a split passes if the average ratings differ by at most this
MAX_EXACT_PLAYERS = 20   # up to here every split is tried; above it a bounded search
# Rating points that count as no real difference: splits this close to the most even one
# are equally good, and a mid-match choice may be this much worse if it favours the team behind.
LEVEL_TOLERANCE = 5
START_FETCH_TIMEOUT = 5  # seconds to wait for qlstats during the countdown
LOOKUP_PAUSE = 10        # seconds without new batch lookups after a failed one, so a countdown waits only once
RECHECK_DELAY = 0.3      # seconds to wait after a player joins or leaves during the countdown
WAIT_KEEP = 1800         # seconds a player who asked to join keeps his place in line
PROMPT_EVERY = 30        # seconds between two "press join" messages to the same player
ANNOUNCE_WAIT = 3        # seconds a player waits to join before the chat hears of it
SWAP_MIN_GAIN = 10       # no mid-match swap unless the best one brings the average ratings this much closer
PASS_STEPS = 24          # steps before an uneven-teams pass gives up (players switching by hand can keep it going)
STEP_PAUSE = 0.05        # seconds between two steps of that pass
FRAME_TIMEOUT = 2.0      # seconds a worker thread waits for the main thread to act
TEAM_LABEL = {"red": "^1red", "blue": "^4blue"}
JOIN_REQUESTS = ("red", "blue", "any", "free")    # the "team" requests that would put a spectator in a team

# One way to split the players: the indices of one team, the difference between the
# two average ratings, and the average difference player by player (best vs best, ...).
Split = collections.namedtuple("Split", "team avg_gap level")
# One possible mid-match swap, see ab_swap_plan.
SwapOption = collections.namedtuple("SwapOption", "value red blue together")

Lineup = dict[int, str]  # Steam ID to team colour


class PreviousMatch(TypedDict):
    red: int
    blue: int
    gametype: str
    teams: Lineup


class TeamStats(TypedDict):
    red: int
    blue: int
    avg_red: int
    avg_blue: int
    avg_gap: float
    level_gap: float


class BalanceSummary(TypedDict):
    mode: str
    reason: str
    ratings_ok: bool
    guessed: int        # players without a rating because qlstats did not answer
    moved: list[str]
    specced: str | None


class BalanceInfo(BalanceSummary, total=False):
    """Fields added as the teams are planned, moved and checked."""

    odd_sid: str
    odd_rule: str
    before: TeamStats
    after: TeamStats
    options: int
    manual: bool
    repeat: bool
    earlier: dict[str, object]


class RoundLog(TypedDict):
    round: int | str | None
    won: str
    red: list[str]
    blue: list[str]


class MatchLog(TypedDict):
    t0: float
    start: BalanceInfo | None
    rounds: list[RoundLog]
    events: list[dict[str, int | str | None]]


def parse_rating(text):
    """The rating a command argument stands for, or None if it is not a number >= 0."""
    try:
        rating = int(text)
    except ValueError:
        return None
    return rating if rating >= 0 else None


def line_up(players) -> Lineup:
    """{steam_id: team} for the given players."""
    return {p.steam_id: p.team for p in players}


def team_candidates(ratings):
    """Yield the teams worth looking at, each a tuple of indices into ratings
    (an even number of them, highest first); the other players are the other team.

    #1 and #2 are kept apart and the top four split 2-2: the team always holds
    #1 together with #3 or #4.
    """
    count = len(ratings)
    size = count // 2
    for partner in (2, 3):
        if count <= MAX_EXACT_PLAYERS:
            for rest in itertools.combinations(range(4, count), size - 2):
                yield (0, partner) + rest
            continue

        # On large servers, draft in pairs and try one swap outside the top four.
        team = {0, partner}
        gap = 2 * (ratings[0] + ratings[partner]) - sum(ratings[:4])    # this team's ratings minus the other's
        for i in range(4, count, 2):
            pick = i + 1 if gap > 0 else i
            team.add(pick)
            gap += 2 * ratings[pick] - ratings[i] - ratings[i + 1]
        yield tuple(sorted(team))
        others = set(range(4, count)) - team
        for a in team - {0, partner}:
            for b in others:
                yield tuple(sorted((team - {a}) | {b}))


def find_team_splits(ratings, max_avg_gap=MAX_AVG_GAP, level_tolerance=LEVEL_TOLERANCE):
    """Return the near-best splits (see Split) for an even, descending list of ratings."""
    count = len(ratings)
    if count < 2 or count % 2:
        return []
    if count == 2:
        gap = abs(ratings[0] - ratings[1])
        return [Split((0,), gap, gap)]

    size = count // 2
    total = sum(ratings)

    def average_gap(team):
        return abs(2 * sum(ratings[i] for i in team) - total) / size

    best = min(average_gap(team) for team in team_candidates(ratings))
    # If no split is within the allowed gap, the ones closest to the best will have to do.
    limit = max_avg_gap if best <= max_avg_gap else best + 1
    scored = []
    for team in team_candidates(ratings):
        gap = average_gap(team)
        if gap > limit:
            continue
        members = set(team)
        other = (i for i in range(count) if i not in members)
        level = sum(abs(ratings[i] - ratings[j]) for i, j in zip(team, other)) / size
        scored.append(Split(team, gap, level))
    best_level = min(split.level for split in scored)
    return [split for split in scored if split.level <= best_level + level_tolerance]


def gap_value(red_gap, trailing):
    """How bad a gap between the average ratings (red minus blue) is mid-match: its size,
    plus LEVEL_TOLERANCE if it favours the team that is ahead on score, as a small plus
    should go to the team behind. trailing: that team, or None when the score is level."""
    favours_leader = trailing is not None and red_gap != 0 and (red_gap > 0) != (trailing == "red")
    return abs(red_gap) + (LEVEL_TOLERANCE if favours_leader else 0)


def choose_team_split(options, sids, ratings, mode, current, previous, rng=random):
    """Pick one of the equally good splits and give the teams their colours.

    options:  result of find_team_splits
    sids:     steam ids in the same order as ratings (highest rated first)
    ratings:  the ratings options were found for
    mode:     "keep" (closest to the current teams), "mix" (spread the previous
              teams as evenly as possible) or "random"
    current:  {steam_id: "red"|"blue"} as the teams stand now
    previous: {steam_id: "red"|"blue"} at the end of the previous match (may be empty)
    Returns ({steam_id: "red"|"blue"}, avg_gap, level_gap).
    """
    def colourings(team_a):
        """Both ways to colour a split: [(players who change team, {steam_id: team})]."""
        members = set(team_a)
        out = []
        for a_colour, b_colour in (("red", "blue"), ("blue", "red")):
            teams = {sid: a_colour if i in members else b_colour for i, sid in enumerate(sids)}
            if mode == "keep":
                stay_put(teams)
            moved = sum(1 for sid, team in teams.items() if current.get(sid) != team)
            out.append((moved, teams))
        return out

    def stay_put(teams):
        """Equal ratings are in steam id order, so a split can have two equally rated
        players trade places for nothing: they stay where they are."""
        to_blue = [i for i, sid in enumerate(sids) if current.get(sid) == "red" and teams[sid] == "blue"]
        for i, sid in enumerate(sids):
            if current.get(sid) == "blue" and teams[sid] == "red":
                same = next((j for j in to_blue if ratings[j] == ratings[i]), None)
                if same is not None:
                    to_blue.remove(same)
                    teams[sid], teams[sids[same]] = "blue", "red"

    def fewest_moves(team_a):
        return min(moved for moved, _ in colourings(team_a))

    def mixing(team_a):
        """How unevenly a split spreads the previous teams (0 = each one split in half)."""
        members = set(team_a)
        score = 0
        for colour in ("red", "blue"):
            old_team = [i for i, sid in enumerate(sids) if previous.get(sid) == colour]
            in_a = sum(1 for i in old_team if i in members)
            score += abs(in_a - (len(old_team) - in_a))
        return score

    if mode == "mix":
        scores = [mixing(team) for team, _, _ in options]
    elif mode == "keep":
        scores = [fewest_moves(team) for team, _, _ in options]
    else:
        scores = [0] * len(options)
    best = min(scores)
    pool = [option for option, score in zip(options, scores) if score == best]
    team_a, avg_gap, level = rng.choice(pool)
    cols = colourings(team_a)
    fewest = min(moved for moved, _ in cols)
    teams = rng.choice([colouring for moved, colouring in cols if moved == fewest])
    return teams, avg_gap, level


class mybalance(iouonegirlPlugin):
    """What the plugin does is described at the top of this file.

    Hooks and commands run on the server's main thread. Whatever has to wait (for
    qlstats, for the end of a countdown) runs in a @minqlx.thread worker, and a
    worker hands everything that changes the game (moving a player, a chat or
    console line) back to the main thread (next_frame, run_in_frame), where a move
    is checked against the teams as they are by then.

    minqlx reports team switches, round ends and the start and end of a match up to
    a quarter of a second late (they come from its stats feed), while put() takes
    effect at once: self.teams() is always current, a team_switch hook may lag (and
    gets None for a player who has left the server since).

    Workers and Redis calls log their own failures; a worker that fails while the
    next map loads (there is no game then) stops quietly, as its match is over.
    Hooks on the main thread need no guards against a player leaving halfway: that
    cannot happen there.
    """

    def __init__(self):
        super().__init__(self.__class__.__name__, VERSION)

        for name, default in CVAR_DEFAULTS.items():
            self.set_cvar_once(name, default)

        self.elo_min: int = self.cvar_int("qlx_elo_limit_min")
        self.elo_max: int = self.cvar_int("qlx_elo_limit_max")
        self.GAMES_NEEDED = self.cvar_int("qlx_elo_games_needed")
        self.elo_bumps = []    # [[games_needed, elo_bump]] for regulars, small to big
        try:
            bumps = json.loads(self.get_cvar("qlx_mybalance_elo_bump_regs"))
            # type() and not isinstance(): True and False are ints too
            if not isinstance(bumps, list) or not all(
                isinstance(pair, list) and len(pair) == 2 and all(type(n) is int for n in pair)
                for pair in bumps
            ):
                raise ValueError("expected a list of integer pairs")
            self.elo_bumps = sorted(bumps)
        except (ValueError, TypeError) as exc:
            self.logger.warning("Invalid qlx_mybalance_elo_bump_regs: %s", exc)

        # See match_running. The state reads "in_progress" through the intermission too: a
        # match at its score limit is over (a "!reload mybalance" just after it ended). In a
        # countdown the score can still be the last match's.
        state = self.game.state
        self.game_active = state == "countdown" or (state == "in_progress" and not self.score_limit_reached())
        # Handed over by the instance before a "!reload mybalance" (handle_unload). What
        # belongs to a match only counts while one is under way, like ab_newcomers below.
        kept = self.ab_kept("reload")
        match = kept if self.game_active else {}
        self.last_action = kept.get("last_action", DEFAULT_LAST_ACTION)
        # !prevent (gametypes with rounds): the odd player is left alone through both passes of the next round.
        self.prevent = match.get("prevent", False)
        self.prevent_round = match.get("prevent_round")
        self.slayed_round = match.get("slayed_round")
        self.round_window = None    # open only while the round is counting down
        self.warmup_reminders = True    # switched with !reminders
        self.warmup_job = None

        # Rating limits
        self.kicked = {}       # steam_id -> [name, rating]: flagged by the rating check, for !elokicked
        # steam_id -> the rating check of his connection: {"gt", "api", "block", "rating", "kick"}.
        # "rating" is missing while the lookup runs, then (elo, games), or None if it failed;
        # "kick" is the kick message, added when he is restricted.
        # Callbacks keep the dict and compare it with "is": a newer check is another dict.
        # Kept across "!reload mybalance" with restricted, so that a reload lets nobody out of spec.
        self.checks = self.ab_kept("checks")
        self.restricted = self.ab_kept("restricted")   # steam_id -> clean name: outside the limits, may only spectate
        self.muted = set()     # steam ids muted while they wait for their kick

        # Tokens that call off delayed and threaded work. A job is handed the token that
        # is current when it starts and gives up once the attribute is another object:
        # a newer job has replaced it, or it was set to None.
        self.uneven_job = None      # the pending uneven-teams check in CTF and TDM
        self.ab_job = None          # the start balance (or the old autoshuffle) under way
        self.ab_recheck = None      # the latest "players changed during the countdown" check
        self.ab_epoch = object()    # replaced when a match ends or the map changes: stops passes of the old match

        self.balance_lock = threading.Lock()    # only one uneven-teams pass may move players at a time
        self.pass_again = False     # a pass was left out while another held balance_lock
        # ab_ratings is filled by lookup threads; the lock also lets !elotype throw
        # away the answers that are still on their way.
        self.ratings_lock = threading.Lock()

        # Auto-balance: ratings and the start balance
        self.ab_ratings = {}        # (steam_id, gametype) -> (rating, games, time fetched)
        self.ab_prev_match: PreviousMatch | None = None
        self.ab_pending = None      # the start-balance job that has not reached a result yet
        self.ab_lookup_after = 0    # time.monotonic() from which qlstats may be asked for a batch again
        self.ab_swap_failed = None  # the change (ab_dirty) whose swap check already waited a round for ratings
        self.ab_pending_repeat = False  # ... and whether that job only adjusts teams that were already built
        # {steam_id: team} as the last start balance left the teams, until the match ends.
        # While the countdown runs, this being set also means: the teams are locked.
        self.ab_balanced = None
        # steam_id -> when the player last went from spec into a team. Kept on the minqlx
        # module, so the order is still known after "!reload mybalance".
        self.ab_teamjoin = self.ab_kept("teamjoin")
        here = {p.steam_id for p in self.players()}
        for sid in [s for s in self.ab_teamjoin if s not in here]:
            del self.ab_teamjoin[sid]
        # The ratings are not kept: those of the players here are fetched again.
        if self.ab_enabled():
            self.ab_cache_ratings(list(here))

        # Auto-balance: the match in progress
        self.ab_round = 0           # number of the round being counted down / played
        # steam_id -> when he joined a team during this match (or the locked countdown):
        # these sit out first. Kept across a mid-match reload. Red/blue switches do not count.
        self.ab_newcomers = self.ab_kept("newcomers")
        if not self.game_active:
            self.ab_newcomers.clear()
        # Someone came or went mid-match and the swap check has not looked at it yet: a new
        # object for each such change, so that a worker cannot clear a newer one. Else None.
        self.ab_dirty = match.get("dirty")
        # Put in spec by the uneven-teams pass or placed from the waiting line, team_switch
        # not seen yet: that change is already flagged in ab_dirty (or answers one there),
        # so his team_switch is no new change.
        self.ab_expected = set()
        # steam ids the plugin moved to the other team for this match, the start balance
        # included: preferably not moved again, and "moved" in the match log ...
        self.ab_moved = match.get("moved", set())
        # ... and those moved after the match started: never part of a swap
        self.ab_moved_midmatch = match.get("moved_midmatch", set())
        # (round, {steam_id: what the "Next round" line of that round said happens to him})
        self.ab_warned = (0, {})
        self.ab_log: MatchLog = self.ab_new_log()

        # Auto-balance: the waiting line
        # [(steam_id, since)]: want to play, wait for a second player or a free spot
        self.ab_waiting = match.get("waiting", [])
        self.ab_prompted = {}       # steam_id -> when we last asked him to press join

        self.exceptions = set()     # steam ids the rating limits never apply to
        self.load_exceptions()
        # After a reload: the kick timers of the old instance were called off, so the
        # restricted get new ones, and a check that still waited for qlstats is made again.
        # A restricted player who joined a team while the plugin was not loaded goes back to spec.
        for sid in [s for s in self.checks if s not in here]:
            self.clear_check(sid, disconnected=True)
        self.recheck_ratings([s for s in self.checks if s not in self.restricted])
        self.release_eligible_players()     # the limits are the cvars again: a temporary !elomin or !elomax is gone
        for sid in self.restricted:
            player = self.player(sid)
            if player.team in ("red", "blue", "free"):
                player.put("spectator")
                player.tell("^6Your rating only allows you to spectate.")
        if self.cvar_int("qlx_elo_kick"):
            for sid in self.restricted:
                self.schedule_kick(sid, self.checks[sid])

        self.add_command("prevent", self.cmd_prevent_last, 2)
        self.add_command("last", self.cmd_last_action, 2, usage="[SLAY|SPEC|IGNORE]")
        self.add_command(
            ("load_exceptions", "reload_exceptions", "list_exceptions", "listexceptions", "exceptions"),
            self.cmd_load_exceptions, 3)
        self.add_command(("add_exception", "elo_exception"), self.cmd_add_exception, 3,
                         usage="<name>|<steam_id> <name>")
        self.add_command(("del_exception", "rem_exception"), self.cmd_del_exception, 3,
                         usage="<name>|<id>|<steam_id>")
        self.add_command("elokicked", self.cmd_elo_kicked)
        self.add_command("remkicked", self.cmd_rem_kicked, 2, usage="<id>")
        self.add_command(("nokick", "dontkick"), self.cmd_nokick, 2, usage="[<name>]")
        self.add_command(("limit", "limits", "elolimit"), self.cmd_elo_limit)
        self.add_command(("elomin", "minelo"), self.cmd_min_elo, 3, usage="[ELO]")
        self.add_command(("elomax", "maxelo"), self.cmd_max_elo, 3, usage="[ELO]")
        self.add_command(("rankings", "elotype"), self.cmd_elo_type, usage="[A|B]")
        self.add_command("reminders", self.cmd_warmup_reminders, 2, usage="[ON|OFF]")
        self.add_command("autobalance", self.cmd_autobalance, 3, usage="[ON|OFF|NOW]")
        # PRI_HIGH: these answer before, and instead of, the standard balance plugin's commands.
        # So they answer a wrong use themselves (see usage): RET_USAGE would let that plugin's run too.
        # RET_STOP stops that plugin's command but leaves the player's line in the chat; RET_STOP_ALL
        # also hides the line, and is only used when the answer goes to him alone (as that plugin does).
        self.add_command(("setrating", "setelo"), self.cmd_setrating, 3, priority=minqlx.PRI_HIGH)
        self.add_command(("getrating", "getelo", "elo"), self.cmd_getrating, priority=minqlx.PRI_HIGH,
                         usage="<id>|<name> [gametype]")
        self.add_command(("remrating", "remelo"), self.cmd_remrating, 3, priority=minqlx.PRI_HIGH)
        self.add_command(("teams", "teens"), self.cmd_teams, priority=minqlx.PRI_HIGH)
        self.add_command("balance", self.cmd_balance, 1, priority=minqlx.PRI_HIGH)
        self.add_command(("ratings", "elos", "selo"), self.cmd_ratings, priority=minqlx.PRI_HIGH)
        self.add_command("belo", self.cmd_belo, usage="<id>|<name> [gametype]")

        self.add_hook("team_switch", self.handle_team_switch)
        self.add_hook("round_end", self.handle_round_end)
        self.add_hook("round_countdown", self.handle_round_countdown)
        self.add_hook("round_start", self.handle_round_start)
        self.add_hook("game_start", self.handle_game_start)
        self.add_hook("game_end", self.handle_game_end)
        self.add_hook("map", self.handle_map)
        self.add_hook("player_connect", self.handle_player_connect, priority=minqlx.PRI_HIGH)
        self.add_hook("player_disconnect", self.handle_player_disconnect)
        self.add_hook("unload", self.handle_unload)
        self.add_hook("game_countdown", self.handle_game_countdown)
        self.add_hook("new_game", self.handle_new_game)
        self.add_hook("vote_called", self.handle_vote_called)
        self.add_hook("vote_ended", self.handle_vote_ended, priority=minqlx.PRI_HIGH)   # before the balance plugin's
        self.add_hook("team_switch_attempt", self.handle_team_switch_attempt)

        self.handle_new_game()  # start counting reminders if we are in warmup

        if self.match_running() and self.game.type_short in UNEVEN_TIMER_GAMETYPES:
            self.uneven_teams_pass()

    # ---- Match and round events ------------------------------------------------

    @minqlx.delay(3)
    def handle_new_game(self):
        """Goes off when new maps are loaded, games are aborted, games ended but stay on same map and matchstart."""
        if self.game.state in ("in_progress", "countdown"):
            return
        self.game_active = False
        self.uneven_job = None
        # A new map can bring another gametype: rating checks made for the old one are made again.
        gt = self.game.type_short
        self.recheck_ratings([sid for sid, check in self.checks.items() if check["gt"] != gt])
        self.start_reminders()

    def handle_game_countdown(self):
        self.game_active = True
        self.ab_pending = None      # a start balance still waiting from before is not this countdown's
        if self.ab_enabled():
            self.ab_start_balance()
            self.cancel_shuffle_vote()  # one called in warmup may not pass now and scramble these teams
        elif self.autoshuffle_on():
            self.ab_job = object()
            self.autoshuffle(self.ab_job)

    def handle_game_start(self, data):
        if self.ab_pending is not None and self.ab_pending is self.ab_job:
            if self.ab_pending_repeat:
                # Someone came or went in the last moment of the countdown: round 1 takes care of it.
                self.echo("players changed just before the start, no time to adjust the teams")
            else:
                # The countdown ran out while we were still waiting for the ratings.
                self.msg("^1qlstats too slow^7: teams not balanced.")
        self.ab_pending = None
        self.ab_job = None
        self.game_active = True
        for event in self.ab_log["events"]:     # logged since the real start, before this late hook
            event["t"] = 0
        self.ab_log["t0"] = time.time()
        if self.game.type_short in UNEVEN_TIMER_GAMETYPES:
            self.uneven_teams_pass()

    def handle_round_countdown(self, round_number):
        # Teams that were built but changed again in the last moment get a look at round 1.
        # Here and not at game_start, which can come after round 1's forecast.
        if (round_number == 1 and self.ab_balanced is not None
                and line_up(self.playing().values()) != self.ab_balanced):
            self.ab_dirty = object()
        self.ab_round = round_number
        self.round_window = object()
        self.ab_fill_spots()
        teams = self.teams()
        if len(teams["red"]) + len(teams["blue"]) <= 1:
            return
        self.announce_round_actions(round_number, teams)
        self.uneven_teams_pass(window=self.round_window)

    def announce_round_actions(self, round_number, teams):
        """Say in one chat line what the uneven-teams pass is about to do. A forecast on
        the ratings we have: the pass looks up only players without any rating and
        decides anew just before the round starts.

        The pass's steps are taken on a copy of the teams, each with the pass's own pick,
        until the numbers are even or nobody can be picked: there the pass stops too."""
        sim = {"red": list(teams["red"]), "blue": list(teams["blue"])}
        left_out = set()    # slain or ignored: still on his team, but no longer counted
        moved = []          # moved across: not swapped back
        actions = []
        named = {}      # what this line says happens to whom: nobody gets a second line for just that
        while True:
            counted = {team: [p for p in sim[team] if p.steam_id not in left_out] for team in sim}
            last = self.pick_last(counted)
            if last is None:
                break
            diff = len(counted["red"]) - len(counted["blue"])
            action = "move" if diff % 2 == 0 else self.odd_action()
            if action in ("slay", "ignore"):
                left_out.add(last.steam_id)
                if action == "slay":
                    actions.append(f"slay {last.name}^7")
                    named[last.steam_id] = "slain"
                continue
            sim = {team: [p for p in sim[team] if p.steam_id != last.steam_id] for team in sim}
            if action == "spec":
                actions.append(f"spec {last.name}^7")
                named[last.steam_id] = "to spec"
            else:
                target = "blue" if diff > 0 else "red"
                sim[target].append(last)
                moved.append(last.steam_id)
                actions.append(f"move {last.name}^7 to {target}")
                named[last.steam_id] = f"to {target}"
        # Even numbers end in the swap check, but not after a slay or with "ignore".
        swap = None if self.prevent or left_out else self.ab_swap_plan(sim["red"], sim["blue"], moved)
        if swap:
            r, b = swap
            actions.append(f"swap {r.name}^7/{b.name}^7")
            named[r.steam_id] = named[b.steam_id] = (r.steam_id, b.steam_id)
        self.ab_warned = (round_number, named)
        if actions:
            self.msg(f"^6Next round^7: {', '.join(actions)}.")

    def handle_round_start(self, round_number):
        self.ab_round = round_number
        self.round_window = None
        if self.prevent:
            self.prevent_round = round_number
        self.ab_fill_spots()
        # A second pass: the first ran just before the start, this one catches whoever came or went since.
        self.uneven_teams_pass()

    def handle_round_end(self, data):
        # No round_window = None here: this event comes late, possibly after the next countdown began.
        if self.prevent and data["ROUND"] == self.prevent_round:
            self.prevent = False
            self.prevent_round = None
        self.ab_note_round(data)

    def handle_game_end(self, data):
        self.stop_match()
        self.ab_match_ended(data)
        self.ab_new_match()     # now and not when the next match starts: its round 1 can come first

    def ab_match_ended(self, data):
        """Remember the result and the teams for the next start balance, and store the match log."""
        red, blue = int(data["TSCORE0"]), int(data["TSCORE1"])
        gt = data["GAME_TYPE"].lower()
        aborted = bool(data["ABORTED"])
        teams = self.teams()
        team_of = {p.steam_id: team for team in ("red", "blue") for p in teams[team]}

        if not aborted and gt in AB_GAMETYPES and team_of:
            self.ab_prev_match = {"red": red, "blue": blue, "gametype": gt, "teams": team_of}

        if self.cvar_int("qlx_mybalance_log"):
            record = self.ab_match_record(data, teams, gt, red, blue, aborted)
            # Turned into text here: the worker must not read a log that the next match is writing to.
            self.ab_store_log(json.dumps(record))

    def handle_map(self, mapname, factory):
        self.stop_match()
        self.ab_new_match()

    def stop_match(self):
        """The match is over or the map changes: call off whatever is still under way for
        it, and forget the teams that were built for it."""
        self.ab_epoch = object()
        self.round_window = None
        # Here and not when the next match starts: its round 1 can begin before game_start arrives.
        self.ab_round = 0
        self.ab_warned = (0, {})
        self.prevent = False
        self.prevent_round = None
        self.slayed_round = None
        self.warmup_job = None
        self.uneven_job = None
        self.ab_job = None
        self.ab_pending = None
        self.ab_recheck = None
        self.ab_balanced = None
        self.ab_dirty = None
        self.ab_expected.clear()
        self.ab_waiting = []        # warmup: everyone joins freely again
        self.game_active = False

    def ab_new_match(self, keep_moved=False):
        """Start the bookkeeping of a match afresh (keep_moved: except for who was moved)."""
        if not keep_moved:
            self.ab_moved = set()
        self.ab_moved_midmatch = set()
        self.ab_newcomers.clear()
        self.ab_log = self.ab_new_log()

    def handle_unload(self, plugin):
        if plugin == self.__class__.__name__:
            # For the next instance after a "!reload mybalance" (see __init__); the teams
            # of a countdown are not kept locked.
            self.ab_kept("reload").update(
                last_action=self.last_action, prevent=self.prevent, prevent_round=self.prevent_round,
                slayed_round=self.slayed_round, dirty=self.ab_dirty, moved=self.ab_moved,
                moved_midmatch=self.ab_moved_midmatch, waiting=self.ab_waiting)
            self.warmup_reminders = False   # a handle_new_game still on its way must not start them
            self.stop_match()
            # The checks stay for the next instance. This one's timers and lookups find them
            # no longer, so they do nothing, and its mutes are lifted.
            self.checks = {}
            for sid in self.muted:
                player = self.player(sid)
                if player:
                    player.unmute()
            self.muted.clear()

    # ---- Players leaving and switching teams -----------------------------------

    def handle_player_disconnect(self, player, reason):
        sid = player.steam_id
        self.ab_note_event(player, "disconnect", player.team)
        self.ab_teamjoin.pop(sid, None)
        self.ab_newcomers.pop(sid, None)
        self.ab_expected.discard(sid)
        self.ab_wait_remove(sid)
        self.clear_check(sid, disconnected=True)
        if player.team in ("red", "blue"):
            self.ab_spot_left()

    def ab_spot_left(self):
        """A player has left the server, and a team with him: the teams are adjusted at once."""
        if self.match_running():
            self.ab_dirty = object()
        self.ab_drop_suggestion()
        self.ab_roster_changed()
        # Next frame: while his disconnect hook runs he still counts as on his team.
        minqlx.next_frame(self.ab_fill_spots)()     # someone who waits takes the free spot
        if self.match_running() and self.game.type_short in UNEVEN_TIMER_GAMETYPES:
            self.uneven_job = None
            minqlx.next_frame(self.uneven_teams_pass)()

    def handle_team_switch(self, player, old, new):
        if player is None:
            # He has left the server since. If he went to spec just before, his
            # disconnect found him there: the spot he left is dealt with now.
            if old in ("red", "blue") and new not in ("red", "blue"):
                self.ab_spot_left()
            return
        # The event can come after the plugin has moved him again, so it goes by the team
        # he is in now (minqlx looks him up as it passes the event on). Back on the team
        # he left: the event of his way back follows.
        team = player.team
        if team == old:
            return
        if team in ("red", "blue", "free") and player.steam_id in self.restricted:
            player.put("spectator")
            player.tell("^6Your rating only allows you to spectate.")
            return

        self.ab_drop_suggestion()
        self.ab_track_switch(player, old, team)
        if team in ("red", "blue") and old not in ("red", "blue"):
            self.ab_teamjoin[player.steam_id] = time.time()
        if team in ("red", "blue"):
            self.ab_wait_remove(player.steam_id)
        elif old in ("red", "blue"):
            self.ab_newcomers.pop(player.steam_id, None)
        self.ab_fill_spots()    # someone who waits takes a free spot, before the uneven check below
        self.ab_roster_changed()
        if self.match_running() and self.game.type_short in UNEVEN_TIMER_GAMETYPES:
            self.start_uneven_check(player, team)

    def ab_track_switch(self, player, old, team):
        """Keep track of a team switch: who joined when (ab_newcomers), that players
        came or went (ab_dirty), and an entry in the match log. team: where he is now."""
        if not self.match_running() and not self.ab_locked():
            return
        sid = player.steam_id
        if old == "spectator" and team in ("red", "blue"):
            # One placed from the waiting line is noted already. One the countdown's start
            # balance has placed (his join came before it) starts the match: no newcomer.
            if not (self.ab_locked() and sid in self.ab_balanced):
                self.ab_newcomers.setdefault(sid, time.monotonic())
            if self.ab_enabled():
                self.ab_cache_ratings([sid])
        if not self.match_running():
            return
        if (old in ("red", "blue")) != (team in ("red", "blue")):     # someone came or went (not a swap)
            if sid in self.ab_expected:
                self.ab_expected.discard(sid)
            else:
                self.ab_dirty = object()
        self.ab_note_event(player, "switch", team, old)

    def ab_drop_suggestion(self):
        """The standard balance plugin keeps a "!teams" suggestion until both players have
        agreed and then carries it out, also when the teams have changed since it was
        worked out. Drop the suggestion when the teams change, so that a swap meant
        for other teams cannot make these teams worse. (An agreed swap that it carries
        out is not affected: it drops the suggestion itself before team_switch arrives.)"""
        balance = minqlx.Plugin._loaded_plugins.get("balance")
        if getattr(balance, "suggested_pair", None):
            balance.suggested_pair = None
            balance.suggested_agree = [False, False]
            self.msg("^6!teams^7 suggestion cancelled (teams changed).")

    # ---- Match start: building the teams ---------------------------------------

    def cmd_autobalance(self, player, msg, channel):
        if len(msg) < 2:
            state = "^2on" if self.cvar_int("qlx_mybalance_autobalance") else "^1off"
            try:
                logged = self.db.llen(MATCH_LOG_KEY)
            except Exception:
                self.logger.exception("Could not count stored matches")
                logged = 0
            channel.reply(f"^7Auto-balance is {state}^7, ^6{logged}^7 matches logged. "
                          "Usage: ^6!autobalance on^7|^6off^7|^6now")
            return
        arg = msg[1].lower()
        if arg in ("on", "off"):
            self.set_cvar("qlx_mybalance_autobalance", "1" if arg == "on" else "0")
            channel.reply(f"^7Auto-balance has been turned ^6{arg}^7.")
            if arg == "on":
                self.ab_drop_suggestion()   # this plugin answers !teams from now on
                if self.game.state in ("countdown", "in_progress"):
                    self.cancel_shuffle_vote()  # called while auto-balance was off: no shuffle now
        elif arg == "now":
            if self.game.type_short not in AB_GAMETYPES:
                channel.reply("^7Auto-balance does not support this game mode.")
            elif self.game.state == "in_progress":
                channel.reply("^7Auto-balance only rebuilds the teams before a match starts.")
            elif len(self.playing()) < 2:
                channel.reply("^7Too few players on the teams to balance.")
            else:
                self.ab_start_balance(manual=True)
        else:
            return minqlx.RET_USAGE

    def cmd_balance(self, player, msg, channel):
        """With auto-balance on, !balance is answered here: the standard balance plugin
        would rebuild the teams on its own ratings."""
        if not self.ab_enabled():
            return None     # the standard balance plugin answers
        channel.reply("^6!balance^7 is not used: auto-balance builds the teams at the start of the match.")
        return minqlx.RET_STOP

    def ab_start_balance(self, manual=False, why=None):
        """Build the teams for the match that is about to start. A start balance that
        is still under way is dropped: only the newest job token counts.

        manual: asked for with "!autobalance now". why: the reason for the match log
        when it only adjusts teams that were already built."""
        self.ab_job = object()
        self.ab_pending = None
        self.ab_begin(self.ab_job, manual, why)

    @minqlx.next_frame
    def ab_begin(self, job, manual, why, refresh=True):
        """The start balance, in three steps: note the teams as they are (here), work
        out the new ones (plan: a worker thread, since it waits for qlstats) and move
        the players (apply: back on the main thread). apply only acts if the teams
        still are as noted; if not, it all starts over, for as long as the countdown
        runs, without fetching the ratings again (refresh=False).

        manual: "!autobalance now", which also works in warmup and with the cvar off."""
        if job is not self.ab_job:
            return
        self.ab_pending = None
        gt = self.game.type_short
        phase = self.game.state
        if phase != "countdown" and not (manual and phase == "warmup"):
            return
        if not manual and not self.ab_enabled():
            return

        current = self.playing()
        if len(current) < 2:
            return
        before = line_up(current.values())
        # The teams were already built for this match (the countdown was called off
        # and starts again, or it follows "!autobalance now"): leave them alone, or
        # make the smallest change that works if players came or went in between.
        repeat = (not manual and self.ab_balanced is not None
                  and sum(1 for sid in before if sid in self.ab_balanced) * 2 >= len(before))
        if repeat and before == self.ab_balanced:
            self.echo("teams are already balanced for this match")
            return
        odd, pick_odd = self.ab_odd_one_out(current)

        @minqlx.next_frame
        def failed():
            if job is self.ab_job and self.ab_pending is job:
                self.ab_pending = None
                self.msg("^1Balance failed^7 (see log).")

        @minqlx.thread
        def plan():
            try:
                teams, info, sit_out = self.ab_plan(before, odd, gt, repeat, why, pick_odd, refresh)
            except Exception:
                self.logger.exception("Auto-balance failed")
                failed()
                return
            apply(teams, info, sit_out)

        @minqlx.next_frame
        def apply(teams: Lineup, info: BalanceInfo, sit_out: int | None) -> None:
            if job is not self.ab_job:      # a newer start balance, or the match has started
                return
            if self.game.state != phase:
                # The countdown was called off or began after "!autobalance now" in warmup
                # (the next countdown starts afresh), or the match began and its late
                # game_start hook will say that qlstats was too slow.
                return
            self.ab_pending = None
            if not manual and not self.ab_enabled():    # auto-balance was turned off meanwhile
                return
            live = self.playing()
            if line_up(live.values()) != before:
                self.ab_begin(job, manual, why, refresh=False)
                return

            earlier = self.ab_log["start"] if repeat else None
            self.ab_new_match(keep_moved=repeat)    # a repeated countdown keeps track of who was already moved
            info["manual"] = manual
            info["repeat"] = repeat
            if earlier:     # the log keeps how the teams were built before this adjustment
                info["earlier"] = {k: earlier.get(k) for k in ("mode", "reason", "moved", "specced", "earlier")}
            self.ab_log["start"] = info
            if info["guessed"] and not repeat:     # later adjustments are silent
                if info["guessed"] == len(before):
                    self.msg("^3qlstats does not answer^7 and nobody has a rating: teams not rebuilt.")
                else:
                    self.msg(f"^3qlstats does not answer^7: ^6{info['guessed']}^7 without a rating "
                             f"count as ^6{self.cvar_int('qlx_mybalance_default_rating')}^7.")

            if sit_out is not None or any(before[sid] != target for sid, target in teams.items()):
                self.ab_drop_suggestion()
            if sit_out is not None:
                live[sit_out].put("spectator")
                self.ab_wait_add(live[sit_out], front=True)     # first in line for the next spot
            for sid, target in teams.items():
                if before[sid] != target:
                    live[sid].put(target)
            self.ab_balanced = dict(teams)      # from here on the teams are locked for the countdown
            self.ab_report(before, teams, sit_out, gt, info)

        self.ab_pending = job
        self.ab_pending_repeat = repeat
        plan()

    def ab_odd_one_out(self, current):
        """With an odd number of players one sits out. Returns (his steam id, False):
        the one who went from spec into a team last. Or (None, True) if nobody was seen
        joining: ab_plan then chooses on ratings, never on a place in a list."""
        if len(current) % 2 == 0:
            return None, False
        last = max(current.values(), key=lambda p: (self.ab_join_time(p), p.steam_id))
        if self.ab_join_time(last) > 0:
            return last.steam_id, False
        return None, True

    def ab_plan(
        self, before: Lineup, odd: int | None, gt: str, repeat: bool, why: str | None, pick_odd: bool,
        refresh: bool,
    ) -> tuple[Lineup, BalanceInfo, int | None]:
        """Worker thread: fetch the ratings and work out the teams for the start balance.

        before: {steam_id: team} as it is now. odd: the player who sits out, if that is
        known; pick_odd: there is one, but he is still to be chosen (on ratings).
        Returns ({steam_id: team} for those who play, info for the match log, the
        player who sits out). Without an answer from qlstats it works with what is known.
        info["mode"]: "kept" (the teams were not rebuilt), "keep" for a repeat (the
        smallest change), or else the mode of ab_start_mode."""
        # A repeat or a new try comes moments after the last lookup: then only players
        # without a fresh rating are looked up.
        ok = self.ab_fetch_in_time(list(before), gt, refresh=refresh and not repeat)
        info: BalanceInfo = {
            "mode": "", "reason": "", "ratings_ok": ok, "moved": [], "specced": None,
            "guessed": sum((s, gt) not in self.ab_ratings for s in before),
        }

        if pick_odd:
            odd = self.ab_choose_odd(list(before), gt)
        if odd is not None:
            info["odd_sid"] = str(odd)
            info["odd_rule"] = "ratings (join order unknown)" if pick_odd else "joined last"
        current = {s: team for s, team in before.items() if s != odd}
        sids = sorted(current, key=lambda s: (-self.ab_rating(s, gt), s))
        if repeat:
            mode, reason = "keep", why or "countdown restarted"
        else:
            mode, reason = self.ab_start_mode(sids, gt)
        stats = self.ab_team_stats(before, gt)
        info.update(mode=mode, reason=reason, before=stats)

        # Not a single rating to go on: the teams stay as they are, and if the numbers are
        # uneven those who joined the larger team last move over.
        if info["guessed"] == len(before):
            red = [s for s, team in current.items() if team == "red"]
            blue = [s for s, team in current.items() if team == "blue"]
            larger, other = (red, "blue") if len(red) > len(blue) else (blue, "red")
            larger.sort(key=lambda s: self.ab_teamjoin.get(s, 0))
            info.update(mode="kept", reason="no ratings, qlstats does not answer")
            return current | {s: other for s in larger[len(current) // 2:]}, info, odd

        # After an even match, teams that already follow the rules and are close enough stay as they are.
        top = [current[s] for s in sids[:4]]
        valid_top = top[0] != top[1] and top.count("red") == len(top) // 2
        if (mode == "keep" and not repeat and valid_top and odd is None and stats["red"] == stats["blue"]
                and stats["avg_gap"] < self.cvar_int("qlx_mybalance_keep_gap")):
            info["mode"] = "kept"
            return current, info, odd

        ratings = [self.ab_rating(s, gt) for s in sids]
        options = find_team_splits(ratings)
        previous = self.ab_prev_match["teams"] if self.ab_prev_match else {}
        teams, _, _ = choose_team_split(options, sids, ratings, mode, current, previous)
        info["options"] = len(options)
        return teams, info, odd

    def ab_start_mode(self, sids: list[int], gt: str) -> tuple[str, str]:
        """How much should be shaken up? Decided by the previous match only.
        Returns (mode for choose_team_split, reason for the match log)."""
        prev = self.ab_prev_match
        if not prev or prev.get("gametype") != gt:
            return "random", "fresh start"
        stayed = sum(1 for s in sids if s in prev["teams"])
        if stayed * 2 < len(sids):
            return "random", "fresh start, mostly new players"
        score = f"{prev['red']}-{prev['blue']}"
        margin = abs(prev["red"] - prev["blue"])
        if gt in ROUND_GAMETYPES:
            even = self.cvar_int("qlx_mybalance_even_margin")
            blowout = self.cvar_int("qlx_mybalance_blowout_margin")
        else:   # frags or captures: use the same proportions as 3 and 5 rounds out of 15
            total = max(1, prev["red"] + prev["blue"])
            even, blowout = 0.2 * total, 0.33 * total
        if margin <= even:
            return "keep", f"last match was even, {score}"
        if margin >= blowout:
            return "mix", f"last match was one-sided, {score}"
        return "random", f"last match {score}"

    def ab_choose_odd(self, steam_ids: list[int], gt: str) -> int:
        """Odd number, and nobody was seen joining a team (the plugin was loaded with the
        players already in). Nobody is picked for his place in a list: the one whose
        sitting out leaves the most even teams does, then the lower rating."""
        evenness = {}   # rating -> (level, avg_gap) of the best teams without a player of that rating

        def key(sid):
            rating = self.ab_rating(sid, gt)
            if rating not in evenness:
                rest = sorted((self.ab_rating(s, gt) for s in steam_ids if s != sid), reverse=True)
                options = find_team_splits(rest)
                evenness[rating] = (round(min(o.level for o in options), 2), round(min(o.avg_gap for o in options), 2))
            return (*evenness[rating], rating, sid)

        return min(steam_ids, key=key)

    @minqlx.next_frame
    def ab_report(self, before: Lineup, planned: Lineup, odd: int | None, gt: str, info: BalanceInfo) -> None:
        """One frame after the start balance moved the players: check that the teams
        came out as planned, tell those who were moved and write the chat line."""
        if self.ab_log["start"] is not info or self.game.type_short != gt:
            return
        live = self.playing()
        actual = line_up(live.values())
        stats = self.ab_team_stats(actual, gt)
        info["after"] = stats
        if odd is not None and odd not in live:
            player = self.player(odd)
            if player and player.team == "spectator":
                info["specced"] = str(odd)
                player.tell("^7Odd number: you wait in spec, first in line, and join when one more player does.")
        for sid, team in planned.items():
            if before[sid] != team and actual.get(sid) == team:
                self.ab_moved.add(sid)
                info["moved"].append(str(sid))
                live[sid].center_print(f"You were moved to the {team} team")
        if actual != planned:
            if actual.keys() - {odd} != planned.keys() and self.ab_locked():
                # Someone joined or left between apply and this frame. Keep the
                # lock so that the outstanding roster check can still run.
                if self.ab_recheck is None:
                    self.ab_roster_changed()
                return
            self.ab_balanced = None     # not what was planned: no lock, and the next countdown starts over
            self.msg("^1Balance incomplete^7: check teams.")
            return
        # One line per match start, later adjustments are silent. Without any rating the
        # averages say nothing: apply has said that the teams are not rebuilt.
        if not info.get("repeat") and info["guessed"] < len(before):
            self.msg(f"^6Balanced^7: ^1{stats['avg_red']} ^7vs ^4{stats['avg_blue']}")

    def ab_team_stats(self, team_of: Lineup, gt: str) -> TeamStats:
        """Numbers describing a line-up. team_of: {steam_id: "red"|"blue"}."""
        red = sorted((self.ab_rating(s, gt) for s, t in team_of.items() if t == "red"), reverse=True)
        blue = sorted((self.ab_rating(s, gt) for s, t in team_of.items() if t == "blue"), reverse=True)
        avg_red = sum(red) / len(red) if red else 0
        avg_blue = sum(blue) / len(blue) if blue else 0
        n = min(len(red), len(blue))
        level = sum(abs(a - b) for a, b in zip(red, blue)) / n if n else 0
        return {"red": len(red), "blue": len(blue), "avg_red": round(avg_red), "avg_blue": round(avg_blue),
                "avg_gap": round(abs(avg_red - avg_blue), 1), "level_gap": round(level, 1)}

    def ab_locked(self):
        """Has the start balance built the teams, with the countdown still running? Then they are locked."""
        return self.ab_balanced is not None and self.ab_enabled() and self.game.state == "countdown"

    def ab_roster_changed(self):
        """Someone joined or left a team during the countdown. Teams the start balance
        has built get a new look: the smallest change that works. If none are built
        or being built (there were too few players, say), they are built now."""
        if self.ab_enabled() and self.game.state == "countdown":
            token = self.ab_recheck = object()
            minqlx.delay(RECHECK_DELAY)(self.ab_recheck_now)(token)     # a moment, so several changes become one

    def ab_recheck_now(self, token):
        if token is not self.ab_recheck or not self.ab_enabled() or self.game.state != "countdown":
            return
        self.ab_recheck = None
        if self.ab_balanced is None:
            if self.ab_pending is None:
                self.ab_start_balance()
        elif line_up(self.playing().values()) != self.ab_balanced:
            self.ab_start_balance(why="players changed")

    @minqlx.delay(5)
    def autoshuffle(self, job):
        if job is not self.ab_job or self.game.state != "countdown" or self.ab_enabled():
            return
        self.center_print("*autoshuffle*")
        self.msg("^7Autoshuffle...")
        self.shuffle()

        if "balance" in minqlx.Plugin._loaded_plugins:
            self.msg("^7Balancing on skill ratings...")
            balance = minqlx.Plugin._loaded_plugins["balance"]
            teams = self.teams()
            gt = self.game.type_short
            players = {p.steam_id: gt for p in teams["red"] + teams["blue"]}
            balance.add_request(players, balance.callback_balance, minqlx.CHAT_CHANNEL)
        else:
            self.msg("^7Couldn't balance on skill, make sure ^6balance^7 is loaded.")

    def autoshuffle_on(self):
        """Will the old autoshuffle run at the next match start? Only where auto-balance is not used."""
        return (self.cvar_int("qlx_mybalance_autoshuffle") != 0 and not self.ab_enabled()
                and self.game.type_short not in ("ffa", "duel", "race"))

    def handle_vote_called(self, caller, vote, args):
        if vote.lower() != "shuffle":
            return
        if self.autoshuffle_on():
            self.msg("^7Callvote shuffle ^1DENIED ^7since the server will ^3autoshuffle ^7on match start.")
            return minqlx.RET_STOP_ALL
        # From the countdown on the teams are auto-balance's: a shuffle would undo them, and so would
        # the balance plugin's own balance that follows a passed shuffle vote (qlx_balanceAuto).
        if self.ab_enabled() and self.game.state in ("countdown", "in_progress"):
            caller.tell("^7Callvote shuffle is only allowed in warmup: auto-balance takes care of the teams.")
            return minqlx.RET_STOP_ALL

    def cancel_shuffle_vote(self):
        """Call off a shuffle vote under way. Configstring 9 holds the vote; force_vote
        is False if there is none."""
        if minqlx.get_configstring(9).partition(" ")[0].lower() == "shuffle" and minqlx.force_vote(False):
            self.msg("^7Shuffle vote cancelled: auto-balance takes care of the teams.")

    def handle_vote_ended(self, votes, vote, args, passed):
        # The balance plugin follows a passed shuffle vote with a balance on its own ratings
        # (qlx_balanceAuto), 3.5 s later: by then the countdown may have begun. RET_STOP keeps
        # it from running; the start balance builds the teams anyway.
        if passed and vote.lower() == "shuffle" and self.ab_enabled():
            return minqlx.RET_STOP

    # ---- During the match: uneven teams ----------------------------------------

    def start_uneven_check(self, player, new):
        """CTF and TDM, after a team switch: uneven teams get qlx_mybalance_uneven_time
        seconds to sort themselves out, then the uneven-teams pass runs. The chat hears of
        it once: not again for each switch while a check is pending, and not while a pass
        is under way (the switch is its own spec, and its next step evens the teams)."""
        pending = self.uneven_job is not None
        self.uneven_job = None
        teams = self.teams()
        diff = len(teams["red"]) - len(teams["blue"])
        if not diff or (abs(diff) == 1 and self.odd_action() == "ignore"):
            return
        delay = max(0, self.cvar_int("qlx_mybalance_uneven_time"))
        if not pending and not self.balance_lock.locked():
            self.msg(f"^7Uneven teams. Checking again in ^6{delay}^7 seconds.")
        job = self.uneven_job = object()
        bigger = "red" if diff > 0 else "blue"
        if new == bigger and abs(diff) == 1 and self.odd_action() == "spec":
            # He made the teams uneven himself: held where he stands until the check.
            self.hold_player(job, delay * 10, player.steam_id, new, player.position())
        else:
            minqlx.delay(delay)(self.run_uneven_check)(job)

    def run_uneven_check(self, job):
        """The wait is over: run the uneven-teams pass, unless a newer check replaced this one."""
        if job is self.uneven_job and self.match_running():
            self.uneven_job = None
            self.uneven_teams_pass()

    def hold_player(self, job, ticks, sid, team, pos):
        """Keep a player at pos until the check runs, one call per tick of 0.1 seconds.
        Stops if he leaves that team: his team_switch then starts a new check."""
        if job is not self.uneven_job or not self.match_running():
            return
        if ticks <= 0:
            self.run_uneven_check(job)
            return
        player = self.player(sid)
        if not player or player.team != team:
            return
        player.position(x=pos[0], y=pos[1], z=pos[2])
        player.velocity(x=0, y=0, z=0)
        if ticks % 10 == 0:
            player.center_print(f"^7Teams are uneven. ^6{ticks // 10}^7s until check.")
        minqlx.delay(0.1)(self.hold_player)(job, ticks - 1, sid, team, pos)

    @minqlx.thread
    def uneven_teams_pass(self, window=None):
        """The uneven-teams pass (a worker thread): make the numbers on the two teams equal again.

        One player at a time. An even difference: a player is moved across. An odd
        one: odd_action() says what happens to the player who is over. Waiting players
        take free spots first (see apply_team_action). Each action is
        carried out on the main thread and waited for before the next player is
        picked. Started at a round countdown (window: that countdown's round_window)
        it ends, once the numbers are even and nobody was left out of the count to get
        there, with the check for a rating swap. Without a window it runs at once.

        One pass at a time: a pass that finds another under way leaves it to that one,
        which then runs once more on the teams as they are by then.
        """
        epoch = self.ab_epoch
        if window is not None:
            # Wait until 0.8 seconds before the round starts, so that whoever joins or
            # leaves during the countdown counts and the move still lands in time.
            delay_cvar = "g_freezeRoundDelay" if self.game.type_short == "ft" else "g_roundWarmupDelay"
            time.sleep(max(self.get_cvar(delay_cvar, int) / 1000 - 0.8, 0))
            if window is not self.round_window:
                return
        self.pass_again = True      # set first, so that a pass that is just finishing sees it
        if not self.balance_lock.acquire(False):
            return
        self.pass_again = False     # this pass sees the teams as they are now
        try:
            excluded_ids = set()    # not counted: the odd player we leave alone ("ignore") or have slain
            handled_ids = set()     # acted on in this pass: being offered one of them again means no progress
            stuck_diff = None       # team difference before the last move or spec
            for _ in range(PASS_STEPS):
                if not self.match_running() or epoch is not self.ab_epoch:
                    return
                teams = self.teams()
                if len(teams["red"]) + len(teams["blue"]) <= 1 or self.score_limit_reached():
                    return

                eligible = {team: [p for p in teams[team] if p.steam_id not in excluded_ids]
                            for team in ("red", "blue")}
                diff = len(eligible["red"]) - len(eligible["blue"])
                if diff == 0:
                    if excluded_ids or window is None:
                        return
                    break
                if diff == stuck_diff:
                    self.echo("the last action had no effect, stopping this pass")
                    return
                last = self.pick_last(eligible)
                if not last:
                    return
                if last.steam_id in handled_ids:
                    self.echo(f"{last.name} was already handled, stopping this pass")
                    return

                # An even difference: one player moves across. An odd one: a player is over.
                action = "move" if diff % 2 == 0 else self.odd_action()
                if action == "ignore":
                    excluded_ids.add(last.steam_id)
                    continue
                target = ("blue" if diff > 0 else "red") if action == "move" else "spectator"

                changed = self.run_in_frame("team action", self.apply_team_action,
                                            epoch, teams, last, action, target, handled_ids)
                if changed is None:
                    return      # it failed or timed out: trying again would only fill the console
                if changed is not True:     # not done, or a waiting player took the spot: look again
                    time.sleep(STEP_PAUSE)
                    continue
                handled_ids.add(last.steam_id)
                if action == "slay":    # slaying does not take a player off his team
                    excluded_ids.add(last.steam_id)
                stuck_diff = diff if action in ("move", "spec") else None
                time.sleep(STEP_PAUSE)
            else:
                self.echo("balancing stopped after retry limit (manual switches?)")
                return
        except Exception:
            if self.game is not None:
                raise
            return      # no game: the next map has begun to load, so this match is over
        finally:
            self.balance_lock.release()
            if self.pass_again:
                self.pass_again = False
                self.balance_again()
        # A slow rating lookup must not block the headcount check at round start.
        self.ab_swap(epoch, window, teams)

    @minqlx.next_frame
    def balance_again(self):
        """A pass was left out while another ran: a waiting player takes a spot that came
        free meanwhile (that is not done during a pass), then a new pass runs."""
        self.ab_fill_spots()
        self.uneven_teams_pass()

    def apply_team_action(self, epoch, teams, last, action, target, handled=()):
        """Main thread: carry out what the uneven-teams pass chose for `last`, unless
        the teams or the rules have changed since. Returns whether it was done, or
        "filled" if waiting players took the free spots instead. handled: the players
        this pass has dealt with, who are not put back."""
        if not self.match_running() or epoch is not self.ab_epoch:
            return False
        live = self.playing()
        if line_up(live.values()) != line_up(teams["red"] + teams["blue"]):
            return False
        if action != "move" and action != self.odd_action():
            return False
        # A spot that opened just now goes to the waiting line first (the late team_switch of
        # whoever left has not given it yet). Not a lone player in place of a move, though:
        # that leaves the numbers odd, so someone would sit out instead.
        waiting = [p for p in self.ab_wait_list()[0] if p.steam_id not in handled]
        if (action != "move" or len(waiting) > 1) and self.ab_fill_spots(prompt=False, skip=handled):
            return "filled"
        player = live[last.steam_id]
        source = player.team
        if action == "slay":
            player.health = 0
            if self.game.type_short in ROUND_GAMETYPES:
                self.slayed_round = self.ab_round
        else:
            self.ab_drop_suggestion()
            player.put(target)
            if action == "spec":
                self.ab_expected.add(player.steam_id)
                if self.ab_wait_active():   # first in line when a spot opens or another player joins
                    self.ab_wait_add(player, front=True)
                    player.tell("^7Uneven teams: you wait in spec, first in line, and join when one more player does.")
                else:
                    player.tell("^7You were moved to spec to even the teams.")
        self.note_team_action(player, action, source, target)
        return True

    def note_team_action(self, player, action, source, target):
        """The uneven-teams pass has dealt with a player: keep the books and say so in the chat."""
        if action == "move":
            self.ab_moved.add(player.steam_id)    # preferably not moved again this match
            self.ab_moved_midmatch.add(player.steam_id)
            self.ab_note_event(player, "plugin_move", target)
            outcome = f"to {target}"
        elif action == "spec":
            self.ab_note_event(player, "plugin_spec", source)
            outcome = "to spec"
        else:
            self.ab_note_event(player, "plugin_slay", source)
            outcome = "slain"
        if not self.ab_announced(player.steam_id, outcome):
            self.msg(f"^6Teams^7: {player.name}^7 {outcome}.")

    def ab_announced(self, sid, outcome):
        """Did this round's "Next round" line say just that would happen to him? Then
        there is no second line when it does."""
        warned_round, warned = self.ab_warned
        return warned_round == self.ab_round and warned.get(sid) == outcome

    def odd_action(self):
        """What happens to the odd player right now: "spec", "slay" or "ignore"."""
        if self.prevent or self.slayed_round == self.ab_round:
            return "ignore"
        return self.last_setting()

    def last_setting(self):
        """The !last action as it is carried out: "slay" becomes "spec" while anti_rape is loaded."""
        if self.last_action == "slay" and "anti_rape" in minqlx.Plugin._loaded_plugins:
            return "spec"
        return self.last_action

    def score_limit_reached(self):
        """A team has reached the limit: the match is over, nobody needs to be moved."""
        name = SCORE_LIMITS.get(self.game.type_short)
        if name is None:
            return False
        limit = getattr(self.game, name)
        return limit > 0 and limit in (self.game.blue_score, self.game.red_score)

    def pick_last(self, teams):
        """The player to deal with when the numbers are uneven ("the last one"), or None.
        With auto-balance on, ab_pick_player chooses. Otherwise the classic rule: the
        lowest score, or whoever joined a team last while nothing has been scored.

        Only asked during a match: by the uneven-teams pass, and by the forecast at a round
        countdown. Not match_running(): round 1's countdown can come before the state turns "in_progress"."""
        if self.ab_enabled():
            return self.ab_pick_player(teams)

        red, blue = teams["red"], teams["blue"]
        if len(red) == len(blue):
            return None
        bigger_team = red if len(red) > len(blue) else blue
        if self.game.red_score + self.game.blue_score >= 1:
            return min(bigger_team, key=lambda p: (self.score_of(p), -self.ab_join_time(p), p.steam_id))
        last = max(bigger_team, key=lambda p: (self.ab_join_time(p), p.steam_id))
        # Nobody was seen joining (plugin loaded with the players in): nobody is picked, and
        # the teams stay uneven until there is a score to go by.
        return last if self.ab_join_time(last) > 0 else None

    def ab_pick_player(self, teams):
        """Who is moved across, or sits out, when the numbers are uneven mid-match?

        This only makes the choice that the uneven-teams pass needs anyway. It goes
        in favour of the team that is behind on score: that team should end up with
        a small plus on rating.
        """
        red, blue = list(teams["red"]), list(teams["blue"])
        diff = len(red) - len(blue)
        if diff == 0:
            return None
        source, other, source_name = (red, blue, "red") if diff > 0 else (blue, red, "blue")
        gt = self.game.type_short
        trailing = self.ab_trailing()

        def avg(team):
            return sum(self.ab_rating(p.steam_id, gt) for p in team) / len(team) if team else 0

        def value(p, moves):
            """How the teams compare once p has left the bigger team (moves: for the other one)."""
            src = [q for q in source if q.steam_id != p.steam_id]
            gap = avg(src) - avg(other + [p] if moves else other)
            return gap_value(gap if source_name == "red" else -gap, trailing)

        # A later joiner on the larger team gives up the spot first, even
        # after several rounds. Scores and ratings cannot override join order.
        # With "spec" one on the smaller team goes before a starter; the pass
        # then moves a player across.
        if abs(diff) % 2:
            joined = [p for p in source if p.steam_id in self.ab_newcomers]
            if not joined and self.odd_action() == "spec":
                joined = [p for p in other if p.steam_id in self.ab_newcomers]
            if joined:
                # get: on the pass's thread the main thread can drop one of them meanwhile.
                return max(joined, key=lambda p: self.ab_newcomers.get(p.steam_id, 0))

        played = (self.game.red_score + self.game.blue_score) >= 1
        if played:
            ranked = sorted(source, key=lambda p: (self.score_of(p), -self.ab_join_time(p), p.steam_id))
        else:
            ranked = sorted(source, key=lambda p: (-self.ab_join_time(p), p.steam_id))

        if abs(diff) % 2 == 0:
            # Someone moves across. Nobody is moved twice in one match if it can be avoided.
            candidates = [p for p in ranked if p.steam_id not in self.ab_moved] or ranked
            return min(candidates, key=lambda p: value(p, moves=True))

        size = max(1, self.cvar_int("qlx_mybalance_last_pool"))
        if played:
            pool = ranked[:size]
        else:
            # No round played yet, so "last" is who went into a team last. Players who were
            # already in when the plugin was loaded all count as earlier, in no order: if
            # nobody was seen joining, the whole team is looked at, not the end of a list.
            known = [p for p in ranked if self.ab_join_time(p) > 0]
            pool = known[:size] if known else ranked
        return min(pool, key=lambda p: value(p, moves=False))

    def ab_join_time(self, player):
        """When we saw this player go from spec into a team. 0 = not seen: he was already
        playing when the plugin was first loaded, so he joined before everyone we did see.
        Switching between red and blue does not change it."""
        return self.ab_teamjoin.get(player.steam_id, 0)

    @staticmethod
    def score_of(player):
        """His score. minqlx reads it live, so a worker thread still holding a player
        who has just left gets no stats: he counts as 0."""
        stats = player.stats
        return stats.score if stats else 0

    def ab_trailing(self):
        """The team that is behind on score, or None when it is level."""
        red, blue = self.game.red_score, self.game.blue_score
        if red == blue:
            return None
        return "red" if red < blue else "blue"

    def cmd_last_action(self, player, msg, channel):
        anti_rape = "anti_rape" in minqlx.Plugin._loaded_plugins
        if len(msg) < 2:
            if self.last_action == "slay" and anti_rape:
                channel.reply("^7The current action is ^6slay^7, but will ^6spec^7 since ^6anti_rape^7 is active.")
            else:
                channel.reply(f"^7The current action when teams are uneven is: ^6{self.last_action}^7.")
            return

        action = msg[1].lower()
        if action not in ("slay", "spec", "ignore"):
            return minqlx.RET_USAGE

        self.last_action = action
        if action == "slay" and anti_rape:
            channel.reply("^7Action has been set to ^6slay^7, but will ^6spec^7 because ^6anti_rape^7 is loaded.")
        else:
            channel.reply(f"^7Action has been succesfully changed to: ^6{action}^7.")

    def cmd_prevent_last(self, player, msg, channel):
        # CTF and TDM have no rounds to end it, so there it would last the whole match.
        if self.game.type_short in UNEVEN_TIMER_GAMETYPES:
            channel.reply("^7!prevent does not work in CTF and TDM. Use ^6!last ignore^7 instead.")
            return
        self.prevent = True
        self.prevent_round = None       # handle_round_start sets the round it is for
        channel.reply("^7You will prevent the last player to be acted on at the start of next round.")

    # ---- During the match: one swap when the ratings have drifted --------------

    def cmd_teams(self, player, msg, channel):
        """With auto-balance on, !teams is answered here: with our ratings, and with what
        this plugin will do anyway, so that no second plugin suggests swaps of its own.
        Also who is waiting to join."""
        if not self.ab_enabled():
            return None     # the standard balance plugin answers
        gt = self.game.type_short
        teams = self.teams()
        if not teams["red"] or not teams["blue"]:
            channel.reply("^7Both teams need players.")
            return minqlx.RET_STOP
        red, blue = (round(sum(self.ab_rating(p.steam_id, gt) for p in teams[team]) / len(teams[team]))
                     for team in ("red", "blue"))
        lead = "^1" if red > blue else "^4"
        channel.reply(f"^1{red} ^7vs ^4{blue}^7 - DIFFERENCE: {lead}{abs(red - blue)}")
        limit = self.cvar_int("qlx_mybalance_swap_gap")
        if self.game.state != "in_progress":
            channel.reply("^7The teams are balanced at the start of the match.")
        elif gt not in ROUND_GAMETYPES or limit <= 0:
            channel.reply("^7No swaps during this match.")
        elif self.prevent and self.prevent_round is None:   # prevent_round is set once its round starts
            channel.reply("^7No swap at the next round start (^6!prevent^7).")
        elif len(teams["red"]) != len(teams["blue"]):
            # The !last setting, not odd_action(): a slay or !prevent in the round under way does
            # not hold the next one. After a slay or "ignore" the uneven-teams pass makes no swap.
            if (len(teams["red"]) - len(teams["blue"])) % 2 == 0 or self.last_setting() == "spec":
                channel.reply("^7Uneven teams: the next round start evens them first (see ^6!last^7), "
                              "a swap can only come after that.")
            else:
                channel.reply(f"^7Uneven teams: with ^6!last {self.last_setting()}^7 they stay uneven, so no swap.")
        elif self.ab_swap_plan(teams["red"], teams["blue"]):
            # Not which two: that depends on the score at the round start.
            channel.reply("^6Next round^7: two players swap teams.")
        else:
            channel.reply(f"^7No swap planned. One only comes after players come or go, "
                          f"with a difference over {limit}.")
        if self.ab_wait_active():
            fresh, stale = self.ab_wait_list()
            if fresh or stale:      # in the order they get a spot
                channel.reply("^7Waiting to join: " + "^7, ".join(p.name for p in fresh + stale) + "^7.")
        return minqlx.RET_STOP

    def ab_swap(self, epoch, window, teams):
        """Part of the uneven-teams pass (its thread, at a CA or FT round countdown): the
        numbers are even now, so if players came or went since the last check, see
        whether one swap is needed."""
        try:
            change = self.ab_dirty
            if window is not self.round_window or self.prevent or not change or not self.ab_enabled():
                return
            red, blue = list(teams["red"]), list(teams["blue"])
            gt = self.game.type_short
            # Ratings do not change during a match (qlstats updates them when one ends), so only
            # players without any are looked up: a newcomer whose lookup when he joined has not
            # come back, or a player who counted as the default at the start while qlstats was down.
            # Only once per change: a slow answer would come after the round start every round.
            missing = [p.steam_id for p in red + blue if (p.steam_id, gt) not in self.ab_ratings]
            if self.ab_swap_failed is not change and not self.ab_fetch_ratings(missing, gt, timeout=2):
                self.ab_swap_failed = change
                return                      # still a rating missing: wait a round, then go on with the default
            if window is not self.round_window or change is not self.ab_dirty:
                return
            swap = self.ab_swap_plan(red, blue)
            self.run_in_frame("swap", self.apply_swap, epoch, window, change, red + blue, swap)
        except Exception:
            if self.game is not None:   # no game: the next map has begun to load, the match is over
                self.logger.exception("Swap check failed")

    def ab_swap_plan(self, red, blue, skip=()):
        """The numbers are even, but did the comings and goings leave one team clearly
        stronger? Returns the one swap that fixes it best as (red player, blue player),
        or None if none is called for.

        Only after a player has left or joined mid-match, only when the average ratings
        differ by more than qlx_mybalance_swap_gap, and never a player who was already
        moved across during this match. The gap comes first; among swaps that are about
        as good, one that keeps the two best players apart is taken, then low scores.
        A player we have no rating for counts as the default."""
        limit = self.cvar_int("qlx_mybalance_swap_gap")
        gt = self.game.type_short
        if limit <= 0 or not self.ab_dirty or not self.ab_enabled() or gt not in ROUND_GAMETYPES:
            return None
        if len(red) != len(blue) or len(red) < 2:
            return None
        # ab_swap goes on with the default only after it has waited a round for a missing rating:
        # before that, a forecast on the default could announce a swap that does not come.
        missing = any((p.steam_id, gt) not in self.ab_ratings for p in red + blue)
        if missing and self.ab_swap_failed is not self.ab_dirty:
            return None

        def rating(p):
            return self.ab_rating(p.steam_id, gt)

        size = len(red)
        gap = (sum(rating(p) for p in red) - sum(rating(p) for p in blue)) / size     # in favour of red
        if abs(gap) <= limit:
            return None
        trailing = self.ab_trailing()
        red_ids = {p.steam_id for p in red}
        # A swap that puts both members of a newly joined pair on one side would cost an
        # original player his spot, or his team, if one of the pair left afterwards.
        new_red = {p.steam_id for p in red if p.steam_id in self.ab_newcomers}
        new_blue = {p.steam_id for p in blue if p.steam_id in self.ab_newcomers}
        best_two = {p.steam_id for p in sorted(red + blue, key=lambda p: (-rating(p), p.steam_id))[:2]}
        together_now = len(best_two & red_ids) != 1
        options = []
        for r in red:
            if r.steam_id in self.ab_moved_midmatch or r.steam_id in skip:
                continue
            for b in blue:
                if b.steam_id in self.ab_moved_midmatch or b.steam_id in skip:
                    continue
                if new_red and new_blue:
                    if len(new_red) == 1 and r.steam_id in new_red and b.steam_id not in new_blue:
                        continue
                    if len(new_blue) == 1 and b.steam_id in new_blue and r.steam_id not in new_red:
                        continue
                new_gap = gap - 2 * (rating(r) - rating(b)) / size
                if abs(new_gap) > abs(gap) - SWAP_MIN_GAIN:
                    continue
                # Swapping exactly one of the two best changes whether they share a team.
                together = together_now != ((r.steam_id in best_two) != (b.steam_id in best_two))
                options.append(SwapOption(gap_value(new_gap, trailing), r, b, together))
        if not options:
            return None
        best = min(options, key=lambda o: o.value)
        close = [o for o in options if o.value <= best.value + LEVEL_TOLERANCE]
        pick = min(close, key=lambda o: (o.together, self.score_of(o.red) + self.score_of(o.blue), o.value))
        return pick.red, pick.blue

    def apply_swap(self, epoch, window, change, players, swap):
        """Only acknowledge a decision while its countdown and roster are still current."""
        if (not self.match_running() or epoch is not self.ab_epoch or self.prevent or not self.ab_enabled()
                or window is not self.round_window or change is not self.ab_dirty):
            return False
        live = self.playing()
        if line_up(live.values()) != line_up(players):
            return False
        if swap is None:
            self.ab_dirty = None
            return True
        r, b = swap
        self.ab_drop_suggestion()
        live[r.steam_id].put("blue")
        live[b.steam_id].put("red")
        self.ab_dirty = None
        self.ab_moved.update((r.steam_id, b.steam_id))
        self.ab_moved_midmatch.update((r.steam_id, b.steam_id))
        self.ab_note_event(r, "plugin_swap", "blue", "red")
        self.ab_note_event(b, "plugin_swap", "red", "blue")
        if not self.ab_announced(r.steam_id, (r.steam_id, b.steam_id)):
            self.msg(f"^6Teams^7: swap {r.name}^7/{b.name}^7.")
        live[r.steam_id].center_print("You were moved to the blue team")
        live[b.steam_id].center_print("You were moved to the red team")
        return True

    # ---- Joining while the teams must stay even: the waiting line --------------

    def handle_team_switch_attempt(self, player, old, new):
        """A spectator wants to join mid-match. Uneven numbers: he fills the smaller team.
        Even numbers: nobody joins alone. He waits until a second player wants in
        (then one goes to each team) or until a spot is free. Nobody can switch
        between red and blue.

        The same goes for the rest of the countdown once the start balance has
        built the teams."""
        if new == "spectator":  # he wants to watch: an old place in line must not put him back in
            self.ab_wait_remove(player.steam_id)
        if player.steam_id in self.restricted and new in JOIN_REQUESTS:
            player.tell("^6Your rating only allows you to spectate.")
            return minqlx.RET_STOP_ALL
        if not self.ab_wait_active():
            if old == "spectator" and new in JOIN_REQUESTS:
                # Noted now: his team_switch comes late, maybe after the countdown has begun.
                self.ab_teamjoin[player.steam_id] = time.time()
            return
        if old in ("red", "blue") and new in JOIN_REQUESTS:
            when = "until the match starts" if self.ab_locked() else "during the match"
            player.tell(f"^7Teams are locked {when}.")
            return minqlx.RET_STOP_ALL
        if old != "spectator" or new not in JOIN_REQUESTS:
            return
        # Already waiting (asked within the join window): the chat has heard of him.
        known = any(p.steam_id == player.steam_id for p in self.ab_wait_list()[0])
        # A disconnect schedules a fill for the next frame. Honour the
        # queue even if a new join attempt gets here first.
        if self.ab_waiting:
            if any(sid == player.steam_id for sid, _ in self.ab_waiting):
                self.ab_wait_add(player)    # he asks again: fresh, so he is not passed over
            self.ab_fill_spots(prompt=False)    # a spot that stays free is his
            if player.steam_id in self.playing():
                return minqlx.RET_STOP_ALL
        teams = self.teams()
        red, blue = len(teams["red"]), len(teams["blue"])
        limit = int(self.game.teamsize)
        if limit and min(red, blue) >= limit:   # full: the server says so itself
            return
        if red != blue:                 # a spot is free: he takes it
            target = "red" if red < blue else "blue"
            self.ab_place_joiner(player, target)
            player.tell(f"^7You were placed on {TEAM_LABEL[target]}^7.")
            return minqlx.RET_STOP_ALL
        fresh, stale = self.ab_wait_list()
        others = [w for w in fresh if w.steam_id != player.steam_id]
        if not others:                  # even teams: nobody joins alone
            self.ab_wait_add(player)
            self.ab_cache_ratings([player.steam_id])
            player.tell("^7Teams are even: you are first in line and join when one more player does.")
            if not known:
                minqlx.delay(ANNOUNCE_WAIT)(self.ab_announce_wait)(player.steam_id)
            self.ab_wait_prompt([w for w in stale if w.steam_id != player.steam_id],
                                "A player wants to join: press join to get in.")
            return minqlx.RET_STOP_ALL
        self.ab_pair_in(others[0], player, teams)
        return minqlx.RET_STOP_ALL

    def ab_announce_wait(self, sid):
        """A while after he began to wait: if he still does, the chat hears of it, so that
        other spectators know one more press of join gets two in. Not at once: when many
        join together, as a countdown begins, the second one mostly comes within a second."""
        if self.game is None or not self.ab_wait_active():  # the next map is loading, or the line is not in use
            return
        for p in self.ab_wait_list()[0]:
            if p.steam_id == sid:
                self.msg(f"^7{p.name}^7 is waiting to join: when one more player presses join, both get in.")

    def ab_wait_active(self):
        """Do the teams have to stay even right now? (locked for the start, or match running)"""
        return self.ab_locked() or (self.match_running() and self.ab_enabled())

    def ab_wait_list(self):
        """The players who are waiting for a spot, first in line first, as two lists:
        those who asked within the join window (they are put in automatically) and
        those who asked longer ago (they may have left the keyboard: they are only
        asked to press join again)."""
        now = time.time()
        window = max(10, self.cvar_int("qlx_mybalance_join_window"))
        keep, fresh, stale = [], [], []
        for sid, since in self.ab_waiting:
            if now - since > WAIT_KEEP or sid in self.restricted:
                continue
            p = self.player(sid)
            if p is None or p.team != "spectator":
                continue
            keep.append((sid, since))
            if now - since <= window:
                fresh.append(p)
            else:
                stale.append(p)
        self.ab_waiting = keep
        return fresh, stale

    def ab_wait_add(self, player, front=False):
        """He wants to play (or was just playing): now counts as the moment he asked."""
        entry = (player.steam_id, time.time())
        known = [i for i, (s, _) in enumerate(self.ab_waiting) if s == player.steam_id]
        if known and not front:
            self.ab_waiting[known[0]] = entry       # asked again: keeps his place in line
            return
        self.ab_wait_remove(player.steam_id)
        if front:
            self.ab_waiting.insert(0, entry)
        else:
            self.ab_waiting.append(entry)

    def ab_wait_remove(self, sid):
        self.ab_waiting = [(s, t) for s, t in self.ab_waiting if s != sid]
        self.ab_prompted.pop(sid, None)

    def ab_wait_prompt(self, players, text):
        """Tell players who asked to join a while ago that now is the time (each of them
        at most once every PROMPT_EVERY seconds)."""
        now = time.time()
        for p in players:
            if now - self.ab_prompted.get(p.steam_id, 0) < PROMPT_EVERY:
                continue
            self.ab_prompted[p.steam_id] = now
            p.center_print(text)
            p.tell("^7" + text)

    def ab_place_joiner(self, player, target):
        """Put a waiting player in a team. His join is noted at once (a newcomer, and a
        change for the swap check): his team_switch comes later, and the round check may
        look at the teams before that."""
        player.put(target)
        sid = player.steam_id
        self.ab_newcomers[sid] = time.monotonic()
        self.ab_teamjoin[sid] = time.time()
        if self.match_running():
            self.ab_dirty = object()
            self.ab_expected.add(sid)
        self.ab_wait_remove(sid)

    def ab_fill_spots(self, prompt=True, skip=None):
        """A spot is free and someone is waiting for one: he takes it. With even teams
        two who wait go in together, one to each team. Returns whether anyone was placed.
        While an uneven-teams pass is under way only the pass fills spots, with skip: the
        players it has dealt with (it may just have put one in spec).
        prompt: a spot that stays free is announced to those who asked long ago."""
        if (skip is None and self.balance_lock.locked()) or not self.ab_wait_active():
            return False
        fresh, stale = self.ab_wait_list()
        if skip:
            fresh = [p for p in fresh if p.steam_id not in skip]
        limit = int(self.game.teamsize)     # 0: no limit
        placed = False
        while True:
            teams = self.teams()
            red, blue = len(teams["red"]), len(teams["blue"])
            if limit and min(red, blue) >= limit:   # full: put() would ignore the limit
                return placed
            if red == blue:
                if len(fresh) < 2:
                    return placed
                self.ab_pair_in(fresh.pop(0), fresh.pop(0), teams)
                placed = True
                continue
            if not fresh:
                break
            player = fresh.pop(0)
            target = "red" if red < blue else "blue"
            self.ab_place_joiner(player, target)
            player.tell(f"^7A spot is free: you were placed on {TEAM_LABEL[target]}^7.")
            placed = True
        if prompt:
            self.ab_wait_prompt(stale, "A spot is free: press join.")
        return placed

    def ab_pair_in(self, first, second, teams):
        """The teams are even and two players want in: one goes to each team,
        the way round that leaves the ratings most even (see gap_value)."""
        gt = self.game.type_short
        trailing = self.ab_trailing() if self.game.state == "in_progress" else None
        size = len(teams["red"]) + 1
        base = (sum(self.ab_rating(p.steam_id, gt) for p in teams["red"])
                - sum(self.ab_rating(p.steam_id, gt) for p in teams["blue"]))

        def value(to_red, to_blue):
            return gap_value((base + self.ab_rating(to_red.steam_id, gt) - self.ab_rating(to_blue.steam_id, gt))
                             / size, trailing)

        to_red, to_blue = (first, second) if value(first, second) <= value(second, first) else (second, first)
        for player, target in ((to_red, "red"), (to_blue, "blue")):
            self.ab_place_joiner(player, target)
            player.tell(f"^7You were placed on {TEAM_LABEL[target]}^7.")

    # ---- Ratings ---------------------------------------------------------------

    def ab_rating(self, steam_id, gt):
        """The cached rating. A player not cached (qlstats has not answered for him)
        counts with the rating set with !setrating, or else the default."""
        entry = self.ab_ratings.get((steam_id, gt))
        if entry:
            return entry[0]
        local = self.local_rating(steam_id, gt)
        return self.cvar_int("qlx_mybalance_default_rating") if local is None else local

    def ab_has_fresh_rating(self, sid, gt):
        """Do we have a rating for him that is fresh enough to decide on?"""
        entry = self.ab_ratings.get((sid, gt))
        return entry is not None and time.time() - entry[2] <= CACHE_EXPIRE

    def ab_ratings_changed(self, sid=None):
        """A previous start plan and any pending swap were based on different ratings."""
        if not self.ab_enabled() or (sid is not None and sid not in self.playing()):
            return
        self.ab_job = self.ab_pending = self.ab_recheck = None
        self.ab_balanced = None
        if self.ab_dirty:
            self.ab_dirty = object()
        if self.game.state == "countdown":
            self.ab_start_balance()

    def ab_fetch_in_time(self, steam_ids, gt, refresh):
        """ab_fetch_ratings for the countdown: gives up after START_FETCH_TIMEOUT whatever
        happens. The timeout of a request does not cover the name lookup, and starts anew
        for every address and every piece of the answer."""
        result = []

        def work():
            try:
                result.append(self.ab_fetch_ratings(steam_ids, gt, START_FETCH_TIMEOUT, refresh))
            except Exception:
                self.logger.exception("Could not fetch ratings for the start balance")

        worker = threading.Thread(target=work, daemon=True)
        worker.start()
        worker.join(START_FETCH_TIMEOUT)
        if worker.is_alive():
            self.ab_lookup_after = time.monotonic() + LOOKUP_PAUSE
        return result == [True]

    def ab_fetch_ratings(self, steam_ids, gt, timeout=REQUEST_TIMEOUT, refresh=False):
        """Look up at qlstats the players we have no fresh rating for (refresh: all of
        them) and cache the answer. It waits for qlstats, so it is for worker threads
        only. Returns False if there was no usable answer.

        A rating set with !setrating comes first and needs no lookup, so it also works
        when qlstats is down; a player without rated games gets the default rating."""
        if not refresh:
            steam_ids = [sid for sid in steam_ids if not self.ab_has_fresh_rating(sid, gt)]
        if not steam_ids:
            return True
        api = self.get_cvar("qlx_balanceApi")
        local = [sid for sid in steam_ids if self.local_rating(sid, gt) is not None]
        if local:
            # Only the number of games is taken from here: the store puts in the local rating.
            known = {sid: self.ab_ratings.get((sid, gt), (0, 0, 0))[:2] for sid in local}
            if not self.ab_store_ratings(local, gt, api, known):
                return False
            steam_ids = [sid for sid in steam_ids if sid not in known]
            if not steam_ids:
                return True
        if time.monotonic() < self.ab_lookup_after:
            return False
        try:
            ratings = self.lookup(steam_ids, gt, api, timeout, skip_untracked=True)
        except LOOKUP_ERRORS as exc:
            self.ab_lookup_after = time.monotonic() + LOOKUP_PAUSE
            self.echo(f"rating lookup failed: {exc}")
            return False

        return self.ab_store_ratings(steam_ids, gt, api, ratings)

    def ab_store_ratings(self, steam_ids, gt, api, ratings):
        """Apply the same default and local overrides to batch and connection lookups."""
        default = self.cvar_int("qlx_mybalance_default_rating")
        with self.ratings_lock:
            if api != self.get_cvar("qlx_balanceApi"):
                return False    # !rankings changed while we waited: this answer is for the other ones
            for sid in steam_ids:
                rating, games = ratings.get(sid, (0, 0))
                local = self.local_rating(sid, gt)
                if local is not None:
                    rating = local
                elif not games:
                    rating = default
                self.ab_ratings[sid, gt] = (rating, games, time.time())
        return True

    @minqlx.thread
    def ab_cache_ratings(self, steam_ids):
        """Fetch, in the background, the ratings of these players that we have no fresh copy of."""
        try:
            self.ab_fetch_ratings(steam_ids, self.game.type_short)
        except Exception:
            if self.game is not None:   # no game: a map is loading, what is missing is looked up later
                self.logger.exception("Could not cache player ratings")

    @staticmethod
    def lookup(ids, gt, api, timeout=REQUEST_TIMEOUT, skip_untracked=False, untracked_ids=None):
        """Ask qlstats: {steam_id: (rating, games)} for those it has a gt rating for.
        Raises if qlstats cannot be reached or the answer makes no sense."""
        url = f"http://qlstats.net/{api}/{'+'.join(map(str, ids))}"
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or not isinstance(data.get("players"), list):
            raise TypeError("Invalid qlstats response")

        untracked = {int(sid) for sid in data.get("untracked", [])}
        if untracked_ids is not None:
            untracked_ids.update(untracked)
        ratings = {}
        for row in data["players"]:
            sid = int(row["steamid"])
            if gt in row and not (skip_untracked and sid in untracked):
                stats = row[gt]
                ratings[sid] = int(stats["elo"]), int(stats["games"])
        return ratings

    def lookup_one(self, sid, gt, api, untracked_ids=None):
        """(rating, games) of one player, (0, 0) if qlstats has none for him, None if qlstats fails."""
        for attempt in range(MAX_ATTEMPTS):
            try:
                return self.lookup([sid], gt, api, untracked_ids=untracked_ids).get(sid, (0, 0))
            except LOOKUP_ERRORS as exc:
                if attempt == MAX_ATTEMPTS - 1:
                    self.echo(f"rating lookup failed: {exc}")
        return None

    @minqlx.thread
    def fetch(self, sid, gt, api, ready):
        untracked = set()
        result = self.lookup_one(sid, gt, api, untracked)
        if result is not None and gt in AB_GAMETYPES:
            try:
                ratings = {} if sid in untracked else {sid: result}
                self.ab_store_ratings([sid], gt, api, ratings)
            except Exception:
                self.logger.exception("Could not cache the connecting player's rating")
        ready(result)

    def cmd_elo_type(self, player, msg, channel):
        if len(msg) < 2:
            api = self.get_cvar("qlx_balanceApi")
            if api == "elo":
                channel.reply("^7The server is retrieving A (normal) rankings.")
            elif api == "elo_b":
                channel.reply("^7The server is retrieving with B (fun server) rankings.")
        elif len(msg) < 3:
            if not self.db.has_permission(player, 3):
                player.tell("^6You don't have the required permission (3) to perform this action. ")
                return minqlx.RET_STOP_ALL
            rankings = {"a": "elo", "b": "elo_b"}
            choice = msg[1].lower()
            if choice not in rankings:
                return minqlx.RET_USAGE
            if rankings[choice] != self.get_cvar("qlx_balanceApi"):
                self.set_cvar("qlx_balanceApi", rankings[choice])
                with self.ratings_lock:
                    self.ab_ratings.clear()
                self.ab_ratings_changed()
                self.recheck_ratings(list(self.checks))
                if self.ab_enabled():
                    self.ab_cache_ratings([p.steam_id for p in self.players()])
            channel.reply(f"^7Switched to ^6{choice.upper()}^7 rankings.")
        else:
            return minqlx.RET_USAGE

    def cmd_setrating(self, player, msg, channel):
        if len(msg) != 3:
            return self.stop_with_usage(msg, channel, "<id>|<name> <rating>")
        sid, name = self.resolve_target(player, msg[1])
        if sid is None:
            return minqlx.RET_STOP_ALL

        rating = parse_rating(msg[2])
        if rating is None:
            channel.reply("Invalid rating.")
            return minqlx.RET_STOP

        gt = self.game.type_short
        with self.ratings_lock:
            self.db[RATING_KEY.format(sid, gt)] = rating
            games = self.ab_ratings.get((sid, gt), (0, 0, 0))[1]
            self.ab_ratings[sid, gt] = (rating, games, time.time())
        self.drop_balance_rating(sid, gt)
        self.ab_ratings_changed(sid)
        self.release_eligible_players()
        channel.reply(f"{name}'s {gt.upper()} rating has been set to ^6{rating}^7.")
        return minqlx.RET_STOP

    def cmd_remrating(self, player, msg, channel):
        if len(msg) != 2:
            return self.stop_with_usage(msg, channel, "<id>|<name>")
        sid, name = self.resolve_target(player, msg[1])
        if sid is None:
            return minqlx.RET_STOP_ALL
        gt = self.game.type_short
        with self.ratings_lock:
            self.db.delete(RATING_KEY.format(sid, gt))
            self.ab_ratings.pop((sid, gt), None)
        self.drop_balance_rating(sid, gt)
        self.ab_ratings_changed(sid)
        self.ab_cache_ratings([sid])
        self.release_eligible_players()
        channel.reply(f"{name}'s locally set {gt.upper()} rating has been deleted.")
        return minqlx.RET_STOP

    @staticmethod
    def stop_with_usage(msg, channel, usage):
        """RET_USAGE for the commands that replace the standard balance plugin's: that
        return value would let its command of the same name run as well."""
        channel.reply(f"^7Usage: ^6{msg[0]} {usage}")
        return minqlx.RET_STOP

    @staticmethod
    def drop_balance_rating(sid, gt):
        """The standard balance plugin keeps its own copy of the ratings, of a local one
        for good. Our !setrating and !remrating answer instead of its commands, so its
        copy is dropped: it looks the rating up again when it needs it."""
        balance = minqlx.Plugin._loaded_plugins.get("balance")
        if balance is not None:
            with balance.ratings_lock:
                balance.ratings.get(sid, {}).pop(gt, None)

    def local_rating(self, sid, gt):
        """The rating set with !setrating, or None. It comes before the one from qlstats."""
        value = self.db.get(RATING_KEY.format(sid, gt))
        return None if value is None else int(value)

    def cmd_getrating(self, player, msg, channel):
        return self.show_rating(player, msg, channel, both=False)

    def cmd_belo(self, player, msg, channel):
        return self.show_rating(player, msg, channel, both=True)

    def show_rating(self, player, msg, channel, both):
        gt = msg[2].lower() if len(msg) > 2 else self.game.type_short
        if gt not in RATING_GAMETYPES:
            player.tell("Invalid gametype. Supported: " + ", ".join(RATING_GAMETYPES))
            return minqlx.RET_STOP_ALL

        sid, name = player.steam_id, player.name
        if len(msg) > 1:
            sid, name = self.resolve_target(player, msg[1])
            if sid is None:
                return minqlx.RET_STOP_ALL

        apis = ("elo", "elo_b") if both else (self.get_cvar("qlx_balanceApi"),)
        self.reply_ratings(sid, name, gt, apis, channel if both else minqlx.CHAT_CHANNEL)
        return minqlx.RET_STOP

    @minqlx.thread
    def reply_ratings(self, sid, name, gt, apis, channel):
        parts = []
        for api in apis:
            result = self.lookup_one(sid, gt, api)
            label = "B" if api == "elo_b" else "A"
            if result is None:
                value = "unavailable"
            else:
                rating, games = result
                value = f"^6{rating} ^7({games} games)"
            parts.append(f"qlstats.net {label}: {value}")

        local = self.local_rating(sid, gt)
        if local is not None:
            parts.append(f"local: ^6{local}")

        @minqlx.next_frame
        def reply():
            channel.reply(f"{name} ^7{gt.upper()} | {' ^7| '.join(parts)}")

        reply()

    def cmd_ratings(self, player, msg, channel):
        """With auto-balance on, !ratings is answered here: the ratings auto-balance goes by,
        the default for a player we have none for. Those are looked up for the next time."""
        if not self.ab_enabled():
            return None     # the standard balance plugin answers
        if not self.players():  # asked from the console
            channel.reply("^7Nobody is on the server.")
            return minqlx.RET_STOP
        gt = self.game.type_short
        missing = [p.steam_id for p in self.players() if (p.steam_id, gt) not in self.ab_ratings]
        if missing:
            self.ab_cache_ratings(missing)
        teams = self.teams()
        for team, colour in (("red", "^1"), ("blue", "^4"), ("spectator", "")):
            ratings = sorted(((self.ab_rating(p.steam_id, gt), p.clean_name) for p in teams[team]), reverse=True)
            if ratings:
                channel.reply(", ".join(f"{name}: {colour}{rating}^7" for rating, name in ratings))
        return minqlx.RET_STOP

    def resolve_target(self, player, query):
        """(steam_id, name) for a command argument: a steam id, a client id or a name.
        (None, None) if nobody matches; the caller has then been told."""
        if len(query) == 17 and query.isdigit():
            sid = int(query)
            target = self.player(sid)
            return sid, target.name if target else str(sid)
        try:
            target = self.find_by_name_or_id(player, query)
        except minqlx.NonexistentPlayerError:    # a client id with nobody in that slot
            player.tell(f"Sorry, but no players matched your tokens: {query}.")
            return None, None
        if not target:
            return None, None
        return target.steam_id, target.name

    # ---- Rating limits ---------------------------------------------------------

    def handle_player_connect(self, player, connected=False):
        """Start the rating check of a connecting player.

        A returned string refuses the connection with that text; the client then
        tries again by itself. With qlx_elo_block_connecters he is refused until
        qlstats has answered and gets his verdict on a later try. Without it he is
        let in at once and dealt with when the answer arrives.
        """
        sid = player.steam_id
        gt = self.game.type_short
        if self.is_exempt(player):
            self.clear_check(sid)
            if self.ab_enabled():
                self.ab_cache_ratings([sid])
            return

        block = not connected and self.cvar_int("qlx_elo_block_connecters")
        api = self.get_cvar("qlx_balanceApi")
        check = self.checks.get(sid)
        if block and check and check["block"] and check["gt"] == gt and check["api"] == api:
            if "rating" not in check:
                return "Fetching your skill rating..."
            return self.check_rating(player, check)

        self.clear_check(sid)
        # "rating" is added when qlstats has answered: (elo, games), or None if it failed
        check = {"gt": gt, "api": api, "block": block}
        self.checks[sid] = check

        @minqlx.next_frame
        def ready(result):
            if self.checks.get(sid) is not check:
                return
            if api != self.get_cvar("qlx_balanceApi"):
                self.recheck_ratings([sid])     # the rankings were switched from the console meanwhile
                return
            check["rating"] = result
            if block:
                return
            current = self.player(sid)
            if not current:
                self.clear_check(sid, disconnected=True)
            elif self.game.type_short != gt:
                self.recheck_ratings([sid])
            else:
                self.check_rating(current, check)

        self.fetch(sid, gt, api, ready)
        if block:
            self.expire_lookup(sid, check)
            return "Fetching your skill rating..."

    @minqlx.delay(60)
    def expire_lookup(self, sid, check):
        # A refused client keeps trying: for a minute it gets the same answer without a new lookup.
        if self.checks.get(sid) is check and sid not in self.restricted:
            self.checks.pop(sid)

    def check_rating(self, player, check):
        """Act on the answer of a rating check: let the player be, refuse him (the
        returned text, only when blocking) or restrict him to spec and maybe kick him."""
        sid = player.steam_id
        if check["rating"] is None or self.is_exempt(player):
            self.clear_check(sid)       # qlstats gave no answer, or he is exempt: nothing to hold against him
            return
        decision = self.evaluate_elo_games(player, *check["rating"])
        if not decision:
            self.clear_check(sid)
            return

        reason, elo = decision
        if check["block"]:
            margin = self.cvar_int("qlx_elo_close_enough")
            if reason == "uninformative":
                return f"This server requires at least {self.GAMES_NEEDED} games."
            limit = self.elo_min if reason == "low" else self.max_elo(sid)
            if abs(elo - limit) > margin:
                return f"^1Sorry, but your skill rating {elo} is too {reason}!"

        # Not blocking, or close enough to the limit: he gets in as a spectator, for the normal kick.
        if sid in self.restricted:
            return
        self.restricted[sid] = player.clean_name
        if len(self.kicked) >= KICKED_MAX and sid not in self.kicked:
            self.kicked.pop(next(iter(self.kicked)))    # the oldest entry goes (dicts keep their order from Python 3.7)
        self.kicked[sid] = [player.name, elo]
        if not check["block"] and player.team in ("red", "blue", "free"):
            player.put("spectator")
        kick = self.cvar_int("qlx_elo_kick")
        end = "An admin can use !nokick before the kick." if kick else "You may spectate."
        if reason == "uninformative":
            issue, kick_text = "not enough rated games", "Not enough rated games"
        else:
            issue, kick_text = f"rating {elo} is too {reason}", f"Glicko ({elo}) was too {reason}"
        check["kick"] = f"{kick_text} for this server."
        self.msg(f"^7{player.name}: {issue}. {end}")
        if kick:
            self.schedule_kick(sid, check)

    def schedule_kick(self, sid, check):
        """Mute the player after 4 seconds and kick him after 21 with check["kick"], unless
        the kick was called off meanwhile (!nokick, an exception, a new rating, he left ...)."""
        def player_to_kick():
            if self.checks.get(sid) is not check:
                return None
            player = self.player(sid)
            if not player:
                self.clear_check(sid, disconnected=True)
                return None
            if self.is_exempt(player):
                self.clear_check(sid)
                return None
            if self.game.type_short != check["gt"] or check["api"] != self.get_cvar("qlx_balanceApi"):
                self.recheck_ratings([sid])     # another gametype, or rankings switched from the console
                return None
            if not self.evaluate_elo_games(player, *check["rating"]):
                self.clear_check(sid)
                return None
            if self.cvar_int("qlx_elo_kick"):
                return player
            if sid in self.muted:
                player.unmute()
                self.muted.remove(sid)
            return None

        @minqlx.delay(4)
        def mute():
            player = player_to_kick()
            if player:
                player.mute()
                self.muted.add(sid)

        @minqlx.delay(21)
        def kick():
            player = player_to_kick()
            if player:
                player.kick(check["kick"])

        mute()
        kick()

    def clear_check(self, sid, disconnected=False):
        """Forget a player's rating check, and lift the mute that came with it."""
        self.checks.pop(sid, None)
        self.restricted.pop(sid, None)
        if sid in self.muted:
            self.muted.remove(sid)
            player = None if disconnected else self.player(sid)
            if player:
                player.unmute()

    def recheck_ratings(self, steam_ids):
        """Make the rating check of these players again (other rankings, or another gametype)."""
        for sid in steam_ids:
            self.clear_check(sid)
            player = self.player(sid)
            if player:
                self.handle_player_connect(player, connected=True)

    def is_exempt(self, player):
        level = self.cvar_int("qlx_mybalance_perm_allowed")
        return player.steam_id in self.exceptions or self.db.has_permission(player, level)

    def evaluate_elo_games(self, player, elo, games):
        """Is the player outside the limits? Returns (reason, rating) with the reason "low",
        "high" or "uninformative" (too few games; only with qlx_mybalance_exclude), or
        None if he may play. A rating set with !setrating counts however few games he has."""
        local = self.local_rating(player.steam_id, self.game.type_short)
        if local is not None:
            elo = local
        elif games < self.GAMES_NEEDED:     # too few games to judge him by
            return ("uninformative", elo) if self.cvar_int("qlx_mybalance_exclude") else None
        elif not elo and not games:
            return None     # nothing known about him at all (only with qlx_elo_games_needed "0")
        if elo < self.elo_min:
            return "low", elo
        if elo > self.max_elo(player.steam_id):
            return "high", elo
        return None

    def max_elo(self, sid):
        """The upper rating limit for this player: regulars get a bump (qlx_mybalance_elo_bump_regs)."""
        if not self.elo_bumps:
            return self.elo_max

        games = sum(int(self.db.get(key.format(sid)) or 0) for key in (COMPLETED_KEY, LEFT_KEY))
        for threshold, bump in reversed(self.elo_bumps):
            if games >= threshold:
                return self.elo_max + bump
        return self.elo_max

    def cmd_elo_limit(self, player, msg, channel):
        low, high = self.elo_min, self.elo_max
        if self.cvar_int("qlx_elo_block_connecters"):
            margin = self.cvar_int("qlx_elo_close_enough")
            close_enough = f" (and normal kick when ^6{margin}^7 from limit)" if margin else ""
            self.msg(f"^7Players will be blocked on connection outside limits: [^6{low}^7-^6{high}^7]{close_enough}.")
        elif self.cvar_int("qlx_elo_kick"):
            self.msg(f"^7The server will kick players who fall outside [^6{low}^7-^6{high}^7].")
        else:
            self.msg(f"^7Players who don't have a skill rating between ^6{low} ^7and ^6{high} ^7are only "
                     "allowed to spec.")

    def release_eligible_players(self):
        """Let players who may only spectate play again if the limits (or a !setrating or
        !remrating) now allow it."""
        for sid in list(self.restricted):
            current, check = self.player(sid), self.checks[sid]
            if current and (check["gt"] != self.game.type_short or check["api"] != self.get_cvar("qlx_balanceApi")):
                self.recheck_ratings([sid])     # made for another gametype, or rankings switched from the console
            # not current: refused at connect after our check (e.g. by a ban), so no disconnect came
            elif (not current or self.is_exempt(current)
                    or not self.evaluate_elo_games(current, *check["rating"])):
                self.clear_check(sid)
                self.kicked.pop(sid, None)

    def cmd_min_elo(self, player, msg, channel):
        if len(msg) < 2:
            channel.reply(f"^7The minimum skill rating required for this server is: ^6{self.elo_min}^7.")
        elif len(msg) < 3:
            new_elo = parse_rating(msg[1])
            if new_elo is None:
                return minqlx.RET_USAGE
            self.elo_min = new_elo
            self.release_eligible_players()
            channel.reply(f"^7The server minimum skill rating has been temporarily set to: ^6{new_elo}^7.")
        else:
            return minqlx.RET_USAGE

    def cmd_max_elo(self, player, msg, channel):
        if len(msg) < 2:
            channel.reply(f"^7The maximum skill rating set for this server is: ^6{self.elo_max}^7.")
        elif len(msg) < 3:
            new_elo = parse_rating(msg[1])
            if new_elo is None:
                return minqlx.RET_USAGE
            self.elo_max = new_elo
            self.release_eligible_players()
            channel.reply(f"^7The server maximum skill ratings has been temporarily set to: ^6{new_elo}^7.")
        else:
            return minqlx.RET_USAGE

    def cmd_elo_kicked(self, player, msg, channel):
        """View a list of kicked players with their ID and elo."""
        self.list_kicked(player, channel)

    @minqlx.thread
    def list_kicked(self, player, channel):
        # A thread, so that the lines can be spaced out without holding up the server.
        @minqlx.next_frame
        def reply(text):
            player.tell(text)       # from the console too: minqlx passes a dummy player that prints there

        entries = list(self.kicked.items())
        if not entries:
            reply("No players kicked since plugin (re)start.")
        for n, (sid, (name, elo)) in enumerate(entries):
            reply(f"^7{n}: ^6{sid}^7 - ^6{elo}^7 - ^6{name}")
            time.sleep(0.2)

    def cmd_rem_kicked(self, player, msg, channel):
        try:
            index = int(msg[1])
            if index < 0:
                return minqlx.RET_USAGE
            sid = list(self.kicked)[index]
        except (ValueError, IndexError):
            return minqlx.RET_USAGE
        name, elo = self.kicked.pop(sid)
        self.clear_check(sid)
        channel.reply(f"^7Removed ^6{name}^7 (glicko {elo}) from the list.")

    def cmd_nokick(self, player, msg, channel):
        query = " ".join(msg[1:]).lower()
        matches = [sid for sid, name in self.restricted.items() if query in name.lower()]
        if not matches:
            player.tell("^7No matching player is waiting for a kick.")
        elif len(matches) > 1:
            player.tell("^7Did you mean " + " ^7or ".join(self.restricted[s] for s in matches) + "^7?")
        else:
            sid = matches[0]
            name = self.restricted[sid]
            self.clear_check(sid)
            self.kicked.pop(sid, None)
            channel.reply(f"^7An admin has prevented {name} from being kicked.")
        return minqlx.RET_STOP_ALL

    def cmd_add_exception(self, player, msg, channel):
        if not 2 <= len(msg) <= 3:
            return minqlx.RET_USAGE
        sid, name = self.resolve_target(player, msg[1])
        if sid is None:
            return minqlx.RET_STOP_ALL
        if len(msg) == 3:
            name = msg[2]
        elif name == str(sid):
            return minqlx.RET_USAGE

        if sid in self.exceptions:
            player.tell("^7This ID is already in the exception list.")
            return minqlx.RET_STOP_ALL
        path = os.path.join(self.get_cvar("fs_homepath"), EXCEPTIONS_FILE)
        try:
            with open(path, "a+", encoding=EXCEPTIONS_ENCODING) as file:
                file.seek(0)
                data = file.read()
                separator = "\n" if data and not data.endswith("\n") else ""
                file.write(f"{separator}{sid} {name}\n")
        except (OSError, UnicodeError) as exc:
            player.tell(f"^1Error adding exception: ^7{exc}")
            return minqlx.RET_STOP_ALL

        self.exceptions.add(sid)
        self.clear_check(sid)
        self.kicked.pop(sid, None)
        player.tell(f"^7Added ^6{name} ^7to the exception list.")
        return minqlx.RET_STOP_ALL

    def cmd_load_exceptions(self, player, msg, channel):
        self.load_exceptions(player)

    def load_exceptions(self, player=None):
        """Read the exceptions file again; a player who asked also gets the list in his console."""
        path = os.path.join(self.get_cvar("fs_homepath"), EXCEPTIONS_FILE)
        names = {p.steam_id: p.name for p in self.players()}
        exceptions = set()
        try:
            if not os.path.exists(path):
                with open(path, "x", encoding=EXCEPTIONS_ENCODING) as file:
                    file.write(f"# STEAMID NAME\n{self.get_cvar('qlx_owner')} (owner)\n")
            with open(path, encoding=EXCEPTIONS_ENCODING) as file:
                for line in file:
                    parts = line.split(maxsplit=1)
                    if not parts or not parts[0].isdigit():
                        continue
                    sid = int(parts[0])
                    exceptions.add(sid)
                    if player:
                        name = parts[1].strip() if len(parts) > 1 else ""
                        player.tell(f"^7{sid} ({names.get(sid, name)})")
        except (OSError, UnicodeError) as exc:
            minqlx.CHAT_CHANNEL.reply(f"^1Error reading exceptions: ^7{exc}")
            return

        self.exceptions = exceptions
        for sid in exceptions.intersection(self.checks):
            self.clear_check(sid)
        if player:
            player.tell(f"^6Open your console to see {len(exceptions)} exceptions.")

    def cmd_del_exception(self, player, msg, channel):
        if len(msg) != 2:
            return minqlx.RET_USAGE
        sid, name = self.resolve_target(player, msg[1])
        if sid is None:
            return minqlx.RET_STOP_ALL
        path = os.path.join(self.get_cvar("fs_homepath"), EXCEPTIONS_FILE)
        try:
            with open(path, "r+", encoding=EXCEPTIONS_ENCODING) as file:
                lines = file.readlines()
                keep = [line for line in lines if line.split()[:1] != [str(sid)]]
                if len(keep) == len(lines):
                    player.tell(f"^7{name} was not in the exception list.")
                    return minqlx.RET_STOP_ALL
                file.seek(0)
                file.writelines(keep)
                file.truncate()
            self.exceptions.discard(sid)
            player.tell(f"^7Removed {name} from the exception list.")
        except (OSError, UnicodeError) as exc:
            player.tell(f"^1Error removing exception: ^7{exc}")
        return minqlx.RET_STOP_ALL

    # ---- Warmup reminders ------------------------------------------------------

    def cmd_warmup_reminders(self, player, msg, channel):
        if len(msg) < 2:
            if self.warmup_reminders:
                seconds = self.get_cvar("qlx_mybalance_warmup_seconds")
                interval = self.get_cvar("qlx_mybalance_warmup_interval")
                channel.reply(f"^7Warmup reminders will be displayed after {seconds}s at {interval}s intervals.")
            else:
                channel.reply("^7Warmup reminders have currently been turned ^6off^7.")
            return
        choice = msg[1].lower()
        if len(msg) > 2 or choice not in ("on", "off"):
            return minqlx.RET_USAGE
        if choice == "on" and not self.warmup_reminders:
            self.warmup_reminders = True
            self.start_reminders()
        elif choice == "off":
            self.warmup_reminders = False
            self.warmup_job = None
        channel.reply(f"^7Warmup reminders have been turned ^6{choice}^7.")

    def start_reminders(self):
        self.warmup_job = object()
        self.check_warmup(self.warmup_job, time.monotonic())

    def check_warmup(self, job, started):
        """One timer per warmup: it ends with the warmup, and a map change or unload
        calls it off. Wait for the second player even on an empty map."""
        if (job is not self.warmup_job or self.game.state != "warmup" or not self.warmup_reminders
                or self.cvar_int("qlx_mybalance_warmup_seconds") < 0):
            return
        teams = self.teams()
        delay = 1
        if (len(teams["red"]) + len(teams["blue"]) > 1
                and time.monotonic() - started >= self.cvar_int("qlx_mybalance_warmup_seconds")):
            plugins = minqlx.Plugin._loaded_plugins
            if "maps" in plugins and plugins["maps"].plugin_active:
                text = "^7Type ^2!s^7 to skip this map, or ^3ready up^7! "
                shuffle_note = "\nTeams will auto shuffle+balance!"
            else:
                text = "^7Time to ^3ready^7 up! "
                shuffle_note = "\nTeams will be auto shuffled and balanced!"
            if self.autoshuffle_on():
                text += shuffle_note
            self.msg(text.replace("\n", ""))    # the line break is for the centre print
            self.center_print(text)
            delay = max(1, self.cvar_int("qlx_mybalance_warmup_interval"))
        minqlx.delay(delay)(self.check_warmup)(job, started)

    # ---- Match log -------------------------------------------------------------

    def ab_new_log(self) -> MatchLog:
        """An empty match log. t0: when the match started (event times count from it),
        start: how the start balance built the teams, rounds: winner and line-ups of
        each round, events: joins, leaves and what the plugin did."""
        return {"t0": time.time(), "start": None, "rounds": [], "events": []}

    def ab_note_event(self, player, kind, team, old=None):
        """Add an event to the match log. team: where the player is now; for
        "plugin_spec" and "disconnect" the team he left."""
        if not self.match_running():
            return
        self.ab_log["events"].append({
            "t": int(time.time() - self.ab_log["t0"]), "round": self.ab_round, "type": kind,
            "sid": str(player.steam_id), "team": team, "from": old,
            "score": f"{self.game.red_score}-{self.game.blue_score}"})

    def ab_note_round(self, data):
        """Add the round that just ended to the match log: who won it, and the teams."""
        teams = self.teams()
        self.ab_log["rounds"].append({
            "round": data["ROUND"], "won": data["TEAM_WON"].lower(),
            "red": [str(p.steam_id) for p in teams["red"]], "blue": [str(p.steam_id) for p in teams["blue"]]})

    def ab_match_record(self, data, teams, gt, red, blue, aborted):
        """The entry of the match that just ended (or was aborted) for the match log."""
        players = []
        for team in ("red", "blue"):
            for p in teams[team]:
                row = {"sid": str(p.steam_id), "name": p.clean_name, "team": team,
                       "moved": p.steam_id in self.ab_moved}
                try:
                    st = p.stats
                    row.update(score=st.score, kills=st.kills, deaths=st.deaths,
                               dmg_dealt=st.damage_dealt, dmg_taken=st.damage_taken)
                except AttributeError:      # no stats: he is still loading the next map
                    pass
                players.append(row)
        seen = {row["sid"] for row in players}
        for rnd in self.ab_log["rounds"]:
            seen.update(rnd["red"])
            seen.update(rnd["blue"])
        ratings = {}
        for sid in seen:
            entry = self.ab_ratings.get((int(sid), gt))
            if entry:
                ratings[sid] = {"rating": entry[0], "games": entry[1]}
        return {"time": time.strftime(TIME_FORMAT), "map": data.get("MAP"), "gametype": gt,
                "red_score": red, "blue_score": blue, "aborted": aborted, "length": data.get("GAME_LENGTH"),
                "autobalance": bool(self.cvar_int("qlx_mybalance_autobalance")),
                "start": self.ab_log["start"], "rounds": self.ab_log["rounds"],
                "events": self.ab_log["events"], "players": players, "ratings": ratings}

    @minqlx.thread
    def ab_store_log(self, entry):
        """Append the match to the log in Redis and keep the list from growing without end."""
        try:
            self.db.rpush(MATCH_LOG_KEY, entry)
            self.db.ltrim(MATCH_LOG_KEY, -MATCH_LOG_MAX, -1)
        except Exception:
            self.logger.exception("Could not store the match log")

    # ---- Small helpers ---------------------------------------------------------

    def ab_enabled(self):
        """Is auto-balance on, and is this a gametype it works in? Also asked by worker
        threads, which can find no game during a map change."""
        game = self.game
        return (game is not None and game.type_short in AB_GAMETYPES
                and self.cvar_int("qlx_mybalance_autobalance") != 0)

    def match_running(self):
        """Is a match being played? From the moment the state turns "in_progress" until it
        ends: game_start and game_end come up to 0.25 s late. game_active, set when the
        countdown begins and cleared when the match ends, is asked too, because after the
        end the state still reads "in_progress" until the next warmup."""
        return self.game_active and self.game.state == "in_progress"

    def cvar_int(self, name):
        """An integer cvar of this plugin, or its default if it is not set to a number."""
        try:
            return int(self.get_cvar(name))
        except (TypeError, ValueError):
            return int(CVAR_DEFAULTS[name])

    @minqlx.next_frame
    def echo(self, text):
        """A line in the server console, for what does not belong in the chat. Next
        frame: console commands must not run on a worker thread."""
        minqlx.console_command(f"echo mybalance: {text}")

    def playing(self):
        """The players on the two teams right now: {steam_id: player}. A minqlx Player is
        a snapshot (its team does not follow later switches), so every check takes a new one."""
        teams = self.teams()
        return {p.steam_id: p for p in teams["red"] + teams["blue"]}

    def run_in_frame(self, what, action, *args):
        """For worker threads: run action(*args) on the main thread in the next server
        frame and wait for it. Returns what it returned, or None if it raised or the
        server took too long (it is then not run any more)."""
        done = threading.Event()
        result = []

        @minqlx.next_frame
        def run():
            if done.is_set():       # nobody is waiting for it any more
                return
            try:
                result.append(action(*args))
            except Exception:
                self.logger.exception("%s failed", what)
            finally:
                done.set()

        run()
        if not done.wait(FRAME_TIMEOUT):
            done.set()
            self.echo(f"{what} timed out")
            return None
        return result[0] if result else None

    @staticmethod
    def ab_kept(name):
        """A dict that survives a reload of this plugin (it lives on the minqlx module)."""
        store = getattr(minqlx, "_mybalance_kept", None)
        if store is None:
            store = {}
            minqlx._mybalance_kept = store
        return store.setdefault(name, {})
