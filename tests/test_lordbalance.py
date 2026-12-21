"""Run from the project root with python3 -B -m unittest discover -s tests."""

import json
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tests.fakeql import (
    Base,
    Player,
    drain,
    frames,
    jobs,
    minqlx,
    plugin,
    start,
    timers,
    trigger,
)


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
        m.cmd_max_elo(None, ["!elomax", "1700"], m)
        self.assertIsNone(m.evaluate_elo_games(p, 1650, 100))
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

    def test_disconnect_during_announcement_does_not_skip_balancing(self):
        m, _players = start([1000, 1100], [900])
        m.run_in_frame = lambda what, fn, *args: fn(*args)
        with patch.object(m, "pick_last", side_effect=minqlx.NonexistentPlayerError):
            m.handle_round_countdown(1)
        self.assertEqual(m.msgs, ["^6Next round^7: spec one player."])
        drain()
        self.assertEqual(len(m.teams()["red"]), 1)

    def test_missing_score_during_announcement_is_rechecked_before_moving(self):
        m, _players = start([1000], [900, 1100])
        m.run_in_frame = lambda what, fn, *args: fn(*args)
        m.game.red_score = None
        with self.assertLogs(m.logger, level="WARNING"):
            m.handle_round_countdown(1)
        self.assertEqual(m.msgs, ["^6Next round^7: spec one player."])
        m.game.red_score = 0
        drain()
        self.assertEqual(len(m.teams()["blue"]), 1)

    def test_missing_game_during_map_change(self):
        m, _players = start([1100], [900])
        m.ab_balanced = plugin.line_up(m.players())
        m.game = None
        self.assertFalse(m.ab_enabled())
        self.assertFalse(m.ab_wait_active())
        self.assertIsNone(m.ab_trailing())

    def test_match_log_keeps_player_without_stats(self):
        m, (p,) = start([1000])
        p.stats = None
        record = m.ab_match_record({}, m.teams(), "ca", 1, 0, False)
        (row,) = record["players"]
        self.assertEqual(row["sid"], str(p.steam_id))
        self.assertNotIn("score", row)


class MatchHistory(unittest.TestCase):
    def test_fallback_scores_are_numeric_when_choosing_the_next_teams(self):
        for gt, red, blue, mode in (
            ("ca", 10, 7, "keep"),
            ("ca", 10, 6, "random"),
            ("ca", 10, 5, "mix"),
            ("ctf", 6, 4, "keep"),
            ("tdm", 75, 25, "mix"),
        ):
            with self.subTest(gt=gt, red=red, blue=blue):
                m, players = start([1000], [1000], gt=gt)
                m.cv["qlx_mybalance_log"] = "0"
                m.game.red_score, m.game.blue_score = str(red), str(blue)
                m.handle_game_end({"TSCORE0": None, "TSCORE1": "invalid"})
                sids = [p.steam_id for p in players]
                self.assertEqual(m.ab_start_mode(sids, gt)[0], mode)

    def test_missing_scores_do_not_replace_the_last_valid_result(self):
        m, _players = start([1000], [1000])
        m.cv["qlx_mybalance_log"] = "0"
        m.ab_match_ended({"TSCORE0": "10", "TSCORE1": "7"})
        previous = m.ab_prev_match
        self.assertIsNotNone(previous)
        m.game.red_score = None
        with self.assertLogs(m.logger, level="WARNING"):
            m.ab_match_ended({})
        self.assertIs(m.ab_prev_match, previous)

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
        m.handle_game_end({"TSCORE0": "10", "TSCORE1": "8"})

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


class Commands(unittest.TestCase):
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


