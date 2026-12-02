"""Loading a dataset from a website: address rules, safe download, column matching.

The download tests run against a small server on this computer, so they need no internet.
"""

from __future__ import annotations

import gzip
import http.server
import socket
import threading
from collections.abc import Iterator
from typing import ClassVar

import pandas as pd
import pytest

from backend.config import FEATURE_COLUMNS
from backend.dataset import validate_labelled
from frontend import webdata
from frontend.webdata import FetchError

CSV = "port,connections,bytes_sent,bytes_received,failed_connections,label\n80,10,500,900,0,normal\n22,300,90,40,45,attack\n"


class _Handler(http.server.BaseHTTPRequestHandler):
    routes: ClassVar[dict[str, tuple[int, dict[str, str], bytes]]] = {}

    def do_GET(self) -> None:
        status, headers, body = self.routes.get(self.path, (404, {}, b"missing"))
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture()
def site() -> Iterator[str]:
    _Handler.routes = {
        "/data.csv": (200, {"Content-Type": "text/csv"}, CSV.encode()),
        "/zipped.csv": (200, {"Content-Type": "application/gzip"}, gzip.compress(CSV.encode())),
        "/page": (200, {"Content-Type": "text/html"}, b"<!DOCTYPE html><html><body>hello</body></html>"),
        "/empty.csv": (200, {"Content-Type": "text/csv"}, b"   \n"),
        "/go": (302, {"Location": "/data.csv"}, b""),
        "/loop": (302, {"Location": "/loop"}, b""),
        "/secret": (403, {}, b"no"),
        "/big.csv": (200, {"Content-Type": "text/csv"}, b"a,b\n" + b"1,2\n" * 5000),
    }
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


# ---- addresses --------------------------------------------------------------------------------


def test_github_and_hugging_face_page_links_become_download_links() -> None:
    assert webdata.normalize_url("https://github.com/o/r/blob/main/d/x.csv") == "https://raw.githubusercontent.com/o/r/main/d/x.csv"
    assert webdata.normalize_url("https://huggingface.co/datasets/o/r/blob/main/x.csv") == "https://huggingface.co/datasets/o/r/resolve/main/x.csv"


def test_a_bare_host_gets_https_and_whitespace_is_ignored() -> None:
    assert webdata.normalize_url("  example.com/a.csv \n") == "https://example.com/a.csv"


@pytest.mark.parametrize("bad", ["", "   ", "file:///etc/passwd", "ftp://example.com/a.csv", "not a url", "https://user:pw@example.com/a.csv", "javascript:alert(1)"])
def test_unsupported_addresses_are_refused(bad: str) -> None:
    with pytest.raises(FetchError):
        webdata.normalize_url(bad)


def _resolver(address: str):
    def resolve(host: str, port: int, type: int = 0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))]

    return resolve


@pytest.mark.parametrize("address", ["127.0.0.1", "10.1.2.3", "192.168.0.9", "172.16.5.5", "169.254.169.254", "0.0.0.0", "::1"])
def test_private_and_local_targets_are_blocked(address: str) -> None:
    with pytest.raises(FetchError, match="blocked"):
        webdata.check_target("https://example.com/a.csv", False, _resolver(address))


def test_localhost_names_are_blocked_without_a_lookup() -> None:
    with pytest.raises(FetchError, match="blocked"):
        webdata.check_target("http://localhost:8000/a.csv", False, _resolver("93.184.216.34"))


def test_a_public_address_passes_and_allow_private_skips_the_check() -> None:
    webdata.check_target("https://example.com/a.csv", False, _resolver("93.184.216.34"))
    webdata.check_target("http://127.0.0.1/a.csv", True, _resolver("127.0.0.1"))


def test_an_unknown_website_gives_a_friendly_message() -> None:
    def broken(*args: object, **kwargs: object):
        raise socket.gaierror("no such host")

    with pytest.raises(FetchError, match="Could not find the website"):
        webdata.check_target("https://nope.invalid/a.csv", False, broken)


# ---- downloading ------------------------------------------------------------------------------


