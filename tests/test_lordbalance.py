"""Run from the project root with python3 -B -m unittest discover -s tests."""

import json
import threading
import time
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
from unittest.mock import Mock, patch

from tests.fakeql import (
    Base,
    drain,
    frames,
    jobs,
    minqlx,
    plugin,
    start,
    timers,
    trigger,
)


def round_pass():
    """The uneven-teams pass of a round countdown, which comes just before the round
    starts. The fake server's round delay is 0.8 s, so its timer has no delay."""
    trigger(0)
    drain()


def round_countdown(m, round_number):
    """A round countdown with nothing happening before its uneven-teams pass."""
    m.handle_round_countdown(round_number)
    drain()
    round_pass()


def game_end(red, blue):
    """The data of a game_end event, as minqlx passes it on."""
    return {
        "TSCORE0": red,
        "TSCORE1": blue,
        "GAME_TYPE": "CA",
        "ABORTED": False,
        "MAP": "test",
        "GAME_LENGTH": 600,
    }


class RatingsAndVotes(unittest.TestCase):
    def test_shuffle_vote_cannot_rebuild_the_teams_once_the_countdown_starts(self):
        m, _ps = start([1000], [1000], phase="countdown")
        with (patch.object(minqlx, "get_configstring", lambda index: "shuffle"),
              patch.object(minqlx, "force_vote", Mock(return_value=True)) as force_vote):
            m.handle_game_countdown()
        force_vote.assert_called_once_with(False)
        self.assertIn("Shuffle vote cancelled", m.msgs[-1])
        # A vote that passed before: the balance plugin's balance after it is not used.
        self.assertEqual(m.handle_vote_ended((5, 1), "shuffle", "", True), minqlx.RET_STOP)
        m.cv["qlx_mybalance_autobalance"] = "0"
        self.assertIsNone(m.handle_vote_ended((5, 1), "shuffle", "", True))

    def test_local_rating_counts_while_qlstats_has_not_answered(self):
        m, (_r, _b, strong, newcomer) = start([1500], [1000], spec=[1300, 500])
        for p in (strong, newcomer):
            del m.ab_ratings[p.steam_id, "ca"]
        m.db[plugin.RATING_KEY.format(strong.steam_id, "ca")] = 2000
        m.ab_pair_in(strong, newcomer, m.teams())
        self.assertEqual(strong.team, "blue")

    def test_restricted_player_who_joined_while_unloaded_goes_back_to_spec(self):
        m, (p,) = start(spec=[1750], phase="warmup")
        m.handle_player_connect(p)
        drain()
        p.team = "red"      # joined while mybalance was not loaded
        RatingUpkeep.reload(m)
        self.assertEqual(p.team, "spectator")

    def test_restriction_ends_when_remrating_or_a_reload_brings_him_inside_the_limits(self):
        m, (p, q) = start(spec=[1400, 1400], phase="warmup")
        m.db[plugin.RATING_KEY.format(p.steam_id, "ca")] = 1700
        m.handle_player_connect(p)
        drain()
        m.cmd_remrating(None, ["!remrating", str(p.steam_id)], m)
        self.assertNotIn(p.steam_id, m.restricted)
        m.cmd_max_elo(None, ["!elomax", "1300"], m)    # until the next reload
        m.handle_player_connect(q)
        drain()
        self.assertIn(q.steam_id, m.restricted)
        m = RatingUpkeep.reload(m)
        self.assertNotIn(q.steam_id, m.restricted)

    def test_rating_check_is_made_again_when_the_gametype_changes_before_the_kick(self):
        m, (p,) = start(spec=[1750], phase="warmup")
        m.handle_player_connect(p)
        drain()
        m.game.type_short = "ctf"
        trigger(4)      # the mute timer finds the check made for CA
        drain()
        self.assertEqual(m.checks[p.steam_id]["gt"], "ctf")
        self.assertIn(p.steam_id, m.restricted)

    def test_commands_that_change_nothing_still_answer(self):
        m, (p,) = start([1000], phase="warmup")
        self.assertEqual(m.cmd_elo_type(p, ["!rankings", "a", "b"], m), minqlx.RET_USAGE)
        m.cmd_autobalance(p, ["!autobalance", "now"], m)
        self.assertEqual(m.msgs[-1], "^7Too few players on the teams to balance.")
        m.people.clear()
        m.cmd_ratings(None, ["!ratings"], m)
        self.assertEqual(m.msgs[-1], "^7Nobody is on the server.")

    def test_autobalance_on_cancels_a_shuffle_vote_during_the_match(self):
        m, _ps = start([1000], [1000])
        m.cv["qlx_mybalance_autobalance"] = "0"
        with (patch.object(minqlx, "get_configstring", lambda index: "shuffle"),
              patch.object(minqlx, "force_vote", Mock(return_value=True)) as force_vote):
            m.cmd_autobalance(None, ["!autobalance", "on"], m)
        force_vote.assert_called_once_with(False)
        self.assertIn("Shuffle vote cancelled", m.msgs[-1])


class Eligibility(unittest.TestCase):
    def test_limit_commands_change_only_the_temporary_limits(self):
        m, (p,) = start(spec=[1100])
        m.cmd_min_elo(p, ["!elomin", "900"], m)
        m.cmd_max_elo(p, ["!elomax", "1300"], m)
        self.assertEqual(m.evaluate_elo_games(p, 899, 100), ("low", 899))
        self.assertIsNone(m.evaluate_elo_games(p, 900, 100))
        self.assertIsNone(m.evaluate_elo_games(p, 1300, 100))
        self.assertEqual(m.evaluate_elo_games(p, 1301, 100), ("high", 1301))
        self.assertEqual(m.get_cvar("qlx_elo_limit_min", int), 0)
        self.assertEqual(m.get_cvar("qlx_elo_limit_max", int), 1600)

    def test_api_change_discards_pending_rating(self):
        m, (admin, p) = start([900], spec=[1750])
        admin.admin = True
        m.lookup = lambda ids, gt, api, **kwargs: {
            p.steam_id: (1750 if api == "elo" else 1200, 100)
        }
        m.handle_player_connect(p)
        m.cmd_elo_type(admin, ["!elotype", "B"], m)
        drain()
        for delay in (4, 21):
            if any(d == delay for d, fn in timers):
                trigger(delay)
        self.assertEqual([a for a in p.actions if a[0] in ("mute", "kick")], [])
        self.assertEqual(m.ab_rating(p.steam_id, "ca"), 1200)

    def test_higher_limit_releases_spectator(self):
        m, (p,) = start(spec=[1650])
        m.cv["qlx_elo_kick"] = "0"
        m.handle_player_connect(p)
        drain()
        self.assertIn(p.steam_id, m.restricted)
        self.assertIn(p.steam_id, m.kicked)
        m.cmd_max_elo(None, ["!elomax", "1700"], m)
        self.assertIsNone(m.evaluate_elo_games(p, 1650, 100))
        self.assertNotIn(p.steam_id, m.restricted)
        self.assertNotIn(p.steam_id, m.kicked)

    def test_local_rating_counts_with_few_games(self):
        m, (p,) = start(spec=[1100])
        m.db[plugin.RATING_KEY.format(p.steam_id, "ca")] = 1700
        self.assertEqual(m.evaluate_elo_games(p, 1100, 3), ("high", 1700))

    def test_too_few_games_is_the_kick_reason(self):
        m, (p,) = start(spec=[1100])
        m.cv["qlx_mybalance_exclude"] = "1"
        m.lookup = lambda ids, *a, **kw: {p.steam_id: (1100, 3)}
        m.handle_player_connect(p)
        drain()
        trigger(4)
        trigger(21)
        self.assertEqual(p.actions[-1], ("kick", "Not enough rated games for this server."))

    def test_new_gametype_repeats_the_rating_check(self):
        m, (p,) = start(spec=[1750], phase="warmup")
        m.cv["qlx_elo_kick"] = "0"
        m.lookup = lambda ids, gt, *a, **kw: {p.steam_id: (1750 if gt == "ca" else 1200, 100)}
        m.handle_player_connect(p)
        drain()
        self.assertIn(p.steam_id, m.restricted)
        m.game.type_short = "ctf"
        m.handle_new_game()
        trigger(3)
        drain()
        self.assertNotIn(p.steam_id, m.restricted)

    def test_spectator_only_checked_before_join(self):
        m, (p,) = start(spec=[1750], gt="ffa", phase="warmup")
        m.cv["qlx_elo_kick"] = "0"
        m.handle_player_connect(p)
        drain()
        self.assertIn(p.steam_id, m.restricted)
        result = m.handle_team_switch_attempt(p, "spectator", "free")
        self.assertIn(result, (minqlx.RET_STOP_ALL, minqlx.RET_STOP_EVENT))

    def test_nokick_cancels_both_callbacks(self):
        m, (p,) = start(spec=[1750])
        m.handle_player_connect(p)
        drain()
        m.cmd_nokick(p, ["!nokick"], m)
        trigger(4)
        trigger(21)
        self.assertNotIn(p.steam_id, m.restricted)
        self.assertFalse(any(a[0] in ("kick", "mute") for a in p.actions))


