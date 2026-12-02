"""Read-only collection of local network information.

Source: ``psutil`` (pure operating-system queries, works on Windows, Linux and
macOS). On Windows psutil reads the TCP/UDP tables through the IP Helper API,
the same information ``netstat`` prints. Nothing is sent on the network, no
packets are captured and nothing is modified.

What this module CAN report
    * local and remote addresses and ports of current sockets
    * TCP state counts, with ESTABLISHED (active) and LISTEN (listening) kept apart
    * the owning process, when the operating system permits the lookup
    * system-wide, cumulative interface counters (bytes, packets, errors, drops)

What it CANNOT report (see ``METRIC_AVAILABILITY``)
    * bytes per connection, per port or per process
    * failed connection attempts
    * connections that opened and closed between two snapshots

No missing value is ever replaced by a zero or an estimate.
"""

from __future__ import annotations

import logging
import platform
import socket
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Literal

import psutil

from .schemas import (
    ConnectionCategory,
    ConnectionRecord,
    InterfaceCounters,
    MetricAvailability,
    NetworkSnapshot,
    SnapshotSummary,
)

logger = logging.getLogger(__name__)

SOURCE = "psutil.net_connections(kind='inet') and psutil.net_io_counters(pernic=True)"

METRIC_AVAILABILITY: list[MetricAvailability] = [
    MetricAvailability(
        metric="Local and remote addresses and ports",
        available=True,
        source="psutil.net_connections",
        note="Current sockets only. Remote fields are empty for listening and unconnected sockets.",
    ),
    MetricAvailability(
        metric="TCP connection state counts",
        available=True,
        source="psutil.net_connections",
        note="ESTABLISHED (active) is counted separately from LISTEN (waiting for connections).",
    ),
    MetricAvailability(
        metric="Owning process (PID and name)",
        available=True,
        source="psutil.Process",
        note="Depends on permissions. Some system processes need an Administrator terminal.",
    ),
    MetricAvailability(
        metric="System-wide bytes and packets (all interfaces)",
        available=True,
        source="psutil.net_io_counters",
        note="Cumulative since boot. Rates are derived from two snapshots by the dashboard.",
    ),
    MetricAvailability(
        metric="Bytes sent or received per connection, port or process",
        available=False,
        source="not collected",
        note="The socket table has no byte counters. This needs packet capture or ETW, which is not implemented.",
    ),
    MetricAvailability(
        metric="Failed connection attempts",
        available=False,
        source="not collected",
        note="A failed attempt leaves no socket behind. It needs firewall or security event logs, not implemented.",
    ),
    MetricAvailability(
        metric="Short-lived connections between snapshots",
        available=False,
        source="not collected",
        note="A snapshot only sees sockets that exist at that instant.",
    ),
]


class CollectorError(RuntimeError):
    """The operating system refused or failed to provide network information."""


def categorise(protocol: str, state: str) -> ConnectionCategory:
    """Map protocol and socket state to ``active`` / ``listening`` / ``transitional`` / ``udp``."""
    if protocol == "UDP":
        return "udp"  # UDP is connectionless: it has no ESTABLISHED or LISTEN state
    if state == psutil.CONN_ESTABLISHED:
        return "active"
    if state == psutil.CONN_LISTEN:
        return "listening"
    return "transitional"  # SYN_SENT, TIME_WAIT, CLOSE_WAIT, FIN_WAIT*, ...


_CATEGORY_ORDER = {"active": 0, "listening": 1, "transitional": 2, "udp": 3}


def _endpoint(address: Any) -> tuple[str | None, int | None]:
    if not address:
        return None, None
    return str(address[0]), int(address[1])


def _process_name(pid: int | None, cache: dict[int, str | None]) -> str | None:
    if pid is None:
        return None
    if pid not in cache:
        try:
            cache[pid] = psutil.Process(pid).name()
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
            cache[pid] = None
    return cache[pid]


