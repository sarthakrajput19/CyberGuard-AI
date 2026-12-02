"""Getting a dataset from a website, and matching its columns to the model's five features.

Pure Python plus ``requests``: no Streamlit here, so every rule can be unit tested.

Safety rules for the download (the dashboard runs on your computer, so it must not become a way to
reach things the website should not reach):

* only ``http`` and ``https`` addresses, with no user name or password in them,
* addresses that point at this computer or a private network are refused (unless
  ``CYBERGUARD_ALLOW_PRIVATE_URLS=1``), and so is every redirect that leads there,
* at most 5 redirects, a time limit, and a size limit that is checked while downloading,
* an HTML page is refused with a hint, instead of being read as data.
"""

from __future__ import annotations

import csv
import gzip
import io
import ipaddress
import os
import re
import socket
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from urllib.parse import unquote, urljoin, urlparse, urlunparse

import pandas as pd
import requests

from backend.config import FEATURE_COLUMNS

MAX_DOWNLOAD_BYTES = 25 * 1024 * 1024
MAX_ROWS = 100_000
MAX_REDIRECTS = 5
TIMEOUT = (5, 25)  # connect, read (seconds)
USER_AGENT = "CyberGuard-AI dataset loader"
LABEL_FIELD = "label"
NO_COLUMN = "(none)"


class FetchError(Exception):
    """A problem the user can understand and fix. The message is shown as it is."""


# ---------------------------------------------------------------------------
# Web addresses
# ---------------------------------------------------------------------------

_GITHUB_BLOB = re.compile(r"^/(?P<owner>[^/]+)/(?P<repo>[^/]+)/blob/(?P<rest>.+)$")
_HF_BLOB = re.compile(r"^/datasets/(?P<owner>[^/]+)/(?P<repo>[^/]+)/blob/(?P<rest>.+)$")


def private_allowed() -> bool:
    return os.environ.get("CYBERGUARD_ALLOW_PRIVATE_URLS", "").strip() == "1"


def normalize_url(raw: str) -> str:
    """Clean up what the user pasted and turn "page" links of GitHub and Hugging Face into download links."""
    text = (raw or "").strip().strip("<>\"'")
    if not text:
        raise FetchError("Paste a web address first, for example https://example.com/data/traffic.csv")
    if "://" not in text:
        if re.match(r"^[\w.-]+\.[a-zA-Z]{2,}(/|$)", text):
            text = "https://" + text
        else:
            raise FetchError("That does not look like a web address. It should start with https://")
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https"):
        raise FetchError("Only http and https addresses are supported (not files on your disk or ftp).")
    if not parsed.hostname:
        raise FetchError("The web address has no website name in it.")
    if parsed.username or parsed.password:
        raise FetchError("Web addresses with a user name or password in them are not accepted.")
    host = parsed.hostname.lower()
    if host in ("github.com", "www.github.com"):
        match = _GITHUB_BLOB.match(parsed.path)
        if match:
            path = f"/{match['owner']}/{match['repo']}/{match['rest']}"
            return urlunparse(("https", "raw.githubusercontent.com", path, "", "", ""))
    if host in ("huggingface.co", "www.huggingface.co"):
        match = _HF_BLOB.match(parsed.path)
        if match:
            path = f"/datasets/{match['owner']}/{match['repo']}/resolve/{match['rest']}"
            return urlunparse(("https", "huggingface.co", path, "", parsed.query, ""))
    return urlunparse(parsed._replace(fragment=""))


def _blocked_address(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    return bool(ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified)


def check_target(url: str, allow_private: bool = False, resolver: Callable = socket.getaddrinfo) -> None:
    """Refuse addresses on this computer or a private network, looking at what the name really points to."""
    if allow_private:
        return
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".lan")):
        raise FetchError("That address points at this computer or a private network, so it is blocked.")
    try:
        infos = resolver(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except (socket.gaierror, OSError, UnicodeError) as exc:
        raise FetchError(f"Could not find the website '{host}'. Check the spelling and your internet connection.") from exc
    if not infos:
        raise FetchError(f"Could not find the website '{host}'.")
    for info in infos:
        if _blocked_address(str(info[4][0])):
            raise FetchError("That address points at this computer or a private network, so it is blocked.")


# ---------------------------------------------------------------------------
# Downloading
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WebFile:
    url: str  # the address that was typed, cleaned up
    final_url: str  # after redirects
    name: str
    content: bytes
    content_type: str


def file_name_from(url: str) -> str:
    parsed = urlparse(url)
    last = unquote(parsed.path.rstrip("/").rsplit("/", 1)[-1]) if parsed.path.strip("/") else ""
    name = re.sub(r"[^\w.\- ]+", "_", last).strip(" ._") or "dataset.csv"
    return f"{parsed.hostname}/{name}"[:90]


def _looks_like_html(content: bytes, content_type: str) -> bool:
    head = content[:512].lstrip().lower()
    return "html" in content_type.lower() or head.startswith((b"<!doctype html", b"<html", b"<head", b"<body"))


def _read_limited(response, max_bytes: int) -> bytes:
    declared = response.headers.get("Content-Length")
    if declared and declared.isdigit() and int(declared) > max_bytes:
        raise FetchError(f"The file is {int(declared) / 1024 / 1024:,.0f} MB, which is more than the {max_bytes // 1024 // 1024} MB limit.")
    chunks, size = [], 0
    for chunk in response.iter_content(chunk_size=64 * 1024):
        size += len(chunk)
        if size > max_bytes:
            raise FetchError(f"The file is larger than the {max_bytes // 1024 // 1024} MB limit, so the download was stopped.")
        chunks.append(chunk)
    return b"".join(chunks)


def _gunzip(content: bytes, max_bytes: int) -> bytes:
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(content)) as handle:
            data = handle.read(max_bytes + 1)
    except (OSError, EOFError) as exc:
        raise FetchError("The file looks compressed (gzip) but could not be unpacked.") from exc
    if len(data) > max_bytes:
        raise FetchError(f"Unpacked, the file is larger than the {max_bytes // 1024 // 1024} MB limit.")
    return data


