"""Small deterministic minqlx simulation for code review. No I/O to any services."""

import logging
import os
import sys
import time
from collections import UserDict, deque
from functools import wraps
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
from types import SimpleNamespace as Obj
from typing import ClassVar

work = TemporaryDirectory()
frames, timers, jobs = deque(), [], deque()


def defer(queue, delay=None):
    def decorate(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            def run():
                return fn(*args, **kwargs)

            queue.append(run if delay is None else (delay, run))

        return wrapper

    return decorate


def trigger(delay):
    task = next(x for x in timers if x[0] == delay)
    timers.remove(task)
    task[1]()


def drain():
    for _ in range(50):
        if not (frames or jobs):
            return
        (frames or jobs).popleft()()
    raise AssertionError("unbounded tasks")


class DB(UserDict[str, int]):
    def has_permission(self, p, level):
        return p.admin

    def delete(self, key):
        return int(self.pop(key, None) is not None)


class Base:
    _loaded_plugins: ClassVar[dict[str, object]] = {}

    def __init__(self, *args):
        self.game = Obj(
            type_short="ca",
            state="warmup",
            red_score=0,
            blue_score=0,
            teamsize="0",
            roundlimit=10,
            fraglimit=50,
            capturelimit=8,
        )
        self.people = {}
        self.db = DB()
        self.msgs = []
        self.cv = {
            "fs_homepath": work.name,
            "qlx_owner": 76561198899999999,
            "g_freezeRoundDelay": 800,
            "g_roundWarmupDelay": 800,
        }
        self.logger = logging.getLogger("lordbalance")
        Base._loaded_plugins = {"mybalance": self}

    def set_cvar_once(self, k, v):
        self.cv.setdefault(k, v)

    def set_cvar(self, k, v):
        self.cv[k] = v

    def get_cvar(self, k, t=str):
        v = self.cv.get(k, "")
        return bool(int(v)) if t is bool else t(v)

    def players(self):
        return list(self.people.values())

    def player(self, sid):
        return self.people.get(sid)

    def teams(self):
        return {
            t: [p for p in self.players() if p.team == t]
            for t in ("red", "blue", "spectator", "free")
        }

    def msg(self, txt):
        self.msgs.append(txt)

    reply = msg
    center_print = msg

    def add_hook(self, *args, **kwargs):
        pass

    add_command = add_hook


class FakeMinqlx(ModuleType):
    Plugin = Base
    PRI_HIGH, RET_USAGE, RET_STOP_ALL, RET_STOP = range(1, 5)
    RET_STOP_EVENT = 5
    CHAT_CHANNEL = Obj(reply=print)
    NonexistentPlayerError = type("NonexistentPlayerError", (Exception,), {})

    def __init__(self):
        super().__init__("minqlx")
        self.next_frame = defer(frames)
        self.thread = defer(jobs)
        self._mybalance_kept: dict[str, dict[int, float]] = {}

    @staticmethod
    def delay(seconds: float):
        return defer(timers, seconds)

    @staticmethod
    def console_command(_command: str) -> None:
        pass

    @staticmethod
    def get_configstring(_index: int) -> str:
        return ""   # no vote under way

    @staticmethod
    def force_vote(_pass_it: bool) -> bool:
        return False


minqlx = FakeMinqlx()


class Player:
    def __init__(self, sid, team):
        self.steam_id = sid
        self.clean_name = self.name = str(sid)
        self.team = team
        self.admin = False
        self.actions = []
        self.stats = Obj(score=0)
        self.health = 100

    def put(self, t):
        self.actions.append(("put", t))
        self.team = t

    def tell(self, m):
        self.actions.append(("tell", m))

    center_print = tell

    def mute(self):
        self.actions.append(("mute",))

    def unmute(self):
        self.actions.append(("unmute",))

    def kick(self, r):
        self.actions.append(("kick", r))

    def position(self, **kwargs):
        return (0, 0, 0)

    def velocity(self, **kwargs):
        pass


def load(file):
    from importlib.util import module_from_spec, spec_from_file_location

    spec = spec_from_file_location("plugins." + Path(file).stem, file)
    if spec is None or spec.loader is None:
        raise ImportError(f"No Python loader for {file}")
    m = module_from_spec(spec)
    from unittest.mock import patch

    modules = {
        "minqlx": minqlx,
        "requests": Obj(RequestException=OSError),
        "plugins": ModuleType("plugins"),
        "plugins.iouonegirl": Obj(iouonegirlPlugin=Base),
    }
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(m)
    return m


plugin = load(os.environ.get("LORDBALANCE", "mybalance.py"))


def start(red=(), blue=(), spec=(), gt="ca", phase="in_progress"):
    frames.clear()
    timers.clear()
    jobs.clear()
    minqlx._mybalance_kept.clear()
    m = plugin.mybalance()
    timers.clear()
    jobs.clear()
    m.game.type_short = gt
    m.game.state = phase
    m.game_active = m.ab_started = phase == "in_progress"
    people = []
    ratings = {}
    for team, group in [("red", red), ("blue", blue), ("spectator", spec)]:
        for rating in group:
            sid = 76561198100000000 + len(people)
            p = Player(sid, team)
            people.append(p)
            m.people[sid] = p
            ratings[sid] = (rating, 100)
            m.ab_ratings[sid, gt] = (rating, 100, time.time())
    m.lookup = lambda ids, *a, **kw: {i: ratings[i] for i in ids}
    return m, people
