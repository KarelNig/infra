"""
InfraGuard dual-server traffic generator.

Server 1 (id=1, local-pc):         real hardware metrics via psutil
Server 2 (id=2, prod-web-cluster): smart simulation with CPU spike logic

    python scripts/traffic_generator.py
"""
import asyncio
import random
from datetime import datetime, timezone

import httpx
import psutil

URL = "http://127.0.0.1:8000/metrics/"


def _bar(v: float, w: int = 10) -> str:
    f = round(v / 100 * w)
    return "[" + "#" * f + "." * (w - f) + "]"


async def generate_local(client: httpx.AsyncClient) -> None:
    """Server 1: real psutil metrics, sent every 1-2 s."""
    print("  [local-pc] generator started — real psutil metrics")
    while True:
        cpu = psutil.cpu_percent(interval=None)
        mem = psutil.virtual_memory().percent
        payload = {
            "server_id":    1,
            "cpu_usage":    round(cpu, 1),
            "memory_usage": round(mem, 1),
            "timestamp":    datetime.now(tz=timezone.utc).isoformat(),
        }
        try:
            resp = await client.post(URL, json=payload, timeout=5)
            ts = payload["timestamp"][11:19]
            print(
                f"[{ts}] local-pc          "
                f" CPU {cpu:5.1f}% {_bar(cpu)}"
                f"  MEM {mem:5.1f}% {_bar(mem)}"
                f"  HTTP {resp.status_code}"
            )
        except Exception as exc:
            print(f"  [!] local-pc: {exc}")
        await asyncio.sleep(random.uniform(1.0, 2.0))


async def generate_simulated(client: httpx.AsyncClient) -> None:
    """Server 2: baseline 20-40 % CPU, 10 % chance of spike to 85-98 %."""
    print("  [prod-web-cluster] generator started — smart simulation with spikes")

    sim_cpu = 30.0
    sim_mem = 55.0
    spike_remaining = 0

    while True:
        # ── Spike state machine ──────────────────────────────────────────
        if spike_remaining > 0:
            target_cpu = random.uniform(85, 98)
            spike_remaining -= 1
            spike_tag = "  ⚡ SPIKE"
        elif random.random() < 0.10:
            spike_remaining = random.randint(3, 8)
            target_cpu = random.uniform(85, 98)
            spike_tag = "  ⚡ SPIKE START"
        else:
            target_cpu = random.uniform(20, 40)
            spike_tag = ""

        # Fast rise, slow fall — mimics real CPU behaviour
        alpha = 0.80 if target_cpu > sim_cpu else 0.25
        sim_cpu = sim_cpu * (1 - alpha) + target_cpu * alpha

        target_mem = random.uniform(45, 65) + (8 if spike_remaining > 0 else 0)
        sim_mem = sim_mem * 0.55 + target_mem * 0.45

        cpu = round(min(sim_cpu, 100.0), 1)
        mem = round(min(sim_mem, 100.0), 1)

        payload = {
            "server_id":    2,
            "cpu_usage":    cpu,
            "memory_usage": mem,
            "timestamp":    datetime.now(tz=timezone.utc).isoformat(),
        }
        try:
            resp = await client.post(URL, json=payload, timeout=5)
            ts = payload["timestamp"][11:19]
            print(
                f"[{ts}] prod-web-cluster "
                f" CPU {cpu:5.1f}% {_bar(cpu)}"
                f"  MEM {mem:5.1f}% {_bar(mem)}"
                f"  HTTP {resp.status_code}{spike_tag}"
            )
        except Exception as exc:
            print(f"  [!] prod-web-cluster: {exc}")

        await asyncio.sleep(random.uniform(1.0, 2.0))


async def main() -> None:
    print("InfraGuard dual-server traffic generator — press Ctrl+C to stop\n")
    # Prime psutil; first call always returns 0.0
    psutil.cpu_percent(interval=None)
    await asyncio.sleep(0.3)

    async with httpx.AsyncClient() as client:
        await asyncio.gather(
            generate_local(client),
            generate_simulated(client),
        )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nStopped.")
