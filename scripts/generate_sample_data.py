"""Generate a SYNTHETIC sample dataset so the project runs out of the box.

The values are random numbers drawn from simple distributions. They are not
real network measurements. Replace ``data/network_traffic.csv`` with your own
data (same five columns) for any real evaluation.

Usage::

    python scripts/generate_sample_data.py
    python scripts/generate_sample_data.py --rows 300 --out data/network_traffic.csv
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

COLUMNS = ["port", "connections", "bytes_sent", "bytes_received", "failed_connections"]
COMMON_PORTS = [80, 443, 53, 22, 8080, 3306, 3389, 25]
PORT_WEIGHTS = [0.24, 0.34, 0.14, 0.08, 0.08, 0.05, 0.04, 0.03]


def generate(rows: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    n_odd = max(2, rows // 25)  # a few deliberately unusual records
    n_normal = rows - n_odd

    normal = pd.DataFrame(
        {
            "port": rng.choice(COMMON_PORTS, size=n_normal, p=PORT_WEIGHTS),
            "connections": rng.integers(3, 61, size=n_normal),
            "bytes_sent": rng.lognormal(mean=9.5, sigma=0.6, size=n_normal).astype(int),
            "bytes_received": rng.lognormal(mean=10.2, sigma=0.7, size=n_normal).astype(int),
            "failed_connections": rng.poisson(0.8, size=n_normal),
        }
    )

    half = n_odd // 2
    scan_like = pd.DataFrame(  # many connections, many failures
        {
            "port": rng.integers(1024, 65535, size=half),
            "connections": rng.integers(150, 400, size=half),
            "bytes_sent": rng.integers(500, 5_000, size=half),
            "bytes_received": rng.integers(200, 3_000, size=half),
            "failed_connections": rng.integers(40, 150, size=half),
        }
    )
    bulk_like = pd.DataFrame(  # very large outbound volume
        {
            "port": rng.choice([443, 22, 8080], size=n_odd - half),
            "connections": rng.integers(5, 30, size=n_odd - half),
            "bytes_sent": rng.integers(50_000_000, 200_000_000, size=n_odd - half),
            "bytes_received": rng.integers(5_000, 50_000, size=n_odd - half),
            "failed_connections": rng.integers(0, 3, size=n_odd - half),
        }
    )

    frame = pd.concat([normal, scan_like, bulk_like], ignore_index=True)
    frame = frame.sample(frac=1.0, random_state=seed).reset_index(drop=True)
    return frame[COLUMNS].astype("int64")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rows", type=int, default=150)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "data" / "network_traffic.csv",
    )
    args = parser.parse_args()
    if args.rows < 20:
        parser.error("--rows must be at least 20")

    frame = generate(args.rows, args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(args.out, index=False)
    print(f"Wrote {len(frame)} synthetic rows to {args.out}")


if __name__ == "__main__":
    main()