def fetch(
    raw_url: str,
    *,
    allow_private: bool | None = None,
    max_bytes: int = MAX_DOWNLOAD_BYTES,
    get: Callable = requests.get,
    resolver: Callable = socket.getaddrinfo,
) -> WebFile:
    """Download one file from a web address. Raises ``FetchError`` with a message fit to show the user."""
    allowed = private_allowed() if allow_private is None else allow_private
    url = normalize_url(raw_url)
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        check_target(current, allowed, resolver)
        try:
            response = get(current, stream=True, allow_redirects=False, timeout=TIMEOUT, headers={"User-Agent": USER_AGENT, "Accept": "text/csv,text/plain,*/*"})
        except requests.exceptions.SSLError as exc:
            raise FetchError("The website's security certificate could not be verified, so nothing was downloaded.") from exc
        except requests.exceptions.Timeout as exc:
            raise FetchError("The website took too long to answer.") from exc
        except requests.exceptions.RequestException as exc:
            raise FetchError(f"Could not download the file ({type(exc).__name__}). Check the address and your internet connection.") from exc
        try:
            if response.status_code in (301, 302, 303, 307, 308):
                location = response.headers.get("Location")
                if not location:
                    raise FetchError("The website redirected without saying where to.")
                current = normalize_url(urljoin(current, location))
                continue
            if response.status_code in (401, 403):
                raise FetchError(f"The website refused access (HTTP {response.status_code}). The file may need a login, which is not supported.")
            if response.status_code == 404:
                raise FetchError("The website answered 'not found' (HTTP 404). Check the address.")
            if response.status_code >= 400:
                raise FetchError(f"The website answered with an error (HTTP {response.status_code}).")
            content_type = str(response.headers.get("Content-Type", ""))
            content = _read_limited(response, max_bytes)
        finally:
            response.close()
        if content[:2] == b"\x1f\x8b":
            content = _gunzip(content, max_bytes)
        if _looks_like_html(content, content_type):
            raise FetchError("That address returns a web page, not a data file. Open the file's 'Raw' or 'Download' link and paste that address.")
        if not content.strip():
            raise FetchError("The file is empty.")
        return WebFile(url, current, file_name_from(current), content, content_type)
    raise FetchError(f"The website redirected more than {MAX_REDIRECTS} times.")


# ---------------------------------------------------------------------------
# Reading the table
# ---------------------------------------------------------------------------


def read_table(content: bytes, max_rows: int = MAX_ROWS, columns: Sequence[str] | None = None) -> tuple[pd.DataFrame, bool]:
    """Parse CSV-like text (comma, semicolon, tab or pipe) with every value kept as text.

    ``columns`` limits the work to the named columns, so a very wide file is not held in memory in full.
    Returns ``(frame, was_cut)``. ``was_cut`` is true when the file had more than ``max_rows`` rows.
    """
    wanted = {str(c).strip() for c in columns} if columns is not None else None
    sample = content[:20_000].decode("utf-8-sig", errors="replace")
    try:
        delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        delimiter = ","
    try:
        frame = pd.read_csv(io.BytesIO(content), sep=delimiter, dtype=str, encoding="utf-8-sig", encoding_errors="replace",
                            on_bad_lines="skip", nrows=max_rows + 1, keep_default_na=False, na_values=[""],
                            usecols=(lambda name: str(name).strip() in wanted) if wanted is not None else None)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeError, ValueError) as exc:
        raise FetchError(f"The file could not be read as a table: {exc}") from exc
    frame.columns = [str(c).strip() for c in frame.columns]
    if frame.empty or len(frame.columns) < 2:
        raise FetchError("The file has no table in it (it needs a header row and at least two columns).")
    cut = len(frame) > max_rows
    return (frame.iloc[:max_rows].reset_index(drop=True) if cut else frame), cut


# ---------------------------------------------------------------------------
# Matching columns to the five features
# ---------------------------------------------------------------------------