class Recovery(unittest.TestCase):
    def test_bad_qlstats_payloads_are_retried(self):
        m, (p,) = start(spec=[1100])
        del m.lookup
        sid = p.steam_id
        row = {"steamid": str(sid), "ca": {"elo": 1234, "games": 50}}
        with patch.object(plugin.requests, "get", create=True) as get:
            get.return_value.json.side_effect = [
                {"players": {}},
                {"players": [None]},
                {"players": [row]},
            ]
            self.assertEqual(m.lookup_one(sid, "ca", "elo"), (1234, 50))
            self.assertEqual(get.call_count, 3)
            get.assert_called_with(
                f"http://qlstats.net/elo/{sid}", timeout=plugin.REQUEST_TIMEOUT
            )

    def test_cache_error_is_logged_and_the_rating_still_reaches_the_caller(self):
        m, (p,) = start(spec=[1100])
        results = []
        error = ConnectionError("Redis offline")
        fail_cache = patch.object(m, "ab_store_ratings", side_effect=error)
        with fail_cache, self.assertLogs(m.logger, level="ERROR") as logs:
            m.fetch(p.steam_id, "ca", "elo", results.append)
            drain()
        self.assertEqual(results, [(1100, 100)])
        exc_info = logs.records[0].exc_info
        if exc_info is None:
            self.fail("The log entry is missing the exception")
        self.assertIs(exc_info[1], error)

    def test_missing_game_during_map_change(self):
        m, _players = start([1100], [900])
        m.game = None
        self.assertFalse(m.ab_enabled())

    def test_worker_output_goes_through_the_main_thread(self):
        m, (_, joiner, _) = start([1000, 1100], [1000])
        with patch.object(minqlx, "console_command") as console:
            m.echo("hello")
            console.assert_not_called()
            drain()
        console.assert_called_once_with("echo mybalance: hello")
        m.apply_team_action(joiner, "spec", "spectator")
        self.assertEqual(m.msgs, [f"^6Teams^7: {joiner.name}^7 to spec."])

    def test_match_log_keeps_player_without_stats(self):
        m, (p,) = start([1000])
        p.stats = None
        record = m.ab_match_record({}, m.teams(), "ca", 1, 0, False)
        (row,) = record["players"]
        self.assertEqual(row["sid"], str(p.steam_id))
        self.assertNotIn("score", row)


class MatchStartAndReload(unittest.TestCase):
    def test_start_balance_waits_for_players_and_plans_again_while_they_come(self):
        m, ps = start([1600], [], [1500, 1100, 1000, 900, 800], phase="countdown")
        m.lookup = Mock(wraps=m.lookup)
        m.handle_game_countdown()
        drain()     # a single player: nothing to balance yet
        ps[1].team = "blue"
        m.handle_team_switch(ps[1], "spectator", "blue")
        if timers:
            trigger(0.3)
        for pair in (ps[2:4], ps[4:6]):
            frames.popleft()()  # begin
            pair[0].team, pair[1].team = "red", "blue"     # they join while the ratings are looked up
            jobs.popleft()()  # plan
            frames.popleft()()  # apply: the teams have changed, so it plans again
        drain()
        self.assertEqual(m.lookup.call_count, 1)    # the new plans go by the ratings just fetched
        self.assertEqual(m.ab_balanced, plugin.line_up(m.playing().values()))

    def test_the_match_runs_from_its_real_start_to_its_real_end(self):
        m, ps = start([1000, 1000], [1000, 1000], [1000], gt="ctf", phase="countdown")
        m.handle_game_countdown()
        drain()
        m.game.state = "in_progress"    # game_start comes up to 0.25 s later
        self.assertEqual(m.handle_team_switch_attempt(ps[0], ps[0].team, "any"), minqlx.RET_STOP_ALL)
        self.assertEqual(m.handle_team_switch_attempt(ps[4], "spectator", "any"), minqlx.RET_STOP_ALL)
        m.handle_game_start({})
        m.game.state = "warmup"     # aborted: game_end comes up to 0.25 s later
        m.handle_player_disconnect(ps[0], "quit")
        del m.people[ps[0].steam_id]
        drain()
        self.assertEqual([p.team for p in ps[4:]], ["spectator"])
        self.assertFalse([msg for msg in m.msgs if msg.startswith("^6Teams")])

    def test_round_one_before_game_start_goes_by_this_match(self):
        m, (r1, _r2, b1, b2, late) = start([1600, 900], [1500, 1000], [400], phase="countdown")
        m.ab_balanced = plugin.line_up(m.playing().values())    # built by the start balance
        b2.team, late.team = "spectator", "blue"    # in the last moment of the countdown
        m.game.state = "in_progress"
        m.handle_round_countdown(1)
        self.assertEqual(m.msgs, [f"^6Next round^7: swap {r1.name}^7/{b1.name}^7."])
        m.ab_newcomers[late.steam_id] = time.monotonic()
        m.handle_game_end(game_end(10, 8))
        b1.team = "spectator"   # the next match, before its start balance is done
        m.handle_round_countdown(1)
        self.assertEqual(m.msgs[1:], [f"^6Next round^7: spec {r1.name}^7."])

    def test_reload_during_the_match_keeps_the_line_the_moves_and_the_admin_settings(self):
        m, (r1, _r2, _b, waiting) = start([1000, 1000], [1000], [1000])
        m.cmd_last_action(None, ["!last", "slay"], m)
        m.cmd_prevent_last(None, ["!prevent"], m)
        m.ab_wait_add(waiting)
        m.ab_moved_midmatch.add(r1.steam_id)
        m.slayed_round = 3
        m = RatingUpkeep.reload(m)
        self.assertEqual((m.last_action, m.prevent, m.slayed_round), ("slay", True, 3))
        self.assertEqual(m.ab_moved_midmatch, {r1.steam_id})
        self.assertEqual([sid for sid, _ in m.ab_waiting], [waiting.steam_id])


class MatchHistory(unittest.TestCase):
    def test_match_log_keeps_the_balance_and_players_who_left_after_a_round(self):
        m, players = start([1600, 1400], [1000, 900], phase="countdown")
        entries = []
        m.ab_store_log = entries.append
        m.handle_game_countdown()
        drain()
        m.game.state = "in_progress"
        m.handle_game_start({})
        m.ab_round = 1
        m.handle_round_end({"ROUND": 1, "TEAM_WON": "RED"})
        leaver = players[0]
        m.handle_player_disconnect(leaver, "quit")
        del m.people[leaver.steam_id]
        m.handle_game_end(game_end(10, 8))

        (entry,) = entries
        record = json.loads(entry)
        self.assertEqual((record["red_score"], record["blue_score"]), (10, 8))
        self.assertEqual(record["start"]["before"]["avg_gap"], 550)
        self.assertEqual(record["start"]["after"]["avg_gap"], 50)
        self.assertEqual(record["start"]["options"], 1)
        self.assertEqual(record["rounds"][0]["won"], "red")
        self.assertIn(str(leaver.steam_id), record["rounds"][0][leaver.team])
        self.assertEqual(record["events"][0]["type"], "disconnect")
        self.assertEqual(record["ratings"][str(leaver.steam_id)]["rating"], 1600)

    def test_events_before_the_late_game_start_count_from_the_start(self):
        m, ps = start([1000, 900], [1000])
        m.ab_log["t0"] = time.time() - 100     # the previous match ended long ago
        m.ab_note_event(ps[1], "disconnect", "red")
        m.handle_game_start({})
        m.ab_note_event(ps[2], "switch", "spectator", "blue")
        self.assertEqual([e["t"] for e in m.ab_log["events"]], [0, 0])

    def test_match_log_names_the_odd_player_by_steam_id_text(self):
        m, (_, low, _) = start([1200, 1000], [1100], phase="countdown")
        m.handle_game_countdown()
        drain()
        self.assertEqual(low.team, "spectator")
        self.assertEqual(m.ab_log["start"]["odd_sid"], str(low.steam_id))

    def test_the_odd_player_who_sat_out_the_last_start_is_not_chosen_again(self):
        m, ps = start([1000] * 4, [1000] * 5, phase="warmup")
        for i, p in enumerate(ps):
            m.ab_teamjoin[p.steam_id] = 100 + i
        sat_out, rules = [], []
        for match in range(4):
            m.game.state = "countdown"
            m.handle_game_countdown()
            drain()
            out = next(p for p in ps if p.team == "spectator")
            sat_out.append(out)
            rules.append(m.ab_log["start"]["odd_rule"])
            m.game.state = "in_progress"
            m.handle_game_start({})
            m.stop_match()
            m.game.state = "warmup"
            out.team = "red"        # he rejoins in warmup and so joined last again
            m.ab_teamjoin[out.steam_id] = 200 + match
        self.assertEqual([p.steam_id for p in sat_out],
                         [ps[8].steam_id, ps[7].steam_id, ps[8].steam_id, ps[7].steam_id])
        self.assertEqual(rules[:2], ["joined last", "joined last, not counting the one who sat out last"])

    def test_the_one_who_sat_out_is_kept_across_a_reload(self):
        m, ps = start([1000] * 4, [1000] * 5, phase="warmup")
        m.ab_sat_out = ps[8].steam_id
        m.handle_unload("mybalance")
        self.assertEqual(minqlx._mybalance_kept["reload"]["sat_out"], ps[8].steam_id)

    @staticmethod
    def odd_countdown():
        """Five players in the order they joined, and the countdown's start balance:
        the last one sits out."""
        m, ps = start([1000] * 2, [1000] * 3, phase="warmup")
        for i, p in enumerate(ps):
            m.ab_teamjoin[p.steam_id] = 100 + i
        MatchHistory.countdown(m)
        return m, ps, ps[4]

    @staticmethod
    def countdown(m):
        m.game.state = "countdown"
        m.handle_game_countdown()
        drain()

    @staticmethod
    def game_start(m):
        m.game.state = "in_progress"
        m.handle_game_start({})

    def test_the_one_who_sat_out_is_not_chosen_again_on_ratings_either(self):
        m, ps = start([1200, 1100], [1000], phase="warmup")     # loaded with the players in: no join order
        self.countdown(m)
        (out,) = [p for p in ps if p.team == "spectator"]
        self.game_start(m)
        m.stop_match()
        m.game.state = "warmup"
        out.team = "red"        # he rejoins: the only one who was seen joining
        m.ab_teamjoin[out.steam_id] = time.time()
        self.countdown(m)
        self.assertNotEqual(out.team, "spectator")
        self.assertEqual(m.ab_log["start"]["odd_rule"],
                         "ratings (join order unknown), not counting the one who sat out last")

    def test_a_later_adjustment_in_the_countdown_does_not_forget_who_sits_out(self):
        m, ps, out = self.odd_countdown()
        m.cmd_autobalance(ps[0], ["!autobalance", "now"], m)    # builds the teams of the other four again
        drain()
        self.game_start(m)
        self.assertEqual((out.team, m.ab_sat_out), ("spectator", out.steam_id))

    def test_a_reload_during_the_countdown_does_not_forget_who_sits_out(self):
        m, _ps, out = self.odd_countdown()
        m = RatingUpkeep.reload(m)
        drain()
        self.game_start(m)
        self.assertEqual(m.ab_sat_out, out.steam_id)

    def test_the_one_who_sat_out_is_remembered_until_he_starts_a_match(self):
        m, _ps, out = self.odd_countdown()
        self.game_start(m)
        for joins, remembered in ((False, out.steam_id), (True, None)):
            m.stop_match()
            m.game.state = "warmup"
            if joins:
                out.team = "red"
                m.cv["qlx_mybalance_autobalance"] = "0"     # three against two: nobody sits out
            self.countdown(m)
            self.game_start(m)
            self.assertEqual(m.ab_sat_out, remembered)

    def test_a_sitter_who_got_a_spot_before_the_start_did_not_sit_out(self):
        m, ps, out = self.odd_countdown()
        m.handle_player_disconnect(ps[0], "quit")
        del m.people[ps[0].steam_id]
        drain()         # he takes the free spot
        trigger(0.3)    # and the teams are adjusted
        drain()
        self.game_start(m)
        self.assertEqual((out.team, m.ab_sat_out), (ps[0].team, None))

    def test_nobody_sat_out_a_match_that_never_started(self):
        m, _ps, out = self.odd_countdown()
        m.handle_map("campgrounds", "ca")   # the map changes during the countdown
        m.game.state = "warmup"
        self.countdown(m)       # he keeps watching, the other four start
        self.game_start(m)
        self.assertEqual((out.team, m.ab_sat_out), ("spectator", None))

    def test_match_end_forgets_the_last_round_announcement(self):
        m, (p, _) = start([1000], [1000])
        m.ab_warned = (5, {p.steam_id: "to spec"})
        m.stop_match()
        self.assertEqual(m.ab_warned, (0, {}))