class UnevenCountdown(unittest.TestCase):
    def test_missing_position_keeps_the_balance_timer(self):
        for gt in ("ctf", "tdm"):
            with self.subTest(gt=gt):
                m, (_, joiner, _) = start([1000, 1100], [1000], gt=gt)
                m.cv["qlx_mybalance_uneven_time"] = "2"
                m.run_in_frame = lambda what, fn, *args: fn(*args)
                with patch.object(joiner, "position", return_value=None) as position:
                    m.handle_team_switch(joiner, "spectator", "red")
                    drain()
                    position.assert_called_once_with()
                    self.assertEqual(joiner.team, "red")
                    trigger(2)
                    drain()
                self.assertEqual(joiner.team, "spectator")
                self.assertIsNone(m.uneven_job)

    def test_team_change_cancels_the_timer_even_without_a_position(self):
        m, (_, joiner, _) = start([1000, 1100], [1000], gt="tdm")
        m.cv["qlx_mybalance_uneven_time"] = "2"
        with patch.object(joiner, "position", return_value=None):
            m.start_uneven_check(joiner, "red")
        joiner.team = "spectator"
        m.handle_team_switch(joiner, "red", "spectator")
        trigger(2)
        self.assertFalse(jobs)
        self.assertIsNone(m.uneven_job)

    def test_valid_position_is_held_until_the_timer_expires(self):
        m, (_, joiner, _) = start([1000, 1100], [1000], gt="ctf")
        m.cv["qlx_mybalance_uneven_time"] = "1"
        with patch.object(joiner, "position", return_value=(12, -3, 0)) as position:
            m.start_uneven_check(joiner, "red")
            for tick in range(10):
                self.assertEqual(position.call_count, tick + 2)
                position.assert_called_with(x=12, y=-3, z=0)
                self.assertFalse(jobs)
                trigger(0.1)
        self.assertEqual(len(jobs), 1)
        self.assertIsNone(m.uneven_job)


class Teams(unittest.TestCase):
    def test_intervening_swap_preserves_original_players_when_one_newcomer_leaves(self):
        # The best rating-only swap would group both newcomers on blue.
        m, players = start([1400, 1000], [1300, 1100], [1100, 1500])
        m.run_in_frame = lambda what, fn, *args: fn(*args)
        for p in players[4:]:
            m.handle_team_switch_attempt(p, "spectator", "any")
            drain()
        for p in players[4:]:
            m.handle_team_switch(p, "spectator", p.team)
        drain()
        m.handle_round_countdown(2)
        drain()
        m.handle_round_start(2)
        drain()
        self.assertNotEqual(players[4].team, players[5].team)
        m.handle_player_disconnect(players[5], "quit")
        del m.people[players[5].steam_id]
        drain()
        m.handle_round_countdown(3)
        drain()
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
                    m.run_in_frame = lambda what, fn, *args: fn(*args)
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
                    m.handle_round_countdown(m.ab_round + 1)
                    drain()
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
        m.handle_game_end({"TSCORE0": 10, "TSCORE1": 9})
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

    def test_local_rating_change_rechecks_warmup_teams(self):
        m, (p, q, _r, _s) = start([1600, 900], [1500, 1000], phase="warmup")
        m.cmd_autobalance(None, ["!autobalance", "now"], m)
        drain()
        m.cmd_setrating(None, ["!setrating", str(q.steam_id), "1550"], m)
        m.game.state = "countdown"
        m.handle_game_countdown()
        drain()
        self.assertNotEqual(p.team, q.team)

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
        self.assertEqual(m.ab_rating(p.steam_id, "ca"), 900)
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
        m.handle_round_end({"ROUND": 4})
        m.handle_round_countdown(5)
        self.assertEqual(m.odd_action(), "ignore")
        m.handle_round_start(5)
        self.assertEqual(m.odd_action(), "ignore")
        m.handle_round_end({"ROUND": 5})
        self.assertEqual(m.odd_action(), "spec")

    def test_prevent_cannot_leak_into_next_match(self):
        m, _ps = start([950, 950], [900], gt="ctf")
        m.cmd_prevent_last(None, ["!prevent"], m)
        m.handle_game_end({"TSCORE0": 1, "TSCORE1": 0})
        m.handle_map("test2", "ctf")
        m.handle_game_start({})
        self.assertEqual(m.odd_action(), "spec")

    def test_slay_once_per_round(self):
        m, _ps = start([1300, 1400], [900])
        m.game.blue_score = 1
        m.last_action = "slay"
        m.run_in_frame = lambda what, fn, *args: fn(*args)
        m.handle_round_countdown(5)
        drain()
        m.handle_round_start(5)
        drain()
        self.assertEqual(len([e for e in m.ab_log["events"] if e["type"] == "plugin_slay"]), 1)

    def test_late_joiners_restart_warmup_reminders(self):
        m, (a, b) = start(spec=[900, 1100], phase="warmup")
        m.cv["qlx_mybalance_warmup_seconds"] = "0"
        m.handle_new_game()
        trigger(3)
        drain()
        self.assertFalse(m.msgs)
        for p, team in [(a, "red"), (b, "blue")]:
            p.team = team
            m.handle_team_switch(p, "spectator", team)
        trigger(1)
        self.assertIn("ready", m.msgs[0])
        m.msgs.clear()
        m.handle_game_start({})
        trigger(60)
        self.assertFalse(m.msgs)


