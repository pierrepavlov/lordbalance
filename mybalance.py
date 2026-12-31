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
# This fork adds auto-balance for CA, CTF, DOM, FT and TDM.
#
# Join either team in warmup. We balance by rating during countdown,
# then lock the teams. If the last game was close we try to keep the
# teams together. After a stomp we mix them up.
#
# With an odd number of players, last one in goes to spec and gets
# the next spot. We skip whoever sat out last time. If we don't know
# the join order, ratings decide.
#
# Once teams are locked, hit join to fill a spot or wait for a second
# player. Going to spec yourself takes you out of the queue.
#
# !teams shows team averages, planned swaps and the queue.
# !ratings shows the ratings used for balance. !setrating overrides qlstats.
# If qlstats times out we use what we have. With no ratings at all
# we only even up the numbers.
# With auto-balance on, !balance is disabled and shuffle votes are warmup only.
#
# !autobalance on|off|now
#   Use "now" in warmup or countdown, even with auto-balance off.
# !last spec|slay|ignore
#   What to do with the extra player mid-game. With auto-balance off
#   we go by score or join order. !prevent skips one round in CA/FT.
#
# CA/FT check team sizes at round start. A join or a drop can also trigger
# one swap. CTF/TDM use a timer and check straight away on disconnect.
# In DOM only the queue fills spots mid-game.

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

# Set overrides in server.cfg, e.g. set qlx_mybalance_swap_gap "0"
CVAR_DEFAULTS = {
    "qlx_elo_limit_min": "0",
    "qlx_elo_limit_max": "1600",
    "qlx_elo_games_needed": "10",
    "qlx_balanceApi": "elo",  # elo (A) or elo_b (B), see !elotype
    "qlx_elo_kick": "1",  # 0 lets players outside the limits stay in spec
    "qlx_elo_block_connecters": "0",  # block out-of-range players on connect
    "qlx_mybalance_perm_allowed": "2",  # skip the limits at this permission level and up
    "qlx_mybalance_exclude": "0",  # 1 enforces qlx_elo_games_needed for qlstats ratings
    "qlx_mybalance_uneven_time": "10",  # seconds to wait after a team switch in CTF/TDM
    "qlx_mybalance_elo_bump_regs": "[]",  # [[25,100],[50,200]] adds 100 to max Elo at 25 games, 200 at 50
    "qlx_elo_close_enough": "20",  # allow spec within this margin for !nokick, 0 disables it

    "qlx_mybalance_autobalance": "1",
    "qlx_mybalance_default_rating": "500",  # unknown or untracked
    "qlx_mybalance_keep_gap": "20",  # after a close game, keep valid teams below this gap
    "qlx_mybalance_even_margin": "3",  # CA/FT, won by at most this many rounds
    "qlx_mybalance_blowout_margin": "5",  # CA/FT, mix teams after a win by this many rounds or more
    "qlx_mybalance_last_pool": "3",  # pick from the lowest N scores, or last N joins at 0-0
    "qlx_mybalance_log": "1",  # save the last 2000 games in Redis, including aborts
    "qlx_mybalance_swap_gap": "30",  # swap only above this gap in CA/FT, 0 disables swaps
    "qlx_mybalance_join_window": "300",  # queue timeout in seconds, minimum 10
}

DEFAULT_LAST_ACTION = "spec"

TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
EXCEPTIONS_FILE = "exceptions.txt"  # one <steam_id> <name> per line in fs_homepath
EXCEPTIONS_ENCODING = locale.getpreferredencoding(False)  # keep existing files readable
KICKED_MAX = 15  # !elokicked

PLAYER_KEY = "minqlx:players:{}"
COMPLETED_KEY = PLAYER_KEY + ":games_completed"
LEFT_KEY = PLAYER_KEY + ":games_left"
# Same key as balance.py for !setrating (Steam ID, gametype).
RATING_KEY = "minqlx:players:{0}:ratings:{1}"
MATCH_LOG_KEY = "minqlx:mybalance:matches"  # one JSON record per game
MATCH_LOG_MAX = 2000

RATING_GAMETYPES = ("ca", "ctf", "dom", "ft", "tdm", "duel", "ffa")
MAX_ATTEMPTS = 3
REQUEST_TIMEOUT = 10
CACHE_EXPIRE = 60 * 30
LOOKUP_ERRORS = (requests.RequestException, ValueError, TypeError, KeyError)

AB_GAMETYPES = ("ca", "ctf", "dom", "ft", "tdm")
ROUND_GAMETYPES = ("ca", "ft")
UNEVEN_TIMER_GAMETYPES = ("ctf", "tdm")
SCORE_LIMITS = {"ca": "roundlimit", "tdm": "fraglimit", "ctf": "capturelimit"}

MAX_AVG_GAP = 5
MAX_EXACT_PLAYERS = 20  # try every split up to 10v10
LEVEL_TOLERANCE = 5
START_FETCH_TIMEOUT = 5  # seconds to wait for qlstats during countdown
LOOKUP_PAUSE = 10  # don't stall the same countdown twice if qlstats is down
RECHECK_DELAY = 0.3  # group joins and drops during countdown
ANNOUNCE_WAIT = 3  # seconds before announcing a queued player in chat
SWAP_MIN_GAIN = 10  # minimum improvement in average rating gap
TEAM_LABEL = {"red": "^1red", "blue": "^4blue"}
JOIN_REQUESTS = ("red", "blue", "any", "free")

# avg_gap compares team averages. level compares #1 vs #1, #2 vs #2, etc.
Split = collections.namedtuple("Split", "team avg_gap level")
SwapOption = collections.namedtuple("SwapOption", "value red blue together")

Lineup = dict[int, str]  # Steam ID -> team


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
    guessed: int  # missing ratings after a failed lookup
    moved: list[str]
    specced: str | None


class BalanceInfo(BalanceSummary, total=False):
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
    try:
        rating = int(text)
    except ValueError:
        return None
    return rating if rating >= 0 else None


def line_up(players) -> Lineup:
    return {p.steam_id: p.team for p in players}


def gap_value(red_gap, trailing):
    """Give the losing team a slight edge on close calls. Positive red_gap favours red."""
    favours_leader = trailing is not None and red_gap != 0 and (red_gap > 0) != (trailing == "red")
    return abs(red_gap) + (LEVEL_TOLERANCE if favours_leader else 0)


def team_candidates(ratings):
    """Yield one side of each split as indices into the sorted ratings.
    Pair #1 with #3 or #4 to split the top four and keep #1 and #2 apart.
    """
    count = len(ratings)
    size = count // 2
    for partner in (2, 3):
        if count <= MAX_EXACT_PLAYERS:
            for rest in itertools.combinations(range(4, count), size - 2):
                yield (0, partner) + rest
            continue

        # Too many combinations. Draft in pairs, then try single swaps outside the top four.
        team = {0, partner}
        gap = 2 * (ratings[0] + ratings[partner]) - sum(ratings[:4])
        for i in range(4, count, 2):
            pick = i + 1 if gap > 0 else i
            team.add(pick)
            gap += 2 * ratings[pick] - ratings[i] - ratings[i + 1]
        yield tuple(sorted(team))
        others = set(range(4, count)) - team
        for a in team - {0, partner}:
            for b in others:
                yield tuple(sorted((team - {a}) | {b}))


def find_team_splits(ratings):
    """Find even teams. Pass ratings in descending order."""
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
    # If no split makes the cut, allow one point off the best gap.
    limit = MAX_AVG_GAP if best <= MAX_AVG_GAP else best + 1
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
    return [split for split in scored if split.level <= best_level + LEVEL_TOLERANCE]


