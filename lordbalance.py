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
# - setting up an ELO* limit (minimum and maximum values)
# - kicking players outside this limit
# - - prevent players from getting kicked with !nokick
# - allowing players outside the limit to only spec
# - blocking players outside the limit from connecting
# - - block players, but normal kick those who are close_enough
# - Uneven teams action: spec, slay, ignore
# - Display ready-up interval reminders during a long warmup
# - Optional autoshuffle before a match (disables shuffle callvotes)
# - Freezes then specs players while teams are uneven in CTF and TDM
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
#       ^ (set "1" if you want an automatic shuffle before every match)
#
# - set qlx_mybalance_exclude "0"
#       ^ (set "1" if you want to kick players without enough info/games)
#
# - set qlx_elo_kick "1"
#       ^ (set "1" to kick spectators after they joined)
#
# - set qlx_elo_block_connecters "0"
#       ^ (set "1" to block players from connecting)
#
# - set qlx_elo_close_enough "20"
#       ^ (if blocking is on, and a player's glicko differs less than N from
#          the limit, let them join for a normal kick (giving a chance to !nokick))
#         (set this to 0 to disable this feature)
#
# - set qlx_mybalance_warmup_seconds "300"
#       ^ (how many seconds of warmup before readyup messages come. Set to -1 to disable)
#
# - set qlx_mybalance_warmup_interval "60"
#       ^ (interval in seconds for readyup messages)
#
# - set qlx_mybalance_uneven_time "10"
#       ^ (for CTF and TDM, specify how many seconds to wait before balancing uneven teams)
#
# - set qlx_mybalance_elo_bump_regs "[]"
#       ^ (Add a little bump to the boundary for regulars.
#           This list must be in ordered lists of [games_needed, elo_bump] from small to big
#           E.g. "[ [25,100],  [50,200],  [75,400],  [100,800] ]"
#           --> if a player has played 60 games on our server -> he reaches [50,200] and the upper elo limit adds 200)
#
# ---------------------------------------------------------------------------
# AUTO-BALANCE (added; not part of iouonegirl's original plugin)
#
# At match start (once, during the countdown) the teams are rebuilt on rating.
# For the rest of that countdown the teams are locked: nobody can switch
# between red and blue, and a spectator who joins gets the team that needs him.
# If a player leaves or a spot is filled during that countdown, the teams are
# adjusted again with the smallest change that works, right up to the start.
# While the teams are even nobody joins alone: a spectator who presses join waits
# until a second one does, then one goes to each team. If a spot opens first, the
# one who has waited longest takes it. A player the plugin had to put in spec is
# first in line. Only someone who asked within qlx_mybalance_join_window seconds is
# put in automatically; after that he is asked to press join again. Players who
# only watch are never touched.
# The chat is kept to a minimum: one line when the teams are built, one line
# before a round when something will happen, one line when something failed.
# During the match nobody is moved unless a player leaves or joins. Then the
# numbers are evened as before, and if that leaves the average ratings more than
# qlx_mybalance_swap_gap apart, two players swap teams at the next round start.
# A "!teams" suggestion of the standard balance plugin is dropped whenever the
# teams change, so a swap worked out for other teams is never carried out.
# A countdown that is called off and starts again leaves balanced teams alone,
# or makes the smallest change that works if players came or went in between.
# If qlstats does not answer in time the chat says so and nothing is touched.
# "Joined last" means: went from spec into a team last. Switching between red and
# blue does not count. The order is kept across "!reload mybalance". For players
# who were already in when the plugin was first loaded the order is unknown; then
# nobody is picked for his place in a list (the choice is made on ratings).
# The rules:
#   * equal numbers on both teams; with an odd number the player who joined
#     last waits in spec
#   * the two highest rated players never share a team, the top four split 2-2
#   * aim for an average rating gap of 5 or less, using a bounded search above 20 players
#   * of the splits that pass, the one with the most even levels wins: best vs
#     best, second vs second and so on down the list
#   * the previous match picks among the splits that are equally good:
#       even match        -> the split closest to the current teams, and nothing
#                            is touched if the teams are already even enough
#       one-sided match   -> the old teams are mixed as much as possible
#       mostly new players -> fresh start, rating only
# During the match the plugin never moves anyone on its own. When somebody
# joins or leaves, the choices that have to be made anyway (which team a new
# player gets, who is moved or sits out when the numbers are uneven) go in
# favour of the team that is behind.
#
# - set qlx_mybalance_autobalance "1"
#       ^ (master switch. "0" gives the old behaviour, including autoshuffle)
# - set qlx_mybalance_default_rating "900"
#       ^ (rating used for players qlstats has no rating for, or who are untracked)
# - set qlx_mybalance_keep_gap "20"
#       ^ (after an even match the teams are left alone if their average ratings
#          differ by less than this)
# - set qlx_mybalance_even_margin "3"
#       ^ (previous match counts as even if it was decided by at most this many rounds)
# - set qlx_mybalance_blowout_margin "5"
#       ^ (previous match counts as one-sided from this many rounds)
# - set qlx_mybalance_last_pool "3"
#       ^ (when someone has to sit out mid-match: choose among this many of the
#          lowest scoring players on the bigger team. "1" = always the lowest score)
# - set qlx_mybalance_swap_gap "30"
#       ^ (mid-match, after a player has left or joined: if the numbers are even but
#          the average ratings differ by more than this, two players swap teams at
#          the next round start. One swap per change, and nobody is moved across
#          twice during a match. "0" = never swap)
# - set qlx_mybalance_join_window "120"
#       ^ (seconds. A player who has to wait for a spot is put in automatically only
#          if he asked to join, or was put in spec by the plugin, within this time.
#          After that he gets a private "press join" message instead, so nobody who
#          has left his keyboard is put into a match)
# - set qlx_mybalance_log "1"
#       ^ (store one entry per finished match in Redis, in the list
#          "minqlx:mybalance:matches": newest last, the latest 2000 are kept.
#          Export with: redis-cli lrange minqlx:mybalance:matches 0 -1 > matches.jsonl)
#
# Admin command: !autobalance [on|off|now]   ("now" runs it at once, e.g. in warmup)
# ---------------------------------------------------------------------------
#
import minqlx
import requests
import itertools
import threading
import random
import json
import time
import os

from .iouonegirl import iouonegirlPlugin

VERSION = "v0.56.5"

# Options: spec, slay, ignore
# "spec" keeps the teams equal in numbers during the match; change it with !last
DEFAULT_LAST_ACTION = "spec"

TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
PLAYER_KEY = "minqlx:players:{}"
COMPLETED_KEY = PLAYER_KEY + ":games_completed"
LEFT_KEY = PLAYER_KEY + ":games_left"

EXCEPTIONS_FILE = "exceptions.txt"

# Elo retrieval vars
EXT_SUPPORTED_GAMETYPES = ("ca", "ctf", "dom", "ft", "tdm", "duel", "ffa")
RATING_KEY = "minqlx:players:{0}:ratings:{1}" # 0 == steam_id, 1 == short gametype.
MAX_ATTEMPTS = 3
REQUEST_TIMEOUT = 10 # seconds; without one a lookup thread can hang forever
CACHE_EXPIRE = 60*30 # 30 minutes TTL.
SUPPORTED_GAMETYPES = ("ca", "ctf", "dom", "ft", "tdm")

# Auto-balance
MAX_AVG_GAP = 5
MAX_EXACT_PLAYERS = 20
LEVEL_TOLERANCE = 5      # splits this close to the most even one count as equally good
ROUND_GAMETYPES = ("ca", "ft")   # the margins in the cvars are rounds in these gametypes
START_FETCH_TIMEOUT = 5  # seconds to wait for qlstats during the countdown
RECHECK_DELAY = 0.3      # seconds to wait after a player joins or leaves during the countdown
WAIT_KEEP = 1800         # seconds a player who asked to join keeps his place in line
PROMPT_EVERY = 30        # seconds between two "press join" messages to the same player
MATCH_LOG_KEY = "minqlx:mybalance:matches"   # Redis list, one JSON entry per finished match
MATCH_LOG_MAX = 2000     # older entries are dropped


def team_candidates(ratings):
    """Keep #1 and #2 apart and split the top four evenly."""
    count = len(ratings)
    size = count // 2
    for third in (2, 3):
        if count <= MAX_EXACT_PLAYERS:
            for rest in itertools.combinations(range(4, count), size - 2):
                yield (0, third) + rest
            continue

        # On large servers, draft in pairs and try one swap outside the top four.
        team = {0, third}
        gap = 2 * (ratings[0] + ratings[third]) - sum(ratings[:4])
        for i in range(4, count, 2):
            pick = i + 1 if gap > 0 else i
            team.add(pick)
            gap += 2 * ratings[pick] - ratings[i] - ratings[i + 1]
        yield tuple(sorted(team))
        others = set(range(4, count)) - team
        for a in team - {0, third}:
            for b in others:
                yield tuple(sorted((team - {a}) | {b}))


def find_team_splits(ratings, max_avg_gap=MAX_AVG_GAP, level_tolerance=LEVEL_TOLERANCE):
    """Return near-best splits for an even, descending list of ratings."""
    count = len(ratings)
    if count < 2 or count % 2:
        return []
    if count == 2:
        gap = abs(ratings[0] - ratings[1])
        return [((0,), gap, gap)]

    size = count // 2
    total = sum(ratings)

    def average_gap(team):
        return abs(2 * sum(ratings[i] for i in team) - total) / size

    best = min(average_gap(team) for team in team_candidates(ratings))
    limit = max_avg_gap if best <= max_avg_gap else best + 1
    scored = []
    for team in team_candidates(ratings):
        gap = average_gap(team)
        if gap > limit:
            continue
        members = set(team)
        other = (i for i in range(count) if i not in members)
        level = sum(abs(ratings[i] - ratings[j]) for i, j in zip(team, other)) / size
        scored.append((team, gap, level))
    best_level = min(s[2] for s in scored)
    return [s for s in scored if s[2] <= best_level + level_tolerance]


