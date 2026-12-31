"""Rebuild the small synthetic release investigation. No customer data is used."""

import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path

HEADER = ("event_id", "account_id", "at", "event", "version", "channel")
# version, channel, prior free usage, accounts, payers, failed uses, refunds
CELLS = (
    ("v1", "direct", True, 40, 20, 1, 1),
    ("v1", "partner", True, 30, 12, 1, 0),
    ("v1", "direct", False, 20, 4, 1, 0),
    ("v1", "partner", False, 10, 1, 1, 0),
    ("v2", "direct", True, 20, 11, 2, 1),
    ("v2", "partner", True, 10, 5, 1, 0),
    ("v2", "direct", False, 40, 10, 7, 1),
    ("v2", "partner", False, 30, 6, 4, 1),
)


def generate() -> list[tuple[str, ...]]:
    rows = []
    origin = datetime(2026, 5, 1, 8, tzinfo=timezone.utc)

    def add(account: int, at: datetime, event: str, version="", channel=""):
        rows.append(
            (
                f"E{len(rows) + 1:04}",
                f"A{account:03}",
                at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                event,
                version,
                channel,
            )
        )

    index = 0
    for version, channel, prior, size, paid, failed, refunded in CELLS:
        for i in range(size):
            index += 1
            start = origin + timedelta(days=(index - 1) % 14, minutes=i)
            if prior:
                add(index, start - timedelta(days=4), "free_use")
            add(index, start, "trial", version, channel)
            add(
                index,
                start + timedelta(minutes=5),
                "failed_use" if i < failed else "use",
            )
            add(index, start + timedelta(days=1), "use")
            if i < paid:
                add(index, start + timedelta(days=2), "purchase")
            if i < refunded:
                add(index, start + timedelta(days=3), "refund")

    # A retry must not move an account between arms. An immature trial, an
    # event after the snapshot and a repeated delivery should not inflate totals.
    add(1, origin + timedelta(days=1), "trial", "v2", "direct")
    add(index + 1, origin + timedelta(days=28), "trial", "v2", "partner")
    add(index + 1, origin + timedelta(days=31), "purchase")
    rows.append(rows[0])
    return rows


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "examples" / "trials.csv"
    with path.open("w", encoding="utf-8", newline="") as output:
        csv.writer(output, lineterminator="\n").writerows([HEADER, *generate()])
