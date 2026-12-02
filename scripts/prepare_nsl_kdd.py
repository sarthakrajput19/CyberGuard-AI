"""Turn the NSL-KDD files (KDDTrain+.txt, KDDTest+.txt) into a CyberGuard AI dataset.

NSL-KDD does not contain this project's five features exactly, so some columns
are mapped and one is approximated. Every choice is printed when the script runs,
so you can copy it into your report.

    port                <- the ``service`` name converted to its well-known port
                           number (http = 80, ssh = 22, ...). Services that have no
                           well-known port (private, other, ICMP types) are dropped
                           by default.
    connections         <- ``count``
    bytes_sent          <- ``src_bytes``
    bytes_received      <- ``dst_bytes``
    failed_connections  <- round(``count`` x ``serror_rate``). This is an
                           APPROXIMATION (connections that ended in a SYN error),
                           not a measured count of failed connections.
    label               <- 0 if the NSL-KDD label is "normal", otherwise 1.

NSL-KDD has roughly half attack records, but an Isolation Forest assumes that
anomalies are rare. By default the output is therefore re-sampled to 5 % attacks
(``--anomaly-share``). Say so in your report.

Usage::

    python scripts/prepare_nsl_kdd.py KDDTrain+.txt KDDTest+.txt
    python scripts/prepare_nsl_kdd.py KDDTrain+.txt --rows 20000 --anomaly-share 0.05
    python scripts/prepare_nsl_kdd.py KDDTrain+.txt --unmapped placeholder

Then point the API at the new file (Command Prompt)::

    set CYBERGUARD_DATASET_PATH=data\\nsl_kdd_prepared.csv
    uvicorn backend.main:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

#: The 41 NSL-KDD features, then the label, then (in the .txt files) a difficulty score.
KDD_COLUMNS = [
    "duration", "protocol_type", "service", "flag", "src_bytes", "dst_bytes", "land",
    "wrong_fragment", "urgent", "hot", "num_failed_logins", "logged_in", "num_compromised",
    "root_shell", "su_attempted", "num_root", "num_file_creations", "num_shells",
    "num_access_files", "num_outbound_cmds", "is_host_login", "is_guest_login", "count",
    "srv_count", "serror_rate", "srv_serror_rate", "rerror_rate", "srv_rerror_rate",
    "same_srv_rate", "diff_srv_rate", "srv_diff_host_rate", "dst_host_count",
    "dst_host_srv_count", "dst_host_same_srv_rate", "dst_host_diff_srv_rate",
    "dst_host_same_src_port_rate", "dst_host_srv_diff_host_rate", "dst_host_serror_rate",
    "dst_host_srv_serror_rate", "dst_host_rerror_rate", "dst_host_srv_rerror_rate",
]

#: Service name -> well-known port. Only services whose port is standard are listed.
#: Anything else (private, other, ICMP types such as ecr_i) has no port and is "unmapped".
SERVICE_PORTS: dict[str, int] = {
    "echo": 7, "discard": 9, "systat": 11, "daytime": 13, "netstat": 15, "ftp_data": 20,
    "ftp": 21, "ssh": 22, "telnet": 23, "smtp": 25, "time": 37, "name": 42, "whois": 43,
    "domain": 53, "domain_u": 53, "tftp_u": 69, "gopher": 70, "remote_job": 71, "rje": 77,
    "finger": 79, "ctf": 84, "http": 80, "supdup": 95, "hostnames": 101, "iso_tsap": 102,
    "csnet_ns": 105, "pop_2": 109, "pop_3": 110, "sunrpc": 111, "uucp_path": 117,
    "nntp": 119, "auth": 113, "ntp_u": 123, "netbios_ns": 137, "netbios_dgm": 138,
    "netbios_ssn": 139, "imap4": 143, "link": 245, "vmnet": 175, "bgp": 179, "irc": 194,
    "ldap": 389, "nnsp": 433, "http_443": 443, "efs": 520, "courier": 530, "uucp": 540,
    "klogin": 543, "kshell": 544, "exec": 512, "login": 513, "shell": 514, "printer": 515,
    "x11": 6000, "http_8001": 8001, "http_2784": 2784, "z39_50": 210,
}

NEEDED = ["service", "src_bytes", "dst_bytes", "count", "serror_rate"]
LABEL_NAMES = ("label", "class", "attack")
PLACEHOLDER_BASE = 60000


def read_nsl_kdd(path: Path) -> pd.DataFrame:
    """Read one NSL-KDD file, with or without a header row."""
    first = path.read_text(encoding="utf-8", errors="replace").splitlines()[0].lower()
    has_header = "duration" in first or "src_bytes" in first
    frame = pd.read_csv(path, header=0 if has_header else None, low_memory=False)
    if not has_header:
        width = frame.shape[1]
        if width == len(KDD_COLUMNS) + 2:
            frame.columns = KDD_COLUMNS + ["label", "difficulty"]
        elif width == len(KDD_COLUMNS) + 1:
            frame.columns = KDD_COLUMNS + ["label"]
        else:
            sys.exit(f"{path.name}: expected 42 or 43 columns without a header, found {width}.")
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    missing = [c for c in NEEDED if c not in frame.columns]
    if missing:
        sys.exit(f"{path.name}: missing column(s) {', '.join(missing)}. Found: {', '.join(frame.columns)}")
    label_col = next((c for c in LABEL_NAMES if c in frame.columns), None)
    if label_col is None:
        sys.exit(f"{path.name}: no label column (looked for {', '.join(LABEL_NAMES)}).")
    frame = frame.rename(columns={label_col: "label_raw"})
    return frame


def convert(frame: pd.DataFrame, unmapped: str) -> tuple[pd.DataFrame, dict[str, int]]:
    """Return the CyberGuard frame and a count of rows dropped, by reason."""
    dropped: dict[str, int] = {}
    work = frame.copy()
    for col in ("src_bytes", "dst_bytes", "count", "serror_rate"):
        work[col] = pd.to_numeric(work[col], errors="coerce")
    bad = work[["src_bytes", "dst_bytes", "count", "serror_rate"]].isna().any(axis=1)
    if bad.any():
        dropped["non-numeric values"] = int(bad.sum())
        work = work.loc[~bad]

    service = work["service"].astype(str).str.strip().str.lower()
    port = service.map({k.lower(): v for k, v in SERVICE_PORTS.items()})
    if unmapped == "placeholder":
        names = sorted(service[port.isna()].unique())
        codes = {name: PLACEHOLDER_BASE + i for i, name in enumerate(names)}
        port = port.fillna(service.map(codes))
    no_port = port.isna()
    if no_port.any():
        top = service[no_port].value_counts().head(5)
        dropped["service has no well-known port (" + ", ".join(f"{k}: {v}" for k, v in top.items()) + ")"] = int(no_port.sum())
        work, port = work.loc[~no_port], port.loc[~no_port]

    failed = (work["count"] * work["serror_rate"].clip(0, 1)).round()
    label = (work["label_raw"].astype(str).str.strip().str.lower() != "normal").astype(int)
    out = pd.DataFrame(
        {
            "port": port.astype(int),
            "connections": work["count"].round().astype(int),
            "bytes_sent": work["src_bytes"].round().astype("int64"),
            "bytes_received": work["dst_bytes"].round().astype("int64"),
            "failed_connections": failed.astype(int),
            "label": label,
        }
    ).reset_index(drop=True)
    return out, dropped


def resample(frame: pd.DataFrame, rows: int, share: float, seed: int) -> pd.DataFrame:
    """Pick ``rows`` records with about ``share`` of them labelled 1."""
    normal, attack = frame[frame["label"] == 0], frame[frame["label"] == 1]
    want_attack = int(round(rows * share))
    want_normal = rows - want_attack
    if len(normal) < want_normal:
        print(f"  note: only {len(normal):,} normal rows available, wanted {want_normal:,}.")
        want_normal = len(normal)
    if len(attack) < want_attack:
        print(f"  note: only {len(attack):,} attack rows available, wanted {want_attack:,}.")
        want_attack = len(attack)
    picked = pd.concat([normal.sample(want_normal, random_state=seed), attack.sample(want_attack, random_state=seed)])
    return picked.sample(frac=1.0, random_state=seed).reset_index(drop=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("inputs", nargs="+", type=Path, help="KDDTrain+.txt and optionally KDDTest+.txt")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "data" / "nsl_kdd_prepared.csv")
    parser.add_argument("--rows", type=int, default=10_000, help="rows in the output (default 10000)")
    parser.add_argument("--anomaly-share", type=float, default=0.05, help="share of label 1 in the output (default 0.05)")
    parser.add_argument("--unmapped", choices=("drop", "placeholder"), default="drop",
                        help="drop rows whose service has no well-known port (default), or give them a placeholder code (NOT a real port)")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if not 0.0 < args.anomaly_share < 0.5:
        parser.error("--anomaly-share must be between 0 and 0.5")
    if args.rows < 200:
        parser.error("--rows must be at least 200")

    frames = []
    for path in args.inputs:
        if not path.exists():
            sys.exit(f"File not found: {path}")
        frame = read_nsl_kdd(path)
        print(f"Read {path.name}: {len(frame):,} rows")
        frames.append(frame)
    raw = pd.concat(frames, ignore_index=True)

    converted, dropped = convert(raw, args.unmapped)
    print(f"\nAfter mapping: {len(converted):,} of {len(raw):,} rows kept")
    for reason, count in dropped.items():
        print(f"  dropped {count:,}: {reason}")
    print(f"  label 0 (normal): {(converted['label'] == 0).sum():,}   label 1 (attack): {(converted['label'] == 1).sum():,}")

    final = resample(converted, args.rows, args.anomaly_share, args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    final.to_csv(args.out, index=False)
    print(f"\nWrote {len(final):,} rows to {args.out}")
    print(f"  label 0: {(final['label'] == 0).sum():,}   label 1: {(final['label'] == 1).sum():,} "
          f"({(final['label'] == 1).mean():.1%} attacks)")
    if args.unmapped == "placeholder":
        print(f"  WARNING: ports >= {PLACEHOLDER_BASE} are placeholder codes for services without a port, not real ports.")
    print("\nFor your report: connections = count, failed_connections = round(count x serror_rate) is an approximation,")
    print("and the file was re-sampled to the attack share above. Next: set CYBERGUARD_DATASET_PATH to this file.")


if __name__ == "__main__":
    main()