def choose_team_split(options, sids, mode, current, previous, rng=random):
    """Pick one of the equally good splits and give the teams their colours.

    options:  result of find_team_splits
    sids:     steam ids in the same order as the ratings (highest rated first)
    mode:     "keep" (closest to the current teams), "mix" (spread the previous
              teams as evenly as possible) or "random"
    current:  {steam_id: "red"|"blue"} as the teams stand now
    previous: {steam_id: "red"|"blue"} at the end of the previous match (may be empty)
    Returns ({steam_id: "red"|"blue"}, avg_gap, level_gap).
    """
    def colourings(team_a):
        members = set(team_a)
        out = []
        for a_colour, b_colour in (("red", "blue"), ("blue", "red")):
            teams = dict((sids[i], a_colour if i in members else b_colour) for i in range(len(sids)))
            moved = sum(1 for sid in teams if current.get(sid) != teams[sid])
            out.append((moved, teams))
        return out

    def mixing(team_a):
        members = set(team_a)
        score = 0
        for colour in ("red", "blue"):
            in_a = sum(1 for i in range(len(sids)) if previous.get(sids[i]) == colour and i in members)
            in_b = sum(1 for i in range(len(sids)) if previous.get(sids[i]) == colour and i not in members)
            score += abs(in_a - in_b)
        return score

    if mode == "mix" and previous:
        best = min(mixing(o[0]) for o in options)
        pool = [o for o in options if mixing(o[0]) == best]
    elif mode == "keep":
        fewest = min(min(c[0] for c in colourings(o[0])) for o in options)
        pool = [o for o in options if min(c[0] for c in colourings(o[0])) == fewest]
    else:
        pool = options
    team_a, avg_gap, level = rng.choice(pool)
    cols = colourings(team_a)
    fewest = min(c[0] for c in cols)
    teams = rng.choice([c[1] for c in cols if c[0] == fewest])
    return teams, avg_gap, level