class Swap(unittest.TestCase):
    def simulate(self, event):
        if event == "roster":
            m, ps = start([1100, 1500], [1200, 1400])
        else:
            m, ps = start([1550, 1450], [1400, 800])
        m.ab_dirty = object()
        m.ab_ratings.clear()
        waiting, release = threading.Event(), threading.Event()
        lookup = m.lookup

        def slow(*args, **kwargs):
            waiting.set()
            if not release.wait(5):
                raise TimeoutError
            return lookup(*args, **kwargs)

        m.lookup = slow
        m.handle_round_countdown(2)

        pool = ThreadPoolExecutor(max_workers=1)
        self.addCleanup(pool.shutdown)
        worker = pool.submit(jobs.popleft())
        try:
            self.assertTrue(waiting.wait(2))
            if event == "roster":
                m.handle_player_disconnect(ps[2], "quit")
                del m.people[ps[2].steam_id]
                other = Player(76561198900000009, "blue")
                m.people[other.steam_id] = other
                m.ab_ratings[other.steam_id, "ca"] = (900, 100, time.time())
                m.handle_team_switch(other, "spectator", "blue")
            if event == "late":
                m.handle_round_start(2)
                if jobs:
                    jobs.popleft()()  # run the direct pass while ratings are pending
        finally:
            release.set()
        deadline = time.monotonic() + 1
        while not worker.done() and not frames and time.monotonic() < deadline:
            time.sleep(0.002)
        if event == "off":
            m.cmd_autobalance(None, ["!autobalance", "off"], m)
        if event == "timeout":
            worker.result(timeout=3)
        drain()
        worker.result(timeout=3)
        return m, ps

    def test_valid_plan_swaps_once_and_clears_dirty_flag(self):
        m, ps = self.simulate("on_time")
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

    def test_round_start_invalidates_slow_plan(self):
        _m, ps = self.simulate("late")
        self.assertEqual([p.team for p in ps], ["red", "red", "blue", "blue"])

    def test_autobalance_off_cancels_pending_swap(self):
        _m, ps = self.simulate("off")
        self.assertEqual([p.team for p in ps], ["red", "red", "blue", "blue"])

    def test_stale_plan_cannot_mark_new_teams_as_checked(self):
        m, _ps = self.simulate("roster")
        self.assertTrue(m.ab_dirty)

    @patch.object(plugin, "FRAME_TIMEOUT", 0.1)
    def test_expired_frame_does_not_move_players(self):
        m, ps = self.simulate("timeout")
        self.assertEqual([p.team for p in ps], ["red", "red", "blue", "blue"])
        self.assertTrue(m.ab_dirty)


if __name__ == "__main__":
    unittest.main(verbosity=2)
