"""Run only against an isolated PayLink test database."""
import argparse
import asyncio
import json
import math
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import httpx
from app.auth import create_access_token
from app.wallet import top_up_wallet
from sqlalchemy import text

from app.database import engine


def unique_key():
    return uuid4().hex


def create_customer(balance="1000.00"):
    token = uuid4().hex[:12]

    with engine.begin() as connection:
        user_id = connection.execute(
            text("""
                INSERT INTO dbo.users (
                    phone, password_hash, full_name, role
                )
                OUTPUT INSERTED.id
                VALUES (
                    :phone, 'TEST_ONLY',
                    'Payment Test Customer', 'CUSTOMER'
                )
            """),
            {"phone": f"TEST-{token}"},
        ).scalar_one()

        connection.execute(
            text("""
                INSERT INTO dbo.wallets (
                    owner_user_id, wallet_type, account_code
                )
                VALUES (
                    :user_id, 'CUSTOMER', :account_code
                )
            """),
            {
                "user_id": user_id,
                "account_code": f"TEST-{token}",
            },
        )

    result = top_up_wallet(
        user_id,
        Decimal(balance),
        "CARD",
        unique_key(),
    )

    assert result["success"], result

    return user_id


def create_inquiry(
    user_id,
    biller_code="ELECTROCO",
    account="123456789",
    amount="300.00",
    fee="0.00",
    expired=False,
    status="OK",
):
    amount = Decimal(amount)
    fee = Decimal(fee)

    with engine.begin() as connection:
        service_id = connection.execute(
            text("""
                SELECT TOP 1 s.id
                FROM dbo.biller_services s
                JOIN dbo.billers b
                    ON b.id = s.biller_id
                WHERE b.code = :code
                  AND s.is_active = 1
                ORDER BY s.id
            """),
            {"code": biller_code},
        ).scalar_one()

        field_name = (
            "phone_number"
            if biller_code == "TOPUPNET"
            else "account_number"
        )

        created_offset = -30 if expired else 0
        expires_offset = -15 if expired else 15

        inquiry_id = connection.execute(
            text("""
                INSERT INTO dbo.bill_inquiries (
                    customer_id,
                    service_id,
                    input_values,
                    amount_due,
                    fee,
                    total,
                    status,
                    created_at,
                    expires_at
                )
                OUTPUT INSERTED.id
                VALUES (
                    :customer_id,
                    :service_id,
                    :input_values,
                    :amount,
                    :fee,
                    :total,
                    :status,
                    DATEADD(
                        MINUTE, :created_offset,
                        SYSUTCDATETIME()
                    ),
                    DATEADD(
                        MINUTE, :expires_offset,
                        SYSUTCDATETIME()
                    )
                )
            """),
            {
                "customer_id": user_id,
                "service_id": service_id,
                "input_values": json.dumps(
                    {field_name: account}
                ),
                "amount": amount,
                "fee": fee,
                "total": amount + fee,
                "status": status,
                "created_offset": created_offset,
                "expires_offset": expires_offset,
            },
        ).scalar_one()

    return inquiry_id


async def benchmark(jobs, rate, duration, concurrency):
    results = []
    queue = asyncio.Queue()
    limits = httpx.Limits(max_connections=concurrency,
                          max_keepalive_connections=concurrency)
    async with httpx.AsyncClient(base_url="http://api:8000", limits=limits,
                                 timeout=30) as client:
        health = await client.get("/health")
        health.raise_for_status()
        start = time.monotonic()

        async def worker():
            while True:
                job = await queue.get()
                if job is None:
                    return
                user, inquiry, token, key = job
                sent = time.monotonic()
                state = "ERROR"
                payment_id = None
                try:
                    response = await client.post(
                        "/api/payments",
                        headers={"Authorization": f"Bearer {token}"},
                        json={"inquiry_id": inquiry, "idempotency_key": key},
                    )
                    if response.status_code == 200:
                        data = response.json()
                        payment = data.get("payment") or {}
                        state = str(payment.get("state", "MISSING_STATE"))
                        payment_id = payment.get("id")
                        if not data.get("success") or data.get("duplicate"):
                            state = "UNSUCCESSFUL_OR_DUPLICATE"
                    else:
                        state = f"HTTP_{response.status_code}"
                except (httpx.HTTPError, ValueError) as exc:
                    state = type(exc).__name__
                ended = time.monotonic()
                results.append({"user": user, "inquiry": inquiry,
                                "payment_id": payment_id, "state": state,
                                "sent": sent-start, "finished": ended-start,
                                "latency_ms": (ended-sent)*1000})

        workers = [asyncio.create_task(worker()) for _ in range(concurrency)]
        for i, job in enumerate(jobs):
            await asyncio.sleep(max(0, start+i/rate-time.monotonic()))
            queue.put_nowait(job)
        for _ in workers:
            queue.put_nowait(None)
        await asyncio.gather(*workers)
        elapsed = time.monotonic()-start
    counts = Counter(r["state"] for r in results)
    completed = [r for r in results if r["state"] == "COMPLETED"]
    within = sum(r["finished"] <= duration for r in completed)
    buckets = [sum(i <= r["finished"] < i+1 for r in completed)
               for i in range(duration)]
    latencies = sorted(r["latency_ms"] for r in results)
    report = {"target_rps": rate, "duration_seconds": duration,
              "requests": len(jobs), "states": dict(counts),
              "elapsed_seconds": round(elapsed, 3),
              "completed_within_window": within,
              "completed_per_second_in_window": round(within/duration, 3),
              "completed_per_second_including_drain": round(len(completed)/elapsed, 3),
              "completed_by_second": buckets,
              "p95_http_latency_ms": round(latencies[math.ceil(.95*len(latencies))-1], 2),
              "unique_completed_payment_ids": len({r["payment_id"] for r in completed}),
              "target_met_in_window": within >= rate*duration}
    return report, results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rate", type=int, default=100)
    parser.add_argument("--duration", type=int, default=60)
    parser.add_argument("--concurrency", type=int, default=40)
    parser.add_argument("--output", default="/app/ci-artifacts/performance.json")
    parser.add_argument("--confirm-test-db", action="store_true", required=True)
    args = parser.parse_args()
    if min(args.rate, args.duration, args.concurrency) < 1:
        parser.error("Rate, duration and concurrency must be positive")
    total = args.rate*args.duration
    print(f"Preparing {total} independent test customers and inquiries", flush=True)
    jobs = []
    for i in range(total):
        user = create_customer()
        inquiry = create_inquiry(user, amount="100.00", fee="2.50")
        jobs.append((user, inquiry, create_access_token(user), unique_key()))
        if (i+1) % 100 == 0:
            print(f"Prepared {i+1}/{total}", flush=True)
    # Refresh tokens and expiry after preparation, outside the timed interval.
    jobs = [(u, q, create_access_token(u), k) for u, q, _, k in jobs]
    with engine.begin() as conn:
        for _, inquiry, _, _ in jobs:
            conn.execute(text("UPDATE dbo.bill_inquiries SET expires_at = DATEADD(MINUTE, 15, SYSUTCDATETIME()) WHERE id = :id"), {"id": inquiry})
    print("Starting timed HTTP benchmark", flush=True)
    report, results = asyncio.run(benchmark(jobs, args.rate, args.duration, args.concurrency))
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"summary": report, "requests": results}, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)
    if not report["target_met_in_window"]:
        print("TARGET NOT MET", flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