class mybalance(iouonegirlPlugin):
    def __init__(self):
        super().__init__(self.__class__.__name__, VERSION)

        # set cvars once. EDIT THESE IN SERVER.CFG!
        self.set_cvar_once("qlx_elo_limit_min", "0")
        self.set_cvar_once("qlx_elo_limit_max", "1600")
        self.set_cvar_once("qlx_elo_games_needed", "10")
        self.set_cvar_once("qlx_balanceApi", "elo")
        self.set_cvar_once("qlx_elo_kick", "1")
        self.set_cvar_once("qlx_elo_block_connecters", "0")
        self.set_cvar_once("qlx_mybalance_warmup_seconds", "300")
        self.set_cvar_once("qlx_mybalance_warmup_interval", "60")
        self.set_cvar_once("qlx_mybalance_autoshuffle", "0")
        self.set_cvar_once("qlx_mybalance_perm_allowed", "2")
        self.set_cvar_once("qlx_mybalance_exclude", "0")
        self.set_cvar_once("qlx_mybalance_uneven_time", "10")
        self.set_cvar_once("qlx_mybalance_elo_bump_regs", "[]")
        self.set_cvar_once("qlx_elo_close_enough", "20")
        # auto-balance (see the top of this file)
        self.set_cvar_once("qlx_mybalance_autobalance", "1")
        self.set_cvar_once("qlx_mybalance_default_rating", "900")
        self.set_cvar_once("qlx_mybalance_keep_gap", "20")
        self.set_cvar_once("qlx_mybalance_even_margin", "3")
        self.set_cvar_once("qlx_mybalance_blowout_margin", "5")
        self.set_cvar_once("qlx_mybalance_last_pool", "3")
        self.set_cvar_once("qlx_mybalance_log", "1")
        self.set_cvar_once("qlx_mybalance_swap_gap", "30")
        self.set_cvar_once("qlx_mybalance_join_window", "120")

        self.ELO_MIN = int(self.get_cvar("qlx_elo_limit_min"))
        self.ELO_MAX = int(self.get_cvar("qlx_elo_limit_max"))
        self.GAMES_NEEDED = int(self.get_cvar("qlx_elo_games_needed"))
        self.boundaries = []
        try:
            bumps = json.loads(self.get_cvar("qlx_mybalance_elo_bump_regs"))
            if not isinstance(bumps, list) or not all(
                isinstance(pair, list) and len(pair) == 2 and all(type(n) is int for n in pair)
                for pair in bumps
            ):
                raise ValueError("expected a list of integer pairs")
            self.boundaries = sorted(bumps)
        except (ValueError, TypeError) as exc:
            self.logger.warning("Invalid qlx_mybalance_elo_bump_regs: %s", exc)

        self.prevent = False
        self.last_action = DEFAULT_LAST_ACTION
        self.jointimes = {}

        self.game_active = self.game.state == "in_progress"

        self.uneven_job = None

        self.kicked = {}       # History for !elokicked
        self.checks = {}       # One rating lookup per connection
        self.restricted = {}   # Only players currently limited to spectator
        self.muted = set()

        # Keep broadcasting warmup reminders?
        self.warmup_reminders = True

        # Only one balance_before_start pass may move players at a time
        self.balance_lock = threading.Lock()

        self.ratings_lock = threading.RLock()

        # Auto-balance state
        self.ab_ratings = {}        # (steam_id, gametype) -> (rating, games, time fetched)
        self.ab_prev_match = None   # {"red": score, "blue": score, "gametype": .., "teams": {steam_id: team}}
        self.ab_start_done = False
        self.ab_job = None
        self.ab_pending = None      # the start-balance job that has not reached a result yet
        self.ab_pending_repeat = False  # ... and whether that job only adjusts teams that were already built
        self.ab_epoch = object()    # changes when a match ends or the map changes; stops passes of the old match
        # steam_id -> when the player last went from spec into a team. Kept on the minqlx
        # module, so the order is still known after "!reload mybalance".
        self.ab_teamjoin = self.ab_kept("teamjoin")
        try:
            here = set(p.steam_id for p in self.players())
            for sid in [s for s in self.ab_teamjoin if s not in here]:
                del self.ab_teamjoin[sid]
        except Exception:
            pass
        self.ab_applying = False    # True while the start balance itself is moving players
        self.ab_recheck = None      # token of the latest "players changed during the countdown" check
        self.ab_dirty = False       # a player left or joined mid-match and the ratings have not been looked at since
        self.ab_midmoved = set()    # steam ids this plugin moved across during the running match
        self.ab_waiting = []        # [(steam_id, since)]: want to play, wait for a second player or a free spot
        self.ab_warned = (0, set()) # (round, steam ids named in the "Next round" line of that round)
        self.ab_prompted = {}       # steam_id -> when we last asked him to press join
        self.ab_balanced = None     # {steam_id: team} as the last start balance left the teams, until the match ends
        self.ab_moved = set()       # steam ids this plugin moved between teams in the current match
        self.ab_joined = {}         # steam_id -> (round, time) of players who joined a team mid-match
        self.ab_round = 0           # number of the round being counted down / played
        self.ab_log = self.ab_new_log()

        self.exceptions = set()
        self.cmd_help_load_exceptions(None, None, None)

        self.add_command("prevent", self.cmd_prevent_last, 2)
        self.add_command("last", self.cmd_last_action, 2, usage="[SLAY|SPEC|IGNORE]")
        self.add_command(("load_exceptions", "reload_exceptions", "list_exceptions", "listexceptions", "exceptions"), self.cmd_help_load_exceptions, 3)
        self.add_command(("add_exception", "elo_exception"), self.cmd_add_exception, 3, usage="<name>|<steam_id> <name>")
        self.add_command(("del_exception", "rem_exception"), self.cmd_del_exception, 3, usage="<name>|<id>|<steam_id>")
        self.add_command("elokicked", self.cmd_elo_kicked)
        self.add_command("remkicked", self.cmd_rem_kicked, 2, usage="<id>")
        self.add_command(("nokick", "dontkick"), self.cmd_nokick, 2, usage="[<name>]")
        self.add_command(("limit", "limits", "elolimit"), self.cmd_elo_limit)
        self.add_command(("elomin", "minelo"), self.cmd_min_elo, 3, usage="[ELO]")
        self.add_command(("elomax", "maxelo"), self.cmd_max_elo, 3, usage="[ELO]")
        self.add_command(("rankings", "elotype"), self.cmd_elo_type, usage="[A|B]")
        self.add_command("reminders", self.cmd_warmup_reminders, 2, usage="[ON|OFF]")
        self.add_hook("team_switch", self.handle_team_switch)
        self.add_hook("round_end", self.handle_round_end)
        self.add_hook("round_countdown", self.handle_round_count)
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
        self.add_hook("team_switch_attempt", self.handle_team_switch_attempt)
        self.add_command("autobalance", self.cmd_autobalance, 3, usage="[ON|OFF|NOW]")

        self.add_command(("setrating", "setelo"), self.cmd_setrating, 3, priority=minqlx.PRI_HIGH, usage="<id>|<name> <rating>")
        self.add_command(("getrating", "getelo", "elo"), self.cmd_getrating, priority=minqlx.PRI_HIGH, usage="<id>|<name> [gametype]")
        self.add_command(("remrating", "remelo"), self.cmd_remrating, 3, priority=minqlx.PRI_HIGH, usage="<id>|<name>")
        self.add_command("belo", self.cmd_getratings, usage="<id>|<name> [gametype]")

        self.handle_new_game() # start counting reminders if we are in warmup

        if self.game_active and self.game.type_short in ['ctf', 'tdm']:
            self.balance_before_start(self.game.type_short, True)


    def cmd_elo_type(self, player, msg, channel):
        if len(msg) < 2:
            if self.get_cvar('qlx_balanceApi') == 'elo':
                channel.reply("^7The server is retrieving A (normal) rankings.")
            elif self.get_cvar('qlx_balanceApi') == 'elo_b':
                channel.reply("^7The server is retrieving with B (fun server) rankings.")
            return
        elif len(msg) < 3:
            if not self.db.has_permission(player, 3):
                player.tell("^6You don't have the required permission (3) to perform this action. ")
                return minqlx.RET_STOP_ALL
            rankings = {'a':'elo', 'b': 'elo_b'}
            if not (msg[1].lower() in rankings):
                return minqlx.RET_USAGE
            self.set_cvar('qlx_balanceApi', rankings[msg[1].lower()])
            with self.ratings_lock:
                self.ab_ratings.clear()
            self.ab_job = None
            channel.reply("^7Switched to ^6{}^7 rankings.".format(msg[1].upper()))
            return


    def cmd_min_elo(self, player, msg, channel):
        if len(msg) < 2:
            channel.reply("^7The minimum skill rating required for this server is: ^6{}^7.".format(self.ELO_MIN))
        elif len(msg) < 3:
            try:
                new_elo = int(msg[1])
                if new_elo < 0:
                    return minqlx.RET_USAGE
            except:
                return minqlx.RET_USAGE
            self.ELO_MIN = new_elo
            channel.reply("^7The server minimum skill rating has been temporarily set to: ^6{}^7.".format(new_elo))
        else:
            return minqlx.RET_USAGE

    def cmd_max_elo(self, player, msg, channel):
        if len(msg) < 2:
            channel.reply("^7The maximum skill rating set for this server is: ^6{}^7.".format(self.ELO_MAX))
        elif len(msg) < 3:
            try:
                new_elo = int(msg[1])
                if new_elo < 0:
                    return minqlx.RET_USAGE
            except:
                return minqlx.RET_USAGE
            self.ELO_MAX = new_elo
            channel.reply("^7The server maximum skill ratings has been temporarily set to: ^6{}^7.".format(new_elo))
        else:
            return minqlx.RET_USAGE

    def cmd_elo_limit(self, player, msg, channel):
        if int(self.get_cvar('qlx_elo_block_connecters')):
            close_enough = self.get_cvar("qlx_elo_close_enough", int)
            if close_enough:
                close_enough = " (and normal kick when ^6{}^7 from limit)".format(close_enough)
            else:
                close_enough = ""

            self.msg("^7Players will be blocked on connection outside limits: [^6{}^7-^6{}^7]{}.".format(self.ELO_MIN, self.ELO_MAX, close_enough))
        elif int(self.get_cvar('qlx_elo_kick')):
            self.msg("^7The server will kick players who fall outside [^6{}^7-^6{}^7].".format(self.ELO_MIN, self.ELO_MAX))
        else:
            self.msg("^7Players who don't have a skill rating between ^6{} ^7and ^6{} ^7are only allowed to spec.".format(self.ELO_MIN, self.ELO_MAX))


    # View a list of kicked players with their ID and elo
    @minqlx.thread
    def cmd_elo_kicked(self, player, msg, channel):
        @minqlx.next_frame
        def reply(m):
            if player: player.tell(m)
            else: channel.reply(m)

        entries = list(self.kicked.items())
        if not entries:
            reply("No players kicked since plugin (re)start.")
        for n, (sid, (name, elo)) in enumerate(entries):
            reply("^7{}: ^6{}^7 - ^6{}^7 - ^6{}".format(n, sid, elo, name))
            time.sleep(0.2)
        return minqlx.RET_STOP_ALL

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
        channel.reply("^7Removed ^6{}^7 (glicko {}) from the list.".format(name, elo))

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
            channel.reply("^7An admin has prevented {} from being kicked.".format(name))
        return minqlx.RET_STOP_ALL

    def cmd_add_exception(self, player, msg, channel):
        if not 2 <= len(msg) <= 3:
            return minqlx.RET_USAGE
        sid, name = self.rating_target(player, msg[1])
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
            with open(path, "a+") as file:
                file.seek(0)
                data = file.read()
                if data and not data.endswith("\n"):
                    file.write("\n")
                file.write("{} {}\n".format(sid, name))
        except OSError as exc:
            player.tell("^1Error adding exception: ^7{}".format(exc))
            return minqlx.RET_STOP_ALL

        self.exceptions.add(sid)
        self.clear_check(sid)
        self.kicked.pop(sid, None)
        player.tell("^7Added ^6{} ^7to the exception list.".format(name))
        return minqlx.RET_STOP_ALL

    def cmd_help_load_exceptions(self, player, msg, channel):
        path = os.path.join(self.get_cvar("fs_homepath"), EXCEPTIONS_FILE)
        names = {p.steam_id: p.name for p in self.players()}
        exceptions = set()
        try:
            if not os.path.exists(path):
                with open(path, "x") as file:
                    file.write("# STEAMID NAME\n{} (owner)\n".format(self.get_cvar("qlx_owner")))
            with open(path) as file:
                for line in file:
                    parts = line.split(maxsplit=1)
                    if not parts or not parts[0].isdigit():
                        continue
                    sid = int(parts[0])
                    exceptions.add(sid)
                    if player:
                        name = parts[1].strip() if len(parts) > 1 else ""
                        player.tell("^7{} ({})".format(sid, names.get(sid, name)))
        except OSError as exc:
            minqlx.CHAT_CHANNEL.reply("^1Error reading exceptions: ^7{}".format(exc))
            return

        self.exceptions = exceptions
        for sid in exceptions.intersection(self.checks):
            self.clear_check(sid)
        if player:
            player.tell("^6Open your console to see {} exceptions.".format(len(exceptions)))

    def cmd_del_exception(self, player, msg, channel):
        if len(msg) != 2:
            return minqlx.RET_USAGE
        sid, name = self.rating_target(player, msg[1])
        if sid is None:
            return minqlx.RET_STOP_ALL
        path = os.path.join(self.get_cvar("fs_homepath"), EXCEPTIONS_FILE)
        try:
            with open(path, "r+") as file:
                lines = file.readlines()
                keep = [line for line in lines if line.split()[:1] != [str(sid)]]
                if len(keep) == len(lines):
                    player.tell("^7{} was not in the exception list.".format(name))
                    return minqlx.RET_STOP_ALL
                file.seek(0)
                file.writelines(keep)
                file.truncate()
            self.exceptions.discard(sid)
            player.tell("^7Removed {} from the exception list.".format(name))
        except OSError as exc:
            player.tell("^1Error removing exception: ^7{}".format(exc))
        return minqlx.RET_STOP_ALL

    def handle_vote_called(self, caller, vote, args):
        if vote.lower() != "shuffle": return

        if self.game.type_short in ["ffa", "duel"]: return

        if self.get_cvar("qlx_mybalance_autoshuffle", int):
            self.msg("^7Callvote shuffle ^1DENIED ^7since the server will ^3autoshuffle ^7on match start.")
            return minqlx.RET_STOP_ALL


    def cmd_warmup_reminders(self, player, msg, channel):
        if len(msg) < 2 and self.warmup_reminders:
            s = self.get_cvar('qlx_mybalance_warmup_seconds')
            i = self.get_cvar('qlx_mybalance_warmup_interval')
            channel.reply("^7Warmup reminders will be displayed after {}s at {}s intervals.".format(s,i))
        elif len(msg) < 2:
            channel.reply("^7Warmup reminders have currently been turned ^6off^7.")
        elif len(msg) < 3 and msg[1].lower() in ['on', 'off']:
            if not self.warmup_reminders and (msg[1].lower() == 'on'):
                self.warmup_reminders = True
                self.check_warmup(time.time(), self.game.map)
            self.warmup_reminders = msg[1].lower() == 'on'
            channel.reply("^7Warmup reminders have been turned ^6{}^7.".format(msg[1].lower()))
        else:
            return minqlx.RET_USAGE


    # Goes off when new maps are loaded, games are aborted, games ended but stay on same map and matchstart
    @minqlx.delay(3)
    def handle_new_game(self):
        if self.game.state in ["in_progress", "countdown"]: return
        self.game_active = False
        self.uneven_job = None
        self.check_warmup(time.time(), self.game.map)

    @minqlx.thread
    def check_warmup(self, warmup, mapname):
        while self.is_game_in_warmup() and self.game_with_map_loaded(mapname) and self.warmup_reminders and \
            self.is_plugin_still_loaded() and self.is_warmup_seconds_enabled() and \
            self.is_there_more_than_one_player_joined():
            diff = time.time() - warmup # difference in seconds
            if diff >= int(self.get_cvar('qlx_mybalance_warmup_seconds')):
                pgs = minqlx.Plugin._loaded_plugins
                if 'maps' in pgs and pgs['maps'].plugin_active:
                    m = "^7Type ^2!s^7 to skip this map, or ^3ready up^7! "
                    if self.get_cvar("qlx_mybalance_autoshuffle", int):
                        m += "\nTeams will auto shuffle+balance!"
                    self.msg(m.replace('\n', ''))
                    self.center_print(m)
                else:
                    m = "^7Time to ^3ready^7 up! "
                    if self.get_cvar("qlx_mybalance_autoshuffle", int):
                        m += "\nTeams will be auto shuffled and balanced!"
                    self.msg(m.replace('\n', ''))
                    self.center_print(m)
                time.sleep(int(self.get_cvar('qlx_mybalance_warmup_interval')))
                continue
            time.sleep(1)

    def is_game_in_warmup(self) -> bool:
        if not self.game:
            return False

        return self.game.state == "warmup"

    def game_with_map_loaded(self, mapname) -> bool:
        if not self.game:
            return False

        return self.game.map == mapname

    def is_plugin_still_loaded(self) -> bool:
        # A reload can leave an older reminder thread running.
        return minqlx.Plugin._loaded_plugins.get(self.__class__.__name__) is self

    def is_warmup_seconds_enabled(self) -> bool:
        return self.get_cvar('qlx_mybalance_warmup_seconds', int) > -1

    def is_there_more_than_one_player_joined(self) -> bool:
        teams = self.teams()
        return len(teams["red"] + teams["blue"]) > 1

    def handle_game_countdown(self):
        if self.game.type_short in ("ffa", "race"):
            return
        if self.ab_enabled():
            self.ab_start_balance()
        elif self.get_cvar("qlx_mybalance_autoshuffle", int):
            self.ab_job = object()
            self.autoshuffle(self.ab_job)

    @minqlx.delay(5)
    def autoshuffle(self, job):
        if job is not self.ab_job or not self.game or self.game.state != "countdown" or self.ab_enabled():
            return
        self.center_print("*autoshuffle*")
        self.msg("^7Autoshuffle...")
        self.shuffle()

        if 'balance' in minqlx.Plugin._loaded_plugins:
            self.msg("^7Balancing on skill ratings...")
            b = minqlx.Plugin._loaded_plugins['balance']
            teams = self.teams()
            players = dict([(p.steam_id, self.game.type_short) for p in teams["red"] + teams["blue"]])
            b.add_request(players, b.callback_balance, minqlx.CHAT_CHANNEL)
        else:
            self.msg("^7Couldn't balance on skill, make sure ^6balance^7 is loaded.")


    def clear_check(self, sid, disconnected=False):
        self.checks.pop(sid, None)
        self.restricted.pop(sid, None)
        if sid in self.muted:
            self.muted.remove(sid)
            player = None if disconnected else self.player(sid)
            if player and player.steam_id == sid:
                player.unmute()

    def handle_unload(self, plugin):
        if plugin == self.__class__.__name__:
            self.ab_job = None
            self.game_active = False
            self.uneven_job = None
            for sid in list(self.checks):
                self.clear_check(sid)

    def is_exempt(self, player):
        level = self.get_cvar("qlx_mybalance_perm_allowed", int)
        return player.steam_id in self.exceptions or self.db.has_permission(player, level)

    def handle_player_connect(self, player):
        sid = player.steam_id
        gt = self.game.type_short
        self.jointimes[sid] = time.time()
        if self.is_exempt(player):
            self.clear_check(sid)
            return

        block = self.get_cvar("qlx_elo_block_connecters", bool)
        api = self.get_cvar("qlx_balanceApi")
        check = self.checks.get(sid)
        if block and check and check["block"] and check["gt"] == gt and check["api"] == api:
            if "rating" not in check:
                return "Fetching your skill rating..."
            return self.check_rating(player, check)

        self.clear_check(sid)
        check = {"gt": gt, "api": api, "block": block}
        self.checks[sid] = check

        @minqlx.next_frame
        def ready(result):
            if self.checks.get(sid) is not check:
                return
            check["rating"] = result
            if block:
                return
            current = self.player(sid)
            if current and current.steam_id == sid and self.game and self.game.type_short == gt:
                self.check_rating(current, check)
            else:
                self.clear_check(sid, disconnected=True)

        self.fetch(sid, gt, api, ready)
        if block:
            self.expire_lookup(sid, check)
            return "Fetching your skill rating..."

    @minqlx.delay(60)
    def expire_lookup(self, sid, check):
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
            margin = self.get_cvar("qlx_elo_close_enough", int)
            if reason == "uninformative":
                return "This server requires at least {} games.".format(self.GAMES_NEEDED)
            limit = self.ELO_MIN if reason == "low" else self.max_elo(sid)
            if abs(elo - limit) > margin:
                return "^1Sorry, but your skill rating {} is too {}!".format(elo, reason)

        if sid in self.restricted:
            return
        self.restricted[sid] = player.clean_name
        if len(self.kicked) >= 15 and sid not in self.kicked:
            self.kicked.pop(next(iter(self.kicked)))
        self.kicked[sid] = [player.name, elo]
        if not check["block"] and player.team in ("red", "blue", "free"):
            player.put("spectator")
        kick = self.get_cvar("qlx_elo_kick", bool)
        end = "An admin can use !nokick before the kick." if kick else "You may spectate."
        issue = "not enough rated games" if reason == "uninformative" else "rating {} is too {}".format(elo, reason)
        self.msg("^7{}: {}. {}".format(player.name, issue, end))
        if kick:
            self.schedule_kick(sid, check, elo, reason)

    def schedule_kick(self, sid, check, elo, reason):
        def current_player():
            if self.checks.get(sid) is not check:
                return None
            player = self.player(sid)
            if not player or player.steam_id != sid:
                self.clear_check(sid, disconnected=True)
                return None
            if not self.game or self.game.type_short != check["gt"] or self.is_exempt(player):
                self.clear_check(sid)
                return None
            if not self.evaluate_elo_games(player, *check["rating"]):
                self.clear_check(sid)
                return None
            if self.get_cvar("qlx_elo_kick", bool):
                return player
            if sid in self.muted:
                player.unmute()
                self.muted.remove(sid)
            return None

        @minqlx.delay(4)
        def mute():
            player = current_player()
            if player:
                player.mute()
                self.muted.add(sid)

        @minqlx.delay(21)
        def kick():
            player = current_player()
            if player:
                player.kick("Glicko ({}) was too {} for this server.".format(elo, reason))

        mute()
        kick()

    def handle_player_disconnect(self, player, reason):
        self.ab_note_event(player, "disconnect", player.team)
        self.jointimes.pop(player.steam_id, None)
        self.ab_teamjoin.pop(player.steam_id, None)
        self.ab_wait_remove(player.steam_id)
        if player.team in ("red", "blue"):
            if self.game_active:
                self.ab_dirty = True
            self.ab_drop_suggestion()
            self.ab_roster_changed()
            minqlx.next_frame(self.ab_fill_spots)()     # someone who waits takes the free spot
        self.clear_check(player.steam_id, disconnected=True)
        if self.game_active and player.team != "spectator" and self.game.type_short in ("ctf", "tdm"):
            self.uneven_job = None
            minqlx.next_frame(self.balance_before_start)(self.game.type_short, True)


    def handle_team_switch(self, player, old, new):
        if new in ("red", "blue", "free") and player.steam_id in self.restricted:
            player.put("spectator")
            player.tell("^6Your rating only allows you to spectate.")
            return

        self.ab_drop_suggestion(player, old, new)
        self.ab_note_switch(player, old, new)
        if new in ("red", "blue") and old not in ("red", "blue"):
            self.ab_teamjoin[player.steam_id] = time.time()
        if new in ("red", "blue"):
            self.ab_wait_remove(player.steam_id)
        elif old in ("red", "blue"):
            minqlx.next_frame(self.ab_fill_spots)()     # someone who waits takes the free spot
        self.ab_roster_changed()
        if not self.game_active or self.game.type_short not in ("ctf", "tdm"):
            return

        self.uneven_job = None
        teams = self.teams()
        diff = len(teams["red"]) - len(teams["blue"])
        if not diff or (abs(diff) == 1 and self.odd_action() == "ignore"):
            return
        delay = max(0, self.get_cvar("qlx_mybalance_uneven_time", int))
        self.msg("^7Uneven teams. Checking again in ^6{}^7 seconds.".format(delay))
        self.uneven_job = object()
        bigger = "red" if diff > 0 else "blue"
        if new == bigger and abs(diff) == 1 and self.odd_action() == "spec":
            self.check_uneven(self.uneven_job, delay * 10, player.steam_id, player.position())
        else:
            minqlx.delay(delay)(self.check_uneven)(self.uneven_job, 0)

    def check_uneven(self, job, ticks, sid=None, pos=None):
        if job is not self.uneven_job or not self.game_active:
            return
        if ticks <= 0:
            self.uneven_job = None
            self.balance_before_start(self.game.type_short, True)
            return
        player = self.player(sid)
        if not player or player.steam_id != sid or player.team == "spectator":
            return
        player.position(x=pos[0], y=pos[1], z=pos[2])
        player.velocity(reset=True)
        if ticks % 10 == 0:
            player.center_print("^7Teams are uneven. ^6{}^7s until check.".format(ticks // 10))
        minqlx.delay(0.1)(self.check_uneven)(job, ticks - 1, sid, pos)

    def odd_action(self):
        if self.prevent:
            return "ignore"
        if self.last_action == "slay" and "anti_rape" in minqlx.Plugin._loaded_plugins:
            return "spec"
        return self.last_action

    @minqlx.thread
    def balance_before_start(self, roundnumber, direct=False):
        match = self.ab_epoch
        if not direct:
            countdown = int(self.get_cvar('g_roundWarmupDelay'))
            if self.game.type_short == "ft":
                countdown = int(self.get_cvar('g_freezeRoundDelay'))
            time.sleep(max(countdown / 1000 - 0.8, 0))

        if not self.balance_lock.acquire(False):
            return
        try:
            excluded_ids = set()
            handled_ids = set()
            stuck_diff = None   # team difference before the last move or spec
            # Bound retries, including cases where players manually switch teams.
            for attempt in range(24):
                if not self.game_active or match is not self.ab_epoch:
                    return
                teams = self.teams()
                if len(teams['red']) + len(teams['blue']) <= 1:
                    return
                if self.game.type_short == 'ca' and self.game.roundlimit > 0 and self.game.roundlimit in [self.game.blue_score, self.game.red_score]:
                    return
                if self.game.type_short == 'tdm' and self.game.fraglimit > 0 and self.game.fraglimit in [self.game.blue_score, self.game.red_score]:
                    return
                if self.game.type_short == 'ctf' and self.game.capturelimit > 0 and self.game.capturelimit in [self.game.blue_score, self.game.red_score]:
                    return

                eligible = {
                    'red': [p for p in teams['red'] if p.steam_id not in excluded_ids],
                    'blue': [p for p in teams['blue'] if p.steam_id not in excluded_ids],
                }
                diff = len(eligible['red']) - len(eligible['blue'])
                if diff == 0:
                    if not excluded_ids:
                        self.ab_swap(match, teams)
                    return
                if diff == stuck_diff:
                    minqlx.console_command("echo mybalance: the last action had no effect, stopping this pass")
                    return
                last = self.algo_get_last(eligible)
                if not last:
                    return
                source = 'red' if diff > 0 else 'blue'
                if last.team != source:
                    time.sleep(0.05)  # don't spin on a stale snapshot
                    continue  # Player changed team while we were selecting.
                if last.steam_id in handled_ids:
                    minqlx.console_command("echo mybalance: {} was already handled, stopping this pass".format(last.name))
                    return

                action = "move" if diff % 2 == 0 else self.odd_action()
                if action == "ignore":
                    excluded_ids.add(last.steam_id)
                    continue
                target = "spectator"
                if action == "move":
                    target = "blue" if diff > 0 else "red"

                done = threading.Event()
                result = {'changed': False}

                @minqlx.next_frame
                def apply_action():
                    try:
                        if done.is_set() or not self.game_active or match is not self.ab_epoch:
                            return
                        live = self.playing()
                        expected = {p.steam_id: p.team for p in teams["red"] + teams["blue"]}
                        if {sid: p.team for sid, p in live.items()} != expected:
                            return
                        if action != "move" and action != self.odd_action():
                            return
                        player = live[last.steam_id]
                        if action == 'slay':
                            player.health = 0
                        else:
                            self.ab_drop_suggestion()
                            player.put(target)
                            if action == 'spec':    # first in line when a spot opens or another player joins
                                self.ab_wait_add(player, front=True)
                                player.tell("^7Uneven teams: you wait in spec and join when one more player does.")
                        result['changed'] = True
                    except Exception as exc:
                        result['failed'] = True
                        minqlx.console_command("echo mybalance: team action failed: {}".format(exc))
                    finally:
                        done.set()

                apply_action()
                if not done.wait(2.0):
                    done.set()
                    self.ab_echo("balancing timed out")
                    return
                if result.get('failed'):
                    return      # the server refused the move: trying again would only fill the console
                if not result['changed']:
                    time.sleep(0.05)
                    continue
                handled_ids.add(last.steam_id)
                # A line in the chat only if the "Next round" line did not already name him.
                quiet = self.ab_warned[0] == self.ab_round and last.steam_id in self.ab_warned[1]
                if action == 'move':
                    self.ab_moved.add(last.steam_id)   # moved at most once per match
                    self.ab_midmoved.add(last.steam_id)
                    self.ab_note_event(last, "plugin_move", target)
                    if not quiet:
                        self.msg("^6Teams^7: {}^7 to {}.".format(last.name, target))
                elif action == 'spec':
                    self.ab_note_event(last, "plugin_spec", source)
                    if not quiet:
                        self.msg("^6Teams^7: {}^7 to spec.".format(last.name))
                else:
                    self.ab_note_event(last, "plugin_slay", source)
                    if not quiet:
                        self.msg("^6Teams^7: {}^7 slain.".format(last.name))
                    # Slaying does not remove a player from the roster.
                    excluded_ids.add(last.steam_id)
                stuck_diff = diff if action in ('move', 'spec') else None
                time.sleep(0.05)
            minqlx.console_command("echo mybalance: balancing stopped after retry limit (manual switches?)")
        finally:
            self.balance_lock.release()

    def cmd_last_action(self, player, msg, channel):
        if len(msg) < 2:
            if self.last_action == 'slay' and 'anti_rape' in minqlx.Plugin._loaded_plugins:
                return channel.reply("^7The current action is ^6slay^7, but will ^6spec^7 since ^6anti_rape^7 is active.")
            return channel.reply("^7The current action when teams are uneven is: ^6{}^7.".format(self.last_action))

        action = msg[1].lower()
        if action not in ["slay", "spec", "ignore"]:
            return minqlx.RET_USAGE

        self.last_action = action

        if self.last_action == 'slay' and 'anti_rape' in minqlx.Plugin._loaded_plugins:
            return channel.reply("^7Action has been set to ^6slay^7, but will ^6spec^7 because ^6anti_rape^7 is loaded.")
        channel.reply("^7Action has been succesfully changed to: ^6{}^7.".format(action))


    def handle_round_end(self, data):
        self.prevent = False
        self.ab_note_round(data)

    def handle_round_count(self, round_number):
        self.ab_round = round_number
        self.ab_fill_spots()
        teams = self.teams()
        red, blue = len(teams["red"]), len(teams["blue"])
        if red + blue <= 1:
            return
        moves, odd = divmod(abs(red - blue), 2)
        name = None     # the player the first action is expected to hit
        last = None
        if red != blue:
            try:
                last = self.algo_get_last(teams)
                name = last.name + "^7" if last else None
            except Exception:
                name = None
        acts = odd and self.odd_action() != "ignore"
        actions = []
        named = set()       # the players this line names; they get no second line when it happens
        if acts:
            actions.append("{} {}".format(self.odd_action(), name or "one player"))
            if last is not None:
                named.add(last.steam_id)
        if moves:
            target = "blue" if red > blue else "red"
            alone = name and moves == 1 and not odd
            who = name if alone else "{} player{}".format(moves, "" if moves == 1 else "s")
            actions.append("move {} to {}".format(who, target))
            if alone and last is not None:
                named.add(last.steam_id)
        swap = None     # with even numbers (now, or after the action above): is one swap coming?
        try:
            sim = {"red": list(teams["red"]), "blue": list(teams["blue"])}
            skip = ()
            if red != blue and last is not None and abs(red - blue) <= 2 and (acts or not odd):
                sim[last.team] = [q for q in sim[last.team] if q.steam_id != last.steam_id]
                if not odd:         # he moves across, and is then not swapped back
                    sim["blue" if last.team == "red" else "red"].append(last)
                    skip = (last.steam_id,)
            if not self.prevent:
                swap = self.ab_swap_plan(sim["red"], sim["blue"], skip)
        except Exception:
            swap = None
        if swap:
            actions.append("swap {}^7/{}^7".format(swap["red"].name, swap["blue"].name))
            named.update((swap["red"].steam_id, swap["blue"].steam_id))
        if actions:
            self.ab_warned = (round_number, named)
            self.msg("^6Next round^7: {}.".format(", ".join(actions)))
        self.balance_before_start(round_number)

    def handle_round_start(self, round_number):
        self.ab_round = round_number
        self.ab_fill_spots()
        self.balance_before_start(round_number, True)

    def handle_game_start(self, data):
        if self.ab_pending is not None and self.ab_pending is self.ab_job:
            if self.ab_pending_repeat:
                # Someone came or went in the last moment of the countdown: round 1 takes care of it.
                self.ab_echo("players changed just before the start, no time to adjust the teams")
            else:
                # The countdown ran out while we were still waiting for the ratings.
                self.msg("^1qlstats too slow^7: teams not balanced.")
        self.ab_pending = None
        self.ab_job = None
        self.uneven_job = None
        self.game_active = True
        self.ab_match_started()
        if self.game.type_short in ("ctf", "tdm"):
            self.balance_before_start(self.game.type_short, True)

    def handle_game_end(self, data):
        self.ab_epoch = object()
        self.ab_waiting = []        # warmup: everyone joins freely again
        self.ab_job = None
        self.uneven_job = None
        self.game_active = False
        self.ab_match_ended(data)

    def handle_map(self, mapname, factory):
        self.ab_epoch = object()
        self.ab_waiting = []
        self.ab_recheck = None
        self.ab_job = None
        self.uneven_job = None
        self.game_active = False
        self.ab_start_done = False
        self.ab_pending = None
        self.ab_balanced = None
        self.ab_dirty = False

    def cmd_prevent_last(self, player, msg, channel):
        self.prevent = True
        channel.reply("^7You will prevent the last player to be acted on at the start of next round.")


    def rating_target(self, player, query):
        if len(query) == 17 and query.isdigit():
            sid = int(query)
            target = self.player(sid)
            return sid, target.name if target else str(sid)
        target = self.find_by_name_or_id(player, query)
        if not target:
            return None, None
        return target.steam_id, target.name

    def cmd_setrating(self, player, msg, channel):
        if len(msg) != 3:
            return minqlx.RET_USAGE
        sid, name = self.rating_target(player, msg[1])
        if sid is None:
            return minqlx.RET_STOP_ALL

        try:
            rating = int(msg[2])
            if rating < 0:
                raise ValueError
        except ValueError:
            channel.reply("Invalid rating.")
            return minqlx.RET_STOP_ALL

        gt = self.game.type_short
        with self.ratings_lock:
            self.db[RATING_KEY.format(sid, gt)] = rating
            games = self.ab_ratings.get((sid, gt), (0, 0, 0))[1]
            self.ab_ratings[sid, gt] = (rating, games, time.time())
        if self.ELO_MIN <= rating <= self.max_elo(sid):
            self.clear_check(sid)
            self.kicked.pop(sid, None)
        channel.reply("{}'s {} rating has been set to ^6{}^7.".format(name, gt.upper(), rating))
        return minqlx.RET_STOP

    def cmd_remrating(self, player, msg, channel):
        if len(msg) != 2:
            return minqlx.RET_USAGE
        sid, name = self.rating_target(player, msg[1])
        if sid is None:
            return minqlx.RET_STOP_ALL
        gt = self.game.type_short
        with self.ratings_lock:
            key = RATING_KEY.format(sid, gt)
            if key in self.db:
                del self.db[key]
            self.ab_ratings.pop((sid, gt), None)
        self.ab_cache_ratings([sid])
        channel.reply("{}'s locally set {} rating has been deleted.".format(name, gt.upper()))

        return minqlx.RET_STOP


    def cmd_getrating(self, player, msg, channel):
        return self.show_rating(player, msg, channel, both=False)

    def cmd_getratings(self, player, msg, channel):
        return self.show_rating(player, msg, channel, both=True)

    def show_rating(self, player, msg, channel, both):
        gt = msg[2].lower() if len(msg) > 2 else self.game.type_short
        if gt not in EXT_SUPPORTED_GAMETYPES:
            player.tell("Invalid gametype. Supported: " + ", ".join(EXT_SUPPORTED_GAMETYPES))
            return minqlx.RET_STOP_ALL

        sid, name = player.steam_id, player.name
        if len(msg) > 1:
            sid, name = self.rating_target(player, msg[1])
            if sid is None:
                return minqlx.RET_STOP_ALL

        apis = ("elo", "elo_b") if both else (self.get_cvar("qlx_balanceApi"),)
        self.reply_ratings(sid, name, gt, apis, channel if both else minqlx.CHAT_CHANNEL)
        return minqlx.RET_STOP

    # Auto-balance

    def ab_enabled(self):
        try:
            return bool(self.get_cvar("qlx_mybalance_autobalance", int)) and self.game.type_short in SUPPORTED_GAMETYPES
        except Exception:
            return False

    def ab_int(self, name, default):
        try:
            return int(self.get_cvar(name))
        except Exception:
            return default

    def ab_new_log(self):
        return {"t0": time.time(), "start": None, "rounds": [], "events": []}

    def ab_echo(self, text):
        minqlx.console_command("echo mybalance: {}".format(text))

    # ---- ratings -----------------------------------------------------

    def ab_rating(self, steam_id, gt):
        """The cached rating, or the default for players we know nothing about."""
        entry = self.ab_ratings.get((steam_id, gt))
        return entry[0] if entry else self.ab_int("qlx_mybalance_default_rating", 900)

    def has_rating(self, sid, gt):
        entry = self.ab_ratings.get((sid, gt))
        return entry is not None and time.time() - entry[2] <= CACHE_EXPIRE

    def ab_fetch_ratings(self, steam_ids, gt, timeout=REQUEST_TIMEOUT):
        if not steam_ids:
            return True
        api = self.get_cvar("qlx_balanceApi")
        try:
            ratings = self.lookup(steam_ids, gt, api, timeout, skip_untracked=True)
        except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
            self.ab_echo("rating lookup failed: {}".format(exc))
            return False

        default = self.ab_int("qlx_mybalance_default_rating", 900)
        with self.ratings_lock:
            if api != self.get_cvar("qlx_balanceApi"):
                return False
            for sid in steam_ids:
                rating, games = ratings.get(sid, (0, 0))
                if not games:
                    rating = default
                key = RATING_KEY.format(sid, gt)
                if key in self.db:
                    rating = int(self.db[key])
                self.ab_ratings[sid, gt] = (rating, games, time.time())
        return True

    @minqlx.thread
    def ab_cache_ratings(self, steam_ids):
        """Make sure we have a fresh rating for these players (used when someone joins mid-match)."""
        try:
            gt = self.game.type_short
            missing = [sid for sid in steam_ids if not self.has_rating(sid, gt)]
            if missing:
                self.ab_fetch_ratings(missing, gt)
        except Exception as e:
            self.ab_echo("rating cache failed: {}".format(e))

    def ab_team_stats(self, team_of, gt):
        """Numbers describing a line-up. team_of: {steam_id: "red"|"blue"}."""
        red = sorted((self.ab_rating(s, gt) for s, t in team_of.items() if t == "red"), reverse=True)
        blue = sorted((self.ab_rating(s, gt) for s, t in team_of.items() if t == "blue"), reverse=True)
        avg_red = sum(red) / len(red) if red else 0
        avg_blue = sum(blue) / len(blue) if blue else 0
        n = min(len(red), len(blue))
        level = sum(abs(a - b) for a, b in zip(red, blue)) / n if n else 0
        return {"red": len(red), "blue": len(blue), "avg_red": int(round(avg_red)), "avg_blue": int(round(avg_blue)),
                "avg_gap": round(abs(avg_red - avg_blue), 1), "level_gap": round(level, 1)}

    def ab_trailing(self):
        """The team that is behind on score, or None when it is level."""
        try:
            red, blue = self.game.red_score, self.game.blue_score
        except Exception:
            return None
        if red == blue:
            return None
        return "red" if red < blue else "blue"

    # ---- at match start ------------------------------------------------

    def ab_start_mode(self, sids, gt):
        """How much should be shaken up? Decided by the previous match only."""
        prev = self.ab_prev_match
        if not prev or prev.get("gametype") != gt:
            return "random", "fresh start"
        stayed = sum(1 for s in sids if s in prev["teams"])
        if stayed * 2 < len(sids):
            return "random", "fresh start, mostly new players"
        score = "{}-{}".format(prev["red"], prev["blue"])
        margin = abs(prev["red"] - prev["blue"])
        if gt in ROUND_GAMETYPES:
            even = self.ab_int("qlx_mybalance_even_margin", 3)
            blowout = self.ab_int("qlx_mybalance_blowout_margin", 5)
        else:   # frags or captures: use the same proportions as 3 and 5 rounds out of 15
            total = max(1, prev["red"] + prev["blue"])
            even, blowout = 0.2 * total, 0.33 * total
        if margin <= even:
            return "keep", "last match was even, {}".format(score)
        if margin >= blowout:
            return "mix", "last match was one-sided, {}".format(score)
        return "random", "last match {}".format(score)

    def ab_wait_active(self):
        """Do the teams have to stay even right now? (built and locked for the start, or match running)"""
        if not self.game or not self.ab_enabled():
            return False
        if self.game.state == "countdown":
            return self.ab_balanced is not None
        return self.game_active and self.game.state == "in_progress"

    def ab_wait_list(self):
        """The players who are waiting for a spot, first in line first, as two lists:
        those who asked within the join window (they are put in automatically) and
        those who asked longer ago (they may have left the keyboard: they are only
        asked to press join again)."""
        now = time.time()
        window = max(10, self.ab_int("qlx_mybalance_join_window", 120))
        keep, fresh, stale = [], [], []
        for sid, since in self.ab_waiting:
            if now - since > WAIT_KEEP or sid in self.restricted:
                continue
            try:
                p = self.player(sid)
            except Exception:
                p = None
            if p is None or p.team != "spectator":
                continue
            keep.append((sid, since))
            (fresh if now - since <= window else stale).append(p)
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
        """Tell players who asked to join a while ago that now is the time (not more than twice a minute)."""
        now = time.time()
        for p in players:
            if now - self.ab_prompted.get(p.steam_id, 0) < PROMPT_EVERY:
                continue
            self.ab_prompted[p.steam_id] = now
            p.center_print(text)
            p.tell("^7" + text)

    def ab_fill_spots(self):
        """A spot is free and someone is waiting for one: he takes it."""
        try:
            if self.ab_applying or not self.ab_wait_active():
                return
            fresh, stale = self.ab_wait_list()
            while True:
                teams = self.teams()
                red, blue = len(teams["red"]), len(teams["blue"])
                if red == blue:
                    return
                if not fresh:
                    break
                player = fresh.pop(0)
                self.ab_wait_remove(player.steam_id)
                target = "red" if red < blue else "blue"
                player.put(target)
                player.tell("^7A spot is free: you were placed on {}^7.".format("^1red" if target == "red" else "^4blue"))
            self.ab_wait_prompt(stale, "A spot is free: press join.")
        except Exception as e:
            self.ab_echo("filling a free spot failed: {}".format(e))

    def ab_pair_in(self, first, second, teams):
        """The teams are even and two players want in: one goes to each team,
        the way round that leaves the ratings most even."""
        gt = self.game.type_short
        trailing = self.ab_trailing() if self.game.state == "in_progress" else None
        n = float(len(teams["red"]) + 1)
        base = (sum(self.ab_rating(p.steam_id, gt) for p in teams["red"])
                - sum(self.ab_rating(p.steam_id, gt) for p in teams["blue"]))

        def value(to_red, to_blue):
            gap = (base + self.ab_rating(to_red.steam_id, gt) - self.ab_rating(to_blue.steam_id, gt)) / n
            return abs(gap) + (LEVEL_TOLERANCE if trailing is not None and (gap > 0) != (trailing == "red") else 0)

        to_red, to_blue = (first, second) if value(first, second) <= value(second, first) else (second, first)
        for player, target, colour in ((to_red, "red", "^1red"), (to_blue, "blue", "^4blue")):
            self.ab_wait_remove(player.steam_id)
            player.put(target)
            player.tell("^7You were placed on {}^7.".format(colour))

    def ab_swap_plan(self, red, blue, skip=()):
        """The numbers are even, but did the comings and goings leave one team clearly
        stronger? Returns the one swap that fixes it best, or None if none is called for.

        Only after a player has left or joined mid-match, only when the average ratings
        differ by more than qlx_mybalance_swap_gap, and never a player who was already
        moved across during this match. The gap comes first; among swaps that are about
        as good, one that keeps the two best players apart is taken, then low scores."""
        limit = self.ab_int("qlx_mybalance_swap_gap", 30)
        gt = self.game.type_short
        if limit <= 0 or not self.ab_dirty or not self.ab_enabled() or gt not in ROUND_GAMETYPES:
            return None
        if len(red) != len(blue) or len(red) < 2:
            return None
        if not all(self.has_rating(p.steam_id, gt) for p in red + blue):
            return None

        def rating(p):
            return self.ab_rating(p.steam_id, gt)

        n = float(len(red))
        gap = (sum(rating(p) for p in red) - sum(rating(p) for p in blue)) / n     # in favour of red
        if abs(gap) <= limit:
            return None
        trailing = self.ab_trailing()
        red_ids = set(p.steam_id for p in red)
        best_two = set(p.steam_id for p in sorted(red + blue, key=lambda p: (-rating(p), p.steam_id))[:2])
        together_now = len(best_two & red_ids) != 1
        options = []
        for r in red:
            if r.steam_id in self.ab_midmoved or r.steam_id in skip:
                continue
            for b in blue:
                if b.steam_id in self.ab_midmoved or b.steam_id in skip:
                    continue
                new_gap = gap - 2 * (rating(r) - rating(b)) / n
                together = together_now != ((r.steam_id in best_two) != (b.steam_id in best_two))
                value = abs(new_gap)                # as even as possible ...
                if trailing is not None and (new_gap > 0) != (trailing == "red"):
                    value += LEVEL_TOLERANCE        # ... and rather a small plus for the team that is behind
                options.append((value, new_gap, r, b, together))
        if not options:
            return None
        top = min(options, key=lambda o: o[0])
        if abs(top[1]) > abs(gap) - 10:        # not worth moving two players for
            return None
        close = [o for o in options if o[0] <= top[0] + LEVEL_TOLERANCE]

        def score(p):
            try:
                return p.stats.score
            except Exception:
                return 0
        _, new_gap, r, b, _ = min(close, key=lambda o: (o[4], score(o[2]) + score(o[3]), o[0]))
        return {"red": r, "blue": b, "gap": int(round(abs(gap))), "after": int(round(abs(new_gap)))}

    def ab_swap(self, match, teams):
        """Part of the uneven-teams pass (its thread): the numbers are even now, so if players
        came or went since the ratings were last looked at, see whether one swap is needed."""
        try:
            if self.prevent or not self.ab_dirty or not self.ab_enabled():
                return
            gt = self.game.type_short
            red, blue = list(teams["red"]), list(teams["blue"])
            if gt not in ROUND_GAMETYPES or len(red) != len(blue):
                return
            missing = [p.steam_id for p in red + blue if not self.has_rating(p.steam_id, gt)]
            if missing and not self.ab_fetch_ratings(missing, gt, timeout=2):
                return                      # no rating for a newcomer yet: look again next round
            plan = self.ab_swap_plan(red, blue)
            if plan is None:
                self.ab_dirty = False       # looked at: fine as it is, or nothing we may do
                return
            r, b = plan["red"], plan["blue"]
            done = threading.Event()
            result = {"ok": False}

            @minqlx.next_frame
            def apply_swap():
                try:
                    if not self.game_active or match is not self.ab_epoch or self.prevent:
                        return
                    live = self.playing()
                    expected = {p.steam_id: p.team for p in red + blue}
                    if {sid: p.team for sid, p in live.items()} != expected:
                        return
                    self.ab_drop_suggestion()
                    live[r.steam_id].put("blue")
                    live[b.steam_id].put("red")
                    live[r.steam_id].center_print("You were moved to the blue team")
                    live[b.steam_id].center_print("You were moved to the red team")
                    result["ok"] = True
                except Exception as exc:
                    minqlx.console_command("echo mybalance: swap failed: {}".format(exc))
                finally:
                    done.set()

            apply_swap()
            if not done.wait(2.0) or not result["ok"]:
                return
            self.ab_dirty = False
            self.ab_moved.update((r.steam_id, b.steam_id))
            self.ab_midmoved.update((r.steam_id, b.steam_id))   # moved across at most once per match
            self.ab_note_event(r, "plugin_swap", "blue", "red")
            self.ab_note_event(b, "plugin_swap", "red", "blue")
            if not (self.ab_warned[0] == self.ab_round and {r.steam_id, b.steam_id} <= self.ab_warned[1]):
                self.msg("^6Teams^7: swap {}^7/{}^7.".format(r.name, b.name))
        except Exception as e:
            self.ab_echo("swap check failed: {}".format(e))

    def ab_drop_suggestion(self, player=None, old=None, new=None):
        """The standard balance plugin keeps a "!teams" suggestion until both players have
        agreed and then carries it out, also when the teams have changed since it was
        worked out. Drop the suggestion when the teams change, so that a swap meant
        for other teams cannot make these teams worse."""
        try:
            balance = minqlx.Plugin._loaded_plugins.get("balance")
            pair = getattr(balance, "suggested_pair", None)
            if not pair:
                return
            agreed = getattr(balance, "suggested_agree", None) or [False, False]
            if (player is not None and all(agreed) and old in ("red", "blue") and new in ("red", "blue")
                    and any(player.steam_id == q.steam_id for q in pair)):
                return      # this is the agreed swap itself being carried out
            balance.suggested_pair = None
            balance.suggested_agree = [False, False]
            self.msg("^6!teams^7 suggestion cancelled (teams changed).")
        except Exception as e:
            self.ab_echo("could not drop the !teams suggestion: {}".format(e))

    @staticmethod
    def ab_kept(name):
        """A dict that survives a reload of this plugin (it lives on the minqlx module)."""
        try:
            store = getattr(minqlx, "_mybalance_kept", None)
            if not isinstance(store, dict):
                store = {}
                minqlx._mybalance_kept = store
            return store.setdefault(name, {})
        except Exception:
            return {}

    def ab_join_time(self, player):
        """When we saw this player go from spec into a team. 0 = not seen: he was already
        playing when the plugin was first loaded, so he joined before everyone we did see.
        Switching between red and blue does not change it."""
        return self.ab_teamjoin.get(player.steam_id, 0)

    def ab_choose_odd(self, steam_ids, gt):
        """Odd number, and nobody was seen joining a team (the plugin was loaded with the
        players already in). Nobody is picked for his place in a list: the one whose
        sitting out leaves the most even teams does, then the lower rating."""
        best, seen = None, {}
        for sid in sorted(steam_ids):
            mine = self.ab_rating(sid, gt)
            if mine not in seen:
                rest = sorted((self.ab_rating(s, gt) for s in steam_ids if s != sid), reverse=True)
                options = find_team_splits(rest)
                seen[mine] = (min(o[2] for o in options), min(o[1] for o in options)) if options else (1e9, 1e9)
            key = (round(seen[mine][0], 2), round(seen[mine][1], 2), mine, sid)
            if best is None or key < best[0]:
                best = (key, sid)
        return best[1] if best else None

    def ab_roster_changed(self):
        """Someone joined or left a team. Once the start balance has built the teams,
        a change during the countdown gets a new look: the smallest change that works."""
        try:
            if self.ab_applying or self.ab_balanced is None or not self.game:
                return
            if self.game.state != "countdown" or not self.ab_enabled():
                return
            token = self.ab_recheck = object()
            minqlx.delay(RECHECK_DELAY)(self.ab_recheck_now)(token)     # a moment, so several changes become one
        except Exception as e:
            self.ab_echo("roster check failed: {}".format(e))

    def ab_recheck_now(self, token):
        try:
            if token is not self.ab_recheck or self.ab_balanced is None or not self.game:
                return
            if self.game.state != "countdown" or not self.ab_enabled():
                return
            if {sid: p.team for sid, p in self.playing().items()} != self.ab_balanced:
                self.ab_start_balance(why="players changed")
        except Exception as e:
            self.ab_echo("roster check failed: {}".format(e))

    def ab_start_balance(self, manual=False, why=None):
        self.ab_job = object()
        self.ab_pending = None
        self.ab_begin(self.ab_job, manual, True, why)

    @minqlx.next_frame
    def ab_begin(self, job, manual, retry=True, why=None):
        if job is not self.ab_job or not self.game:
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
        before = {sid: p.team for sid, p in current.items()}
        # The teams were already built for this match (the countdown was called off
        # and starts again, or it follows "!autobalance now"): leave them alone, or
        # make the smallest change that works if players came or went in between.
        repeat = (not manual and self.ab_balanced is not None
                  and sum(1 for sid in before if sid in self.ab_balanced) * 2 >= len(before))
        if repeat and before == self.ab_balanced:
            self.ab_echo("teams are already balanced for this match")
            return
        odd = None
        pick_odd = False
        if len(current) % 2:        # the one who went from spec into a team last sits out
            last = max(current.values(), key=lambda p: (self.ab_join_time(p), p.steam_id))
            if self.ab_join_time(last) > 0:
                odd = last.steam_id
            else:                   # nobody was seen joining: decided on ratings, never on list order
                pick_odd = True

        @minqlx.next_frame
        def failed():
            if job is self.ab_job and self.ab_pending is job:
                self.ab_pending = None
                self.msg("^1Balance failed^7 (see log).")

        @minqlx.thread
        def plan():
            try:
                teams, info = self.ab_plan(before, odd, gt, repeat, why, pick_odd)
            except Exception:
                self.logger.exception("Auto-balance failed")
                failed()
                return
            apply(teams, info, info.get("odd_sid", odd))

        @minqlx.next_frame
        def apply(teams, info, odd):
            if job is not self.ab_job or not self.game:
                return
            if self.game.state != phase or self.game.type_short != gt:
                # Countdown called off: nothing to do. Match already running:
                # handle_game_start tells the players that the answer came too late.
                return
            if not manual and not self.ab_enabled():
                self.ab_pending = None
                return
            live = self.playing()
            if {sid: p.team for sid, p in live.items()} != before:
                if retry:
                    self.ab_begin(job, manual, False, why)
                else:
                    self.ab_pending = None
                    self.msg("^1Teams kept changing^7: not balanced.")
                return

            self.ab_pending = None
            self.ab_start_done = True
            earlier = self.ab_log.get("start") if repeat else None
            if not repeat:      # a repeated countdown keeps track of who was already moved
                self.ab_moved.clear()
            self.ab_joined.clear()
            self.ab_round = 0
            self.ab_log = self.ab_new_log()
            info["manual"] = manual
            info["repeat"] = repeat
            if isinstance(earlier, dict):   # the log keeps how the teams were built before this adjustment
                info["earlier"] = dict((k, earlier.get(k)) for k in ("mode", "reason", "moved", "specced", "earlier"))
            self.ab_log["start"] = info
            if teams is None:
                self.msg("^1No ratings from qlstats^7: teams not balanced.")
                return

            if odd is not None or any(before[sid] != target for sid, target in teams.items()):
                self.ab_drop_suggestion()
            self.ab_applying = True     # our own moves are not "players changed"
            try:
                if odd is not None:
                    live[odd].put("spectator")
                    self.ab_wait_add(live[odd], front=True)     # first in line for the next spot
                for sid, target in teams.items():
                    if before[sid] != target:
                        live[sid].put(target)
            finally:
                self.ab_applying = False
            self.ab_balanced = dict(teams)      # from here on the teams are locked for the countdown
            self.ab_report(before, teams, odd, gt, info)

        self.ab_pending = job
        self.ab_pending_repeat = repeat
        plan()

    def playing(self):
        teams = self.teams()
        return {p.steam_id: p for p in teams["red"] + teams["blue"]}

    def ab_plan(self, before, odd, gt, repeat=False, why=None, pick_odd=False):
        need = list(before)
        if repeat:      # the ratings were fetched moments ago: only look up players we have nothing for
            need = [s for s in before if not self.has_rating(s, gt)]
        ok = self.ab_fetch_ratings(need, gt, timeout=START_FETCH_TIMEOUT)
        info = {"mode": "none", "reason": "no ratings", "ratings_ok": ok, "moved": [], "specced": None}
        if not ok and not all(self.has_rating(s, gt) for s in before):
            return None, info

        if pick_odd:
            odd = self.ab_choose_odd(list(before), gt)
            info["odd_sid"] = odd
        if odd is not None:
            info["odd_rule"] = "ratings (join order unknown)" if pick_odd else "joined last"
        current = {s: team for s, team in before.items() if s != odd}
        sids = sorted(current, key=lambda s: (-self.ab_rating(s, gt), s))
        mode, reason = self.ab_start_mode(sids, gt)
        if repeat:
            mode, reason = "keep", why or "countdown restarted"
        stats = self.ab_team_stats(before, gt)
        info.update(mode=mode, reason=reason, before=stats)

        top = [current[s] for s in sids[:4]]
        valid_top = top[0] != top[1] and top.count("red") == len(top) // 2
        if (mode == "keep" and not repeat and valid_top and odd is None and stats["red"] == stats["blue"]
                and stats["avg_gap"] < self.ab_int("qlx_mybalance_keep_gap", 20)):
            info["mode"] = "kept"
            return current, info

        options = find_team_splits([self.ab_rating(s, gt) for s in sids])
        previous = self.ab_prev_match["teams"] if self.ab_prev_match else {}
        teams, _, _ = choose_team_split(options, sids, mode, current, previous)
        info["options"] = len(options)
        return teams, info

    @minqlx.next_frame
    def ab_report(self, before, planned, odd, gt, info):
        if self.ab_log.get("start") is not info or not self.game or self.game.type_short != gt:
            return
        live = self.playing()
        actual = {sid: p.team for sid, p in live.items()}
        stats = self.ab_team_stats(actual, gt)
        info["after"] = stats
        if odd is not None and odd not in live:
            player = self.player(odd)
            if player and player.team == "spectator":
                info["specced"] = str(odd)
                player.tell("^7Odd number: you wait in spec and join when one more player does.")
        names = []
        for sid, team in planned.items():
            if before[sid] != team and actual.get(sid) == team:
                self.ab_moved.add(sid)
                info["moved"].append(str(sid))
                names.append(live[sid].name)
                live[sid].center_print("You were moved to the {} team".format(team))
        if actual != planned:
            self.ab_balanced = None     # not what was planned: no lock, and the next countdown starts over
            self.msg("^1Balance incomplete^7: check teams.")
            return
        if not info.get("repeat"):      # one line per match start; later adjustments are silent
            self.msg("^6Balanced^7: ^1{} ^7vs ^4{}".format(stats["avg_red"], stats["avg_blue"]))

    def cmd_autobalance(self, player, msg, channel):
        if len(msg) < 2:
            state = "^2on" if self.get_cvar("qlx_mybalance_autobalance", int) else "^1off"
            try:
                logged = self.db.llen(MATCH_LOG_KEY)
            except Exception:
                logged = 0
            channel.reply("^7Auto-balance is {}^7, ^6{}^7 matches logged. Usage: ^6!autobalance on^7|^6off^7|^6now".format(state, logged))
            return
        arg = msg[1].lower()
        if arg in ("on", "off"):
            self.ab_job = None
            self.set_cvar("qlx_mybalance_autobalance", "1" if arg == "on" else "0")
            channel.reply("^7Auto-balance has been turned ^6{}^7.".format(arg))
        elif arg == "now":
            if self.game.type_short not in SUPPORTED_GAMETYPES:
                channel.reply("^7Auto-balance does not support this game mode.")
            elif self.game.state == "in_progress":
                channel.reply("^7Auto-balance only rebuilds the teams before a match starts.")
            else:
                self.ab_start_balance(manual=True)
        else:
            return minqlx.RET_USAGE

    # ---- during the match ------------------------------------------------

    def ab_recently_joined(self, steam_id):
        entry = self.ab_joined.get(steam_id)
        if not entry:
            return False
        joined_round, joined_time = entry
        if self.game.type_short in ROUND_GAMETYPES:
            return self.ab_round - joined_round <= 1
        return time.time() - joined_time <= 30

    def ab_pick_player(self, teams):
        """Who is moved across, or sits out, when the numbers are uneven mid-match?

        The plugin never starts a move on its own; this only makes the choice that
        the uneven-teams logic needs anyway. The choice goes in favour of the team
        that is behind on score: it should end up with a small plus on rating.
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

        def outcome(src, oth):
            gap = avg(src) - avg(oth)                   # in favour of the bigger team
            if trailing is None:
                return (0, abs(gap))                    # level score: as even as possible
            plus = gap if trailing == source_name else -gap
            return (0, plus) if plus >= 0 else (1, -plus)   # smallest plus for the team behind, else smallest minus

        def without(p):
            return [q for q in source if q.steam_id != p.steam_id]

        played = (self.game.red_score + self.game.blue_score) >= 1
        if played:
            ranked = sorted(source, key=lambda p: (p.stats.score, -self.ab_join_time(p), p.steam_id))
        else:
            ranked = sorted(source, key=lambda p: (-self.ab_join_time(p), p.steam_id))

        if abs(diff) % 2 == 0:
            # Someone moves across. Nobody is moved twice in one match if it can be avoided.
            candidates = [p for p in ranked if p.steam_id not in self.ab_moved] or ranked
            return min(candidates, key=lambda p: outcome(without(p), other + [p]))

        # Someone sits out. A player who just joined and made the teams uneven is the one.
        recent = [p for p in source if self.ab_recently_joined(p.steam_id)]
        if recent:
            return max(recent, key=lambda p: self.ab_joined[p.steam_id][1])
        size = max(1, self.ab_int("qlx_mybalance_last_pool", 3))
        if played:
            pool = ranked[:size]
        else:
            # No round played yet, so "last" is who went into a team last. Players who were
            # already in when the plugin was loaded all count as earlier, in no order: if
            # nobody was seen joining, the whole team is looked at, not the end of a list.
            known = [p for p in ranked if self.ab_join_time(p) > 0]
            pool = known[:size] if known else ranked
        return min(pool, key=lambda p: outcome(without(p), other))

    def handle_team_switch_attempt(self, player, old, new):
        """A spectator wants to join mid-match. Uneven numbers: he fills the smaller team.
        Even numbers: nobody joins alone. He waits until a second player wants in
        (then one goes to each team) or until a spot is free.

        The same goes for the rest of the countdown once the start balance has
        built the teams, and nobody can switch between red and blue then."""
        try:
            if not self.ab_enabled():
                return
            locked = self.game.state == "countdown" and self.ab_balanced is not None
            if not locked and not (self.game_active and self.game.state == "in_progress"):
                return
            if player.steam_id in self.restricted:
                return
            if locked and old in ("red", "blue") and new in ("red", "blue", "any"):
                player.tell("^7Teams are locked until the match starts.")
                return minqlx.RET_STOP_ALL
            if old != "spectator" or new not in ("red", "blue", "any"):
                return
            teams = self.teams()
            red, blue = len(teams["red"]), len(teams["blue"])
            try:
                limit = int(self.game.teamsize)
            except Exception:
                limit = 0
            if red != blue:                 # a spot is free: he takes it
                target = "red" if red < blue else "blue"
                if target == new or (limit and len(teams[target]) >= limit):
                    return
                player.put(target)
                player.tell("^7You were placed on {}^7.".format("^1red" if target == "red" else "^4blue"))
                return minqlx.RET_STOP_ALL
            if limit and red >= limit:      # full: the server says so itself
                return
            fresh, stale = self.ab_wait_list()
            others = [w for w in fresh if w.steam_id != player.steam_id]
            if not others:                  # even teams: nobody joins alone
                self.ab_wait_add(player)
                self.ab_cache_ratings([player.steam_id])
                player.tell("^7Teams are even: you join when one more player does.")
                self.ab_wait_prompt([w for w in stale if w.steam_id != player.steam_id],
                                    "A player wants to join: press join to get in.")
                return minqlx.RET_STOP_ALL
            self.ab_pair_in(others[0], player, teams)
            return minqlx.RET_STOP_ALL
        except Exception as e:
            self.ab_echo("join placement failed: {}".format(e))

    # Match log

    def ab_note_event(self, player, kind, team, old=None):
        if not self.game_active:
            return
        try:
            self.ab_log["events"].append({
                "t": int(time.time() - self.ab_log["t0"]), "round": self.ab_round, "type": kind,
                "sid": str(player.steam_id), "team": team, "from": old,
                "score": "{}-{}".format(self.game.red_score, self.game.blue_score)})
        except Exception:
            pass

    def ab_note_switch(self, player, old, new):
        try:
            if not self.game_active:
                # Joined a balanced team during the countdown: remembered, so that he
                # is the one who sits out if the numbers are still uneven at round 1.
                if (old == "spectator" and new in ("red", "blue") and self.ab_balanced is not None
                        and self.game and self.game.state == "countdown" and self.ab_enabled()):
                    self.ab_joined[player.steam_id] = (0, time.time())
                    self.ab_cache_ratings([player.steam_id])
                return
            if old == "spectator" and new in ("red", "blue"):
                self.ab_joined[player.steam_id] = (self.ab_round, time.time())
                if self.ab_enabled():
                    self.ab_cache_ratings([player.steam_id])
            if (old in ("red", "blue")) != (new in ("red", "blue")):     # someone came or went (not a swap)
                self.ab_dirty = True
            self.ab_note_event(player, "switch", new, old)
        except Exception:
            pass

    def ab_note_round(self, data):
        try:
            teams = self.teams()
            self.ab_log["rounds"].append({
                "round": data.get("ROUND"), "won": str(data.get("TEAM_WON", "")).lower(),
                "red": [str(p.steam_id) for p in teams["red"]], "blue": [str(p.steam_id) for p in teams["blue"]]})
        except Exception:
            pass

    def ab_match_started(self):
        # Teams that were built but changed again in the last moment get a look at round 1.
        try:
            self.ab_dirty = (self.ab_balanced is not None and
                             {sid: p.team for sid, p in self.playing().items()} != self.ab_balanced)
        except Exception:
            self.ab_dirty = False
        self.ab_midmoved = set()
        if not self.ab_start_done:      # no start balance ran for this match: begin with a clean slate
            self.ab_moved = set()
            self.ab_joined = {}
            self.ab_round = 0
            self.ab_log = self.ab_new_log()
        self.ab_log["t0"] = time.time()

    def ab_match_ended(self, data):
        try:
            data = data if isinstance(data, dict) else {}
            try:
                red, blue = int(data["TSCORE0"]), int(data["TSCORE1"])
            except Exception:
                red, blue = self.game.red_score, self.game.blue_score
            gt = str(data.get("GAME_TYPE") or self.game.type_short).lower()
            aborted = bool(data.get("ABORTED"))
            teams = self.teams()
            team_of = dict((p.steam_id, "red") for p in teams["red"])
            team_of.update((p.steam_id, "blue") for p in teams["blue"])

            if not aborted and gt in SUPPORTED_GAMETYPES and team_of:
                self.ab_prev_match = {"red": red, "blue": blue, "gametype": gt, "teams": team_of, "time": time.time()}

            if not self.get_cvar("qlx_mybalance_log", int):
                return
            players = []
            for team in ("red", "blue"):
                for p in teams[team]:
                    row = {"sid": str(p.steam_id), "name": p.clean_name, "team": team,
                           "moved": p.steam_id in self.ab_moved}
                    try:
                        st = p.stats
                        row.update(score=st.score, kills=st.kills, deaths=st.deaths,
                                   dmg_dealt=st.damage_dealt, dmg_taken=st.damage_taken)
                    except Exception:
                        pass
                    players.append(row)
            seen = set(row["sid"] for row in players)
            for rnd in self.ab_log["rounds"]:
                seen.update(rnd["red"]); seen.update(rnd["blue"])
            ratings = {}
            for sid in seen:
                entry = self.ab_ratings.get((int(sid), gt))
                if entry:
                    ratings[sid] = {"rating": entry[0], "games": entry[1]}
            record = {"time": time.strftime(TIME_FORMAT), "map": data.get("MAP"), "gametype": gt,
                      "red_score": red, "blue_score": blue, "aborted": aborted, "length": data.get("GAME_LENGTH"),
                      "autobalance": bool(self.get_cvar("qlx_mybalance_autobalance", int)),
                      "start": self.ab_log.get("start"), "rounds": self.ab_log["rounds"],
                      "events": self.ab_log["events"], "players": players, "ratings": ratings}
            self.ab_store_log(record)
        except Exception as e:
            self.ab_echo("match log failed: {}".format(e))
        finally:
            self.ab_start_done = False
            self.ab_balanced = None
            self.ab_dirty = False

    @minqlx.thread
    def ab_store_log(self, record):
        """Append the match to the log in Redis and keep the list from growing without end."""
        try:
            self.db.rpush(MATCH_LOG_KEY, json.dumps(record))
            self.db.ltrim(MATCH_LOG_KEY, -MATCH_LOG_MAX, -1)
        except Exception as e:
            self.ab_echo("could not store the match log: {}".format(e))


    def find_time(self, player):
        return self.jointimes.get(player.steam_id, 0)

    def algo_get_last(self, excluded_teams=None):
        teams = excluded_teams or self.teams()
        if self.game_active and self.ab_enabled():
            try:
                picked = self.ab_pick_player(teams)
                if picked:
                    return picked
            except Exception as e:
                self.ab_echo("smart pick failed, using the classic rule: {}".format(e))

        red, blue = teams["red"], teams["blue"]
        if len(red) == len(blue):
            return None
        bigger_team = red if len(red) > len(blue) else blue
        if self.game.red_score + self.game.blue_score >= 1:
            return min(bigger_team, key=lambda p: (p.stats.score, -self.ab_join_time(p), p.steam_id))
        last = max(bigger_team, key=lambda p: (self.ab_join_time(p), p.steam_id))
        # Nobody was seen joining (plugin loaded with the players in): nobody is picked at random.
        return last if self.ab_join_time(last) > 0 else None


    @staticmethod
    def lookup(ids, gt, api, timeout=REQUEST_TIMEOUT, skip_untracked=False):
        url = "http://qlstats.net/{}/{}".format(api, "+".join(map(str, ids)))
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or not isinstance(data.get("players"), list):
            raise ValueError("Invalid qlstats response")

        untracked = {int(sid) for sid in data.get("untracked", [])} if skip_untracked else set()
        ratings = {}
        for row in data["players"]:
            if not isinstance(row, dict):
                raise ValueError("Invalid qlstats player")
            sid = int(row["steamid"])
            if sid not in untracked and gt in row:
                stats = row[gt]
                ratings[sid] = int(stats["elo"]), int(stats["games"])
        return ratings

    def lookup_one(self, sid, gt, api):
        for attempt in range(MAX_ATTEMPTS):
            try:
                return self.lookup([sid], gt, api).get(sid, (0, 0))
            except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
                if attempt == MAX_ATTEMPTS - 1:
                    self.ab_echo("rating lookup failed: {}".format(exc))
        return None

    @minqlx.thread
    def fetch(self, sid, gt, api, ready):
        ready(self.lookup_one(sid, gt, api))

    @minqlx.thread
    def reply_ratings(self, sid, name, gt, apis, channel):
        parts = []
        for api in apis:
            result = self.lookup_one(sid, gt, api)
            label = "B" if api == "elo_b" else "A"
            value = "^6{} ^7({} games)".format(*result) if result else "unavailable"
            parts.append("qlstats.net {}: {}".format(label, value))

        key = RATING_KEY.format(sid, gt)
        if key in self.db:
            parts.append("local: ^6{}".format(self.db[key]))

        @minqlx.next_frame
        def reply():
            channel.reply("{} ^7{} | {}".format(name, gt.upper(), " ^7| ".join(parts)))

        reply()

    def max_elo(self, sid):
        if not self.boundaries:
            return self.ELO_MAX
        try:
            completed = int(self.db[COMPLETED_KEY.format(sid)])
        except:
            completed = 0
        try:
            left = int(self.db[LEFT_KEY.format(sid)])
        except:
            left = 0

        for threshold, boundary in reversed(self.boundaries):
            if left + completed >= threshold:
                return self.ELO_MAX + boundary
        return self.ELO_MAX

    def evaluate_elo_games(self, player, elo, games):
        key = RATING_KEY.format(player.steam_id, self.game.type_short)
        if key in self.db:
            elo = int(self.db[key])
        max_elo = self.max_elo(player.steam_id)
        if self.get_cvar("qlx_mybalance_exclude", int) and games < self.GAMES_NEEDED:
            return "uninformative", elo
        if games < self.GAMES_NEEDED or (not elo and not games):
            return None
        if elo < self.ELO_MIN:
            return "low", elo
        if elo > max_elo:
            return "high", elo
        return None
