"""SIE client reliability: cold starts, rate limits, timeouts, explicit failure and the warm-up command.

Everything here uses fake transports or a local fake server. No request reaches SIE and no credits are spent.
"""
import io
import json
import socket
import threading
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError

import pytest

from regression_replay import cli
from regression_replay.investigate.discovery import SieRequiredError, _require
from regression_replay.investigate.sie import SieBudget, SieCall, SieService
from regression_replay.models import digest
from regression_replay.policy import Approval, AuditLog, Policy
from regression_replay.ranking import (
    SIE_MAX_RPS, SIE_TIMEOUT_S, RankingError, SieClient, SieUnavailable, client_from_args,
)

KEY = "sk-test-not-a-real-key-123456"
OK = {"scores": [{"item_id": "a", "score": 0.9}], "usage": {"credits_charged": 3}}


class Clock:
    """Time moves only when the client sleeps, so waits are exact."""

    def __init__(self):
        self.now, self.sleeps = 1000.0, []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(round(seconds, 6))
        self.now += seconds


def headers(**values):
    m = Message()
    for k, v in values.items():
        m[k.replace("_", "-")] = str(v)
    return m


class Response:
    def __init__(self, body, hdrs=None):
        self.body, self.headers = json.dumps(body).encode(), hdrs or headers()

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def http_error(status, body=None, **hdrs):
    return HTTPError("https://sie.invalid/v1/score/m", status, "error", headers(**hdrs), io.BytesIO(json.dumps(body or {}).encode()))


class Script:
    """A fake urlopen that plays back responses and exceptions in order and records each request."""

    def __init__(self, *steps):
        self.steps, self.requests = list(steps), []

    def __call__(self, request, timeout):
        self.requests.append((request, timeout))
        step = self.steps.pop(0)
        if isinstance(step, BaseException):
            raise step
        return step


def client(script, clock, states=None, **kw):
    return SieClient(api_key=KEY, base_url="https://sie.invalid", opener=script, sleep=clock.sleep, clock=clock,
                     on_state=(lambda s, d: states.append(s)) if states is not None else None, **kw)


def test_cold_start_waits_out_provisioning_and_loading_then_reports_ready():
    clock, states = Clock(), []
    script = Script(http_error(503, {"error": {"code": "PROVISIONING"}}, Retry_After=60, X_SIE_Error_Code="PROVISIONING"),
                    http_error(503, {"detail": {"code": "MODEL_LOADING"}}, Retry_After=2),
                    Response(OK))
    c = client(script, clock, states)
    payload, _ = c.post("/v1/score/m", {"q": 1})
    assert payload == OK and states == ["provisioning", "loading", "ready"]
    assert [s for s in clock.sleeps if s >= 1] == [60, 2]
    assert len(c.attempts) == 3 and all(t == SIE_TIMEOUT_S for _, t in script.requests)
    assert c.client_usage()["attempts"] == 3 and c.client_usage()["waited_s"] >= 62


def test_rate_limit_429_is_retried_after_retry_after_and_non_integer_waits_five_seconds():
    clock, states = Clock(), []
    script = Script(http_error(429, Retry_After=1, X_SIE_Error_Code="RATE_LIMIT"),
                    http_error(503, Retry_After="soon", X_SIE_Error_Code="MODEL_LOADING"), Response(OK))
    client(script, clock, states).post("/v1/score/m", {})
    assert states == ["rate_limited", "loading", "ready"] and [s for s in clock.sleeps if s >= 1] == [1, 5]


@pytest.mark.parametrize("error, reason", [
    (http_error(502, {"detail": {"code": "MODEL_LOAD_FAILED"}}, Retry_After=30, X_SIE_Error_Code="MODEL_LOAD_FAILED"),
     "model_load_failed"),
])
def test_model_load_failure_is_unavailable_and_never_retried(error, reason):
    clock, states = Clock(), []
    script = Script(error, Response(OK))
    with pytest.raises(SieUnavailable) as exc:
        client(script, clock, states).post("/v1/score/m", {})
    assert exc.value.reason == reason and exc.value.state == "unavailable" and len(script.requests) == 1
    assert states == ["unavailable"]


@pytest.mark.parametrize("error", [http_error(503, X_SIE_Error_Code="PROVISIONING"),  # no Retry-After
                                   http_error(400), http_error(401), http_error(500)])