class Commands(unittest.TestCase):
    def test_shuffle_vote_is_denied_from_the_countdown_on(self):
        m, (p, _q) = start([1000], [1000], phase="countdown")
        self.assertEqual(m.handle_vote_called(p, "shuffle", ""), minqlx.RET_STOP_ALL)
        self.assertIn("only allowed in warmup", p.actions[-1][1])
        m.game.state = "in_progress"
        self.assertEqual(m.handle_vote_called(p, "shuffle", ""), minqlx.RET_STOP_ALL)

    def test_ratings_shows_the_ratings_autobalance_goes_by(self):
        m, (r, b, s) = start([1400], [1100], spec=[900])
        del m.ab_ratings[b.steam_id, "ca"]
        self.assertEqual(m.cmd_ratings(None, ["!ratings"], m), minqlx.RET_STOP)
        self.assertEqual(m.msgs, [f"{r.name}: ^11400^7", f"{b.name}: ^4500^7", f"{s.name}: 900^7"])
        drain()     # the missing rating is looked up for the next time
        self.assertEqual(m.ab_rating(b.steam_id, "ca"), 1100)
        m.cv["qlx_mybalance_autobalance"] = "0"
        self.assertIsNone(m.cmd_ratings(None, ["!ratings"], m))

    def test_commands_answered_in_the_chat_leave_the_players_line(self):
        m, (p,) = start([1400])
        self.assertEqual(m.cmd_teams(None, ["!teams"], m), minqlx.RET_STOP)    # both teams need players
        self.assertEqual(m.cmd_remrating(None, ["!remrating"], m), minqlx.RET_STOP)    # usage
        self.assertEqual(m.cmd_setrating(None, ["!setrating", str(p.steam_id), "x"], m), minqlx.RET_STOP)

    def test_teams_says_no_swap_comes_while_slay_keeps_the_teams_uneven(self):
        m, _ps = start([1400, 1200, 900], [1100, 1000])
        m.ab_dirty = object()
        m.last_action = "slay"
        m.slayed_round = m.ab_round = 3     # slain at this round's start: the next one slays again
        m.cmd_teams(None, ["!teams"], m)
        self.assertEqual(m.msgs[1], "^7Uneven teams: with ^6!last slay^7 they stay uneven, so no swap.")

    def test_balance_is_answered_here_while_autobalance_is_on(self):
        m, _ps = start([1400], [1100])
        self.assertEqual(m.cmd_balance(None, ["!balance"], m), minqlx.RET_STOP)
        self.assertIn("not used", m.msgs[0])
        m.cv["qlx_mybalance_autobalance"] = "0"
        self.assertIsNone(m.cmd_balance(None, ["!balance"], m))

    def test_autobalance_on_drops_a_teams_suggestion(self):
        m, (p, q) = start([1000], [1000])
        m.cv["qlx_mybalance_autobalance"] = "0"
        balance = Obj(suggested_pair=(p, q), suggested_agree=[True, False])
        Base._loaded_plugins["balance"] = balance
        m.cmd_autobalance(None, ["!autobalance", "on"], m)
        self.assertIsNone(balance.suggested_pair)

    def test_rating_reply_distinguishes_zero_from_unavailable(self):
        m, (p,) = start(spec=[1100])
        m.db[plugin.RATING_KEY.format(p.steam_id, "ca")] = 1234
        with patch.object(m, "lookup_one", side_effect=[(0, 0), None]):
            m.reply_ratings(p.steam_id, "^3Test", "ca", ("elo", "elo_b"), m)
            drain()
        (message,) = m.msgs
        self.assertEqual(
            message,
            "^3Test ^7CA | qlstats.net A: ^60 ^7(0 games) "
            "^7| qlstats.net B: unavailable ^7| local: ^61234",
        )

    @patch.object(plugin, "EXCEPTIONS_ENCODING", "utf-8")
    def test_exception_list_survives_reload_and_removal(self):
        m, (p,) = start(spec=[1100])
        with TemporaryDirectory() as folder:
            m.cv["fs_homepath"] = folder
            m.load_exceptions()
            initial = m.exceptions.copy()
            m.cmd_add_exception(p, ["!add_exception", str(p.steam_id), "Åke"], m)
            m.exceptions.clear()
            m.load_exceptions()
            self.assertEqual(m.exceptions, initial | {p.steam_id})
            m.cmd_del_exception(p, ["!del_exception", str(p.steam_id)], m)
            m.load_exceptions()
            self.assertEqual(m.exceptions, initial)

    @patch.object(plugin, "EXCEPTIONS_ENCODING", "ascii")
    def test_unencodable_name_does_not_add_an_exception(self):
        m, (p,) = start(spec=[1100])
        with TemporaryDirectory() as folder:
            m.cv["fs_homepath"] = folder
            m.load_exceptions()
            initial = m.exceptions.copy()
            m.cmd_add_exception(p, ["!add_exception", str(p.steam_id), "Åke"], m)
            self.assertIn("Error adding exception", p.actions[-1][1])
            self.assertEqual(m.exceptions, initial)
            m.load_exceptions()
            self.assertEqual(m.exceptions, initial)

    def test_setrating_replaces_the_balance_plugin_command(self):
        m, (p,) = start(spec=[1100])
        balance = Obj(
            ratings={p.steam_id: {"ca": {"elo": 1100, "games": 100, "local": False}}},
            ratings_lock=threading.RLock(),
        )
        Base._loaded_plugins["balance"] = balance
        result = m.cmd_setrating(None, ["!setrating", str(p.steam_id)], m)
        self.assertEqual(result, minqlx.RET_STOP)
        self.assertIn("Usage", m.msgs[-1])
        m.cmd_setrating(None, ["!setrating", str(p.steam_id), "1400"], m)
        self.assertEqual(balance.ratings, {p.steam_id: {}})

    def test_autobalance_on_keeps_a_pending_start_balance(self):
        m, _ps = start([1000], [1000], phase="countdown")
        m.handle_game_countdown()
        job = m.ab_job
        m.cmd_autobalance(None, ["!autobalance", "on"], m)
        self.assertIs(m.ab_job, job)

    def test_teams_shows_the_swap_the_plugin_will_make(self):
        m, ps = start([1400, 1200], [1100, 1000])
        self.assertEqual(m.cmd_teams(None, ["!teams"], m), minqlx.RET_STOP)
        self.assertEqual(m.msgs[0], "^11300 ^7vs ^41050^7 - DIFFERENCE: ^1250")
        self.assertIn("No swap planned", m.msgs[1])     # nobody came or went
        m.ab_dirty = object()
        m.msgs.clear()
        m.cmd_teams(None, ["!teams"], m)
        self.assertEqual(m.msgs[1], "^6Next round^7: two players swap teams.")
        self.assertEqual([p.team for p in ps], ["red", "red", "blue", "blue"])   # only shown

    def test_teams_shows_who_is_waiting_to_join(self):
        m, (_r, _b, long_ago, first, second) = start([1000], [1000], [1000, 1000, 1000])
        now = time.time()
        m.ab_waiting = [(long_ago.steam_id, now - 600), (first.steam_id, now - 200), (second.steam_id, now)]
        m.cmd_teams(None, ["!teams"], m)
        self.assertEqual(m.msgs[-1], f"^7Waiting to join: {first.name}^7, {second.name}^7.")

    def test_teams_is_left_to_the_balance_plugin_without_autobalance(self):
        m, _ps = start([1400], [1100])
        m.cv["qlx_mybalance_autobalance"] = "0"
        self.assertIsNone(m.cmd_teams(None, ["!teams"], m))
        self.assertFalse(m.msgs)

    def test_teams_with_uneven_numbers_puts_those_first(self):
        m, _ps = start([1400, 1200, 900], [1100, 1000])
        m.ab_dirty = object()
        m.cmd_teams(None, ["!teams"], m)
        self.assertIn("Uneven teams", m.msgs[1])

    def test_teams_counts_prevent_only_for_the_round_it_holds(self):
        m, _ps = start([1400, 1200], [1100, 1000])
        m.ab_dirty = object()
        m.cmd_prevent_last(None, ["!prevent"], m)
        m.msgs.clear()
        m.cmd_teams(None, ["!teams"], m)
        self.assertIn("!prevent", m.msgs[1])
        m.handle_round_start(3)     # that round is under way: the next one is not held
        m.msgs.clear()
        m.cmd_teams(None, ["!teams"], m)
        self.assertEqual(m.msgs[1], "^6Next round^7: two players swap teams.")


