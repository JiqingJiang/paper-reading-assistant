"""SSRF protection for user-configured outbound LLM/embedding endpoints."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from app.domain.common import AppError

_BLOCKED_METADATA_HOSTS = {
    "169.254.169.254",  # AWS / GCP / Azure IMDS
    "metadata.google.internal",
    "metadata.goog",
    "100.100.100.200",  # Alibaba Cloud IMDS
}

_LOCAL_HOSTNAMES = {
    "localhost",
    "127.0.0.1",
    "::1",
    "host.docker.internal",
}


def _is_blocked_ip(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
    *,
    allow_private: bool,
) -> str | None:
    # Always block link-local (cloud metadata 169.254.x.x / fe80::) and unspecified/multicast
    if ip.is_link_local:
        return "禁止访问链路本地地址或云元数据服务（Link-Local / IMDS）。"
    if ip.is_unspecified or ip.is_multicast:
        return "禁止访问未指定地址或组播地址。"
    if not allow_private and (ip.is_private or ip.is_loopback or ip.is_reserved):
        return "当前安全策略禁止访问内网或本机回环地址，请使用公网 HTTPS 接口或由管理员开启本地模型白名单。"
    return None


def validate_outbound_url(
    url: str,
    *,
    allow_private: bool = False,
    resolve_dns: bool = False,
) -> str:
    """Validate an outbound HTTP(S) endpoint URL against SSRF vectors.

    Always blocks non-HTTP(S) schemes, credentials in URL, cloud metadata hosts,
    and link-local IPs. Blocks private/loopback IPs when `allow_private=False`.
    """
    cleaned = (url or "").strip().rstrip("/")
    if not cleaned:
        raise AppError("INVALID_URL", "Base URL 不能为空。", 400)

    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise AppError("INVALID_URL_SCHEME", "仅支持 http:// 或 https:// 协议的接口地址。", 400)
    if not parsed.hostname:
        raise AppError("INVALID_URL_HOST", "Base URL 缺少有效主机名。", 400)
    if parsed.username or parsed.password:
        raise AppError("INVALID_URL_CREDENTIALS", "Base URL 不允许内嵌用户名或密码。", 400)

    host = parsed.hostname.lower().strip(".")
    if host in _BLOCKED_METADATA_HOSTS:
        raise AppError("SSRF_BLOCKED", "禁止访问云实例元数据地址。", 400)

    if not allow_private and host in _LOCAL_HOSTNAMES:
        raise AppError(
            "SSRF_BLOCKED",
            "当前环境禁止配置本机/内网地址作为外部模型端点。",
            400,
        )

    # Direct IP literal check
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None

    if ip_obj is not None:
        reason = _is_blocked_ip(ip_obj, allow_private=allow_private)
        if reason:
            raise AppError("SSRF_BLOCKED", reason, 400)
        return cleaned

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(
                host, parsed.port or (443 if parsed.scheme == "https" else 80)
            )
        except OSError:
            # Let downstream HTTP client report network/DNS connectivity errors
            return cleaned
        for info in infos:
            addr = info[4][0]
            try:
                resolved_ip = ipaddress.ip_address(addr)
            except ValueError:
                continue
            reason = _is_blocked_ip(resolved_ip, allow_private=allow_private)
            if reason:
                raise AppError("SSRF_BLOCKED", reason, 400)

    return cleaned