def test_only_429_and_503_with_retry_after_are_retried(error):
    clock = Clock()
    script = Script(error, Response(OK))
    with pytest.raises(RankingError):
        client(script, clock).post("/v1/score/m", {})
    assert len(script.requests) == 1 and not [s for s in clock.sleeps if s >= 1]


def test_wait_limit_stops_before_starting_an_attempt_that_would_pass_it():
    clock, states = Clock(), []
    script = Script(*[http_error(503, Retry_After=60, X_SIE_Error_Code="PROVISIONING") for _ in range(5)])
    with pytest.raises(SieUnavailable) as exc:
        client(script, clock, states, max_wait_s=100).post("/v1/score/m", {})
    assert exc.value.reason == "wait_limit" and len(script.requests) == 2
    assert [s for s in clock.sleeps if s >= 1] == [60] and states[-1] == "unavailable"


@pytest.mark.parametrize("error", [TimeoutError("read timed out"), socket.timeout("timed out"),
                                   URLError(socket.timeout("timed out"))])
def test_timeouts_fail_explicitly_without_retrying(error):
    clock, states = Clock(), []
    script = Script(error, Response(OK))
    with pytest.raises(SieUnavailable) as exc:
        client(script, clock, states).post("/v1/score/m", {})
    assert exc.value.reason == "timeout" and "150 s" in str(exc.value) and len(script.requests) == 1


def test_requests_start_at_most_four_per_second_and_follow_a_lower_server_limit():
    clock = Clock()
    script = Script(*[Response(OK) for _ in range(5)], *[Response(OK, headers(X_SIE_RateLimit_RPS="2")) for _ in range(3)],
                    *[Response(OK, headers(X_SIE_RateLimit_RPS="50")) for _ in range(3)])
    c = client(script, clock)
    starts = []
    for _ in range(11):
        c.post("/v1/score/m", {})
        starts.append(c._last_start)
    gaps = [round(b - a, 6) for a, b in zip(starts, starts[1:], strict=False)]
    assert all(g >= 1 / SIE_MAX_RPS for g in gaps)          # never faster than 4 per second
    assert gaps[5:8] == [0.5, 0.5, 0.5]                      # the server said 2 per second
    assert c.effective_rps == SIE_MAX_RPS and c.server_rps == 50  # a higher server limit does not raise ours


def test_credentials_never_appear_in_errors_attempts_or_returned_headers():
    clock = Clock()
    script = Script(http_error(503, Retry_After=1, X_SIE_Error_Code="PROVISIONING"),
                    Response(OK, headers(X_SIE_Request_Id="r-1", X_Api_Key_Hint="sk-test")), http_error(500))
    c = client(script, clock)
    _, hdrs = c.post("/v1/score/m", {})
    assert "X-Api-Key-Hint" not in hdrs and KEY not in json.dumps(c.attempts)
    with pytest.raises(RankingError) as exc:
        c.post("/v1/score/m", {})
    assert KEY not in str(exc.value)
    assert script.requests[0][0].get_header("Authorization") == "Bearer " + KEY  # only ever sent in this header


class Args:
    def __init__(self, **kw):
        self.sie_timeout, self.sie_rps, self.sie_max_wait = kw.get("t", 150), kw.get("r", 4), kw.get("w", 900)


def test_cli_refuses_timeouts_below_150_s_and_rates_above_four_per_second():
    with pytest.raises(ValueError, match="at least 150"):
        client_from_args(Args(t=60))
    with pytest.raises(ValueError, match="at most 4"):
        client_from_args(Args(r=5))
    c = client_from_args(Args(t=200, r=2))
    assert c.timeout_s == 200 and c.max_rps == 2


# ---------------------------------------------------------------- warm-up command against a local fake SIE


class FakeSie(BaseHTTPRequestHandler):
    plan: list = []
    seen: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeSie.seen.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        status, hdrs, payload = FakeSie.plan.pop(0)
        self.send_response(status)
        for k, v in hdrs.items():
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode())


@pytest.fixture
def fake_sie(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeSie)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("SIE_BASE_URL", f"http://127.0.0.1:{server.server_address[1]}")
    monkeypatch.setenv("SIE_API_KEY", KEY)
    FakeSie.seen = []
    yield FakeSie
    server.shutdown()


def test_warmup_dry_run_sends_nothing(fake_sie, tmp_path, capsys):
    fake_sie.plan = []
    assert cli.main(["sie-warmup", "--ledger", str(tmp_path / "w.jsonl")]) == 0
    assert fake_sie.seen == [] and not (tmp_path / "w.jsonl").exists()
    assert "Dry run: nothing was sent" in capsys.readouterr().out