class LateEventsAndRaces(unittest.TestCase):
    def test_a_spot_left_just_before_a_disconnect_goes_to_the_waiting_line(self):
        m, (leaver, _r, _b1, _b2, waiting) = start([1000, 1000], [1000, 1000], [1000])
        m.ab_wait_add(waiting)
        leaver.team = "spectator"   # he goes to spec and quits before his team_switch comes
        m.handle_player_disconnect(leaver, "quit")
        del m.people[leaver.steam_id]
        m.handle_team_switch(None, "red", "spectator")     # minqlx no longer finds him
        drain()
        self.assertEqual(waiting.team, "red")

    def test_a_player_without_stats_counts_as_no_score(self):
        m, (loading, _r, _b) = start([1000, 1000], [1000])
        m.game.red_score = 1
        loading.stats = None
        self.assertIsNotNone(m.pick_last(m.teams()))

    def test_a_lookup_that_finds_the_next_map_loading_stops_quietly(self):
        m, (_r, b) = start([1000], [1000])
        del m.ab_ratings[b.steam_id, "ca"]
        with self.assertNoLogs(m.logger, level="ERROR"):
            m.ab_note_change()  # his rating is looked up in the background
            m.game = None       # the map begins to load before that worker runs
            drain()

    def test_players_who_leave_while_the_next_map_loads_are_taken_off_the_books(self):
        m, (r, _r, _b1, _b2, waiting) = start([1000] * 2, [1000] * 2, [1000])
        m.ab_wait_add(waiting)
        m.game = None       # the map changes mid-match: there is no game until it has loaded
        m.handle_player_disconnect(waiting, "kicked")
        m.handle_player_disconnect(r, "disconnected")
        drain()
        self.assertFalse(m.ab_waiting)
        self.assertNotIn(r.steam_id, m.ab_teamjoin)

    def test_late_events_neither_undo_nor_repeat_what_the_plugin_did_since(self):
        m, ps = start([1000] * 4, [1000], [1000, 1000])
        earlier, joiner = ps[5:]
        for p in (earlier, joiner):
            m.handle_team_switch_attempt(p, "spectator", "any")     # 4v1: both take a spot on blue
        self.assertTrue(m.ab_dirty)     # a change for the swap check at once
        round_countdown(m, 2)           # the latest newcomer sits out, a red is moved across
        for p, old, new in ((earlier, "spectator", "blue"), (joiner, "spectator", "blue"),
                            (joiner, "blue", "spectator")):    # their team_switch events come only now
            m.handle_team_switch(p, old, new)
        self.assertEqual(m.ab_waiting[0][0], joiner.steam_id)
        self.assertIsNone(m.ab_dirty)

    def test_a_join_just_before_the_countdown_is_seen_but_no_newcomer(self):
        m, ps = start([1000, 1000], [1000], [1000, 1000], phase="warmup")
        early, last = ps[3:]
        m.handle_team_switch_attempt(early, "spectator", "blue")
        m.handle_team_switch_attempt(last, "spectator", "red")
        early.team, last.team = "blue", "red"
        m.game.state = "countdown"
        m.handle_game_countdown()
        drain()
        m.handle_team_switch(early, "spectator", "blue")    # their team_switch events come only now
        m.handle_team_switch(last, "spectator", "red")
        self.assertEqual(last.team, "spectator")    # odd number: who joined last waits
        self.assertNotIn(early.steam_id, m.ab_newcomers)

    def test_a_join_just_before_the_start_is_no_newcomer_when_its_event_comes_after_it(self):
        for autobalance in ("1", "0"):      # with teams built by the start balance, and without
            m, ps = start([1000, 1000], [1000], [1000, 1000], phase="countdown")
            m.cv["qlx_mybalance_autobalance"] = autobalance
            late, later = ps[3:]
            m.handle_game_countdown()
            late.team = "blue"      # in the last moment of the countdown
            drain()
            m.game.state = "in_progress"    # the match begins before his team_switch comes
            m.handle_team_switch(late, "spectator", "blue")
            m.handle_game_start({})
            later.team = "red"
            m.handle_team_switch(later, "spectator", "red")
            self.assertEqual(list(m.ab_newcomers), [later.steam_id])

    def test_ctf_announces_uneven_teams_once_and_not_for_a_spot_that_is_filled(self):
        m, (r1, _r2, b1, b2, waiting) = start([1000, 1000], [1000, 1000], [1000], gt="ctf")
        m.ab_wait_add(waiting)
        r1.team = "spectator"   # he leaves, but b2's join of a moment before is reported first
        m.handle_team_switch(b2, "spectator", "blue")
        m.handle_team_switch(r1, "red", "spectator")
        self.assertEqual((waiting.team, m.msgs), ("red", []))
        b1.team = b2.team = "spectator"     # two leave within one report
        m.handle_team_switch(b1, "blue", "spectator")
        m.handle_team_switch(b2, "blue", "spectator")
        self.assertEqual(m.msgs, ["^7Uneven teams. Checking again in ^610^7 seconds."])


class UnevenCountdown(unittest.TestCase):
    def test_team_change_that_evens_the_teams_cancels_the_check(self):
        m, (_, joiner, _, other) = start([1000, 1100], [1000], [1000], gt="tdm")
        m.start_uneven_check(joiner, "red")
        other.team = "blue"
        m.handle_team_switch(other, "spectator", "blue")
        trigger(0.1)
        self.assertFalse(timers)
        self.assertIsNone(m.uneven_job)

    def test_hold_ends_once_the_player_is_on_another_team(self):
        m, (_, joiner, _) = start([1000, 1100], [1000], gt="ctf")
        with patch.object(joiner, "position", return_value=(12, -3, 0)) as position:
            m.start_uneven_check(joiner, "red")
            joiner.put("blue")  # his team_switch comes later
            trigger(0.1)
        self.assertEqual(position.call_count, 2)
        self.assertFalse(timers)

    def test_valid_position_is_held_until_the_timer_expires(self):
        m, (_, joiner, _) = start([1000, 1100], [1000], gt="ctf")
        m.cv["qlx_mybalance_uneven_time"] = "1"
        with patch.object(joiner, "position", return_value=(12, -3, 0)) as position:
            m.start_uneven_check(joiner, "red")
            for tick in range(10):
                self.assertEqual(position.call_count, tick + 2)
                position.assert_called_with(x=12, y=-3, z=0)
                self.assertEqual(joiner.team, "red")
                trigger(0.1)
        self.assertEqual(joiner.team, "spectator")  # the uneven-teams pass has run
        self.assertIsNone(m.uneven_job)


