"""단일 워커용 화면 계측. 고정된 화면·기능 코드만 보관하며 업무 DB에 쓰지 않는다."""
from __future__ import annotations

import logging
import math
import os
import secrets
from collections import OrderedDict, defaultdict, deque
from dataclasses import dataclass
from threading import Lock
from time import monotonic

from . import nav

LOG = logging.getLogger(__name__)
ENABLED = os.getenv("LCOMFINE_PROFILING", "1") != "0"
PILOT = ("WO-010", "MAT-020", "QC-020", "SHP-020", "RPT-070")
SCREENS = {s.screen_id: s for s in nav.SCREENS}
PATHS = {s.path: s.screen_id for s in nav.SCREENS}
LIMIT = 50000


@dataclass(frozen=True, slots=True)
class Event:
    at: float
    screen: str
    kind: str
    ms: int
    error: str = ""
    function: str = ""
    device: str = ""


class Monitor:
    def __init__(self):
        self.events = deque(maxlen=LIMIT)
        self.tickets = OrderedDict()
        self.lock = Lock()
        self.started = monotonic()

    def _expire(self, now):
        while self.events and self.events[0].at < now - 86400:
            self.events.popleft()
        while self.tickets and next(iter(self.tickets.values()))[0] < now - 120:
            self.tickets.popitem(last=False)

    def ticket(self, screen):
        token = secrets.token_urlsafe(18)
        with self.lock:
            now = monotonic()
            self._expire(now)
            if len(self.tickets) >= 4096:
                self.tickets.popitem(last=False)
            self.tickets[token] = (now, screen)
        return token

    def ready(self, token, ms, device):
        if not 0 <= ms <= 120000 or device not in ("좁은 화면", "일반 화면"):
            return
        with self.lock:
            now = monotonic()
            self._expire(now)
            row = self.tickets.pop(token, None)
            if row:
                self.events.append(Event(now, row[1], "ready", ms, device=device))

    def record(self, request, start, status):
        if not ENABLED:
            return
        try:
            state = request.state
            sid = getattr(state, "metric_screen", PATHS.get(request.url.path))
            if sid not in SCREENS or request.method not in ("GET", "POST"):
                return
            if request.method == "POST":
                if not getattr(state, "metric_function", None):
                    return
                kind = "save"
            elif request.headers.get("x-requested-with") == "progress-refresh":
                kind = "refresh"
            else:
                kind = "get"
            status = getattr(state, "metric_status", status)
            error = ("서버" if status >= 500 else "인증·권한" if status in (401, 403) else
                     "입력·업무" if status >= 400 else "")
            with self.lock:
                now = monotonic()
                self._expire(now)
                self.events.append(Event(now, sid, kind, round((now-start)*1000), error,
                                         getattr(state, "metric_function", "")))
        except Exception:
            LOG.warning("화면 계측 건너뜀")

    def report(self, hours, pilot):
        with self.lock:
            now = monotonic()
            self._expire(now)
            events = list(self.events)
        grouped = defaultdict(list)
        for event in events:
            if event.at >= now - hours * 3600:
                grouped[event.screen].append(event)
        rows = []
        for sid in PILOT if pilot else SCREENS:
            values = grouped[sid]
            gets = [e for e in values if e.kind == "get" and not e.error]
            ready = [e for e in values if e.kind == "ready"]
            saves = [e for e in values if e.kind == "save"]
            errors = [e for e in values if e.error]
            alarms = []
            # 직전에 끝난 연속 두 구간만 평가한다.
            for kind, label in (("get", "응답 지연"), ("save", "저장 실패")):
                if all(_alert([e for e in values if e.kind == kind and
                               now-(i+1)*900 <= e.at < now-i*900], kind) for i in (0, 1)):
                    alarms.append(label)
            rows.append(dict(screen=SCREENS[sid], views=len(ready), gets=len(gets),
                             auto=sum(e.kind == "refresh" for e in values),
                             p95=percentile(gets, .95), p75=percentile(ready, .75),
                             narrow=percentile([e for e in ready if e.device=="좁은 화면"],.75),
                             saves=len(saves), failed=sum(bool(e.error) for e in saves),
                             errors=len(errors), alarms=alarms,
                             causes=sorted({(e.function or "조회", e.error) for e in errors})))
        return dict(rows=rows, minutes=int((now-self.started)/60), capped=len(events)==LIMIT,
                    hours=hours, pilot=pilot, enabled=ENABLED)


def percentile(events, p):
    if not events:
        return None
    return sorted(e.ms for e in events)[math.ceil(len(events)*p)-1]


def _alert(events, kind):
    if kind == "save":
        return len(events) >= 30 and sum(bool(e.error) for e in events) / len(events) > .05
    ok = [e for e in events if not e.error]
    return len(ok) >= 30 and percentile(ok, .95) > 2000


monitor = Monitor()