def test_warmup_waits_for_provisioning_and_logs_cost_to_its_own_ledger(fake_sie, tmp_path, capsys):
    fake_sie.plan = [(503, {"Retry-After": "0", "X-SIE-Error-Code": "PROVISIONING"}, {"error": {"code": "PROVISIONING"}}),
                     (200, {"X-SIE-Request-Id": "req-9", "X-SIE-RateLimit-RPS": "4"},
                      {"scores": [{"item_id": "warmup", "score": 0.5}], "usage": {"credits_charged": 2, "input_tokens": 9}})]
    ledger = tmp_path / "warm.jsonl"
    assert cli.main(["sie-warmup", "--spend", "--ledger", str(ledger)]) == 0
    out = capsys.readouterr().out
    assert "SIE provisioning" in out and "SIE ready" in out and KEY not in out
    row = json.loads(ledger.read_text(encoding="utf-8"))
    assert row["purpose"] == "warm-up" and row["status"] == "ready" and row["attempts"] == 2 and row["credits"] == 2.0
    assert len(fake_sie.seen) == 2 and fake_sie.seen[0]["path"] == "/v1/score/Qwen/Qwen3-Reranker-4B"
    assert KEY not in ledger.read_text(encoding="utf-8")


def test_warmup_reports_unavailable_when_the_model_cannot_load(fake_sie, tmp_path, capsys):
    fake_sie.plan = [(502, {"X-SIE-Error-Code": "MODEL_LOAD_FAILED"}, {"detail": {"code": "MODEL_LOAD_FAILED"}})]
    ledger = tmp_path / "warm.jsonl"
    assert cli.main(["sie-warmup", "--spend", "--ledger", str(ledger)]) == 3
    assert json.loads(ledger.read_text(encoding="utf-8"))["status"] == "unavailable" and "unavailable" in capsys.readouterr().out


def test_warmup_refuses_a_short_timeout(fake_sie, tmp_path):
    assert cli.main(["sie-warmup", "--spend", "--sie-timeout", "30", "--ledger", str(tmp_path / "w")]) == 2
    assert fake_sie.seen == []


# ---------------------------------------------------------------- V2: explicit failure, attempts recorded


def call(status):
    return SieCall(call_id="sie-001", stage="discovery.rerank", capability="rerank", model="m", endpoint="/v1/score/m",
                   mode="live", status=status, request_digest="d", input_items=1, input_chars=1, error="boom")


def test_v2_discovery_stops_instead_of_switching_to_bm25():
    live = SieService("live", None)
    live.calls.append(call("error"))
    with pytest.raises(SieRequiredError, match="Nothing was switched to BM25"):
        _require(live, live.calls[0], "discovery.rerank")
    allowed = SieService("live", None, allow_fallback=True)
    allowed.calls.append(call("error"))
    _require(allowed, allowed.calls[0], "discovery.rerank")          # labelled fallback only when asked for
    _require(SieService("off", None), None, "discovery.rerank")      # SIE switched off on purpose
    ok = SieService("recorded", None)
    ok.calls.append(call("ok"))
    _require(ok, ok.calls[0], "discovery.rerank")


def test_v2_calls_record_attempts_and_waiting(tmp_path):
    clock = Clock()
    script = Script(http_error(503, Retry_After=3, X_SIE_Error_Code="MODEL_LOADING"), Response(OK))
    c = client(script, clock)
    b = SieBudget(max_calls=5, max_input_chars=10_000, max_estimated_credits=100, models=["m"], stages=["discovery"])
    policy = Policy(AuditLog(tmp_path / "a.jsonl", "x"),
                    [Approval(scope_digest=digest(b.scope()), plan_run_id="s", approved_by="h", approved_at="t", channel="c")])
    s = SieService("live", tmp_path / "rec", c, policy, b, ledger=tmp_path / "ledger.jsonl")
    payload, rec = s._request("discovery.rerank", "rerank", "m", "/v1/score/m", {"q": 1}, items=1, chars=1, purpose="p")
    assert payload == OK and rec.status == "ok" and rec.attempts == 2 and rec.waited_s >= 3
    assert len((tmp_path / "ledger.jsonl").read_text(encoding="utf-8").splitlines()) == 1  # one logical request, one ledger row
