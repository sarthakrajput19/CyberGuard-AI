"""Network collector: classification and honesty about unavailable metrics.

The operating system is replaced by fake psutil data, so these tests are
deterministic and prove the counting logic. One extra test takes a real snapshot
of the machine running the tests.
"""

from __future__ import annotations

import socket
from types import SimpleNamespace

import psutil
import pytest

from backend import network_collector as nc


def conn(kind, laddr, raddr, status, pid, family=socket.AF_INET):
    return SimpleNamespace(family=family, type=kind, laddr=laddr, raddr=raddr, status=status, pid=pid)


TCP, UDP = socket.SOCK_STREAM, socket.SOCK_DGRAM

FAKE_TABLE = [
    conn(TCP, ("0.0.0.0", 80), (), "LISTEN", 4),
    conn(TCP, ("0.0.0.0", 443), (), "LISTEN", 4),
    conn(TCP, ("::", 135), (), "LISTEN", 900, family=socket.AF_INET6),
    conn(TCP, ("192.168.1.5", 50001), ("93.184.216.34", 443), "ESTABLISHED", 100),
    conn(TCP, ("192.168.1.5", 50002), ("93.184.216.34", 443), "ESTABLISHED", 100),
    conn(TCP, ("192.168.1.5", 50003), ("142.250.1.1", 80), "ESTABLISHED", 101),
    conn(TCP, ("192.168.1.5", 50004), ("142.250.1.1", 80), "TIME_WAIT", None),
    conn(TCP, ("192.168.1.5", 50005), ("142.250.1.1", 80), "CLOSE_WAIT", 101),
    conn(TCP, ("192.168.1.5", 50006), ("10.0.0.9", 22), "SYN_SENT", 101),
    conn(UDP, ("0.0.0.0", 5353), (), "NONE", 200),
    conn(UDP, ("0.0.0.0", 5355), (), "NONE", 200),
]


class FakeProcess:
    names = {4: "System", 100: "chrome.exe", 101: "firefox.exe", 200: "svchost.exe"}

    def __init__(self, pid):
        if pid == 900:
            raise psutil.AccessDenied(pid)
        self.pid = pid

    def name(self):
        return self.names[self.pid]


@pytest.fixture
def fake_os(monkeypatch):
    monkeypatch.setattr(nc.psutil, "net_connections", lambda kind="inet": list(FAKE_TABLE))
    monkeypatch.setattr(nc.psutil, "Process", FakeProcess)
    counters = SimpleNamespace(
        bytes_sent=1000, bytes_recv=2000, packets_sent=10, packets_recv=20, errin=1, errout=2, dropin=3, dropout=4
    )
    monkeypatch.setattr(nc.psutil, "net_io_counters", lambda pernic=False: {"Ethernet": counters, "Wi-Fi": counters})


def test_counts_are_exact_and_listening_is_not_active(fake_os):
    snap = nc.NetworkCollector().snapshot()
    s = snap.summary
    assert (s.active_tcp, s.listening_tcp, s.transitional_tcp, s.udp_sockets) == (3, 3, 3, 2)
    assert s.total_sockets == len(FAKE_TABLE) == 11
    assert snap.tcp_state_counts == {
        "CLOSE_WAIT": 1, "ESTABLISHED": 3, "LISTEN": 3, "SYN_SENT": 1, "TIME_WAIT": 1
    }


def test_every_record_has_exactly_one_category(fake_os):
    snap = nc.NetworkCollector().snapshot()
    by_state = {(r.protocol, r.state): r.category for r in snap.connections}
    assert by_state[("TCP", "ESTABLISHED")] == "active"
    assert by_state[("TCP", "LISTEN")] == "listening"
    assert by_state[("TCP", "TIME_WAIT")] == by_state[("TCP", "SYN_SENT")] == "transitional"
    assert by_state[("UDP", "NONE")] == "udp"


def test_remote_fields_are_none_when_absent_not_invented(fake_os):
    snap = nc.NetworkCollector().snapshot()
    listening = [r for r in snap.connections if r.category == "listening"]
    assert all(r.remote_address is None and r.remote_port is None for r in listening)
    established = next(r for r in snap.connections if r.category == "active")
    assert (established.remote_address, established.remote_port) == ("93.184.216.34", 443)


def test_ip_version_and_process_resolution(fake_os):
    snap = nc.NetworkCollector().snapshot()
    ipv6 = next(r for r in snap.connections if r.local_port == 135)
    assert ipv6.ip_version == "IPv6" and ipv6.process is None  # AccessDenied -> None, not a guess
    assert next(r for r in snap.connections if r.pid == 100).process == "chrome.exe"
    assert any("process names" in w for w in snap.warnings)


def test_process_lookup_can_be_disabled(fake_os):
    snap = nc.NetworkCollector().snapshot(resolve_processes=False)
    assert all(r.process is None for r in snap.connections)


def test_limit_trims_the_list_but_not_the_counts(fake_os):
    snap = nc.NetworkCollector().snapshot(limit=4)
    assert len(snap.connections) == 4 and snap.truncated is True
    assert snap.summary.total_sockets == 11 and snap.summary.active_tcp == 3
    assert [r.category for r in snap.connections][:3] == ["active"] * 3  # active sorted first


def test_interface_counters_are_summed_not_invented(fake_os):
    snap = nc.NetworkCollector().snapshot()
    assert len(snap.interfaces) == 2
    assert snap.interface_totals.bytes_sent == 2000 and snap.interface_totals.bytes_received == 4000


def test_no_interfaces_gives_none_and_a_warning_not_zeros(fake_os, monkeypatch):
    monkeypatch.setattr(nc.psutil, "net_io_counters", lambda pernic=False: {})
    snap = nc.NetworkCollector().snapshot()
    assert snap.interface_totals is None and snap.interfaces == []
    assert any("No network interfaces" in w for w in snap.warnings)


def test_connection_records_carry_no_byte_or_failure_fields(fake_os):
    fields = set(nc.ConnectionRecord.model_fields)
    assert not fields & {"bytes_sent", "bytes_received", "failed_connections"}


def test_unavailable_metrics_are_declared(fake_os):
    snap = nc.NetworkCollector().snapshot()
    unavailable = {m.metric for m in snap.metric_availability if not m.available}
    assert any("per connection" in name for name in unavailable)
    assert any("Failed connection" in name for name in unavailable)


def test_permission_error_becomes_collector_error(monkeypatch):
    def deny(kind="inet"):
        raise psutil.AccessDenied()

    monkeypatch.setattr(nc.psutil, "net_connections", deny)
    with pytest.raises(nc.CollectorError, match="Administrator"):
        nc.NetworkCollector().snapshot()


def test_real_snapshot_has_consistent_structure():
    try:
        snap = nc.NetworkCollector().snapshot(limit=50)
    except nc.CollectorError as exc:
        pytest.skip(f"OS refused access: {exc}")
    s = snap.summary
    assert s.total_sockets == s.active_tcp + s.listening_tcp + s.transitional_tcp + s.udp_sockets
    assert sum(snap.tcp_state_counts.values()) == s.active_tcp + s.listening_tcp + s.transitional_tcp
    assert len(snap.connections) <= 50