class JoinsAndSwitches(unittest.TestCase):
    def test_a_player_who_goes_to_spec_himself_is_not_put_back_from_the_line(self):
        m, (w, _r, _b1, _b2) = start([1000, 1000], [1000, 1000])
        m.ab_waiting = [(w.steam_id, time.time())]    # asked before a countdown was called off
        m.handle_team_switch_attempt(w, "red", "spectator")
        w.team = "spectator"
        m.handle_team_switch(w, "red", "spectator")
        drain()
        self.assertEqual(w.team, "spectator")

    def test_the_chat_hears_nothing_of_a_player_who_got_in_at_once(self):
        m, (_r, _b, first, second) = start([1000], [1000], [1000, 1000])
        m.handle_team_switch_attempt(first, "spectator", "any")
        m.handle_team_switch_attempt(second, "spectator", "any")
        drain()
        trigger(plugin.ANNOUNCE_WAIT)
        self.assertEqual({first.team, second.team}, {"red", "blue"})
        self.assertFalse(m.msgs)

    def test_the_chat_hears_once_that_a_player_waits_to_join(self):
        m, (_r, _b, waiting) = start([1000], [1000], [1000])
        m.handle_team_switch_attempt(waiting, "spectator", "any")
        m.handle_team_switch_attempt(waiting, "spectator", "any")   # presses again
        drain()
        self.assertEqual([d for d, _fn in timers], [plugin.ANNOUNCE_WAIT])
        trigger(plugin.ANNOUNCE_WAIT)
        self.assertEqual(m.msgs, [f"^7{waiting.name}^7 is waiting to join: "
                                  "when one more player presses join, both get in."])
        self.assertIn(("tell", "^7Teams are even: you are first in line and join when one more player does. "
                               "Your place lasts 300 seconds: join again to keep it."), waiting.actions)

    def test_spot_left_in_ctf_is_filled_before_the_uneven_check(self):
        m, (leaver, _r, _b1, _b2, waiting) = start([1000, 1000], [1000, 1000], [1000], gt="ctf")
        m.ab_wait_add(waiting)
        leaver.team = "spectator"   # his team_switch comes later
        m.handle_team_switch(leaver, "red", "spectator")
        self.assertEqual(waiting.team, "red")
        self.assertFalse(m.msgs)
        self.assertFalse(timers)

    def test_no_uneven_line_for_what_the_pass_does_itself(self):
        m, ps = start([1000] * 4, [1000], gt="ctf")
        m.uneven_teams_pass()       # one sits out and one is moved across, in one go
        (specced,) = [p for p in ps if p.team == "spectator"]
        (moved,) = [p for p in ps[:4] if p.team == "blue"]
        m.handle_team_switch(specced, "red", "spectator")   # their team_switch events come only now
        m.handle_team_switch(moved, "red", "blue")
        self.assertEqual(m.msgs, [f"^6Teams^7: {specced.name}^7 to spec.", f"^6Teams^7: {moved.name}^7 to blue."])
        self.assertIsNone(m.uneven_job)

    def test_a_place_in_line_older_than_the_join_window_is_gone(self):
        m, (_r, _b, long_ago, joiner) = start([1000], [1000], [1000, 1000])
        m.ab_waiting = [(long_ago.steam_id, time.time() - 600)]
        m.handle_team_switch_attempt(joiner, "spectator", "any")
        self.assertEqual(joiner.team, "spectator")      # nobody in line to go in with
        self.assertEqual([sid for sid, _ in m.ab_waiting], [joiner.steam_id])
        self.assertFalse(long_ago.actions)              # and no word to him

    def test_the_join_window_sets_how_long_a_place_in_line_lasts(self):
        m, (_r, _b, first, second) = start([1000], [1000], [1000, 1000])
        m.cv["qlx_mybalance_join_window"] = "60"
        m.ab_waiting = [(first.steam_id, time.time() - 90)]
        m.handle_team_switch_attempt(second, "spectator", "any")
        self.assertEqual(second.actions, [("tell", "^7Teams are even: you are first in line and join when one more "
                                                   "player does. Your place lasts 60 seconds: join again to keep it.")])
        m.ab_waiting = [(second.steam_id, time.time() - 30)]
        m.handle_team_switch_attempt(first, "spectator", "any")
        self.assertEqual({first.team, second.team}, {"red", "blue"})

    def test_a_free_spot_is_not_offered_to_a_player_whose_place_in_line_has_run_out(self):
        m, (leaver, _r, _b1, _b2, long_ago) = start([1000, 1000], [1000, 1000], [1000])
        m.ab_waiting = [(long_ago.steam_id, time.time() - 600)]
        leaver.team = "spectator"
        m.handle_team_switch(leaver, "red", "spectator")
        self.assertEqual(long_ago.team, "spectator")
        self.assertFalse(long_ago.actions)
        self.assertFalse(m.ab_waiting)

    def test_a_player_the_start_balance_put_in_spec_keeps_his_place_for_the_whole_match(self):
        m, ps, benched = MatchHistory.odd_countdown()
        MatchHistory.game_start(m)
        self.assertEqual(benched.actions[-1], ("tell", "^7Odd number: you wait in spec, first in line, and join "
                                                       "when one more player does."))
        leaver, team = ps[0], ps[0].team
        with patch.object(plugin.time, "time", return_value=time.time() + 3600):    # long past the join window
            leaver.team = "spectator"
            m.handle_team_switch(leaver, team, "spectator")
        self.assertEqual(benched.team, team)

    def test_pressing_join_does_not_make_the_place_of_a_player_the_pass_put_in_spec_run_out(self):
        m, ps = start([1000] * 3, [1000] * 2)
        benched = ps[2]
        m.ab_newcomers[benched.steam_id] = time.monotonic()
        round_countdown(m, 2)       # the newcomer on the larger team sits out
        m.handle_team_switch_attempt(benched, "spectator", "any")
        self.assertEqual([a for a in benched.actions if a[0] == "tell"], [
            ("tell", "^7Uneven teams: you wait in spec, first in line, and join when one more player does."),
            ("tell", "^7Teams are even: you are first in line and join when one more player does.")])
        self.assertEqual(m.ab_waiting, [(benched.steam_id, None)])

    def test_asking_again_keeps_the_place_in_line(self):
        m, (_r, _b, first, second) = start([1000], [1000], [1000, 1000])
        m.game.teamsize = "1"   # full teams: both wait
        now = time.time()
        m.ab_waiting = [(first.steam_id, now - 200), (second.steam_id, now - 100)]
        m.handle_team_switch_attempt(first, "spectator", "any")
        self.assertEqual([sid for sid, _ in m.ab_waiting], [first.steam_id, second.steam_id])
        self.assertGreater(m.ab_waiting[0][1], now - 1)

    def test_a_joiner_takes_the_free_spot_past_a_player_whose_place_in_line_has_run_out(self):
        m, (_r1, _r2, _b, long_ago, joiner) = start([1000, 1000], [1000], [1000, 1000])
        m.ab_waiting = [(long_ago.steam_id, time.time() - 600)]
        m.handle_team_switch_attempt(joiner, "spectator", "any")
        self.assertEqual(joiner.team, "blue")
        self.assertFalse(long_ago.actions)

    def test_no_switch_between_red_and_blue_during_the_match(self):
        m, (switcher, _r, _b1, _b2) = start([1000, 1000], [1000, 1000])
        self.assertEqual(m.handle_team_switch_attempt(switcher, "red", "blue"), minqlx.RET_STOP_ALL)
        self.assertEqual(switcher.actions, [("tell", "^7Teams are locked during the match.")])
        self.assertIsNone(m.handle_team_switch_attempt(switcher, "red", "spectator"))


