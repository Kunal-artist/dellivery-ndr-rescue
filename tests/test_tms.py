import json
import logging
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from app.simulator import Simulator
from app.tms import Tms, TmsError


URL = "https://unit.invalid"
NDR = {"awb": "AWB701", "ndr_id": "N1", "reason_code": "CUSTOMER_NOT_REACHABLE"}
SLOT = {"date": "2026-12-22", "slot": "morning"}


class Clock:
    now = 0.0

    def sleep(self, seconds):
        self.now += seconds


def client(handler, clock=None, **options):
    clock = clock or Clock()
    return Tms(
        URL,
        transport=httpx.MockTransport(handler),
        clock=lambda: clock.now,
        sleep=clock.sleep,
        **options,
    )


def test_scan_dedup_and_budget():
    clock = Clock()
    calls = []

    def handle(request):
        calls.append(clock.now)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "3"})
        if len(calls) == 2:
            return httpx.Response(500)
        assert request.url.params["status"] == "open" and request.url.params["per_page"] == "50"
        page = int(request.url.params["page"])
        start = (page - 1) * 50
        rows = [
            dict(NDR, awb=f"AWB{i}", ndr_id=str(i)) for i in range(max(0, start - 1), start + 50)
        ]
        return httpx.Response(
            200, json={"data": rows, "next_page": page + 1 if page < 40 else None}
        )

    tms = client(handle, clock)
    ids = [r["ndr_id"] for rows, _ in tms.pages("k") for r in rows]
    assert len(ids) == len(set(ids)) == 2000
    assert len(calls) == 42 and calls[1] >= 3
    assert all(calls[i] - calls[i - 30] >= 60 for i in range(30, len(calls)))


def test_quota_persists_per_key(tmp_path):
    clock = Clock()
    path = tmp_path / "quota.db"

    def handler(_):
        return httpx.Response(200, json={"data": [NDR]})

    first = client(handler, clock, quota_path=path)
    for _ in range(30):
        first.lookup("secret1", NDR["awb"])
    first.close()
    second = client(handler, clock, quota_path=path)
    second.lookup("secret2", NDR["awb"])
    assert clock.now == 0
    second.lookup("secret1", NDR["awb"])
    assert clock.now >= 60
    second.close()
    assert b"secret1" not in path.read_bytes()


def test_lost_response_retry_and_replay():
    sim = Simulator([NDR])
    sim.drop_next = True
    tms = Tms(URL, transport=sim.transport, sleep=lambda _: None)
    attempts = []
    args = ("tenant", NDR["awb"], "reattempt", SLOT, "unique")
    receipt = tms.apply(*args, on_attempt=attempts.append)
    assert attempts == [1, 2] and receipt["status"] == "applied"
    with ThreadPoolExecutor(4) as workers:
        assert all(
            result == receipt for result in workers.map(lambda _: tms.apply(*args), range(4))
        )
    assert len(sim.effects) == 1
    with pytest.raises(TmsError) as conflict:
        tms.apply("tenant", NDR["awb"], "reattempt", dict(SLOT, slot="evening"), "unique")
    assert conflict.value.status == 409 and conflict.value.ambiguous
    tms.apply("other", *args[1:])
    assert len(sim.effects) == 2


@pytest.mark.parametrize(
    "status,count,ambiguous", [(403, 1, False), (422, 1, False), (503, 4, True), (429, 4, False)]
)
def test_error_policy(status, count, ambiguous, caplog):
    caplog.set_level(logging.DEBUG)
    requests = []

    def handler(req):
        requests.append(req)
        return httpx.Response(status, json={"error": "private-address"})

    with pytest.raises(TmsError) as failure:
        client(handler).apply("secret-token", NDR["awb"], "reattempt", SLOT, "unique")
    assert len(requests) == count
    assert failure.value.status == status and failure.value.ambiguous is ambiguous
    assert failure.value.retryable is (count == 4)
    assert {r.headers["Idempotency-Key"] for r in requests} == {"unique"}
    assert all(json.loads(r.content) == dict(SLOT, note="Customer confirmed") for r in requests)
    for canary in ("private-address", "secret-token", "AWB701"):
        assert canary not in caplog.text + str(failure.value)


def test_read_contracts_and_cycles():
    sim = Simulator([NDR])
    tms = Tms(URL, transport=sim.transport)
    assert tms.lookup("k", "AWB701") == NDR
    assert list(tms.pages("k")) == [([NDR], None)]
    assert tms.serviceable("k", "560001")
    assert not tms.serviceable("k", "999999")
    assert not tms.serviceable("k", "56000")
    with pytest.raises(TmsError):
        tms.lookup("k", "missing")
    cycling = client(lambda _: httpx.Response(200, json={"data": [NDR], "next_page": 1}))
    with pytest.raises(TmsError):
        list(cycling.pages("k"))
    malformed = client(lambda _: httpx.Response(200, json={"serviceable": "false"}))
    with pytest.raises(TmsError):
        malformed.serviceable("k", "560001")
    with pytest.raises(TmsError):
        malformed.apply("k", "AWB701", "prepaid", {}, "unique")


def test_ambiguous_write_not_overturned_by_later_rejection():
    attempts = iter([503, 422])
    tms = client(lambda _: httpx.Response(next(attempts)))
    with pytest.raises(TmsError) as error:
        tms.apply("k", "AWB701", "prepaid", {}, "unique")
    assert error.value.ambiguous and not error.value.retryable


def test_oversized_retry_after_defers_without_blocking_worker():
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(429, headers={"Retry-After": "7200"})

    clock = Clock()
    tms = client(handler, clock)
    for _ in range(2):
        with pytest.raises(TmsError) as unavailable:
            tms.lookup("key", NDR["awb"])
        assert unavailable.value.status == 429 and unavailable.value.retryable
    assert len(calls) == 1 and clock.now < 1


def test_request_boundaries():
    calls = []

    def redirect(request):
        calls.append(request)
        return httpx.Response(307, headers={"Location": "https://second.invalid"})

    tms = client(redirect)
    with pytest.raises(TmsError):
        tms.lookup("token", "../another")
    with pytest.raises(TmsError):
        tms.apply("token", "AWB701", "opt_out", {}, "")
    assert not calls
    with pytest.raises(TmsError):
        tms.lookup("token", "AWB701")
    assert len(calls) == 1 and calls[0].url.host == "unit.invalid"


def test_credentials_are_isolated_across_lookups():
    seen = []

    def handler(request):
        assert request.url.path == "/v1/ndr" and request.url.params["awb"] == "AWB701"
        seen.append((request.headers["Authorization"], request.headers.get("Cookie")))
        return httpx.Response(
            200, json={"data": [NDR]}, headers={"Set-Cookie": "session=first; Path=/"}
        )

    tms = client(handler)
    for key in ("first", "second"):
        tms.lookup(key, "AWB701")
    assert seen == [("Bearer first", None), ("Bearer second", None)]


def test_mismatched_receipt_never_accepted():
    tms = client(
        lambda _: httpx.Response(
            200,
            json=dict(
                awb="AWB701", status="REATTEMPT_SCHEDULED", next_attempt=dict(SLOT, slot="evening")
            ),
        )
    )
    with pytest.raises(TmsError) as exc:
        tms.apply("tenant", "AWB701", "reattempt", SLOT, "operation")
    assert exc.value.ambiguous
