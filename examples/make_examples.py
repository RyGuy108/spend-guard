"""Write the example daily ad stats and edit log (deterministic)."""

import csv
import datetime as dt
import os

HERE = os.path.dirname(os.path.abspath(__file__))
TODAY = dt.date(2026, 12, 13)

# ad set: channel, daily budget, conversions per day for days 14..1 ago
SETS = {
    "meta-lookalike": ("Meta", 40, [4, 5, 4, 5, 4, 4, 5, 4, 5, 4, 5, 4, 4, 5]),
    "meta-broad": ("Meta", 30, [2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2]),
    "google-brand": ("Google", 20, [2, 3, 2, 2, 3, 2, 2, 2, 3, 2, 2, 2, 2, 2]),
    "google-generic": ("Google", 30, [1, 1, 0, 1, 1, 1, 0, 1, 1, 1, 0, 1, 1, 1]),
    "tiktok-test": ("TikTok", 10, [0] * 14),
    "youtube-shorts": ("YouTube", 25, [3, 3, 3, 3, 3, 3, 3, 1, 0, 1, 0, 1, 0, 1]),
}


def main() -> None:
    rows = []
    for name, (channel, budget, convs) in SETS.items():
        for i, conv in enumerate(convs):
            day = TODAY - dt.timedelta(days=14 - i)
            rows.append({"date": day.isoformat(), "channel": channel, "ad_set": name,
                         "spend": budget, "conversions": conv, "budget": budget})
    with open(os.path.join(HERE, "daily.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    edits = [{"ad_set": "google-brand", "date": (TODAY - dt.timedelta(days=3)).isoformat(),
              "kind": "budget"},
             {"ad_set": "tiktok-test", "date": (TODAY - dt.timedelta(days=8)).isoformat(),
              "kind": "launch"}]
    with open(os.path.join(HERE, "edits.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["ad_set", "date", "kind"])
        w.writeheader()
        w.writerows(edits)


if __name__ == "__main__":
    main()