class Teams(unittest.TestCase):
    def test_intervening_swap_preserves_original_players_when_one_newcomer_leaves(self):
        # The best rating-only swap would group both newcomers on blue.
        m, players = start([1400, 1000], [1300, 1100], [1100, 1500])
        for p in players[4:]:
            m.handle_team_switch_attempt(p, "spectator", "any")
            drain()
        for p in players[4:]:
            m.handle_team_switch(p, "spectator", p.team)
        drain()
        round_countdown(m, 2)
        m.handle_round_start(2)
        drain()
        self.assertNotEqual(players[4].team, players[5].team)
        m.handle_player_disconnect(players[5], "quit")
        del m.people[players[5].steam_id]
        drain()
        round_countdown(m, 3)
        self.assertEqual(players[4].team, "spectator")
        self.assertEqual(set(m.playing()), {p.steam_id for p in players[:4]})

    def test_pair_is_known_before_delayed_team_events(self):
        m, players = start([1000, 1000], [1000, 1000], [1550, 1500])
        m.game.red_score = 1
        m.cv["qlx_mybalance_last_pool"] = "1"
        for p in players[4:]:
            m.handle_team_switch_attempt(p, "spectator", "any")
            p.stats.score = 99
        departed, remaining = players[4:]
        m.handle_player_disconnect(departed, "quit")
        del m.people[departed.steam_id]
        self.assertIs(m.pick_last(m.teams()), remaining)

    def test_pair_joining_two_vs_two_never_benches_an_original_player(self):
        for rounds_later in (0, 1, 5):
            for leaving in ("red", "blue"):
                with self.subTest(rounds_later=rounds_later, leaving=leaving):
                    m, players = start([1000, 1000], [1000, 1000], [1550, 1500])
                    m.game.red_score = 1
                    m.ab_round = 2
                    m.cv["qlx_mybalance_last_pool"] = "1"
                    for p in players[4:]:
                        m.handle_team_switch_attempt(p, "spectator", "any")
                        drain()
                    self.assertEqual({p.team for p in players[4:]}, {"red", "blue"})
                    for p in players[4:]:
                        m.handle_team_switch(p, "spectator", p.team)
                        p.stats.score = 99
                    drain()
                    departed, remaining = sorted(players[4:], key=lambda p: p.team != leaving)
                    m.ab_round += rounds_later
                    m.handle_player_disconnect(departed, "quit")
                    del m.people[departed.steam_id]
                    drain()
                    round_countdown(m, m.ab_round + 1)
                    m.handle_round_start(m.ab_round)
                    drain()
                    self.assertEqual([p.team for p in players[:4]], ["red"] * 2 + ["blue"] * 2)
                    self.assertEqual(remaining.team, "spectator")
                    self.assertEqual(m.ab_waiting[0][0], remaining.steam_id)

    def test_latest_newcomer_on_larger_team_sits_out_even_after_many_rounds(self):
        m, (original, earlier, latest, _a, _b) = start([1000, 1200, 1550], [1000, 1000])
        m.game.red_score = 1
        m.ab_round = 2
        m.handle_team_switch(earlier, "spectator", "red")
        m.ab_round = 4
        m.handle_team_switch(latest, "spectator", "red")
        m.handle_team_switch(original, "blue", "red")
        latest.stats.score = 100
        m.cv["qlx_mybalance_last_pool"] = "1"
        m.ab_round = 9
        self.assertIs(m.pick_last(m.teams()), latest)

    def test_next_match_starts_with_no_newcomers(self):
        m, (p, _q) = start([1000], [1000])
        m.handle_team_switch(p, "spectator", "red")
        self.assertIn(p.steam_id, m.ab_newcomers)
        m.handle_game_end(game_end(10, 9))
        m.handle_game_start({})
        self.assertFalse(m.ab_newcomers)

    def test_small_advantage_has_bounded_cost(self):
        m, players = start([1600, 1000, 1000], [1001, 1001])
        m.game.blue_score = 1
        chosen = m.ab_pick_player(m.teams())

        def gap(sit):
            teams = {p.steam_id: p.team for p in players if p != sit}
            return m.ab_team_stats(teams, "ca")["avg_gap"]

        self.assertLessEqual(gap(chosen), min(map(gap, players[:3])) + plugin.LEVEL_TOLERANCE)

    def start_without_qlstats(self, local):
        """A lopsided 2v2 countdown with qlstats down; the first `local` players have a local rating."""
        m, people = start(red=[0, 0], blue=[0, 0], phase="countdown")
        m.ab_ratings.clear()
        for p, rating in list(zip(people, (1800, 1700, 900, 800)))[:local]:
            m.db[plugin.RATING_KEY.format(p.steam_id, "ca")] = rating
        asked = []

        def down(ids, *args, **kwargs):
            asked.extend(ids)
            raise plugin.requests.RequestException("down")

        m.lookup = down
        m.ab_start_balance()
        drain()
        return m, people, asked

    def test_local_ratings_balance_the_teams_without_qlstats(self):
        _m, people, asked = self.start_without_qlstats(local=4)
        self.assertEqual(asked, [])
        self.assertNotEqual(people[0].team, people[1].team)
        self.assertEqual([p.team for p in people].count("red"), 2)

    def test_unknown_player_counts_as_default_without_qlstats(self):
        m, people, asked = self.start_without_qlstats(local=3)
        self.assertEqual(asked, [people[3].steam_id])
        self.assertEqual(m.ab_rating(people[3].steam_id, "ca"), 500)
        self.assertEqual(people[0].team, people[3].team)    # 1800 + 500 against 1700 + 900
        self.assertNotEqual(people[0].team, people[1].team)
        self.assertTrue(any("does not answer" in msg for msg in m.msgs))
        # The guess is not kept as his rating, and a second attempt does not wait again.
        self.assertFalse(m.ab_has_fresh_rating(people[3].steam_id, "ca"))
        m.ab_start_balance()
        drain()
        self.assertEqual(len(asked), 1)

    def test_countdown_adjustment_does_not_repeat_the_qlstats_line(self):
        m, people, _asked = self.start_without_qlstats(local=3)
        m.handle_player_disconnect(people[1], "quit")
        del m.people[people[1].steam_id]
        trigger(0.3)
        drain()
        self.assertEqual(len(m.ab_balanced), 2)     # the teams were adjusted
        self.assertEqual(sum("does not answer" in msg for msg in m.msgs), 1)

    def test_nobody_rated_without_qlstats_keeps_the_teams(self):
        m, ps = start([0, 0, 0], [0], phase="countdown")
        m.ab_ratings.clear()
        m.lookup = Mock(side_effect=plugin.requests.RequestException("down"))
        m.ab_teamjoin[ps[2].steam_id] = time.time()     # joined red last
        m.ab_start_balance()
        drain()
        self.assertEqual([p.team for p in ps], ["red", "red", "blue", "blue"])
        self.assertEqual(
            m.msgs, ["^3qlstats does not answer^7 and nobody has a rating: teams not rebuilt."]
        )
        self.assertEqual(m.ab_log["start"]["mode"], "kept")

    def test_old_rating_goes_before_the_default_without_qlstats(self):
        m, ps = start([1800, 1700], [900, 800], phase="countdown")
        for key, (rating, games, _) in list(m.ab_ratings.items()):
            m.ab_ratings[key] = (rating, games, 0)
        m.lookup = Mock(side_effect=plugin.requests.RequestException("down"))
        m.ab_start_balance()
        drain()
        self.assertEqual(ps[0].team, ps[3].team)
        self.assertFalse(any("does not answer" in msg for msg in m.msgs))

    def test_hanging_lookup_does_not_outlast_the_countdown(self):
        m, ps = start([1800, 1700], [900, 800], phase="countdown")
        release = threading.Event()
        self.addCleanup(release.set)
        m.lookup = lambda *args, **kwargs: release.wait(5) and {}
        with patch.object(plugin, "START_FETCH_TIMEOUT", 0.05):
            m.ab_start_balance()
            drain()
        self.assertEqual(ps[0].team, ps[3].team)

    def test_local_rating_change_rechecks_warmup_teams(self):
        m, (p, q, _r, _s) = start([1600, 900], [1500, 1000], phase="warmup")
        m.cmd_autobalance(None, ["!autobalance", "now"], m)
        drain()
        m.cmd_setrating(None, ["!setrating", str(q.steam_id), "1550"], m)
        m.game.state = "countdown"
        m.handle_game_countdown()
        drain()
        self.assertNotEqual(p.team, q.team)

    def test_warmup_balance_overtaken_by_the_countdown_is_not_too_slow(self):
        m, _ps = start([1000, 1100], [900, 1000], phase="warmup")
        m.cv["qlx_mybalance_autobalance"] = "0"
        m.cmd_autobalance(None, ["!autobalance", "now"], m)
        frames.popleft()()  # ab_begin, still in warmup
        m.game.state = "countdown"
        m.handle_game_countdown()
        drain()
        m.game.state = "in_progress"
        m.handle_game_start({})
        self.assertFalse(m.msgs)

    def test_second_joiner_uses_already_fetched_rating(self):
        m, (_r, _b, first, second) = start([1200], [1000], [1100, 1500])
        for p in (first, second):
            del m.ab_ratings[p.steam_id, "ca"]
            m.handle_player_connect(p)
        drain()
        for p in (first, second):
            m.handle_team_switch_attempt(p, "spectator", "any")
            drain()
        self.assertEqual((first.team, second.team), ("red", "blue"))

    def test_untracked_joiner_uses_default_and_local_rating_takes_precedence(self):
        m, (p, q) = start(spec=[1100, 1200])
        del m.lookup  # exercise the qlstats response parser
        m.db[plugin.RATING_KEY.format(q.steam_id, "ca")] = 1400
        response = {
            "players": [
                {"steamid": str(x.steam_id), "ca": {"elo": 1300, "games": 10}} for x in (p, q)
            ],
            "untracked": [str(p.steam_id), str(q.steam_id)],
        }
        with patch.object(plugin.requests, "get", create=True) as get:
            get.return_value.json.return_value = response
            for player in (p, q):
                m.handle_player_connect(player)
            drain()
        self.assertEqual(m.ab_rating(p.steam_id, "ca"), 500)
        self.assertEqual(m.ab_rating(q.steam_id, "ca"), 1400)

    def test_queue_priority_in_frame_after_disconnect(self):
        m, (_r1, r2, _b1, _b2, waiting, new) = start([950, 1100], [1000, 1050], [1100, 1150])
        m.handle_team_switch_attempt(waiting, "spectator", "any")
        drain()
        m.handle_player_disconnect(r2, "quit")
        del m.people[r2.steam_id]
        m.handle_team_switch_attempt(new, "spectator", "any")
        drain()
        self.assertEqual((waiting.team, new.team), ("red", "spectator"))

    def test_a_player_whose_place_in_line_has_run_out_gets_the_free_spot_when_he_asks_again(self):
        m, (_r1, _r2, _b, waiting) = start([1000, 1000], [1000], [1000])
        m.ab_waiting = [(waiting.steam_id, time.time() - 600)]
        m.handle_team_switch_attempt(waiting, "spectator", "any")
        self.assertEqual(waiting.team, "blue")
        self.assertEqual(waiting.actions, [("put", "blue"), ("tell", "^7You were placed on ^4blue^7.")])

    def test_countdown_recheck_cannot_move_players_after_unload(self):
        m, ps = start([1300, 1400], [950], phase="countdown")
        m.ab_balanced = {ps[0].steam_id: "red", ps[2].steam_id: "blue"}
        m.ab_roster_changed()
        m.handle_unload("mybalance")
        Base._loaded_plugins.clear()
        if timers:
            trigger(0.3)
        drain()
        self.assertFalse(any(a[0] == "put" for p in ps for a in p.actions))

    def test_roster_change_before_report_is_rechecked(self):
        m, ps = start([1200, 900], [1100, 1000], phase="countdown")
        m.handle_game_countdown()
        frames.popleft()()  # begin
        jobs.popleft()()  # plan
        frames.popleft()()  # apply
        m.handle_player_disconnect(ps[0], "quit")
        del m.people[ps[0].steam_id]
        drain()
        if timers:
            trigger(0.3)
        drain()
        self.assertEqual(len(m.teams()["red"]), len(m.teams()["blue"]))

    def test_prevent_applies_to_next_round(self):
        m, _ps = start([900, 900], [900])
        m.ab_round = 4
        m.cmd_prevent_last(None, ["!prevent"], m)
        m.handle_round_end({"ROUND": 4, "TEAM_WON": "RED"})
        m.handle_round_countdown(5)
        self.assertEqual(m.odd_action(), "ignore")
        m.handle_round_start(5)
        self.assertEqual(m.odd_action(), "ignore")
        m.handle_round_end({"ROUND": 5, "TEAM_WON": "BLUE"})
        self.assertEqual(m.odd_action(), "spec")

    def test_prevent_is_refused_without_rounds(self):
        for gt in ("ctf", "tdm"):
            with self.subTest(gt=gt):
                m, _ps = start([950, 950], [900], gt=gt)
                m.cmd_prevent_last(None, ["!prevent"], m)
                self.assertFalse(m.prevent)
                self.assertIn("does not work in CTF and TDM", m.msgs[-1])

    def test_prevent_cannot_leak_into_next_match(self):
        m, _ps = start([950, 950], [900])
        m.cmd_prevent_last(None, ["!prevent"], m)
        m.handle_game_end(game_end(1, 0))
        m.handle_map("test2", "ca")
        m.handle_game_start({})
        self.assertEqual(m.odd_action(), "spec")

    def test_late_round_end_does_not_stop_the_next_countdown_pass(self):
        m, _ps = start([1000, 1100], [1000])
        m.handle_round_countdown(3)
        m.handle_round_end({"ROUND": 2, "TEAM_WON": "RED"})
        round_pass()
        self.assertEqual(len(m.teams()["red"]), 1)

    def test_slay_once_per_round(self):
        m, _ps = start([1300, 1400], [900])
        m.game.blue_score = 1
        m.last_action = "slay"
        round_countdown(m, 5)
        m.handle_round_start(5)
        drain()
        self.assertEqual(len([e for e in m.ab_log["events"] if e["type"] == "plugin_slay"]), 1)


