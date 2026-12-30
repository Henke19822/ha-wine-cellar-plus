"""Bounded direct HTTPS image download for explicit, user-selected search suggestions.

No arbitrary URL endpoint: the server accepts only opaque tokens issued for search
results. DNS is pinned to a validated public address, TLS still verifies the hostname,
and redirects, private addresses, SVG/HTML and oversized bodies are rejected.
"""
import http.client
import ipaddress
import re
import socket
import ssl
from urllib.parse import urlsplit
import plus_lookup

MAX_BYTES = 3 * 1024 * 1024
MIMES = {"image/jpeg", "image/png", "image/webp"}


class ImageError(Exception):
    pass


def public_addresses(host):
    try:
        records = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        ips = list(dict.fromkeys(r[4][0] for r in records))
        if not ips or any(not ipaddress.ip_address(ip).is_global or ipaddress.ip_address(ip).is_multicast for ip in ips):
            raise ImageError("Image host is not a public internet address.")
        ipv4 = [ip for ip in ips if ipaddress.ip_address(ip).version == 4]
        if not ipv4:
            raise ImageError("The image host does not have a public IPv4 address.")
        return ipv4
    except (OSError, ValueError):
        raise ImageError("Could not resolve the public image host.") from None


def image_mime(data):
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


def download(url):
    if not plus_lookup.source_url(url, blocked=True):
        raise ImageError("Invalid or blocked product image URL.")
    # No embedded credentials, URL fragments, raw control chars, or non-HTTPS ports.
    if re.search(r"[\x00-\x20\x7f\\]", url):
        raise ImageError("Invalid product image URL.")
    p = urlsplit(url)
    ips = public_addresses(p.hostname)
    # Pin the TCP connection to the already verified public address. Python's
    # HTTPSConnection still uses the original hostname for SNI/certificate checks.
    conn = http.client.HTTPSConnection(p.hostname, 443, timeout=12, context=ssl.create_default_context())
    conn._create_connection = lambda address, timeout, source_address=None: socket.create_connection((ips[0],443), timeout, source_address)
    try:
        path = (p.path or "/") + ("?" + p.query if p.query else "")
        conn.request("GET", path, headers={"Accept":"image/jpeg,image/png,image/webp","User-Agent":"WineCellarPlus/0.1.1","Accept-Encoding":"identity"})
        r = conn.getresponse()
        if r.status != 200:  # no redirects, including redirect-to-LAN
            raise ImageError("The image source did not return a direct image (HTTP %s)." % r.status)
        mime = (r.getheader("Content-Type") or "").split(";")[0].strip().lower()
        if mime not in MIMES:
            raise ImageError("The source did not return a supported product image.")
        length = r.getheader("Content-Length")
        if length and (not length.isdigit() or int(length) > MAX_BYTES):
            raise ImageError("The product image is too large.")
        data = r.read(MAX_BYTES+1)
        if len(data) > MAX_BYTES or image_mime(data) != mime:
            raise ImageError("The product image could not be validated.")
        return data, mime
    except ImageError:
        raise
    except (OSError, ValueError, http.client.HTTPException):
        raise ImageError("Could not download that picture securely.") from None
    finally:
        conn.close()