_SYNONYMS: dict[str, tuple[str, ...]] = {
    "port": ("port", "dst_port", "dstport", "destination_port", "dport", "dsport", "server_port", "remote_port", "resp_p", "id_resp_p"),
    "connections": ("connections", "connection_count", "conn_count", "num_connections", "n_connections", "count", "srv_count", "flows", "flow_count", "total_connections"),
    "bytes_sent": ("bytes_sent", "src_bytes", "sbytes", "orig_bytes", "bytes_out", "tx_bytes", "sent_bytes", "total_length_of_fwd_packets", "totlen_fwd_pkts", "fwd_bytes", "upload_bytes", "out_bytes"),
    "bytes_received": ("bytes_received", "dst_bytes", "dbytes", "resp_bytes", "bytes_in", "rx_bytes", "received_bytes", "total_length_of_bwd_packets", "totlen_bwd_pkts", "bwd_bytes", "download_bytes", "in_bytes", "bytes_recv"),
    "failed_connections": ("failed_connections", "failed_connection_count", "failed", "num_failed_logins", "failed_logins", "login_failures", "failed_attempts", "conn_failed", "failures", "failed_conn"),
    LABEL_FIELD: ("label", "is_anomaly", "anomaly", "target", "class", "attack", "attack_cat", "attack_type", "is_attack", "malicious", "result", "outcome"),
}
FIELDS: tuple[str, ...] = (*FEATURE_COLUMNS, LABEL_FIELD)


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name).strip().lower()).strip("_")


def suggest_mapping(columns: Sequence[str]) -> dict[str, str | None]:
    """For each feature (and the label), the column that most likely holds it, or ``None``. A column is used once."""
    by_key: dict[str, str] = {}
    for column in columns:
        by_key.setdefault(_key(column), column)
    used: set[str] = set()
    mapping: dict[str, str | None] = {}
    for field in FIELDS:
        found: str | None = None
        for candidate in _SYNONYMS[field]:  # the feature's own name comes first, then looser matches
            match = by_key.get(candidate)
            if match is not None and match not in used:
                found = match
                break
        if found:
            used.add(found)
        mapping[field] = found
    return mapping


def mapping_problem(mapping: Mapping[str, str | None], columns: Sequence[str]) -> str | None:
    """Why this mapping cannot be applied, or ``None`` when it is fine."""
    missing = [f for f in FEATURE_COLUMNS if not mapping.get(f)]
    if missing:
        return "Choose a column for: " + ", ".join(missing) + "."
    chosen = [v for v in (mapping.get(f) for f in FIELDS) if v]
    repeated = sorted({v for v in chosen if chosen.count(v) > 1})
    if repeated:
        return "The same column cannot be used twice: " + ", ".join(repeated) + "."
    unknown = [v for v in chosen if v not in columns]
    if unknown:
        return "These columns are not in the file: " + ", ".join(unknown) + "."
    return None


def apply_mapping(
    frame: pd.DataFrame,
    mapping: Mapping[str, str | None],
    *,
    round_decimals: bool = True,
    normal_values: Sequence[str] = ("normal", "benign", "0"),
) -> tuple[pd.DataFrame, list[str]]:
    """Build the table the validator expects: the five features in order, plus ``label`` (0 or 1) if one was chosen.

    Nothing is guessed. Decimal values are rounded only when asked (and counted in the returned notes). Values that are
    not numbers are kept as they are, so the validator can count and reject them. In the label column, the listed values
    mean normal (0), every other non-blank value means anomalous (1), and blanks stay blank (the row is then unlabelled).
    """
    problem = mapping_problem(mapping, list(frame.columns))
    if problem:
        raise ValueError(problem)
    notes: list[str] = []
    out = pd.DataFrame(index=frame.index)
    for feature in FEATURE_COLUMNS:
        source = str(mapping[feature])
        text = frame[source]
        if round_decimals:
            number = pd.to_numeric(text, errors="coerce")
            finite = number.notna() & number.abs().lt(9e18)
            fractional = finite & number.ne(number.round())
            text = text.copy()
            text[finite] = number[finite].round().astype("int64").astype(str)
            if int(fractional.sum()):
                notes.append(f"{int(fractional.sum()):,} decimal value(s) in '{source}' were rounded to whole numbers.")
        out[feature] = text
    label_source = mapping.get(LABEL_FIELD)
    if label_source:
        normal = {v.strip().lower() for v in normal_values if v.strip()} | {"0.0"}
        raw = frame[label_source]
        cleaned = raw.astype("string").str.strip().str.lower()
        out[LABEL_FIELD] = pd.Series(pd.NA, index=frame.index, dtype="string").mask(cleaned.notna() & cleaned.isin(normal), "0").mask(
            cleaned.notna() & ~cleaned.isin(normal) & cleaned.ne(""), "1")
        notes.append(f"Label column '{label_source}': {', '.join(sorted(normal - {'0.0'}))} mean normal, every other value means anomalous.")
    return out, notes


def to_csv_bytes(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False).encode("utf-8")