class WaitingLineFills(unittest.TestCase):
    def test_a_spot_that_opens_just_before_the_pass_goes_to_the_waiting_line(self):
        m, ps = start([1000] * 4, [1000] * 4, [1000])
        m.handle_team_switch_attempt(ps[8], "spectator", "any")
        m.handle_round_countdown(2)
        ps[0].team = "spectator"    # his team_switch only comes after the pass
        round_pass()
        self.assertEqual([p.team for p in ps[1:]], ["red"] * 3 + ["blue"] * 4 + ["red"])
        self.assertFalse(m.msgs)

    def test_a_lone_waiting_player_does_not_fill_an_even_gap_in_place_of_a_move(self):
        m, ps = start([1000] * 4, [1000] * 4, [1000])
        m.handle_team_switch_attempt(ps[8], "spectator", "any")
        m.handle_round_countdown(2)
        ps[0].team = ps[1].team = "spectator"   # their team_switch only comes after the pass
        round_pass()
        self.assertEqual([p.team for p in ps[2:]].count("red"), 3)  # one is moved across
        self.assertEqual(ps[8].team, "spectator")

    def test_two_waiting_players_go_in_together_while_the_teams_are_even(self):
        m, ps = start([1000] * 2, [1000] * 2, [1000] * 2)
        for p in ps[4:]:
            m.ab_wait_add(p)
        m.handle_round_countdown(3)
        self.assertEqual({p.team for p in ps[4:]}, {"red", "blue"})

    def test_nobody_is_put_on_a_team_at_the_teamsize_limit(self):
        m, ps = start([1000] * 4, [1000] * 3, [1000])
        m.game.teamsize = "3"   # lowered mid-match
        m.ab_wait_add(ps[7])
        round_countdown(m, 2)
        self.assertEqual(ps[7].team, "spectator")
        self.assertEqual(len(m.teams()["red"]), 3)


class RoundActions(unittest.TestCase):
    def test_round_one_before_the_late_game_start_is_announced_and_done_once(self):
        m, ps = start([1000, 1000], [1000], phase="countdown")
        m.cv["qlx_mybalance_autobalance"] = "0"
        m.last_action = "slay"
        m.ab_teamjoin[ps[1].steam_id] = time.time()     # joined last
        m.game.state = "in_progress"
        m.handle_round_countdown(1)
        m.handle_game_start({})     # comes up to 0.25 s after round 1's countdown began
        round_pass()
        m.handle_round_start(1)
        drain()
        self.assertEqual(m.msgs, [f"^6Next round^7: slay {ps[1].name}^7."])
        self.assertEqual([e["round"] for e in m.ab_log["events"]], [1])

    def test_round_one_forecast_names_whom_the_pass_will_pick(self):
        m, ps = start([1400, 1000, 900, 700], [1300, 1000, 900])
        m.game_active = False       # round 1's countdown comes before game_start
        for i, p in enumerate(ps):
            m.ab_teamjoin[p.steam_id] = 1000 - i    # the 1400 joined last
        m.announce_round_actions(1, m.teams())
        self.assertEqual(m.msgs, [f"^6Next round^7: spec {ps[2].name}^7."])
        m.game_active = True
        self.assertIs(m.pick_last(m.teams()), ps[2])

    def test_a_named_player_who_gets_another_action_is_named_again(self):
        m, ps = start([1600, 1500, 1400], [1000, 900, 950])
        m.game.red_score, m.game.blue_score = 2, 1
        m.ab_dirty = object()
        m.handle_round_countdown(4)
        self.assertEqual(m.msgs, [f"^6Next round^7: swap {ps[0].name}^7/{ps[4].name}^7."])
        m.handle_player_disconnect(ps[1], "quit")     # during the countdown
        del m.people[ps[1].steam_id]
        drain()
        round_pass()
        self.assertEqual(m.msgs[1:], [f"^6Teams^7: {ps[4].name}^7 to spec.",
                                      f"^6Teams^7: swap {ps[0].name}^7/{ps[3].name}^7."])

    def test_nothing_is_announced_that_the_pass_will_not_do(self):
        # Auto-balance off and nothing scored: only a player seen joining can be picked.
        m, ps = start([1000, 1000, 1000, 1000, 1000], [1000, 1000])
        m.cv["qlx_mybalance_autobalance"] = "0"
        round_countdown(m, 2)
        self.assertEqual(m.msgs, [])
        m.ab_teamjoin[ps[0].steam_id] = time.time()
        round_countdown(m, 3)
        self.assertEqual(m.msgs, [f"^6Next round^7: spec {ps[0].name}^7."])
        self.assertEqual([p.team for p in ps], ["spectator"] + ["red"] * 4 + ["blue"] * 2)

    def test_spec_without_a_waiting_line_promises_no_spot(self):
        m, ps = start([1000, 1000], [1000])
        m.cv["qlx_mybalance_autobalance"] = "0"
        m.apply_team_action(ps[1], "spec", "spectator")
        self.assertEqual(ps[1].actions[-1], ("tell", "^7You were moved to spec to even the teams."))
        self.assertFalse(m.ab_waiting)

    def test_a_newcomer_on_the_smaller_team_sits_out_before_a_starter(self):
        m, (r1, r2, r3, b1, newcomer) = start([1300, 1200, 1100], [1250, 1200])
        m.game.red_score, m.game.blue_score = 3, 2
        m.ab_newcomers[newcomer.steam_id] = time.monotonic()
        round_countdown(m, 7)
        self.assertEqual(m.msgs, [f"^6Next round^7: spec {newcomer.name}^7, move {r2.name}^7 to blue."])
        teams = [p.team for p in (r1, r2, r3, b1, newcomer)]
        self.assertEqual(teams, ["red", "blue", "red", "blue", "spectator"])


