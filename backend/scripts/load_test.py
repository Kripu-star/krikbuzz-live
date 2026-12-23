"""Checks a running site the way the judges do: many fans, every ball, within 1 second.

    uv run python scripts/load_test.py https://your-site [--clients 50] [--seconds 40]

A tenth of the fans drop their connection part-way, stay away for a few balls, and
come back with their last seq.

Delay is (time received - time saved), both on the server's clock. This computer's
clock can't be trusted (under WSL it was seen running 8% slow), so we compare it with
the server's before and after the run and correct for the difference.
"""

import argparse
import asyncio
import json
import time
import urllib.request
from collections import Counter
from datetime import datetime

from websockets.asyncio.client import connect

now = time.perf_counter  # steady: never jumps, though it may run fast or slow


def compare_clocks(site: str) -> tuple[float, float]:
    """(our time, server time) at the same moment, from the quickest of several requests."""
    samples = []
    for _ in range(8):
        start = now()
        with urllib.request.urlopen(f"{site}/api/health", timeout=10) as response:
            end = now()
            server = int(response.headers["X-Server-Time"]) / 1000
        samples.append((end - start, (start + end) / 2, server))
    return min(samples)[1:]


class Client:
    def __init__(self, url: str, drops: bool):
        self.url, self.drops = url, drops
        self.seqs: list[int] = []
        self.arrivals: list[tuple[float, float, float]] = []  # (connected, received, saved)
        self.server = "?"

    async def watch(self, until: float) -> None:
        since = self.seqs[-1] if self.seqs else 0
        async with connect(f"{self.url}&since={since}", open_timeout=15) as ws:
            self.server = ws.response.headers.get("X-Served-By", "?")
            connected = now()
            while (left := until - now()) > 0:
                try:
                    message = json.loads(await asyncio.wait_for(ws.recv(), left))
                except TimeoutError:
                    return
                if message["type"] == "ball":
                    self.seqs.append(message["seq"])
                    self.arrivals.append((connected, now(), datetime.fromisoformat(message["at"]).timestamp()))

    async def run(self, seconds: float) -> None:
        end = now() + seconds
        if self.drops:
            await self.watch(now() + seconds / 3)
            await asyncio.sleep(seconds / 4)
        await self.watch(end)


async def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument("site")
    args.add_argument("--clients", type=int, default=50)
    args.add_argument("--seconds", type=float, default=40)
    a = args.parse_args()

    site = a.site.rstrip("/")
    url = site.replace("http", "ws", 1) + "/ws?matchId=demo"
    clients = [Client(url, drops=i % 10 == 0) for i in range(a.clients)]

    our_start, server_start = compare_clocks(site)
    await asyncio.gather(*(c.run(a.seconds) for c in clients))
    our_end, server_end = compare_clocks(site)
    speed = (server_end - server_start) / (our_end - our_start)

    def on_server_clock(ours: float) -> float:
        return server_start + (ours - our_start) * speed

    # Balls saved before a client connected were replays, so their age is not a delay.
    delays = sorted(
        on_server_clock(received) - saved
        for c in clients for connected, received, saved in c.arrivals if saved > on_server_clock(connected)
    )
    broken = [c for c in clients if not c.seqs or c.seqs != list(range(c.seqs[0], c.seqs[-1] + 1))]
    newest = max(c.seqs[-1] for c in clients if c.seqs)
    behind = [c for c in clients if c.seqs and c.seqs[-1] < newest - 1]  # the last ball may be mid-flight

    print(f"clients        {len(clients)}, of which {sum(c.drops for c in clients)} dropped and came back")
    print(f"API copies     {dict(Counter(c.server for c in clients))}")
    print(f"balls          up to seq {newest}, {len(delays)} live deliveries timed")
    print(f"missing/repeat {len(broken)} clients, behind at the end: {len(behind)}")
    print(f"delay ms       median {delays[len(delays) // 2] * 1000:.0f}, slowest {delays[-1] * 1000:.0f}, fastest {delays[0] * 1000:.0f}")
    print(f"clock          ours ran at {1 / speed:.1%} of the server's speed (corrected)")
    ok = not broken and not behind and delays[-1] < 1
    print("PASS" if ok else "FAIL")
    raise SystemExit(not ok)


asyncio.run(main())