def _interface_counters() -> tuple[list[InterfaceCounters], InterfaceCounters | None, list[str]]:
    try:
        per_nic = psutil.net_io_counters(pernic=True) or {}
    except (OSError, RuntimeError) as exc:
        return [], None, [f"Interface counters are unavailable: {exc}"]

    rows = [
        InterfaceCounters(
            interface=name,
            bytes_sent=c.bytes_sent,
            bytes_received=c.bytes_recv,
            packets_sent=c.packets_sent,
            packets_received=c.packets_recv,
            errors_in=c.errin,
            errors_out=c.errout,
            drops_in=c.dropin,
            drops_out=c.dropout,
        )
        for name, c in sorted(per_nic.items())
    ]
    if not rows:
        return [], None, ["No network interfaces reported counters."]
    totals = InterfaceCounters(
        interface="All interfaces (sum)",
        bytes_sent=sum(r.bytes_sent for r in rows),
        bytes_received=sum(r.bytes_received for r in rows),
        packets_sent=sum(r.packets_sent for r in rows),
        packets_received=sum(r.packets_received for r in rows),
        errors_in=sum(r.errors_in for r in rows),
        errors_out=sum(r.errors_out for r in rows),
        drops_in=sum(r.drops_in for r in rows),
        drops_out=sum(r.drops_out for r in rows),
    )
    return rows, totals, []


class NetworkCollector:
    """Takes point-in-time, read-only snapshots of the local network state."""

    def snapshot(self, limit: int = 2000, resolve_processes: bool = True) -> NetworkSnapshot:
        """Collect one snapshot.

        Counts are computed over ALL sockets. ``limit`` only trims the returned
        connection list, and ``truncated`` tells the caller when that happened.
        """
        try:
            raw = psutil.net_connections(kind="inet")
        except psutil.AccessDenied as exc:
            raise CollectorError(
                "Access denied while reading the connection table. "
                "Start the API from an Administrator terminal and try again."
            ) from exc
        except OSError as exc:
            raise CollectorError(f"Could not read the connection table: {exc}") from exc

        names: dict[int, str | None] = {}
        records: list[ConnectionRecord] = []
        tcp_states: Counter[str] = Counter()
        category_counts: Counter[str] = Counter()

        for conn in raw:
            protocol: Literal["TCP", "UDP"]
            if conn.type == socket.SOCK_STREAM:
                protocol = "TCP"
            elif conn.type == socket.SOCK_DGRAM:
                protocol = "UDP"
            else:
                continue
            state = str(conn.status)
            category = categorise(protocol, state)
            local_address, local_port = _endpoint(conn.laddr)
            remote_address, remote_port = _endpoint(conn.raddr)
            if local_address is None or local_port is None:
                continue  # no local endpoint, nothing meaningful to show

            category_counts[category] += 1
            if protocol == "TCP":
                tcp_states[state] += 1

            records.append(
                ConnectionRecord(
                    protocol=protocol,
                    ip_version="IPv6" if conn.family == socket.AF_INET6 else "IPv4",
                    local_address=local_address,
                    local_port=local_port,
                    remote_address=remote_address,
                    remote_port=remote_port,
                    state=state,
                    category=category,
                    pid=conn.pid,
                    process=_process_name(conn.pid, names) if resolve_processes else None,
                )
            )

        records.sort(key=lambda r: (_CATEGORY_ORDER[r.category], r.local_port, r.remote_port or 0))
        truncated = len(records) > limit
        interfaces, totals, warnings = _interface_counters()
        if resolve_processes and any(r.pid is not None and r.process is None for r in records):
            warnings.append(
                "Some process names could not be read (permissions). Run from an "
                "Administrator terminal to resolve more of them."
            )

        return NetworkSnapshot(
            collected_at=datetime.now(timezone.utc),
            platform=platform.platform(),
            source=SOURCE,
            summary=SnapshotSummary(
                active_tcp=category_counts["active"],
                listening_tcp=category_counts["listening"],
                transitional_tcp=category_counts["transitional"],
                udp_sockets=category_counts["udp"],
                total_sockets=len(records),
            ),
            tcp_state_counts=dict(sorted(tcp_states.items())),
            connections=records[:limit],
            truncated=truncated,
            interfaces=interfaces,
            interface_totals=totals,
            metric_availability=METRIC_AVAILABILITY,
            warnings=warnings,
        )