class Swap(unittest.TestCase):
    def test_swap_uses_the_default_after_one_round_without_qlstats(self):
        m, ps = start([1600, 1500], [1000, 0])
        del m.ab_ratings[ps[3].steam_id, "ca"]
        m.lookup = Mock(side_effect=plugin.requests.RequestException("down"))
        m.ab_note_change()
        for moved in (False, True):
            round_countdown(m, 2)
            self.assertEqual(any(("put", "blue") in p.actions for p in ps), moved)

    def unrated(self):
        """2 vs 2 that needs a swap, but on ratings that qlstats is only now asked for."""
        m, ps = start([1550, 1450], [1400, 800])
        m.ab_ratings.clear()
        m.ab_note_change()
        return m, ps

    def test_valid_plan_swaps_once_and_clears_dirty_flag(self):
        m, ps = self.unrated()
        for round_number in (2, 3):
            round_countdown(m, round_number)    # qlstats has answered before the check
            self.assertEqual([p.team for p in ps], ["blue", "red", "red", "blue"])
        self.assertFalse(m.ab_dirty)
        self.assertEqual(len(m.ab_moved_midmatch), 2)

    def test_selected_swap_meets_minimum_gain(self):
        m, ps = start([1253, 1063], [1052, 1055])
        m.game.blue_score = 1
        m.ab_dirty = object()
        for p, score in zip(ps, (15, 4, 13, 4)):
            p.stats.score = score
        red, blue = m.ab_swap_plan(ps[:2], ps[2:])
        gap = m.ab_team_stats(plugin.line_up(ps), "ca")["avg_gap"]
        red.team, blue.team = "blue", "red"
        self.assertGreaterEqual(
            gap - m.ab_team_stats(plugin.line_up(ps), "ca")["avg_gap"], plugin.SWAP_MIN_GAIN
        )

    def test_rating_that_comes_after_the_check_counts_at_the_next_round(self):
        m, ps = self.unrated()
        m.handle_round_countdown(2)
        trigger(0)      # the check: qlstats has not answered yet
        self.assertEqual([p.team for p in ps], ["red", "red", "blue", "blue"])
        round_countdown(m, 3)
        self.assertEqual([p.team for p in ps], ["blue", "red", "red", "blue"])

    def test_autobalance_off_cancels_the_announced_swap(self):
        m, ps = start([1550, 1450], [1400, 800])
        m.ab_dirty = object()
        m.handle_round_countdown(2)
        self.assertIn("swap", m.msgs[0])
        m.cmd_autobalance(None, ["!autobalance", "off"], m)
        round_pass()
        self.assertEqual([p.team for p in ps], ["red", "red", "blue", "blue"])

    def newcomer_on_red(self):
        """3 vs 2. The newcomer is the one to sit out, and the 2 vs 2 left then needs a swap."""
        m, players = start([1400, 1200], [1100, 1000], [1300])
        players[4].team = "red"
        m.handle_team_switch(players[4], "spectator", "red")
        drain()
        return m, players

    def test_own_spec_is_no_new_roster_change(self):
        m, ps = self.newcomer_on_red()
        round_countdown(m, 2)
        m.handle_team_switch(ps[4], "red", "spectator")  # the late event of the pass's spec
        self.assertEqual([p.team for p in ps], ["blue", "red", "red", "blue", "spectator"])
        self.assertIsNone(m.ab_dirty)

    def test_late_event_of_the_one_who_sits_out_at_the_start_is_no_roster_change(self):
        m, _ps, out = MatchHistory.odd_countdown()
        m.game.state = "in_progress"    # the match begins before his team_switch comes
        m.handle_team_switch(out, "blue", "spectator")
        self.assertIsNone(m.ab_dirty)

    def test_late_event_of_a_leave_the_check_has_seen_is_no_new_roster_change(self):
        m, ps = start([1600, 1500, 1400, 1300], [1000, 900, 800])
        m.ab_note_change()
        ps[3].team = "spectator"    # he goes to spec just before the pass: his team_switch comes late
        round_countdown(m, 2)
        swapped = [p.team for p in ps]
        self.assertEqual(sorted(swapped[:3] + swapped[4:]), ["blue"] * 3 + ["red"] * 3)
        self.assertNotEqual(swapped[:3], ["red"] * 3)
        m.handle_team_switch(ps[3], "red", "spectator")
        self.assertIsNone(m.ab_dirty)
        round_countdown(m, 3)
        self.assertEqual([p.team for p in ps], swapped)

    def test_late_event_of_a_leave_the_check_has_seen_is_no_news_after_he_quit_either(self):
        m, ps = start([1600, 1500, 1400, 1300], [1000, 900, 800])
        m.ab_note_change()
        ps[3].team = "spectator"    # he goes to spec just before the pass
        round_countdown(m, 2)
        m.handle_player_disconnect(ps[3], "quit")   # and quits before his team_switch comes
        del m.people[ps[3].steam_id]
        m.handle_team_switch(None, "red", "spectator")
        self.assertIsNone(m.ab_dirty)

    def test_a_leave_whose_event_is_still_on_its_way_is_in_the_forecast(self):
        m, ps = start([1500, 1250, 800], [1400, 1150, 950])
        m.ab_checked = plugin.line_up(m.playing().values())     # the last swap check saw these teams
        ps[5].team = "spectator"    # he goes to spec just before the countdown: his team_switch comes late
        m.handle_round_countdown(2)
        forecast = [f"^6Next round^7: spec {ps[2].name}^7, swap {ps[0].name}^7/{ps[3].name}^7."]
        self.assertEqual(m.msgs, forecast)
        m.handle_team_switch(ps[5], "blue", "spectator")
        round_pass()
        self.assertEqual(m.msgs, forecast)      # the pass did what was announced and nothing else
        self.assertEqual([p.team for p in ps[:5]], ["blue", "red", "spectator", "red", "blue"])

    def test_a_leave_taken_for_an_expected_switch_gets_its_swap_check_a_round_later(self):
        m, ps = start([1500, 1250, 800], [1400, 1150, 950], [950])
        leaver, waiting = ps[5:]
        m.ab_waiting = [(waiting.steam_id, time.time())]
        m.handle_player_disconnect(leaver, "quit")
        del m.people[leaver.steam_id]
        drain()                     # the waiting player takes the free spot
        round_countdown(m, 2)       # the swap check sees the teams with him
        waiting.team = "spectator"  # back to spec before the team_switch of his join has come
        m.handle_team_switch(waiting, "spectator", "blue")
        m.handle_team_switch(waiting, "blue", "spectator")
        m.handle_round_start(2)
        drain()                     # 3 vs 2: red's 800 sits out
        m.handle_round_countdown(3)
        self.assertEqual(m.msgs[-1], f"^6Next round^7: swap {ps[0].name}^7/{ps[3].name}^7.")

    def test_old_ratings_still_announce_the_swap(self):
        m, _ps = self.newcomer_on_red()
        for key, (rating, games, _) in list(m.ab_ratings.items()):
            m.ab_ratings[key] = (rating, games, 0)     # looked up long ago
        m.msgs.clear()
        m.announce_round_actions(2, m.teams())
        self.assertIn("swap", m.msgs[0])

    def test_old_ratings_are_not_looked_up_again_during_the_match(self):
        m, ps = self.newcomer_on_red()
        for key, (rating, games, _) in list(m.ab_ratings.items()):
            m.ab_ratings[key] = (rating, games, 0)     # looked up long ago
        asked = []

        def down(ids, *args, **kwargs):
            asked.extend(ids)
            raise plugin.requests.RequestException("down")

        m.lookup = down
        m.ab_note_change()
        round_countdown(m, 2)
        self.assertEqual(asked, [])
        self.assertEqual([p.team for p in ps], ["blue", "red", "red", "blue", "spectator"])

    def test_swap_is_only_announced_once_it_no_longer_waits_for_a_rating(self):
        m, ps = start([1600, 1500], [1000, 0])
        del m.ab_ratings[ps[3].steam_id, "ca"]
        m.lookup = Mock(side_effect=plugin.requests.RequestException("down"))
        m.ab_note_change()
        for round_number, swaps in ((2, False), (3, True)):
            m.msgs.clear()
            round_countdown(m, round_number)
            self.assertEqual(any("swap" in line for line in m.msgs), swaps)
            self.assertEqual(any(("put", "blue") in p.actions for p in ps), swaps)

    def test_slay_announces_no_swap(self):
        m, players = self.newcomer_on_red()
        m.last_action = "slay"
        m.handle_round_countdown(2)
        self.assertEqual(m.msgs, [f"^6Next round^7: slay {players[4].name}^7."])


class RatingUpkeep(unittest.TestCase):
    @staticmethod
    def reload(m):
        """!reload mybalance: m is unloaded and a new instance is loaded on the same server."""
        m.handle_unload("mybalance")
        server = {k: getattr(m, k) for k in ("game", "people", "db", "cv", "msgs", "logger")}
        with patch.object(Base, "__init__", lambda self, *args: vars(self).update(server)):
            new = plugin.mybalance()
        new.lookup = m.lookup
        return new

    def test_a_reload_after_the_match_ended_does_not_treat_it_as_running(self):
        m, (_r, _b, joiner) = start([1000], [1000], [1000])
        m.game.blue_score = m.game.roundlimit   # the intermission: the state still reads in_progress
        m.handle_game_end(game_end(0, m.game.roundlimit))
        new = self.reload(m)
        self.assertFalse(new.match_running())
        self.assertIsNone(new.handle_team_switch_attempt(joiner, "spectator", "any"))   # joins freely
        new.game.state = "countdown"            # the next match, the score still the last one's
        self.assertTrue(self.reload(new).game_active)

    def test_slow_qlstats_does_not_hold_up_the_announced_swap(self):
        m, ps = start([1600, 1500], [1000, 0])
        del m.ab_ratings[ps[3].steam_id, "ca"]
        m.ab_note_change()      # qlstats is asked for the missing rating, and takes its time
        for round_number, team in ((2, "red"), (3, "blue")):
            m.handle_round_countdown(round_number)
            trigger(0)          # the uneven-teams pass, with the lookup still under way
            self.assertEqual(ps[0].team, team)

    def test_ratings_are_fetched_again_after_a_reload_or_a_rankings_switch(self):
        m, ps = start([1800, 1200], [1500, 1500])
        m = self.reload(m)
        drain()
        self.assertEqual(m.ab_rating(ps[0].steam_id, "ca"), 1800)
        ps[0].admin = True
        m.cmd_elo_type(ps[0], ["!elotype", "B"], m)
        drain()
        self.assertEqual(len(m.ab_ratings), 4)

    def test_reload_keeps_restricted_players_in_spec_and_their_kick(self):
        m, (p, saved) = start(spec=[1750, 1800], phase="warmup")
        for q in (p, saved):
            m.handle_player_connect(q)
        drain()
        m.cmd_nokick(None, ["!nokick", saved.name], m)
        trigger(4)  # p is muted while he waits for his kick
        m = self.reload(m)
        self.assertEqual(p.actions[-1], ("unmute",))
        self.assertEqual(m.handle_team_switch_attempt(p, "spectator", "red"), minqlx.RET_STOP_ALL)
        self.assertIsNone(m.handle_team_switch_attempt(saved, "spectator", "red"))
        # The kick timers of the old instance and of the new one.
        for task in [t for t in timers if t[0] in (4, 21)]:
            timers.remove(task)
            task[1]()
        self.assertEqual(p.actions[-1][0], "kick")
        self.assertFalse(any(a[0] in ("mute", "kick") for a in saved.actions))

    def test_client_id_of_an_empty_slot_is_an_unknown_player(self):
        m, (admin,) = start(spec=[1000])
        m.find_by_name_or_id = Mock(side_effect=minqlx.NonexistentPlayerError)
        result = m.cmd_setrating(admin, ["!setrating", "5", "1500"], m)
        self.assertEqual(result, minqlx.RET_STOP_ALL)
        self.assertEqual(admin.actions, [("tell", "Sorry, but no players matched your tokens: 5.")])

    def test_equally_rated_players_do_not_trade_places(self):
        m, ps = start([1200, 500], [500, 500], phase="countdown")
        m.ab_prev_match = {"red": 10, "blue": 9, "gametype": "ca", "teams": plugin.line_up(ps)}
        m.handle_game_countdown()
        drain()
        self.assertFalse([a for p in ps for a in p.actions if a[0] == "put"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
