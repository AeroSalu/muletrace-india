"""Time how long one file takes to load and score at three sizes.

Run:  python -m muletrace.benchmark
The files are synthetic and are made with a tuning seed. Making the files is not part of the measured time.
"""
from __future__ import annotations

import time

from . import generator, ingest
from .service import Analysis

SIZES = (900, 4_500, 13_000)  # ordinary people in the file


def run(people: int) -> dict:
    data = generator.generate(101, n_people=people, n_rings=max(14, people * 14 // 900), n_lookalikes=max(9, people // 100))
    t0 = time.perf_counter()
    ds = ingest.build("benchmark", **data)
    t1 = time.perf_counter()
    a = Analysis("benchmark", ds)
    return dict(payments=len(ds.transactions), accounts=len(ds.accounts), load=t1 - t0, score=time.perf_counter() - t1, rings=len(a.rings))


def main():
    print(f"{'payments':>10} {'accounts':>10} {'load (s)':>10} {'score (s)':>10} {'rings':>7}")
    for people in SIZES:
        r = run(people)
        print(f"{r['payments']:>10,} {r['accounts']:>10,} {r['load']:>10.1f} {r['score']:>10.1f} {r['rings']:>7}")


if __name__ == "__main__":
    main()
