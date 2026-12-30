"""Optional malware scanning through a ClamAV daemon (clamd INSTREAM protocol).

Enabled when CLAMAV_HOST is set. Without it, uploads are recorded as ``scan_skipped``.
"""

from __future__ import annotations

import os
import socket
import struct
from dataclasses import dataclass

CHUNK = 64 * 1024


class ScanUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class ScanResult:
    status: str  # clean | infected | scan_skipped
    signature: str | None = None


def scan_bytes(data: bytes) -> ScanResult:
    host = os.environ.get("CLAMAV_HOST", "")
    if not host:
        return ScanResult("scan_skipped")
    port = int(os.environ.get("CLAMAV_PORT", "3310"))
    try:
        with socket.create_connection((host, port), timeout=15) as sock:
            sock.sendall(b"zINSTREAM\0")
            for offset in range(0, len(data), CHUNK):
                chunk = data[offset : offset + CHUNK]
                sock.sendall(struct.pack("!L", len(chunk)) + chunk)
            sock.sendall(struct.pack("!L", 0))
            reply = b""
            while not reply.endswith(b"\0"):
                part = sock.recv(4096)
                if not part:
                    break
                reply += part
    except OSError as exc:
        raise ScanUnavailable("Malware scanner is unreachable.") from exc
    return parse_reply(reply.rstrip(b"\0").decode("utf-8", errors="replace"))


def parse_reply(reply: str) -> ScanResult:
    # "stream: OK" or "stream: Eicar-Signature FOUND" or "INSTREAM size limit exceeded. ERROR"
    if reply.endswith("OK"):
        return ScanResult("clean")
    if reply.endswith("FOUND"):
        return ScanResult("infected", reply.split(":", 1)[-1].removesuffix("FOUND").strip())
    raise ScanUnavailable(f"Unexpected scanner reply: {reply[:80]}")