def choose_team_split(options, sids, ratings, mode, current, previous, rng=random):
    """Pick a split and assign colours. Steam IDs follow the same order as ratings.
    "keep" minimises moves. "mix" breaks up last game's teams.
    """

    def colourings(team_a):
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
        # Don't swap two equally rated players just because of Steam ID order.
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
        # Zero means both old teams split evenly.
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
    """put() takes effect right away. The minqlx stats feed can lag by 250 ms,
    so check the live teams before acting on a team_switch.
    """

    def __init__(self):
        super().__init__(self.__class__.__name__, VERSION)

        for name, default in CVAR_DEFAULTS.items():
            self.set_cvar_once(name, default)

        # On reload, intermission still says in_progress and countdown can show the old score.
        state = self.game.state
        self.game_active = state == "countdown" or (state == "in_progress" and not self.score_limit_reached())
        kept = self.ab_kept("reload")
        match = kept if self.game_active else {}
        here = {p.steam_id for p in self.players()}

        # Replacing a job token makes its pending callbacks bail out.
        self.ab_job = None
        self.ab_pending = None  # cleared when the balance finishes
        self.ab_pending_repeat = False  # adjusting teams we already balanced
        self.ab_recheck = None
        # A saved lineup doubles as the team lock during countdown.
        self.ab_balanced = None
        self.ab_prev_match: PreviousMatch | None = None
        self.ab_sat_out_last = kept.get("sat_out")
        self.ab_sitting_out = match.get("sit_out")
        # game_start can lag behind game.state.
        self.ab_started = state == "in_progress"
        # Only spec -> team counts as joining. Keep the order across !reload.
        self.ab_teamjoin = self.ab_kept("teamjoin")
        for sid in [s for s in self.ab_teamjoin if s not in here]:
            del self.ab_teamjoin[sid]

        # Mid-game joins sit out first, even after a reload.
        self.ab_newcomers = self.ab_kept("newcomers")
        if not self.game_active:
            self.ab_newcomers.clear()
        # (Steam ID, request time). None keeps the spot until the match ends.
        self.ab_waiting = match.get("waiting", [])

        self.last_action = kept.get("last_action", DEFAULT_LAST_ACTION)
        # !prevent covers both checks at round start.
        self.prevent = match.get("prevent", False)
        self.prevent_round = match.get("prevent_round")
        self.slayed_round = match.get("slayed_round")
        self.ab_round = 0
        self.round_window = None
        self.uneven_job = None
        self.ab_forecast = (0, {})
        # Try to avoid moving anyone twice. Mid-game moves also rule out a swap.
        self.ab_moved = match.get("moved", set())
        self.ab_moved_midmatch = match.get("moved_midmatch", set())

        # Give each lineup change one round to get missing ratings.
        self.ab_change = match.get("dirty")
        self.ab_swap_waited = None
        # A late team_switch might describe a lineup we already checked.
        self.ab_checked = None
        # Steam IDs still waiting for team_switch after our own put().
        self.ab_expected = set()

        self.ab_log: MatchLog = self.ab_new_log()

        self.ratings_lock = threading.Lock()
        self.ab_ratings = {}  # (Steam ID, gametype) -> (rating, games, fetched at)
        self.ab_lookup_after = 0  # monotonic time
        if self.ab_enabled():
            self.ab_cache_ratings(list(here))

        # Rating limits
        self.elo_min: int = self.cvar_int("qlx_elo_limit_min")
        self.elo_max: int = self.cvar_int("qlx_elo_limit_max")
        self.GAMES_NEEDED = self.cvar_int("qlx_elo_games_needed")
        self.elo_bumps = []
        try:
            bumps = json.loads(self.get_cvar("qlx_mybalance_elo_bump_regs"))
            # isinstance(True, int) would pass.
            if not isinstance(bumps, list) or not all(
                isinstance(pair, list) and len(pair) == 2 and all(type(n) is int for n in pair)
                for pair in bumps
            ):
                raise ValueError("expected a list of integer pairs")
            self.elo_bumps = sorted(bumps)
        except (ValueError, TypeError) as exc:
            self.logger.warning("Invalid qlx_mybalance_elo_bump_regs: %s", exc)
        self.kicked = {}
        # Check the dict by identity so an old kick timer can't hit a reconnect.
        self.checks = self.ab_kept("checks")
        self.restricted = self.ab_kept("restricted")
        self.muted = set()
        self.exceptions = set()
        self.load_exceptions()
        # !reload resets temporary Elo limits and cancels kick timers. Recheck before restarting them.
        for sid in [s for s in self.checks if s not in here]:
            self.clear_check(sid, disconnected=True)
        self.recheck_ratings([s for s in self.checks if s not in self.restricted])
        self.release_eligible_players()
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
        self.add_command("autobalance", self.cmd_autobalance, 3, usage="[ON|OFF|NOW]")
        # Run before balance.py. RET_STOP leaves the command in chat, RET_STOP_ALL hides it.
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
        self.add_hook("vote_ended", self.handle_vote_ended, priority=minqlx.PRI_HIGH)
        self.add_hook("team_switch_attempt", self.handle_team_switch_attempt)

        self.handle_new_game()

        if self.match_running() and self.game.type_short in UNEVEN_TIMER_GAMETYPES:
            self.uneven_teams_pass()

    def ab_enabled(self):
        game = self.game
        return (game is not None and game.type_short in AB_GAMETYPES
                and self.cvar_int("qlx_mybalance_autobalance") != 0)

    def match_running(self):
        # game.state stays in_progress through intermission.
        game = self.game
        return self.game_active and game is not None and game.state == "in_progress"

    def ab_locked(self):
        return self.ab_balanced is not None and self.ab_enabled() and self.game.state == "countdown"

    def ab_wait_active(self):
        return self.ab_locked() or (self.match_running() and self.ab_enabled())

    # Match start

    def handle_game_countdown(self):
        self.game_active = True
        self.ab_started = False
        self.ab_pending = None
        if self.ab_enabled():
            self.ab_start_balance()
            self.cancel_shuffle_vote()  # a warmup vote can still be open

    def ab_start_balance(self, manual=False, why=None):
        self.ab_job = object()
        self.ab_pending = None
        self.ab_begin(self.ab_job, manual, why)

    @minqlx.next_frame
    def ab_begin(self, job, manual, why, refresh=True):
        """Read the teams on the main thread, fetch ratings in a worker and apply
        the split back on the main thread. Reuse fresh ratings if we have to retry.
        """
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
        # After a cancelled countdown or !autobalance now, keep the teams if we can.
        # Start over if more than half the players are new.
        repeat = (not manual and self.ab_balanced is not None
                  and sum(1 for sid in before if sid in self.ab_balanced) * 2 >= len(before))
        if repeat and before == self.ab_balanced:
            self.echo("teams are already balanced for this match")
            return
        odd_from, odd_rule = self.ab_odd_one_out(current)

        @minqlx.next_frame
        def failed():
            if job is self.ab_job and self.ab_pending is job:
                self.ab_pending = None
                self.msg("^1Balance failed^7 (see log).")

        @minqlx.thread
        def plan():
            try:
                teams, info, sit_out = self.ab_plan(before, odd_from, odd_rule, gt, repeat, why, refresh)
            except Exception:
                self.logger.exception("Auto-balance failed")
                failed()
                return
            apply(teams, info, sit_out)

        @minqlx.next_frame
        def apply(teams: Lineup, info: BalanceInfo, sit_out: int | None) -> None:
            if job is not self.ab_job:
                return
            if self.game.state != phase:
                # Keep ab_pending so game_start can report a timeout.
                return
            self.ab_pending = None
            if not manual and not self.ab_enabled():
                return
            live = self.playing()
            if line_up(live.values()) != before:
                self.ab_begin(job, manual, why, refresh=False)
                return

            earlier = self.ab_log["start"] if repeat else None
            self.ab_new_match(keep_moved=repeat)
            info["manual"] = manual
            info["repeat"] = repeat
            if earlier:
                info["earlier"] = {k: earlier.get(k) for k in ("mode", "reason", "moved", "specced", "earlier")}
            self.ab_log["start"] = info
            if info["guessed"] and not repeat:
                if info["guessed"] == len(before):
                    self.msg("^3qlstats does not answer^7 and nobody has a rating: teams not rebuilt.")
                else:
                    self.msg(f"^3qlstats does not answer^7: ^6{info['guessed']}^7 without a rating "
                             f"count as ^6{self.cvar_int('qlx_mybalance_default_rating')}^7.")

            if sit_out is not None or any(before[sid] != target for sid, target in teams.items()):
                self.ab_drop_suggestion()
            if sit_out is not None:
                live[sit_out].put("spectator")
                self.ab_wait_add(live[sit_out], front=True)
                # Keep this across rechecks. At game_start we'll know who actually sat out.
                self.ab_sitting_out = sit_out
            for sid, target in teams.items():
                if before[sid] != target:
                    live[sid].put(target)
            self.ab_balanced = dict(teams)
            # The switch to spec can reach us after game_start.
            self.ab_checked = dict(teams)
            self.ab_report(before, teams, sit_out, gt, info)

        self.ab_pending = job
        self.ab_pending_repeat = repeat
        plan()

    def ab_odd_one_out(self, current):
        """Skip whoever sat out last time. If we missed the joins, give ab_plan
        all the remaining candidates and let the ratings decide.
        """
        if len(current) % 2 == 0:
            return [], None
        others = [p for p in current.values() if p.steam_id != self.ab_sat_out_last]
        passed_over = ", not counting the one who sat out last" if len(others) < len(current) else ""
        last = max(others, key=lambda p: (self.ab_join_time(p), p.steam_id))
        if self.ab_join_time(last) > 0:
            return [last.steam_id], "joined last" + passed_over
        return [p.steam_id for p in others], "ratings (join order unknown)" + passed_over

    def ab_plan(
        self, before: Lineup, odd_from: list[int], odd_rule: str | None, gt: str, repeat: bool, why: str | None,
        refresh: bool,
    ) -> tuple[Lineup, BalanceInfo, int | None]:
        """Return the lineup, match log details and Steam ID of whoever sits out."""
        ok = self.ab_fetch_in_time(list(before), gt, refresh=refresh and not repeat)
        info: BalanceInfo = {
            "mode": "", "reason": "", "ratings_ok": ok, "moved": [], "specced": None,
            "guessed": sum((s, gt) not in self.ab_ratings for s in before),
        }

        odd = None
        if odd_from:
            odd = odd_from[0] if len(odd_from) == 1 else self.ab_choose_odd(list(before), odd_from, gt)
            info["odd_sid"] = str(odd)
            info["odd_rule"] = odd_rule
        current = {s: team for s, team in before.items() if s != odd}
        sids = sorted(current, key=lambda s: (-self.ab_rating(s, gt), s))
        if repeat:
            mode, reason = "keep", why or "countdown restarted"
        else:
            mode, reason = self.ab_start_mode(sids, gt)
        stats = self.ab_team_stats(before, gt)
        info.update(mode=mode, reason=reason, before=stats)

        # No ratings at all. Just fix the numbers, moving the last joiners first.
        if info["guessed"] == len(before):
            red = [s for s, team in current.items() if team == "red"]
            blue = [s for s, team in current.items() if team == "blue"]
            larger, other = (red, "blue") if len(red) > len(blue) else (blue, "red")
            larger.sort(key=lambda s: self.ab_teamjoin.get(s, 0))
            info.update(mode="kept", reason="no ratings, qlstats does not answer")
            return current | {s: other for s in larger[len(current) // 2:]}, info, odd

        # After a close game, leave a good split alone.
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
        prev = self.ab_prev_match
        if not prev or prev["gametype"] != gt:
            return "random", "fresh start"
        stayed = sum(1 for s in sids if s in prev["teams"])
        if stayed * 2 < len(sids):
            return "random", "fresh start, mostly new players"
        score = f"{prev['red']}-{prev['blue']}"
        margin = abs(prev["red"] - prev["blue"])
        if gt in ROUND_GAMETYPES:
            even = self.cvar_int("qlx_mybalance_even_margin")
            blowout = self.cvar_int("qlx_mybalance_blowout_margin")
        else:  # roughly 3 and 5 rounds out of 15
            total = max(1, prev["red"] + prev["blue"])
            even, blowout = 0.2 * total, 0.33 * total
        if margin <= even:
            return "keep", f"last match was even, {score}"
        if margin >= blowout:
            return "mix", f"last match was one-sided, {score}"
        return "random", f"last match {score}"

    def ab_choose_odd(self, steam_ids: list[int], candidates: list[int], gt: str) -> int:
        """Try benching each candidate. On a tie, bench the lower rated player."""
        evenness = {}

        def key(sid):
            rating = self.ab_rating(sid, gt)
            if rating not in evenness:
                rest = sorted((self.ab_rating(s, gt) for s in steam_ids if s != sid), reverse=True)
                options = find_team_splits(rest)
                evenness[rating] = (round(min(o.level for o in options), 2), round(min(o.avg_gap for o in options), 2))
            return (*evenness[rating], rating, sid)

        return min(candidates, key=key)

    @minqlx.next_frame
    def ab_report(self, before: Lineup, planned: Lineup, odd: int | None, gt: str, info: BalanceInfo) -> None:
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
                self.ab_tell_wait(player, "Odd number: you wait in spec, first in line, and join when one more "
                                          "player does.")
        for sid, team in planned.items():
            if before[sid] != team and actual.get(sid) == team:
                self.ab_moved.add(sid)
                info["moved"].append(str(sid))
                live[sid].center_print(f"You were moved to the {team} team")
        if actual != planned:
            if actual.keys() - {odd} != planned.keys() and self.ab_locked():
                # Someone joined or left since apply(). Keep the lock and check again.
                if self.ab_recheck is None:
                    self.ab_roster_changed()
                return
            self.ab_balanced = None
            self.msg("^1Balance incomplete^7: check teams.")
            return
        if not info["repeat"] and info["guessed"] < len(before):
            self.msg(f"^6Balanced^7: ^1{stats['avg_red']} ^7vs ^4{stats['avg_blue']}")

    def ab_team_stats(self, team_of: Lineup, gt: str) -> TeamStats:
        red = sorted((self.ab_rating(s, gt) for s, t in team_of.items() if t == "red"), reverse=True)
        blue = sorted((self.ab_rating(s, gt) for s, t in team_of.items() if t == "blue"), reverse=True)
        avg_red = sum(red) / len(red) if red else 0
        avg_blue = sum(blue) / len(blue) if blue else 0
        n = min(len(red), len(blue))
        level = sum(abs(a - b) for a, b in zip(red, blue)) / n if n else 0
        return {"red": len(red), "blue": len(blue), "avg_red": round(avg_red), "avg_blue": round(avg_blue),
                "avg_gap": round(abs(avg_red - avg_blue), 1), "level_gap": round(level, 1)}

    def ab_roster_changed(self):
        # One recheck is enough when several players join at once.
        if self.ab_enabled() and self.game.state == "countdown":
            token = self.ab_recheck = object()
            minqlx.delay(RECHECK_DELAY)(self.ab_recheck_now)(token)

    def ab_recheck_now(self, token):
        if token is not self.ab_recheck or not self.ab_enabled() or self.game.state != "countdown":
            return
        self.ab_recheck = None
        if self.ab_balanced is None:
            if self.ab_pending is None:
                self.ab_start_balance()
        elif line_up(self.playing().values()) != self.ab_balanced:
            self.ab_start_balance(why="players changed")

    def handle_game_start(self, data):
        # The player we sent to spec might already be back in by the time game_start
        # arrives. A mid-game join still counts as having missed the start.
        playing = self.playing()
        sitter = self.ab_sitting_out
        if sitter is not None and (sitter not in playing or sitter in self.ab_newcomers):
            self.ab_sat_out_last = sitter
        elif self.ab_sat_out_last in playing:
            self.ab_sat_out_last = None
        self.ab_sitting_out = None
        if self.ab_pending is not None and self.ab_pending is self.ab_job:
            if self.ab_pending_repeat:
                self.echo("players changed just before the start, no time to adjust the teams")
            else:
                self.msg("^1qlstats too slow^7: teams not balanced.")
        self.ab_pending = None
        self.ab_job = None
        self.game_active = True
        self.ab_started = True
        for event in self.ab_log["events"]:  # events between the actual start and this hook
            event["t"] = 0
        self.ab_log["t0"] = time.time()
        if self.game.type_short in UNEVEN_TIMER_GAMETYPES:
            self.uneven_teams_pass()

    # Team changes

    def handle_team_switch(self, player, old, new):
        if player is None:
            # Spec followed by a quick disconnect. The disconnect hook only saw a spectator.
            if old in ("red", "blue") and new not in ("red", "blue"):
                self.ab_spot_left(checked=line_up(self.playing().values()) == self.ab_checked)
            return
        # A second switch can make "new" stale before the first event arrives.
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
        self.ab_fill_spots()
        self.ab_roster_changed()
        if self.match_running() and self.game.type_short in UNEVEN_TIMER_GAMETYPES:
            self.start_uneven_check(player, team)

    def ab_track_switch(self, player, old, team):
        if not self.match_running() and not self.ab_locked():
            return
        sid = player.steam_id
        if old == "spectator" and team in ("red", "blue"):
            # The stats feed delivers team_switch and game_start in order, even when both
            # are late. A switch before game_start still belongs to the countdown.
            if self.ab_started:
                self.ab_newcomers.setdefault(sid, time.monotonic())
            if self.ab_enabled():
                self.ab_cache_ratings([sid])
        if not self.match_running():
            return
        if (old in ("red", "blue")) != (team in ("red", "blue")):  # ignore red <-> blue
            if sid in self.ab_expected:
                self.ab_expected.discard(sid)
            elif line_up(self.playing().values()) != self.ab_checked:
                self.ab_note_change()
        self.ab_log_event(player, "switch", team, old)

    def handle_player_disconnect(self, player, reason):
        sid = player.steam_id
        self.ab_log_event(player, "disconnect", player.team)
        self.ab_teamjoin.pop(sid, None)
        self.ab_newcomers.pop(sid, None)
        self.ab_expected.discard(sid)
        self.ab_wait_remove(sid)
        self.clear_check(sid, disconnected=True)
        if player.team in ("red", "blue"):
            self.ab_spot_left()

    def ab_spot_left(self, checked=False):
        if self.match_running() and not checked:
            self.ab_note_change()
        self.ab_drop_suggestion()
        self.ab_roster_changed()
        # The disconnecting player still shows up in teams() this frame.
        minqlx.next_frame(self.ab_fill_spots)()
        if self.match_running() and self.game.type_short in UNEVEN_TIMER_GAMETYPES:
            self.uneven_job = None
            minqlx.next_frame(self.uneven_teams_pass)()

    def ab_note_change(self):
        # Start missing lookups now. qlstats only updates ratings between games.
        self.ab_change = object()
        if self.ab_enabled():
            gt = self.game.type_short
            missing = [sid for sid in self.playing() if (sid, gt) not in self.ab_ratings]
            if missing:
                self.ab_cache_ratings(missing)

    # Join queue

    def handle_team_switch_attempt(self, player, old, new):
        if new == "spectator":  # don't pull them straight back in
            self.ab_wait_remove(player.steam_id)
        if new not in JOIN_REQUESTS:
            return
        if player.steam_id in self.restricted:
            player.tell("^6Your rating only allows you to spectate.")
            return minqlx.RET_STOP_ALL
        if not self.ab_wait_active():
            if old == "spectator":
                # Countdown might start before team_switch gets here.
                self.ab_teamjoin[player.steam_id] = time.time()
            return
        if old in ("red", "blue"):
            when = "until the match starts" if self.ab_locked() else "during the match"
            player.tell(f"^7Teams are locked {when}.")
            return minqlx.RET_STOP_ALL
        if old == "spectator":
            return self.ab_join_request(player)

    def ab_join_request(self, player):
        """Fill the smaller team right away. On even teams, wait for a pair."""
        already_waiting = any(p.steam_id == player.steam_id for p in self.ab_wait_list())
        # A join can beat the disconnect callback to a free spot. Check the queue first.
        if self.ab_waiting:
            if already_waiting:
                self.ab_wait_add(player)
            self.ab_fill_spots()
            if player.steam_id in self.playing():
                return minqlx.RET_STOP_ALL
        teams = self.teams()
        red, blue = len(teams["red"]), len(teams["blue"])
        limit = int(self.game.teamsize)
        if limit and min(red, blue) >= limit:  # let the server say the teams are full
            return
        if red != blue:
            target = "red" if red < blue else "blue"
            self.ab_place_joiner(player, target)
            player.tell(f"^7You were placed on {TEAM_LABEL[target]}^7.")
            return minqlx.RET_STOP_ALL
        others = [w for w in self.ab_wait_list() if w.steam_id != player.steam_id]
        if not others:
            self.ab_wait_add(player)
            self.ab_cache_ratings([player.steam_id])
            self.ab_tell_wait(player, "Teams are even: you are first in line and join when one more player does.")
            if not already_waiting:
                minqlx.delay(ANNOUNCE_WAIT)(self.ab_announce_wait)(player.steam_id)
            return minqlx.RET_STOP_ALL
        self.ab_pair_in(others[0], player, teams)
        return minqlx.RET_STOP_ALL

    def ab_wait_add(self, player, front=False):
        """If we sent the player to spec, put them first with no timeout."""
        sid = player.steam_id
        place = next((i for i, (s, _) in enumerate(self.ab_waiting) if s == sid), None)
        if front:
            self.ab_wait_remove(sid)
            self.ab_waiting.insert(0, (sid, None))
        elif place is None:
            self.ab_waiting.append((sid, time.time()))
        elif self.ab_waiting[place][1] is not None:  # renew without losing the spot
            self.ab_waiting[place] = (sid, time.time())

    def ab_wait_remove(self, sid):
        self.ab_waiting = [(s, t) for s, t in self.ab_waiting if s != sid]

    def ab_wait_list(self):
        """Prune the queue and return the remaining spectators in join order."""
        oldest = time.time() - self.ab_join_window()
        line = [(self.player(sid), since) for sid, since in self.ab_waiting
                if (since is None or since >= oldest) and sid not in self.restricted]
        line = [(p, since) for p, since in line if p is not None and p.team == "spectator"]
        self.ab_waiting = [(p.steam_id, since) for p, since in line]
        return [p for p, _ in line]

    def ab_join_window(self):
        return max(10, self.cvar_int("qlx_mybalance_join_window"))

    def ab_tell_wait(self, player, text):
        if dict(self.ab_waiting).get(player.steam_id) is not None:
            text += f" Your place lasts {self.ab_join_window()} seconds: join again to keep it."
        player.tell(f"^7{text}")

    def ab_announce_wait(self, sid):
        # Two quick joins shouldn't generate a waiting message.
        if not self.ab_wait_active():
            return
        for p in self.ab_wait_list():
            if p.steam_id == sid:
                self.msg(f"^7{p.name}^7 is waiting to join: when one more player presses join, both get in.")

    def ab_fill_spots(self):
        if not self.ab_wait_active():
            return
        waiting = self.ab_wait_list()
        limit = int(self.game.teamsize)  # 0 means unlimited
        while True:
            teams = self.teams()
            red, blue = len(teams["red"]), len(teams["blue"])
            if limit and min(red, blue) >= limit:  # put() ignores teamsize
                return
            if red == blue:
                if len(waiting) < 2:
                    return
                self.ab_pair_in(waiting.pop(0), waiting.pop(0), teams)
            elif waiting:
                player = waiting.pop(0)
                target = "red" if red < blue else "blue"
                self.ab_place_joiner(player, target)
                player.tell(f"^7A spot is free: you were placed on {TEAM_LABEL[target]}^7.")
            else:
                return

    def ab_pair_in(self, first, second, teams):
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

    def ab_place_joiner(self, player, target):
        # Record mid-game joins now. The round check can run before team_switch.
        player.put(target)
        sid = player.steam_id
        self.ab_teamjoin[sid] = time.time()
        if self.match_running():
            self.ab_newcomers[sid] = time.monotonic()
            self.ab_note_change()
            self.ab_expected.add(sid)
        self.ab_wait_remove(sid)

    # CA and FT

    def handle_round_countdown(self, round_number):
        if self.ab_change_missed(round_number):
            self.ab_note_change()
        self.ab_round = round_number
        window = self.round_window = object()
        self.ab_fill_spots()
        teams = self.teams()
        if len(teams["red"]) + len(teams["blue"]) <= 1:
            return
        self.announce_forecast(round_number, teams)
        # Wait for late joins but leave 800 ms for the moves to go through.
        delay_cvar = "g_freezeRoundDelay" if self.game.type_short == "ft" else "g_roundWarmupDelay"
        minqlx.delay(max(self.get_cvar(delay_cvar, int) / 1000 - 0.8, 0))(self.round_pass)(window)

    def ab_change_missed(self, round_number):
        """Catch roster changes before we announce the next round, even if team_switch is late."""
        if round_number == 1:
            # Round one can start counting down before game_start.
            return self.ab_balanced is not None and line_up(self.playing().values()) != self.ab_balanced
        return (not self.ab_change and self.ab_checked is not None
                and self.playing().keys() != self.ab_checked.keys())

    def announce_forecast(self, round_number, teams):
        # The actual moves get recalculated just before the round starts.
        steps, after, left_out = self.plan_team_actions(teams)
        actions = []
        named = {}  # don't announce the same move twice
        for player, action, target in steps:
            if action == "slay":
                actions.append(f"slay {player.name}^7")
                named[player.steam_id] = "slain"
            elif action == "spec":
                actions.append(f"spec {player.name}^7")
                named[player.steam_id] = "to spec"
            else:
                actions.append(f"move {player.name}^7 to {target}")
                named[player.steam_id] = f"to {target}"
        # Don't swap someone straight back after moving them.
        moved = [player.steam_id for player, action, _ in steps if action == "move"]
        swap = None if self.prevent or left_out else self.ab_swap_plan(after["red"], after["blue"], moved)
        if swap:
            r, b = swap
            actions.append(f"swap {r.name}^7/{b.name}^7")
            named[r.steam_id] = named[b.steam_id] = (r.steam_id, b.steam_id)
        self.ab_forecast = (round_number, named)
        if actions:
            self.msg(f"^6Next round^7: {', '.join(actions)}.")

    def ab_forecast_said(self, sid, outcome):
        forecast_round, said = self.ab_forecast
        return forecast_round == self.ab_round and said.get(sid) == outcome

    def round_pass(self, window):
        if window is self.round_window:
            self.uneven_teams_pass(swap_check=True)

    def handle_round_start(self, round_number):
        self.ab_round = round_number
        self.round_window = None
        if self.prevent:
            self.prevent_round = round_number
        self.ab_fill_spots()
        # Catch anyone who joined or left in the last 800 ms.
        self.uneven_teams_pass()

    def handle_round_end(self, data):
        # Leave round_window alone. The next countdown may already be running.
        if self.prevent and data["ROUND"] == self.prevent_round:
            self.prevent = False
            self.prevent_round = None
        self.ab_log_round(data)

    # CTF and TDM

    def start_uneven_check(self, player, team):
        """Restart the timer on each switch, but only warn once."""
        pending = self.uneven_job is not None
        self.uneven_job = None
        teams = self.teams()
        diff = len(teams["red"]) - len(teams["blue"])
        if not diff or (abs(diff) == 1 and self.odd_action() == "ignore"):
            return
        delay = max(0, self.cvar_int("qlx_mybalance_uneven_time"))
        if not pending:
            self.msg(f"^7Uneven teams. Checking again in ^6{delay}^7 seconds.")
        job = self.uneven_job = object()
        bigger = "red" if diff > 0 else "blue"
        if team == bigger and abs(diff) == 1 and self.odd_action() == "spec":
            # Hold the extra player in place until the timer runs out.
            self.hold_player(job, delay * 10, player.steam_id, team, player.position())
        else:
            minqlx.delay(delay)(self.run_uneven_check)(job)

    def hold_player(self, job, ticks, sid, team, pos):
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

    def run_uneven_check(self, job):
        if job is self.uneven_job and self.match_running():
            self.uneven_job = None
            self.uneven_teams_pass()

    # Uneven teams

    def uneven_teams_pass(self, swap_check=False):
        teams = self.teams()
        if (not self.match_running() or self.score_limit_reached()
                or len(teams["red"]) + len(teams["blue"]) <= 1):
            return
        # In a 4v2 with one player waiting, move one across for 3v3.
        # Filling a spot first would leave us with an odd number again.
        if (len(teams["red"]) - len(teams["blue"])) % 2 or len(self.ab_wait_list()) > 1:
            self.ab_fill_spots()
        steps, _, left_out = self.plan_team_actions(self.teams())
        for player, action, target in steps:
            self.apply_team_action(player, action, target)
        if swap_check and not left_out:
            self.ab_swap_check(self.teams())

    def plan_team_actions(self, teams):
        """Plan moves on a copy so the round announcement can use the same code.
        Slain and ignored players stay on their team but drop out of the count.
        """
        after = {"red": list(teams["red"]), "blue": list(teams["blue"])}
        left_out = set()
        steps = []
        while True:
            counted = {team: [p for p in after[team] if p.steam_id not in left_out] for team in after}
            last = self.pick_last(counted)
            if last is None:
                return steps, after, bool(left_out)
            diff = len(counted["red"]) - len(counted["blue"])
            action = "move" if diff % 2 == 0 else self.odd_action()
            target = ("blue" if diff > 0 else "red") if action == "move" else "spectator"
            if action in ("slay", "ignore"):
                left_out.add(last.steam_id)
            else:
                after = {team: [p for p in after[team] if p.steam_id != last.steam_id] for team in after}
                if action == "move":
                    after[target].append(last)
            if action != "ignore":
                steps.append((last, action, target))

    def apply_team_action(self, player, action, target):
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
                if self.ab_wait_active():
                    self.ab_wait_add(player, front=True)
                    self.ab_tell_wait(player, "Uneven teams: you wait in spec, first in line, and join when "
                                              "one more player does.")
                else:
                    player.tell("^7You were moved to spec to even the teams.")
        self.note_team_action(player, action, source, target)

    def note_team_action(self, player, action, source, target):
        if action == "move":
            self.ab_moved.add(player.steam_id)
            self.ab_moved_midmatch.add(player.steam_id)
            self.ab_log_event(player, "plugin_move", target)
            outcome = f"to {target}"
        elif action == "spec":
            self.ab_log_event(player, "plugin_spec", source)
            outcome = "to spec"
        else:
            self.ab_log_event(player, "plugin_slay", source)
            outcome = "slain"
        if not self.ab_forecast_said(player.steam_id, outcome):
            self.msg(f"^6Teams^7: {player.name}^7 {outcome}.")

    def odd_action(self):
        if self.prevent or self.slayed_round == self.ab_round:
            return "ignore"
        return self.last_setting()

    def last_setting(self):
        if self.last_action == "slay" and "anti_rape" in minqlx.Plugin._loaded_plugins:
            return "spec"
        return self.last_action

    def pick_last(self, teams):
        # The round one preview can run before the game is in_progress.
        if self.ab_enabled():
            return self.ab_pick_player(teams)

        red, blue = teams["red"], teams["blue"]
        if len(red) == len(blue):
            return None
        bigger_team = red if len(red) > len(blue) else blue
        if self.game.red_score + self.game.blue_score >= 1:
            return min(bigger_team, key=lambda p: (self.score_of(p), -self.ab_join_time(p), p.steam_id))
        last = max(bigger_team, key=lambda p: (self.ab_join_time(p), p.steam_id))
        # Loaded mid-game with no join order. Wait for a score.
        return last if self.ab_join_time(last) > 0 else None

    def ab_pick_player(self, teams):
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
            src = [q for q in source if q.steam_id != p.steam_id]
            gap = avg(src) - avg(other + [p] if moves else other)
            return gap_value(gap if source_name == "red" else -gap, trailing)

        # With !last spec, even a late joiner on the smaller team sits out
        # before a starter. The next move evens up the teams.
        if abs(diff) % 2:
            newcomers = [p for p in source if p.steam_id in self.ab_newcomers]
            if not newcomers and self.odd_action() == "spec":
                newcomers = [p for p in other if p.steam_id in self.ab_newcomers]
            if newcomers:
                return max(newcomers, key=lambda p: self.ab_newcomers[p.steam_id])

        played = (self.game.red_score + self.game.blue_score) >= 1
        if played:
            ranked = sorted(source, key=lambda p: (self.score_of(p), -self.ab_join_time(p), p.steam_id))
        else:
            ranked = sorted(source, key=lambda p: (-self.ab_join_time(p), p.steam_id))

        if abs(diff) % 2 == 0:
            candidates = [p for p in ranked if p.steam_id not in self.ab_moved] or ranked
            return min(candidates, key=lambda p: value(p, moves=True))

        size = max(1, self.cvar_int("qlx_mybalance_last_pool"))
        if played:
            pool = ranked[:size]
        else:
            # If we missed every join, consider the whole team. Slot order means nothing here.
            known = [p for p in ranked if self.ab_join_time(p) > 0]
            pool = known[:size] if known else ranked
        return min(pool, key=lambda p: value(p, moves=False))

    def ab_join_time(self, player):
        """Time of the last join from spec, or 0 if the player was already in on load."""
        return self.ab_teamjoin.get(player.steam_id, 0)

    @staticmethod
    def score_of(player):
        stats = player.stats
        return stats.score if stats else 0

    def ab_trailing(self):
        red, blue = self.game.red_score, self.game.blue_score
        if red == blue:
            return None
        return "red" if red < blue else "blue"

    def score_limit_reached(self):
        name = SCORE_LIMITS.get(self.game.type_short)
        if name is None:
            return False
        limit = getattr(self.game, name)
        return limit > 0 and limit in (self.game.blue_score, self.game.red_score)

    # Mid-game swaps (CA and FT)

    def ab_swap_check(self, teams):
        """Allow one swap per roster change. Wait at most one round for missing ratings."""
        if self.prevent or not self.ab_change or not self.ab_enabled():
            return
        red, blue = teams["red"], teams["blue"]
        if self.ab_swap_must_wait(red + blue):
            self.ab_swap_waited = self.ab_change
        else:
            swap = self.ab_swap_plan(red, blue)
            self.ab_change = None
            if swap:
                self.apply_swap(*swap)
        self.ab_checked = line_up(self.playing().values())

    def ab_swap_must_wait(self, players):
        gt = self.game.type_short
        missing = any((p.steam_id, gt) not in self.ab_ratings for p in players)
        return missing and self.ab_swap_waited is not self.ab_change

    def ab_swap_plan(self, red, blue, skip=()):
        """Pick a red/blue pair that closes the rating gap. For close calls,
        split the top two first, then favour players with lower scores.
        """
        limit = self.cvar_int("qlx_mybalance_swap_gap")
        gt = self.game.type_short
        if limit <= 0 or not self.ab_change or not self.ab_enabled() or gt not in ROUND_GAMETYPES:
            return None
        if len(red) != len(blue) or len(red) < 2:
            return None
        # Don't announce a swap while we're still waiting on a rating.
        if self.ab_swap_must_wait(red + blue):
            return None

        def rating(p):
            return self.ab_rating(p.steam_id, gt)

        size = len(red)
        gap = (sum(rating(p) for p in red) - sum(rating(p) for p in blue)) / size
        if abs(gap) <= limit:
            return None
        trailing = self.ab_trailing()
        red_ids = {p.steam_id for p in red}
        # Keep at least one late joiner on each side if both teams have one.
        # Otherwise a starter may have to switch teams when one of the pair quits.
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
                # Flip together_now only if exactly one of the top two moves.
                together = together_now != ((r.steam_id in best_two) != (b.steam_id in best_two))
                options.append(SwapOption(gap_value(new_gap, trailing), r, b, together))
        if not options:
            return None
        best = min(options, key=lambda o: o.value)
        close = [o for o in options if o.value <= best.value + LEVEL_TOLERANCE]
        pick = min(close, key=lambda o: (o.together, self.score_of(o.red) + self.score_of(o.blue), o.value))
        return pick.red, pick.blue

    def apply_swap(self, r, b):
        self.ab_drop_suggestion()
        r.put("blue")
        b.put("red")
        self.ab_moved.update((r.steam_id, b.steam_id))
        self.ab_moved_midmatch.update((r.steam_id, b.steam_id))
        self.ab_log_event(r, "plugin_swap", "blue", "red")
        self.ab_log_event(b, "plugin_swap", "red", "blue")
        if not self.ab_forecast_said(r.steam_id, (r.steam_id, b.steam_id)):
            self.msg(f"^6Teams^7: swap {r.name}^7/{b.name}^7.")
        r.center_print("You were moved to the blue team")
        b.center_print("You were moved to the red team")

    # Match end and reload

    def handle_game_end(self, data):
        self.stop_match()
        self.ab_match_ended(data)
        self.ab_new_match()  # round one can start counting down before the next game_start

    def ab_match_ended(self, data):
        red, blue = int(data["TSCORE0"]), int(data["TSCORE1"])
        gt = data["GAME_TYPE"].lower()
        aborted = bool(data["ABORTED"])
        teams = self.teams()
        team_of = {p.steam_id: team for team in ("red", "blue") for p in teams[team]}

        if not aborted and gt in AB_GAMETYPES and team_of:
            self.ab_prev_match = {"red": red, "blue": blue, "gametype": gt, "teams": team_of}

        if self.cvar_int("qlx_mybalance_log"):
            record = self.ab_match_record(data, teams, gt, red, blue, aborted)
            # Take a snapshot before the next game starts writing to the log.
            self.ab_store_log(json.dumps(record))

    def handle_map(self, mapname, factory):
        self.stop_match()
        self.ab_new_match()

    @minqlx.delay(3)
    def handle_new_game(self):
        # new_game also fires on cancelled countdowns and restarts on the same map.
        if self.game.state in ("in_progress", "countdown"):
            return
        self.game_active = False
        self.uneven_job = None
        gt = self.game.type_short
        self.recheck_ratings([sid for sid, check in self.checks.items() if check["gt"] != gt])

    def stop_match(self):
        self.round_window = None
        self.ab_round = 0
        self.ab_forecast = (0, {})
        self.prevent = False
        self.prevent_round = None
        self.slayed_round = None
        self.uneven_job = None
        self.ab_job = None
        self.ab_pending = None
        self.ab_recheck = None
        self.ab_balanced = None
        self.ab_sitting_out = None
        self.ab_change = None
        self.ab_checked = None
        self.ab_expected.clear()
        self.ab_waiting = []
        self.game_active = False

    def ab_new_match(self, keep_moved=False):
        if not keep_moved:
            self.ab_moved = set()
        self.ab_moved_midmatch = set()
        self.ab_newcomers.clear()
        self.ab_log = self.ab_new_log()

    def handle_unload(self, plugin):
        if plugin == self.__class__.__name__:
            # Keep the queue and moves across !reload. Let the next countdown lock teams again.
            self.ab_kept("reload").update(
                last_action=self.last_action, sat_out=self.ab_sat_out_last, sit_out=self.ab_sitting_out,
                prevent=self.prevent, prevent_round=self.prevent_round, slayed_round=self.slayed_round,
                dirty=self.ab_change, moved=self.ab_moved, moved_midmatch=self.ab_moved_midmatch,
                waiting=self.ab_waiting)
            self.stop_match()
            # Detach the old callbacks without clearing the checks the new instance needs.
            self.checks = {}
            for sid in self.muted:
                player = self.player(sid)
                if player:
                    player.unmute()
            self.muted.clear()

    # Commands and votes

    def cmd_teams(self, player, msg, channel):
        """Show what the next round would do without scheduling a swap."""
        if not self.ab_enabled():
            return None  # let balance.py handle it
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
        elif self.prevent and self.prevent_round is None:
            channel.reply("^7No swap at the next round start (^6!prevent^7).")
        elif len(teams["red"]) != len(teams["blue"]):
            # A slay or !prevent this round has no effect on the next one.
            if (len(teams["red"]) - len(teams["blue"])) % 2 == 0 or self.last_setting() == "spec":
                channel.reply("^7Uneven teams: the next round start evens them first (see ^6!last^7), "
                              "a swap can only come after that.")
            else:
                channel.reply(f"^7Uneven teams: with ^6!last {self.last_setting()}^7 they stay uneven, so no swap.")
        elif self.ab_swap_plan(teams["red"], teams["blue"]):
            # Scores can still change who gets swapped.
            channel.reply("^6Next round^7: two players swap teams.")
        else:
            channel.reply(f"^7No swap planned. One only comes after players come or go, "
                          f"with a difference over {limit}.")
        if self.ab_wait_active():
            waiting = self.ab_wait_list()
            if waiting:
                channel.reply("^7Waiting to join: " + "^7, ".join(p.name for p in waiting) + "^7.")
        return minqlx.RET_STOP

    def cmd_balance(self, player, msg, channel):
        if not self.ab_enabled():
            return None
        channel.reply("^6!balance^7 is not used: auto-balance builds the teams at the start of the match.")
        return minqlx.RET_STOP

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
                self.ab_drop_suggestion()
                if self.game.state in ("countdown", "in_progress"):
                    self.cancel_shuffle_vote()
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
        # Without a round_end hook this would last all game.
        if self.game.type_short in UNEVEN_TIMER_GAMETYPES:
            channel.reply("^7!prevent does not work in CTF and TDM. Use ^6!last ignore^7 instead.")
            return
        self.prevent = True
        self.prevent_round = None
        channel.reply("^7You will prevent the last player to be acted on at the start of next round.")

    def handle_vote_called(self, caller, vote, args):
        if vote.lower() != "shuffle":
            return
        if self.ab_enabled() and self.game.state in ("countdown", "in_progress"):
            caller.tell("^7Callvote shuffle is only allowed in warmup: auto-balance takes care of the teams.")
            return minqlx.RET_STOP_ALL

    def cancel_shuffle_vote(self):
        # Configstring 9 holds the current vote.
        if minqlx.get_configstring(9).partition(" ")[0].lower() == "shuffle" and minqlx.force_vote(False):
            self.msg("^7Shuffle vote cancelled: auto-balance takes care of the teams.")

    def handle_vote_ended(self, votes, vote, args, passed):
        # qlx_balanceAuto schedules another balance 3.5s after a shuffle vote passes.
        # By then we might already have balanced the teams.
        if passed and vote.lower() == "shuffle" and self.ab_enabled():
            return minqlx.RET_STOP

    def ab_drop_suggestion(self):
        # balance.py can still act on !agree after the teams change.
        balance = minqlx.Plugin._loaded_plugins.get("balance")
        if getattr(balance, "suggested_pair", None):
            balance.suggested_pair = None
            balance.suggested_agree = [False, False]
            self.msg("^6!teams^7 suggestion cancelled (teams changed).")

    # Ratings

    def ab_rating(self, steam_id, gt):
        entry = self.ab_ratings.get((steam_id, gt))
        if entry:
            return entry[0]
        local = self.local_rating(steam_id, gt)
        return self.cvar_int("qlx_mybalance_default_rating") if local is None else local

    def ab_has_fresh_rating(self, sid, gt):
        entry = self.ab_ratings.get((sid, gt))
        return entry is not None and time.time() - entry[2] <= CACHE_EXPIRE

    def local_rating(self, sid, gt):
        value = self.db.get(RATING_KEY.format(sid, gt))
        return None if value is None else int(value)

    @minqlx.thread
    def ab_cache_ratings(self, steam_ids):
        try:
            self.ab_fetch_ratings(steam_ids, self.game.type_short)
        except Exception:
            if self.game is not None:  # no game while the next map loads
                self.logger.exception("Could not cache player ratings")

    def ab_fetch_in_time(self, steam_ids, gt, refresh):
        # requests doesn't include DNS in its timeout. Cap the whole lookup here.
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
        """Fetch missing or expired ratings in a worker. Pass refresh=True for a new match."""
        if not refresh:
            steam_ids = [sid for sid in steam_ids if not self.ab_has_fresh_rating(sid, gt)]
        if not steam_ids:
            return True
        api = self.get_cvar("qlx_balanceApi")
        local = [sid for sid in steam_ids if self.local_rating(sid, gt) is not None]
        if local:
            # Keep the games played. ab_store_ratings fills in the local rating.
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
        default = self.cvar_int("qlx_mybalance_default_rating")
        with self.ratings_lock:
            if api != self.get_cvar("qlx_balanceApi"):
                return False  # !elotype changed while the request was in flight
            for sid in steam_ids:
                rating, games = ratings.get(sid, (0, 0))
                local = self.local_rating(sid, gt)
                if local is not None:
                    rating = local
                elif not games:
                    rating = default
                self.ab_ratings[sid, gt] = (rating, games, time.time())
        return True

    @staticmethod
    def lookup(ids, gt, api, timeout=REQUEST_TIMEOUT, skip_untracked=False, untracked_ids=None):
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
        """Return (rating, games), (0, 0) for unrated players or None on lookup failure."""
        for attempt in range(MAX_ATTEMPTS):
            try:
                return self.lookup([sid], gt, api, untracked_ids=untracked_ids).get(sid, (0, 0))
            except LOOKUP_ERRORS as exc:
                if attempt == MAX_ATTEMPTS - 1:
                    self.echo(f"rating lookup failed: {exc}")
        return None

    def ab_ratings_changed(self, sid=None):
        # A change to a live rating invalidates any split we already calculated.
        if not self.ab_enabled() or (sid is not None and sid not in self.playing()):
            return
        self.ab_job = self.ab_pending = self.ab_recheck = None
        self.ab_balanced = None
        if self.ab_change:
            self.ab_change = object()
        if self.game.state == "countdown":
            self.ab_start_balance()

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
        # RET_USAGE would also run the command in balance.py.
        channel.reply(f"^7Usage: ^6{msg[0]} {usage}")
        return minqlx.RET_STOP

    @staticmethod
    def drop_balance_rating(sid, gt):
        # balance.py caches local ratings indefinitely and never sees our !setrating.
        balance = minqlx.Plugin._loaded_plugins.get("balance")
        if balance is not None:
            with balance.ratings_lock:
                balance.ratings.get(sid, {}).pop(gt, None)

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
        if not self.ab_enabled():
            return None
        if not self.players():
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
        """Accept an offline Steam ID or look up a connected player by slot or name."""
        if len(query) == 17 and query.isdigit():
            sid = int(query)
            target = self.player(sid)
            return sid, target.name if target else str(sid)
        try:
            target = self.find_by_name_or_id(player, query)
        except minqlx.NonexistentPlayerError:
            player.tell(f"Sorry, but no players matched your tokens: {query}.")
            return None, None
        if not target:
            return None, None
        return target.steam_id, target.name

    # Rating limits

    def handle_player_connect(self, player, connected=False):
        """Returning a message makes the client retry. With blocking enabled,
        a later attempt picks up the result. Otherwise check the player after joining.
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
        # No rating key yet means pending. None means the lookup failed.
        check = {"gt": gt, "api": api, "block": block}
        self.checks[sid] = check

        @minqlx.next_frame
        def ready(result):
            if self.checks.get(sid) is not check:
                return
            if api != self.get_cvar("qlx_balanceApi"):
                self.recheck_ratings([sid])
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

        self.fetch_for_check(sid, gt, api, ready)
        if block:
            self.expire_lookup(sid, check)
            return "Fetching your skill rating..."

    @minqlx.thread
    def fetch_for_check(self, sid, gt, api, ready):
        untracked = set()
        result = self.lookup_one(sid, gt, api, untracked)
        if result is not None and gt in AB_GAMETYPES:
            try:
                ratings = {} if sid in untracked else {sid: result}
                self.ab_store_ratings([sid], gt, api, ratings)
            except Exception:
                self.logger.exception("Could not cache the connecting player's rating")
        ready(result)

    @minqlx.delay(60)
    def expire_lookup(self, sid, check):
        # Reuse the result while the client retries.
        if self.checks.get(sid) is check and sid not in self.restricted:
            self.checks.pop(sid)

    def check_rating(self, player, check):
        sid = player.steam_id
        if check["rating"] is None or self.is_exempt(player):
            self.clear_check(sid)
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

        # Players close to the limit can still get in for !nokick.
        if sid in self.restricted:
            return
        self.restricted[sid] = player.clean_name
        if len(self.kicked) >= KICKED_MAX and sid not in self.kicked:
            self.kicked.pop(next(iter(self.kicked)))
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
        # Check again at mute and kick time in case an admin used !nokick or changed the limits.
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
                self.recheck_ratings([sid])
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
        self.checks.pop(sid, None)
        self.restricted.pop(sid, None)
        if sid in self.muted:
            self.muted.remove(sid)
            player = None if disconnected else self.player(sid)
            if player:
                player.unmute()

    def recheck_ratings(self, steam_ids):
        for sid in steam_ids:
            self.clear_check(sid)
            player = self.player(sid)
            if player:
                self.handle_player_connect(player, connected=True)

    def is_exempt(self, player):
        level = self.cvar_int("qlx_mybalance_perm_allowed")
        return player.steam_id in self.exceptions or self.db.has_permission(player, level)

    def evaluate_elo_games(self, player, elo, games):
        """Return (reason, rating) for restricted players. Local ratings bypass the games minimum."""
        local = self.local_rating(player.steam_id, self.game.type_short)
        if local is not None:
            elo = local
        elif games < self.GAMES_NEEDED:
            return ("uninformative", elo) if self.cvar_int("qlx_mybalance_exclude") else None
        elif not elo and not games:
            return None  # unrated with qlx_elo_games_needed set to 0
        if elo < self.elo_min:
            return "low", elo
        if elo > self.max_elo(player.steam_id):
            return "high", elo
        return None

    def max_elo(self, sid):
        # Only the highest matching tier applies.
        if not self.elo_bumps:
            return self.elo_max

        games = sum(int(self.db.get(key.format(sid)) or 0) for key in (COMPLETED_KEY, LEFT_KEY))
        for threshold, bump in reversed(self.elo_bumps):
            if games >= threshold:
                return self.elo_max + bump
        return self.elo_max

    def release_eligible_players(self):
        for sid in list(self.restricted):
            current, check = self.player(sid), self.checks[sid]
            if current and (check["gt"] != self.game.type_short or check["api"] != self.get_cvar("qlx_balanceApi")):
                self.recheck_ratings([sid])
            # Another plugin can reject the connection after our check. No disconnect hook then.
            elif (not current or self.is_exempt(current)
                    or not self.evaluate_elo_games(current, *check["rating"])):
                self.clear_check(sid)
                self.kicked.pop(sid, None)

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
        self.list_kicked(player)

    @minqlx.thread
    def list_kicked(self, player):
        @minqlx.next_frame
        def reply(text):
            player.tell(text)  # minqlx supplies a dummy player for console commands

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

    # Export with redis-cli lrange minqlx:mybalance:matches 0 -1 > matches.jsonl

    def ab_new_log(self) -> MatchLog:
        return {"t0": time.time(), "start": None, "rounds": [], "events": []}

    def ab_log_event(self, player, kind, team, old=None):
        # For plugin_spec and disconnect, team is the team the player left.
        if not self.match_running():
            return
        self.ab_log["events"].append({
            "t": int(time.time() - self.ab_log["t0"]), "round": self.ab_round, "type": kind,
            "sid": str(player.steam_id), "team": team, "from": old,
            "score": f"{self.game.red_score}-{self.game.blue_score}"})

    def ab_log_round(self, data):
        teams = self.teams()
        self.ab_log["rounds"].append({
            "round": data["ROUND"], "won": data["TEAM_WON"].lower(),
            "red": [str(p.steam_id) for p in teams["red"]], "blue": [str(p.steam_id) for p in teams["blue"]]})

    def ab_match_record(self, data, teams, gt, red, blue, aborted):
        players = []
        for team in ("red", "blue"):
            for p in teams[team]:
                row = {"sid": str(p.steam_id), "name": p.clean_name, "team": team,
                       "moved": p.steam_id in self.ab_moved}
                try:
                    st = p.stats
                    row.update(score=st.score, kills=st.kills, deaths=st.deaths,
                               dmg_dealt=st.damage_dealt, dmg_taken=st.damage_taken)
                except AttributeError:  # stats can disappear during a map change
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
        try:
            self.db.rpush(MATCH_LOG_KEY, entry)
            self.db.ltrim(MATCH_LOG_KEY, -MATCH_LOG_MAX, -1)
        except Exception:
            self.logger.exception("Could not store the match log")

    def playing(self):
        # Player.team is a snapshot. Get fresh players after a put().
        teams = self.teams()
        return {p.steam_id: p for p in teams["red"] + teams["blue"]}

    def cvar_int(self, name):
        try:
            return int(self.get_cvar(name))
        except (TypeError, ValueError):
            return int(CVAR_DEFAULTS[name])

    @minqlx.next_frame
    def echo(self, text):
        # Workers need to send console commands via next_frame.
        minqlx.console_command(f"echo mybalance: {text}")

    @staticmethod
    def ab_kept(name):
        """Keep state on the minqlx module across !reload mybalance."""
        store = getattr(minqlx, "_mybalance_kept", None)
        if store is None:
            store = {}
            minqlx._mybalance_kept = store
        return store.setdefault(name, {})