def test_downloads_a_csv(site: str) -> None:
    got = webdata.fetch(site + "/data.csv", allow_private=True)
    assert got.content.decode() == CSV
    assert got.name.endswith("data.csv")


def test_a_redirect_is_followed(site: str) -> None:
    got = webdata.fetch(site + "/go", allow_private=True)
    assert got.final_url.endswith("/data.csv") and got.content.decode() == CSV


def test_a_redirect_to_a_private_address_is_blocked() -> None:
    class Reply:
        def __init__(self, status: int, location: str = "") -> None:
            self.status_code = status
            self.headers = {"Location": location} if location else {}

        def close(self) -> None:
            pass

    def get(url: str, **kwargs: object) -> Reply:
        return Reply(302, "http://169.254.169.254/latest/meta-data/")

    def resolve(host: str, port: int, type: int = 0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254" if host.startswith("169") else "93.184.216.34", port))]

    with pytest.raises(FetchError, match="blocked"):
        webdata.fetch("https://example.com/a.csv", allow_private=False, get=get, resolver=resolve)


def test_a_redirect_loop_stops(site: str) -> None:
    with pytest.raises(FetchError, match="redirected more than"):
        webdata.fetch(site + "/loop", allow_private=True)


def test_gzip_is_unpacked(site: str) -> None:
    assert webdata.fetch(site + "/zipped.csv", allow_private=True).content.decode() == CSV


def test_a_web_page_is_refused_with_a_hint(site: str) -> None:
    with pytest.raises(FetchError, match="Raw"):
        webdata.fetch(site + "/page", allow_private=True)


@pytest.mark.parametrize(("path", "text"), [("/missing", "404"), ("/secret", "refused access"), ("/empty.csv", "empty")])
def test_http_errors_and_empty_files_are_explained(site: str, path: str, text: str) -> None:
    with pytest.raises(FetchError, match=text):
        webdata.fetch(site + path, allow_private=True)


def test_the_size_limit_stops_a_download(site: str) -> None:
    with pytest.raises(FetchError, match="limit"):
        webdata.fetch(site + "/big.csv", allow_private=True, max_bytes=1000)


def test_a_private_server_is_blocked_by_default(site: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CYBERGUARD_ALLOW_PRIVATE_URLS", raising=False)
    with pytest.raises(FetchError, match="blocked"):
        webdata.fetch(site + "/data.csv")
    monkeypatch.setenv("CYBERGUARD_ALLOW_PRIVATE_URLS", "1")
    assert webdata.fetch(site + "/data.csv").content.decode() == CSV


# ---- reading the table ------------------------------------------------------------------------


@pytest.mark.parametrize("sep", [",", ";", "\t", "|"])
def test_the_delimiter_is_detected(sep: str) -> None:
    text = "\n".join(sep.join(row) for row in [["a", "b", "c"], ["1", "2", "3"], ["4", "5", "6"]])
    frame, cut = webdata.read_table(text.encode())
    assert list(frame.columns) == ["a", "b", "c"] and len(frame) == 2 and not cut


def test_a_bom_and_padded_headers_are_cleaned() -> None:
    frame, _ = webdata.read_table("﻿ a , b \n1,2\n".encode())
    assert list(frame.columns) == ["a", "b"]


def test_a_long_file_is_cut_and_says_so() -> None:
    frame, cut = webdata.read_table(("a,b\n" + "1,2\n" * 50).encode(), max_rows=10)
    assert len(frame) == 10 and cut


def test_a_file_without_a_table_is_refused() -> None:
    with pytest.raises(FetchError):
        webdata.read_table(b"just one line of text")


# ---- column matching --------------------------------------------------------------------------


def test_exact_names_match_themselves() -> None:
    mapping = webdata.suggest_mapping([*FEATURE_COLUMNS, "label"])
    assert all(mapping[f] == f for f in FEATURE_COLUMNS) and mapping["label"] == "label"


def test_common_dataset_names_are_recognised() -> None:
    mapping = webdata.suggest_mapping(["Dst Port", "count", "src_bytes", "dst_bytes", "num_failed_logins", "attack_cat"])
    assert mapping == {"port": "Dst Port", "connections": "count", "bytes_sent": "src_bytes", "bytes_received": "dst_bytes",
                       "failed_connections": "num_failed_logins", "label": "attack_cat"}


def test_nothing_is_guessed_when_names_do_not_fit() -> None:
    mapping = webdata.suggest_mapping(["alpha", "beta", "gamma"])
    assert all(value is None for value in mapping.values())


def test_a_column_is_never_used_twice() -> None:
    mapping = webdata.suggest_mapping(["count", "port"])
    assert list(mapping.values()).count("count") <= 1


def test_mapping_problems_are_described() -> None:
    cols = ["a", "b", "c", "d", "e"]
    full = dict(zip(FEATURE_COLUMNS, cols, strict=True))
    assert webdata.mapping_problem(full, cols) is None
    assert "Choose a column" in str(webdata.mapping_problem({**full, "port": None}, cols))
    assert "twice" in str(webdata.mapping_problem({**full, "port": "b"}, cols))
    assert "not in the file" in str(webdata.mapping_problem({**full, "port": "zzz"}, cols))


def _wild_frame() -> pd.DataFrame:
    return pd.DataFrame({
        "Dst Port": ["80", "22", "443", "x"],
        "count": ["10", "300.6", "5", "7"],
        "src_bytes": ["500", "90", "1e3", "100"],
        "dst_bytes": ["900", "40", "2000", "10"],
        "num_failed_logins": ["0", "45", "0", "1"],
        "Label": ["Normal", "DoS", "benign", None],
    })


def test_apply_mapping_builds_the_validators_table() -> None:
    frame = _wild_frame()
    out, notes = webdata.apply_mapping(frame, webdata.suggest_mapping(list(frame.columns)))
    assert list(out.columns) == [*FEATURE_COLUMNS, "label"]
    assert out["connections"].tolist() == ["10", "301", "5", "7"]
    assert out["label"].tolist()[:3] == ["0", "1", "0"] and pd.isna(out["label"].iloc[3])
    assert any("rounded" in n for n in notes) and any("Label column" in n for n in notes)


def test_rounding_can_be_switched_off_and_then_the_validator_rejects_decimals() -> None:
    frame = _wild_frame()
    out, _ = webdata.apply_mapping(frame, webdata.suggest_mapping(list(frame.columns)), round_decimals=False)
    assert out["connections"].iloc[1] == "300.6"
    clean, _labels, report = validate_labelled(out)
    assert report.rows_valid == 2  # the decimal row and the row with port "x" are both rejected
    assert 301 not in clean["connections"].tolist() and 300 not in clean["connections"].tolist()


def test_the_result_passes_the_real_validator() -> None:
    frame = _wild_frame()
    out, _ = webdata.apply_mapping(frame, webdata.suggest_mapping(list(frame.columns)))
    clean, labels, report = validate_labelled(out)
    assert report.is_usable and labels is not None and set(labels.dropna().astype(int)) <= {0, 1}
    assert report.rows_valid == len(clean) == 3  # only the row with port "x" is rejected
    assert clean["connections"].tolist() == [10, 301, 5]
    assert labels.astype(int).tolist() == [0, 1, 0]


def test_without_a_label_column_none_is_added() -> None:
    frame = _wild_frame().drop(columns="Label")
    out, _ = webdata.apply_mapping(frame, webdata.suggest_mapping(list(frame.columns)))
    assert "label" not in out.columns


def test_custom_normal_words_are_respected() -> None:
    frame = pd.DataFrame({**{f: ["1", "2"] for f in FEATURE_COLUMNS}, "tag": ["ok", "bad"]})
    mapping = {**{f: f for f in FEATURE_COLUMNS}, "label": "tag"}
    out, _ = webdata.apply_mapping(frame, mapping, normal_values=["ok"])
    assert out["label"].tolist() == ["0", "1"]


def test_apply_mapping_refuses_an_incomplete_mapping() -> None:
    with pytest.raises(ValueError, match="Choose a column"):
        webdata.apply_mapping(_wild_frame(), {"port": "Dst Port"})
