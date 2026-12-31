#!/usr/bin/env python3
"""Synrise tFUS Workbench Lightweight CLI (v3.5) — Single-File Zero-Heavy-Dependency Client.

Designed for both human R&D engineers and AI Coding Agents (Antigravity / Codex / Claude Code / Cursor).
Connects to Synrise tFUS Workbench over HTTPS (cookie session + X-TFUS-CSRF or Bearer PAT)
to run remote GPU acoustic simulation, hospital DICOM PHI de-identification, 128-ch phased-array
inverse optimization, live 3D k-Wave CUDA verification, FP16 model submission, and SaMD DHF export.

The HTTPS client does not need SSH or a local GPU. Research commands use a separately provisioned client. Only Python 3.9+ stdlib is needed (numpy optional for submit-model).
"""
from __future__ import annotations

import argparse
import ast
import base64
import getpass
import hashlib
import http.client
import io
import ipaddress
import json
import os
import re
import socket
import ssl
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path
from typing import Any

__version__ = '3.5.0'

DEFAULT_SERVER = 'https://tfus.synrise-tech.com'
STATE_DIR = Path(os.environ.get('SYNRISE_TFUS_HOME') or (Path.home() / '.synrise-tfus'))
CONFIG_PATH = STATE_DIR / 'config.json'
COOKIE_PATH = STATE_DIR / 'session.cookies'
CSRF_HEADER = 'X-TFUS-CSRF'


def _ensure_state_dir() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if os.name != 'nt':
        try:
            os.chmod(STATE_DIR, 0o700)
        except OSError:
            pass


def _load_config() -> dict[str, Any]:
    if CONFIG_PATH.is_file():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
        except Exception:
            return {}
    return {}


def _save_config(cfg: dict[str, Any]) -> None:
    _ensure_state_dir()
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding='utf-8')
    if os.name != 'nt':
        try:
            os.chmod(CONFIG_PATH, 0o600)
        except OSError:
            pass


def _restore_session_cache(previous: dict[Path, bytes | None]) -> None:
    failed = False
    for path, contents in previous.items():
        try:
            if contents is None:
                path.unlink(missing_ok=True)
            elif not path.is_file() or path.read_bytes() != contents:
                path.write_bytes(contents)
        except OSError:
            failed = True
    if failed:
        raise OSError('[CACHE ERROR] Could not fully restore the previous session cache after a failed save.')


def _env_truthy(name: str) -> bool:
    return str(os.environ.get(name, '')).strip().lower() in ('1', 'true', 'yes', 'on')


def _multipart_body(field: str, filename: str, data: bytes, content_type: str = 'application/zip') -> tuple[bytes, str]:
    boundary = f'----SynriseBoundary{uuid.uuid4().hex}'
    parts = [
        f'--{boundary}\r\n'.encode('utf-8'),
        f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'.encode('utf-8'),
        f'Content-Type: {content_type}\r\n\r\n'.encode('utf-8'),
        data,
        f'\r\n--{boundary}--\r\n'.encode('utf-8'),
    ]
    return b''.join(parts), f'multipart/form-data; boundary={boundary}'


def _decode_b64_png(b64_str: str) -> bytes | None:
    if not b64_str or not isinstance(b64_str, str):
        return None
    s = b64_str.strip()
    if ',' in s and s.startswith('data:'):
        s = s.split(',', 1)[1]
    try:
        return base64.b64decode(s)
    except Exception:
        return None


def _is_fake_ip(ip_str: str) -> bool:
    """Detect Clash/Mihomo/Surge TUN Fake-IP range (198.18.0.0/15)."""
    try:
        ip = ipaddress.ip_address(ip_str)
        return ip in ipaddress.ip_network('198.18.0.0/15')
    except ValueError:
        return False


def _is_private_lan_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
        return ip.version == 4 and ip.is_private and not ip.is_loopback and not _is_fake_ip(ip_str)
    except ValueError:
        return False


def _lookup_hosts_file(hostname: str) -> str | None:
    hosts_p = (
        Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32' / 'drivers' / 'etc' / 'hosts'
        if os.name == 'nt'
        else Path('/etc/hosts')
    )
    if not hosts_p.is_file():
        return None
    target = hostname.lower()
    try:
        for line in hosts_p.read_text(encoding='utf-8', errors='ignore').splitlines():
            line = line.split('#', 1)[0].strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) >= 2 and target in [p.lower() for p in parts[1:]]:
                if not _is_fake_ip(parts[0]):
                    return parts[0]
    except OSError:
        return None
    return None


def _discover_lan_dns_servers() -> list[str]:
    """Find private corporate LAN DNS servers from physical NICs (bypassing TUN 198.18.x.x)."""
    found: list[str] = []
    seen: set[str] = set()

    def _add(ip_s: str) -> None:
        ip_s = ip_s.strip()
        if ip_s not in seen and _is_private_lan_ip(ip_s):
            seen.add(ip_s)
            found.append(ip_s)

    if os.name == 'nt':
        try:
            r = subprocess.run(
                ['ipconfig', '/all'],
                capture_output=True, text=True, errors='ignore', timeout=4,
            )
            in_dns = False
            for line in r.stdout.splitlines():
                if 'DNS' in line and ':' in line:
                    in_dns = True
                    for m in re.findall(r'\b\d{1,3}(?:\.\d{1,3}){3}\b', line.split(':', 1)[1]):
                        _add(m)
                elif in_dns:
                    if ':' in line:
                        in_dns = False
                    else:
                        for m in re.findall(r'\b\d{1,3}(?:\.\d{1,3}){3}\b', line):
                            _add(m)
        except Exception:
            pass
    else:
        for cmd in (['scutil', '--dns'], ['nmcli', 'dev', 'show']):
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, errors='ignore', timeout=3)
                for m in re.findall(r'\b\d{1,3}(?:\.\d{1,3}){3}\b', r.stdout):
                    _add(m)
            except Exception:
                pass
        resolv = Path('/etc/resolv.conf')
        if resolv.is_file():
            try:
                for line in resolv.read_text(encoding='utf-8', errors='ignore').splitlines():
                    if line.strip().startswith('nameserver'):
                        for m in re.findall(r'\b\d{1,3}(?:\.\d{1,3}){3}\b', line):
                            _add(m)
            except OSError:
                pass
    return found


def _dns_query_a_udp(hostname: str, dns_ip: str, timeout: float = 1.0) -> str | None:
    """Minimal pure-stdlib UDP DNS A-record query to bypass Fake-IP TUN resolvers."""
    txid = os.urandom(2)
    header = txid + struct.pack('!HHHHH', 0x0100, 1, 0, 0, 0)
    qname = b''.join(
        bytes([len(label)]) + label.encode('ascii')
        for label in hostname.strip('.').split('.')
        if label
    ) + b'\x00'
    packet = header + qname + struct.pack('!HH', 1, 1)  # QTYPE=A, QCLASS=IN

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        try:
            sock.sendto(packet, (dns_ip, 53))
            resp, _ = sock.recvfrom(1024)
        except OSError:
            return None

    if len(resp) < 12 or resp[:2] != txid:
        return None
    flags, qdcount, ancount = struct.unpack('!HHH', resp[2:8])
    if (flags & 0x000F) != 0 or ancount == 0:
        return None

    def _skip_name(buf: bytes, offset: int) -> int:
        while offset < len(buf):
            length = buf[offset]
            if length == 0:
                return offset + 1
            if (length & 0xC0) == 0xC0:
                return offset + 2
            offset += 1 + length
        return offset

    off = 12
    for _ in range(qdcount):
        off = _skip_name(resp, off) + 4
    for _ in range(ancount):
        off = _skip_name(resp, off)
        if off + 10 > len(resp):
            break
        rtype, rclass, _ttl, rdlen = struct.unpack('!HHIH', resp[off:off + 10])
        off += 10
        if rtype == 1 and rclass == 1 and rdlen == 4 and off + 4 <= len(resp):
            ip_s = socket.inet_ntoa(resp[off:off + 4])
            if not _is_fake_ip(ip_s):
                return ip_s
        off += rdlen
    return None


def _auto_bypass_fake_ip(server_url: str) -> str:
    """If system DNS returns a Clash/Mihomo TUN Fake-IP (198.18.x.x), resolve real LAN IP automatically."""
    host = urllib.parse.urlparse(server_url).hostname or ''
    if not host:
        return ''
    try:
        ipaddress.ip_address(host)
        return ''  # Already a literal IP
    except ValueError:
        pass
    try:
        sys_ip = socket.gethostbyname(host)
    except OSError:
        sys_ip = ''
    if sys_ip and not _is_fake_ip(sys_ip):
        return ''

    # 1. Try local hosts file
    from_hosts = _lookup_hosts_file(host)
    if from_hosts:
        return from_hosts

    # 2. Query private corporate LAN DNS servers directly (TUN always routes RFC 1918 DIRECT)
    for dns_ip in _discover_lan_dns_servers():
        ans = _dns_query_a_udp(host, dns_ip, timeout=1.0)
        if ans:
            return ans
    return ''


def _make_pinned_https_handler(connect_host: str, ctx: ssl.SSLContext) -> urllib.request.HTTPSHandler:
    """Connect TCP directly to `connect_host` while preserving SNI and Host header (like `curl --resolve`)."""
    class _PinnedHTTPSConnection(http.client.HTTPSConnection):
        def connect(self) -> None:
            raw_sock = socket.create_connection((connect_host, self.port), self.timeout, self.source_address)
            self.sock = self._context.wrap_socket(raw_sock, server_hostname=self.host)

    class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
        def https_open(self, req: urllib.request.Request) -> Any:
            return self.do_open(
                lambda host, **kw: _PinnedHTTPSConnection(host, context=ctx, **kw),
                req,
            )

    return _PinnedHTTPSHandler(context=ctx)


class SynriseClient:
    def __init__(
        self,
        *,
        server: str | None = None,
        connect_host: str | None = None,
        no_proxy: bool | None = None,
        insecure: bool | None = None,
        token: str | None = None,
    ) -> None:
        self.cfg = _load_config()
        self.server = (
            server
            or os.environ.get('SYNRISE_TFUS_SERVER')
            or self.cfg.get('server')
            or DEFAULT_SERVER
        ).rstrip('/')
        self.connect_host = (
            connect_host
            if connect_host is not None
            else (os.environ.get('SYNRISE_TFUS_CONNECT_HOST') or str(self.cfg.get('connect_host') or ''))
        ).strip()
        self._explicit_connect_host = bool(connect_host)
        if not self.connect_host:
            auto_ip = _auto_bypass_fake_ip(self.server)
            if auto_ip:
                self.connect_host = auto_ip
        self.no_proxy = bool(no_proxy) if no_proxy is not None else (
            _env_truthy('SYNRISE_TFUS_NO_PROXY') or bool(self.cfg.get('no_proxy', False)) or bool(self.connect_host)
        )
        # Never inherit persisted insecure=True silently; only explicit --insecure flag or env per invocation
        self.insecure = bool(insecure) if insecure is not None else _env_truthy('SYNRISE_TFUS_INSECURE')
        self.token = token or os.environ.get('SYNRISE_TFUS_TOKEN') or ''
        self.csrf_token = str(self.cfg.get('csrf_token') or '')
        self._origin = self._norm_origin(self.server)
        self.cookies: dict[str, str] = {}
        if COOKIE_PATH.is_file():
            try:
                stored = json.loads(COOKIE_PATH.read_text(encoding='utf-8'))
                if isinstance(stored, dict) and self._norm_origin(str(stored.get('server') or '')) == self._origin:
                    self.cookies = {str(k): str(v) for k, v in (stored.get('cookies') or {}).items()}
            except Exception:
                self.cookies = {}

        class _NoCrossOriginRedirect(urllib.request.HTTPRedirectHandler):
            def __init__(self, expected_origin: tuple[str, str, int]) -> None:
                self._expected_origin = expected_origin

            def redirect_request(self, req, fp, code, msg, headers, newurl):
                target = urllib.parse.urljoin(req.full_url, newurl)
                if SynriseClient._norm_origin(target) != self._expected_origin:
                    raise urllib.error.HTTPError(
                        req.full_url, code, f'Blocked cross-origin redirect to {target}', headers, fp,
                    )
                return super().redirect_request(req, fp, code, msg, headers, newurl)

        handlers: list[Any] = [_NoCrossOriginRedirect(self._origin)]
        if self.no_proxy or self.connect_host:
            handlers.append(urllib.request.ProxyHandler({}))
        ctx = ssl._create_unverified_context() if self.insecure else ssl.create_default_context()
        if self.connect_host:
            handlers.append(_make_pinned_https_handler(self.connect_host, ctx))
        else:
            handlers.append(urllib.request.HTTPSHandler(context=ctx))
        self.opener = urllib.request.build_opener(*handlers)

    @staticmethod
    def _norm_origin(url: str) -> tuple[str, str, int]:
        u = urllib.parse.urlparse(url)
        scheme = (u.scheme or 'https').lower()
        host = (u.hostname or '').lower()
        port = u.port or (443 if scheme == 'https' else 80)
        return (scheme, host, port)

    def _absorb_set_cookies(self, msg_headers: Any) -> None:
        raw_list = msg_headers.get_all('Set-Cookie') if hasattr(msg_headers, 'get_all') else []
        for header_val in raw_list or []:
            first = str(header_val).split(';', 1)[0].strip()
            if '=' not in first:
                continue
            name, val = first.split('=', 1)
            name = name.strip()
            val = val.strip()
            if not name:
                continue
            if val == '' or 'max-age=0' in str(header_val).lower():
                self.cookies.pop(name, None)
            else:
                self.cookies[name] = val

    def _save_session(self, *, username: str | None = None) -> None:
        _ensure_state_dir()
        previous = {path: path.read_bytes() if path.exists() else None
                    for path in (COOKIE_PATH, CONFIG_PATH)}
        cfg = dict(self.cfg)
        cfg['server'] = self.server
        if self._explicit_connect_host and self.connect_host:
            cfg['connect_host'] = self.connect_host
        cfg['no_proxy'] = self.no_proxy
        cfg.pop('insecure', None)  # Never persist TLS verification bypass
        if self.csrf_token:
            cfg['csrf_token'] = self.csrf_token
        if username is not None:
            cfg['username'] = username
        try:
            COOKIE_PATH.write_text(
                json.dumps({'server': self.server, 'cookies': self.cookies}, indent=2, ensure_ascii=False),
                encoding='utf-8',
            )
            if os.name != 'nt':
                try:
                    os.chmod(COOKIE_PATH, 0o600)
                except OSError:
                    pass
            _save_config(cfg)
        except BaseException:
            _restore_session_cache(previous)
            raise
        self.cfg.clear()
        self.cfg.update(cfg)

    def request_raw(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        raw_body: bytes | None = None,
        content_type: str | None = None,
        timeout: int = 120,
        skip_auth_retry: bool = False,
    ) -> tuple[int, dict[str, str], bytes]:
        url = path if path.startswith('http://') or path.startswith('https://') else f'{self.server}{path}'
        headers: dict[str, str] = {'User-Agent': f'synrise-tfus-cli/{__version__}'}
        data: bytes | None = raw_body
        if json_body is not None:
            data = json.dumps(json_body, ensure_ascii=False).encode('utf-8')
            headers['Content-Type'] = 'application/json; charset=utf-8'
        elif content_type:
            headers['Content-Type'] = content_type

        same_origin = self._norm_origin(url) == self._origin
        target_scheme, target_host, _ = self._norm_origin(url)
        if same_origin and (self.token or self.cookies) and target_scheme != 'https' and target_host not in ('127.0.0.1', 'localhost'):
            raise SystemExit(f'[SECURITY BLOCK] Refusing to send credentials over plaintext HTTP: {url}')
        if same_origin:
            if self.token:
                headers['Authorization'] = f'Bearer {self.token}'
            else:
                if self.cookies:
                    headers['Cookie'] = '; '.join(f'{k}={v}' for k, v in self.cookies.items())
                if method.upper() not in ('GET', 'HEAD', 'OPTIONS') and self.csrf_token:
                    headers[CSRF_HEADER] = self.csrf_token

        req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                self._absorb_set_cookies(resp.headers)
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return resp.status, hdrs, resp.read()
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode('utf-8', errors='replace')
            # Auto-login once using env credentials if 401 and env vars exist
            if (
                exc.code == 401
                and not skip_auth_retry
                and not self.token
                and os.environ.get('SYNRISE_TFUS_USER')
                and os.environ.get('SYNRISE_TFUS_PASS')
            ):
                self.login(os.environ['SYNRISE_TFUS_USER'], os.environ['SYNRISE_TFUS_PASS'])
                return self.request_raw(
                    method,
                    path,
                    json_body=json_body,
                    raw_body=raw_body,
                    content_type=content_type,
                    timeout=timeout,
                    skip_auth_retry=True,
                )
            detail = err_body
            try:
                parsed = json.loads(err_body)
                if isinstance(parsed, dict) and 'detail' in parsed:
                    detail = json.dumps(parsed['detail'], ensure_ascii=False)
            except Exception:
                pass
            if exc.code == 401:
                raise SystemExit(
                    f'[AUTH 401] Unauthorized on {self.server}{path}. '
                    f'Run `synrise_tfus_cli.py login` or set SYNRISE_TFUS_USER & SYNRISE_TFUS_PASS. Detail: {detail[:300]}'
                )
            raise SystemExit(f'[HTTP {exc.code}] {method.upper()} {path} failed: {detail[:500]}')
        except urllib.error.URLError as exc:
            hint = ''
            parsed_host = urllib.parse.urlparse(url).hostname or ''
            try:
                resolved_ip = socket.gethostbyname(parsed_host) if parsed_host else ''
            except OSError:
                resolved_ip = ''
            if resolved_ip.startswith('198.18.') and not self.connect_host:
                hint = (
                    f' (Detected Clash/Meta TUN Fake-IP {resolved_ip} for {parsed_host}. '
                    f'Bypass {parsed_host} in your proxy rules OR pass `--connect-host <server-lan-ip>`.)'
                )
            elif not self.no_proxy:
                hint = ' (Tip: if behind a local Clash/Meta/VPN proxy, retry with `--no-proxy` or `--connect-host <ip>`)'
            raise SystemExit(f'[NETWORK ERROR] Cannot reach {url}: {exc.reason}{hint}')

    def request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        raw_body: bytes | None = None,
        content_type: str | None = None,
        timeout: int = 120,
    ) -> dict[str, Any]:
        _, _, body = self.request_raw(
            method, path, json_body=json_body, raw_body=raw_body, content_type=content_type, timeout=timeout
        )
        try:
            return json.loads(body.decode('utf-8'))
        except Exception as exc:
            raise SystemExit(f'[PARSE ERROR] Expected JSON from {path}: {exc} | raw={body[:200]!r}')

    def login(self, username: str, password: str) -> dict[str, Any]:
        scheme, host, _ = self._origin
        if scheme != 'https' and host not in ('127.0.0.1', 'localhost'):
            raise SystemExit('[SECURITY BLOCK] Refusing password login over plaintext HTTP.')
        previous = self.token, self.cookies, self.csrf_token
        # A stale identity must not prevent the password login that replaces it.
        self.token, self.cookies, self.csrf_token = '', {}, ''
        try:
            _, _, body = self.request_raw(
                'POST',
                '/api/v1/accounts/login',
                json_body={'username': username, 'password': password},
                timeout=30,
                skip_auth_retry=True,
            )
            doc = json.loads(body.decode('utf-8'))
            if not isinstance(doc, dict):
                raise SystemExit('[AUTH ERROR] Invalid password-login response.')
            csrf = doc.get('csrf_token') or (doc.get('session') or {}).get('csrf_token') or ''
            if not csrf or not self.cookies.get('tfus_account_session'):
                raise SystemExit('[AUTH ERROR] Login response is missing the session cookie or CSRF token.')
            self.csrf_token = str(csrf)
            self._save_session(username=(doc.get('user') or {}).get('username') or username)
            return doc
        except BaseException:
            self.token, self.cookies, self.csrf_token = previous
            raise

    def logout(self) -> dict[str, Any]:
        try:
            res = self.request_json('POST', '/api/v1/accounts/logout', timeout=20)
        except SystemExit:
            res = {'revoked': False, 'note': 'Local session cleared'}
        if COOKIE_PATH.is_file():
            try:
                COOKIE_PATH.unlink()
            except OSError:
                pass
        self.cookies.clear()
        self.csrf_token = ''
        self.cfg.pop('csrf_token', None)
        self.cfg.pop('username', None)
        _save_config(self.cfg)
        return res


def _emit(data: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, indent=2, ensure_ascii=False))


# =============================================================================
# Subcommand Handlers
# =============================================================================

def cmd_login(client: SynriseClient, args: argparse.Namespace) -> int:
    username = args.username or os.environ.get('SYNRISE_TFUS_USER') or ''
    if not username:
        if sys.stdin.isatty():
            username = input('Synrise Username: ').strip()
        else:
            raise SystemExit('[ERROR] Provide --username or set SYNRISE_TFUS_USER.')
    password = args.password or os.environ.get('SYNRISE_TFUS_PASS') or ''
    if not password:
        if sys.stdin.isatty():
            password = getpass.getpass('Synrise Password: ')
        else:
            raise SystemExit('[ERROR] Provide --password or set SYNRISE_TFUS_PASS.')

    doc = client.login(username, password)
    user = doc.get('user') or {}
    out = {
        'ok': True,
        'server': client.server,
        'username': user.get('username'),
        'display_name': user.get('display_name'),
        'is_platform_admin': user.get('is_platform_admin'),
        'expires_at': doc.get('expires_at'),
        'cookie_file': str(COOKIE_PATH),
    }
    if args.json:
        _emit(out, True)
    else:
        role = 'admin' if out['is_platform_admin'] else 'member'
        print(f"[LOGIN OK] {out['username']} ({role}) @ {client.server}")
        print(f"  Expires : {out['expires_at']}")
        print(f"  Session : {COOKIE_PATH}")
    return 0


def cmd_whoami(client: SynriseClient, args: argparse.Namespace) -> int:
    doc = client.request_json('GET', '/api/v1/accounts/session', timeout=20)
    # Refresh cached CSRF token if present
    csrf = (doc.get('session') or {}).get('csrf_token')
    if csrf and csrf != client.csrf_token:
        client.csrf_token = str(csrf)
        client._save_session(username=(doc.get('user') or {}).get('username'))
    if args.json:
        _emit({'server': client.server, **doc}, True)
    else:
        u = doc.get('user') or {}
        s = doc.get('session') or {}
        role = 'admin' if u.get('is_platform_admin') else 'member'
        print(f"[SESSION] {u.get('username')} ({u.get('display_name')}, {role}) @ {client.server}")
        print(f"  Session ID : {s.get('session_id')}")
        print(f"  Expires At : {s.get('expires_at')}")
    return 0


def cmd_logout(client: SynriseClient, args: argparse.Namespace) -> int:
    res = client.logout()
    if args.json:
        _emit(res, True)
    else:
        print(f"[LOGOUT] Revoked={res.get('revoked')} | cleared {COOKIE_PATH}")
    return 0


def cmd_status(client: SynriseClient, args: argparse.Namespace) -> int:
    health = client.request_json('GET', '/api/health', timeout=20)
    ci = client.request_json('GET', '/api/v2/clinical/ci/status', timeout=20)
    v3 = client.request_json('GET', '/api/v2/benchmark/v3-physics-exact', timeout=20)
    payload = {'server': client.server, 'health': health, 'ci_status': ci, 'v3_physics_exact': v3}
    if args.json:
        _emit(payload, True)
        return 0

    print(f"=== Synrise tFUS Workbench Status ({client.server}) ===")
    print(f"  Health    : {health.get('status')}")
    ci_pass = ci.get('passed')
    ci_tot = ci.get('total')
    print(f"  CI Gate   : {ci_pass}/{ci_tot} PASS (suite={ci.get('suite') or ci.get('phase') or 'phase19'})")
    if v3.get('ready'):
        b650 = v3.get('blind_650k')
        if isinstance(b650, dict):
            sp = (b650.get('mean_fdtd_sec') or 0) / max(b650.get('mean_kwave_sec') or 1e-6, 1e-6)
            print(
                f"  v3.0 Blind 650 kHz (n={b650.get('n')}): "
                f"Dice {b650.get('h3_v11_baseline_dice'):.4f} -> {b650.get('mean_dice_6db'):.4f} | "
                f"Focus {b650.get('mean_focus_diff_mm'):.2f} mm | "
                f"{b650.get('mean_kwave_sec'):.2f}s vs FDTD {b650.get('mean_fdtd_sec'):.1f}s ({sp:.1f}x)"
            )
        ext = v3.get('external_3centers_zeroshot')
        if isinstance(ext, dict):
            sp = (ext.get('mean_fdtd_sec') or 0) / max(ext.get('mean_kwave_sec') or 1e-6, 1e-6)
            print(
                f"  v3.0 Ext 3-Center (n={ext.get('n')}): "
                f"Dice {ext.get('h3_v11_baseline_dice'):.4f} -> {ext.get('mean_dice_6db'):.4f} | "
                f"Focus {ext.get('h3_v11_baseline_intracranial_focus_mm'):.2f} -> {ext.get('mean_intracranial_focus_mm'):.2f} mm | "
                f"{ext.get('mean_kwave_sec'):.2f}s vs FDTD {ext.get('mean_fdtd_sec'):.1f}s ({sp:.1f}x)"
            )
    else:
        print(f"  v3.0 Bench: {v3.get('message', 'not ready')}")
    return 0


def cmd_dicom_ingest(client: SynriseClient, args: argparse.Namespace) -> int:
    if args.sample:
        _, _, raw_zip = client.request_raw('GET', '/api/v2/clinical/dicom/sample.zip', timeout=60)
        fname = 'sample_hospital_dicom.zip'
        if args.save_sample:
            Path(args.save_sample).write_bytes(raw_zip)
    elif args.zip:
        p = Path(args.zip)
        if not p.is_file():
            raise SystemExit(f'[ERROR] File not found: {p}')
        raw_zip = p.read_bytes()
        fname = p.name
    else:
        raise SystemExit('[ERROR] Specify either --zip <hospital_ct.zip> or --sample')

    body, ctype = _multipart_body('dicom_zip', fname, raw_zip)
    res = client.request_json('POST', '/api/v2/clinical/dicom/ingest', raw_body=body, content_type=ctype, timeout=120)
    if args.json:
        _emit(res, True)
        return 0

    phi = res.get('phi_deidentification') or res.get('phi_stripped') or {}
    skull = res.get('skull_summary') or res.get('ct_summary') or {}
    print(f"[DICOM INGEST OK] intake_id={res.get('intake_id') or res.get('dicom_id')}")
    print(f"  Filename : {fname} ({len(raw_zip)/1024:.1f} KB)")
    if isinstance(phi, dict):
        stripped = phi.get('stripped_tags') or phi.get('tags_removed') or list(phi.keys())
        print(f"  PHI Strip: {len(stripped) if isinstance(stripped, list) else stripped} tags removed (SHA-256 receipt recorded)")
    if skull:
        print(f"  CT Stats : {json.dumps(skull, ensure_ascii=False)[:220]}")
    return 0


def cmd_plan(client: SynriseClient, args: argparse.Namespace) -> int:
    payload: dict[str, Any] = {
        'target_id': args.target,
        'frequency_hz': float(args.freq_khz) * 1000.0,
        'duty_cycle': float(args.duty_cycle),
        'on_s': float(args.on_s),
        'cool_s': float(args.cool_s),
        'n_trains': int(args.n_trains),
        'target_brain_mpa': float(args.target_mpa),
        'patient_alias': args.alias or '',
        'solver_mode': 'physics_exact' if args.physics_exact else 'fast',
        'enable_phased_array': bool(args.phased_array),
    }
    if args.dicom_id:
        payload['dicom_id'] = args.dicom_id
    elif args.case_id:
        payload['case_id'] = args.case_id

    res = client.request_json('POST', '/api/v2/clinical/v2/pipeline', json_body=payload, timeout=240)
    saved_files: list[str] = []
    out_dir = Path(args.out_dir) if args.out_dir else None
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        # Save compact JSON without huge base64 blobs
        compact = {k: v for k, v in res.items() if not k.endswith('_b64')}
        if isinstance(compact.get('kwave_verify'), dict):
            compact['kwave_verify'] = {k: v for k, v in compact['kwave_verify'].items() if not k.endswith('_b64')}
        jpath = out_dir / 'plan_result.json'
        jpath.write_text(json.dumps(compact, indent=2, ensure_ascii=False), encoding='utf-8')
        saved_files.append(str(jpath))

        cb_id = res.get('casebook_id') or (res.get('casebook') or {}).get('casebook_id')
        if cb_id:
            _, _, dossier_bytes = client.request_raw(
                'GET', f'/api/v2/clinical/casebook/dossier.html?casebook_id={urllib.parse.quote(str(cb_id))}', timeout=60
            )
            dpath = out_dir / f'dossier_{cb_id}.html'
            dpath.write_bytes(dossier_bytes)
            saved_files.append(str(dpath))

        pa = res.get('phased_array') or {}
        pa_job = pa.get('job_id') if isinstance(pa, dict) else None
        if pa_job:
            _, _, csv_bytes = client.request_raw(
                'GET', f'/api/v2/clinical/diff-cbs/transducer.csv?job_id={urllib.parse.quote(str(pa_job))}', timeout=60
            )
            cpath = out_dir / f'phased_array_drive_{pa_job}.csv'
            cpath.write_bytes(csv_bytes)
            saved_files.append(str(cpath))

        kw = res.get('kwave_verify') or {}
        if isinstance(kw, dict) and kw.get('slice_png_b64'):
            png = _decode_b64_png(kw['slice_png_b64'])
            if png:
                kpath = out_dir / f"kwave_verify_{kw.get('verify_id', 'live')}.png"
                kpath.write_bytes(png)
                saved_files.append(str(kpath))

        env_png = _decode_b64_png(res.get('envelope_png_b64') or '')
        if env_png:
            epath = out_dir / f"safety_envelope_{cb_id or 'plan'}.png"
            epath.write_bytes(env_png)
            saved_files.append(str(epath))

    if args.json:
        compact = {k: v for k, v in res.items() if not k.endswith('_b64')}
        if isinstance(compact.get('kwave_verify'), dict):
            compact['kwave_verify'] = {k: v for k, v in compact['kwave_verify'].items() if not k.endswith('_b64')}
        compact['saved_files'] = saved_files
        _emit(compact, True)
        return 0

    cb = res.get('casebook') or {}
    cb_id = res.get('casebook_id') or cb.get('casebook_id')
    plan_id = res.get('plan_id') or cb.get('plan_id')
    print(f"[PLAN OK] casebook_id={cb_id} | plan_id={plan_id}")
    print(
        f"  Target   : {payload['target_id']} @ {args.freq_khz:.0f} kHz | "
        f"mode={payload['solver_mode']} | source={args.dicom_id or args.case_id or 'default'}"
    )
    print(
        f"  FDA Safe : verdict={cb.get('fda_verdict') or res.get('verdict')} | "
        f"MI={cb.get('fda_mi_brain')} | Ispta={cb.get('fda_ispta_mw_cm2')} mW/cm2 | "
        f"dT_skull={cb.get('bioheat_dt_skull_c')} C"
    )
    pa = res.get('phased_array')
    if isinstance(pa, dict):
        print(
            f"  128-Ch PA: job_id={pa.get('job_id')} | "
            f"skull_hotspot=-{pa.get('skull_hotspot_reduction_pct')}% | "
            f"target_gain=+{pa.get('target_pressure_gain_pct')}% | FSR={pa.get('fsr_gain_x')}x"
        )
    kw = res.get('kwave_verify')
    if isinstance(kw, dict):
        km = kw.get('metrics') or {}
        print(
            f"  k-Wave 3D: verify_id={kw.get('verify_id')} | verdict={kw.get('verdict')} | "
            f"peak={km.get('intracranial_peak_mpa')} MPa | {km.get('elapsed_seconds') or km.get('elapsed_s')}s"
        )
    if saved_files:
        print('  Saved    :')
        for sf in saved_files:
            print(f'    - {sf}')
    return 0


def cmd_phased_array(client: SynriseClient, args: argparse.Namespace) -> int:
    payload: dict[str, Any] = {
        'frequency_hz': float(args.freq_khz) * 1000.0,
        'n_elements': int(args.n_elements),
        'skull_weight': float(args.skull_weight),
        'dual_target': bool(args.dual_target),
        'n_iters': int(args.iters),
    }
    if args.dicom_id:
        payload['dicom_id'] = args.dicom_id
    elif args.case_id:
        payload['case_id'] = args.case_id

    res = client.request_json('POST', '/api/v2/clinical/diff-cbs/optimize', json_body=payload, timeout=180)
    job_id = res.get('job_id')
    saved_files: list[str] = []
    if args.out_dir and job_id:
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        compact = {k: v for k, v in res.items() if not k.endswith('_b64')}
        j_meta = out_dir / f'{job_id}_summary.json'
        j_meta.write_text(json.dumps(compact, indent=2, ensure_ascii=False), encoding='utf-8')
        saved_files.append(str(j_meta))

        _, _, raw_json = client.request_raw(
            'GET', f'/api/v2/clinical/diff-cbs/transducer.json?job_id={urllib.parse.quote(str(job_id))}', timeout=60
        )
        p_json = out_dir / f'{job_id}_transducer_lps_v1.json'
        p_json.write_bytes(raw_json)
        saved_files.append(str(p_json))

        _, _, raw_csv = client.request_raw(
            'GET', f'/api/v2/clinical/diff-cbs/transducer.csv?job_id={urllib.parse.quote(str(job_id))}', timeout=60
        )
        p_csv = out_dir / f'{job_id}_drive_table.csv'
        p_csv.write_bytes(raw_csv)
        saved_files.append(str(p_csv))

        for key in ('comparison_png_b64', 'slice_png_b64', 'plot_png_b64'):
            png = _decode_b64_png(res.get(key) or '')
            if png:
                p_png = out_dir / f'{job_id}_comparison.png'
                p_png.write_bytes(png)
                saved_files.append(str(p_png))
                break

    if args.json:
        compact = {k: v for k, v in res.items() if not k.endswith('_b64')}
        compact['saved_files'] = saved_files
        _emit(compact, True)
        return 0

    m = res.get('metrics') or {}
    print(f"[PHASED-ARRAY OK] job_id={job_id} | {args.n_elements}ch @ {args.freq_khz:.0f} kHz | dual_target={args.dual_target}")
    print(f"  Case      : {res.get('case_label')}")
    print(
        f"  Metrics   : skull_hotspot=-{m.get('skull_hotspot_reduction_pct')}% | "
        f"target_gain=+{m.get('target_pressure_gain_pct')}% | FSR={m.get('fsr_gain_x')}x "
        f"(device={m.get('device')}, iters={m.get('autograd_iters')})"
    )
    if saved_files:
        print('  Saved     :')
        for sf in saved_files:
            print(f'    - {sf}')
    return 0


def cmd_kwave_verify(client: SynriseClient, args: argparse.Namespace) -> int:
    payload: dict[str, Any] = {'frequency_hz': float(args.freq_khz) * 1000.0}
    if args.dicom_id:
        payload['dicom_id'] = args.dicom_id
    elif args.case_id:
        payload['case_id'] = args.case_id
    if args.casebook_id:
        payload['casebook_id'] = args.casebook_id

    res = client.request_json('POST', '/api/v2/clinical/kwave-verify/run', json_body=payload, timeout=240)
    saved_files: list[str] = []
    if args.out_dir:
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        vid = res.get('verify_id', 'kwave')
        compact = {k: v for k, v in res.items() if not k.endswith('_b64')}
        jp = out_dir / f'{vid}_metrics.json'
        jp.write_text(json.dumps(compact, indent=2, ensure_ascii=False), encoding='utf-8')
        saved_files.append(str(jp))
        png = _decode_b64_png(res.get('slice_png_b64') or '')
        if png:
            pp = out_dir / f'{vid}_slice.png'
            pp.write_bytes(png)
            saved_files.append(str(pp))

    if args.json:
        compact = {k: v for k, v in res.items() if not k.endswith('_b64')}
        compact['saved_files'] = saved_files
        _emit(compact, True)
        return 0

    m = res.get('metrics') or {}
    print(f"[KWAVE 3D OK] verify_id={res.get('verify_id')} | verdict={res.get('verdict')}")
    print(
        f"  Peak={m.get('intracranial_peak_mpa')} MPa | elapsed={m.get('elapsed_seconds')}s | "
        f"case={res.get('case_id')} @ {args.freq_khz:.0f} kHz"
    )
    for sf in saved_files:
        print(f'  Saved : {sf}')
    return 0


def cmd_casebooks(client: SynriseClient, args: argparse.Namespace) -> int:
    if args.action == 'list':
        doc = client.request_json('GET', '/api/v2/clinical/casebook/list', timeout=30)
        if args.json:
            _emit(doc, True)
            return 0
        rows = doc.get('casebooks') or doc.get('records') or []
        print(f"=== Patient Casebooks ({len(rows)} total) ===")
        for r in rows[: args.limit]:
            print(
                f"  {r.get('casebook_id')} | {r.get('patient_alias') or r.get('case_id')} | "
                f"{r.get('target_id')} @ {int(round(float(r.get('frequency_hz') or 0)/1000))}kHz | "
                f"FDA={r.get('fda_verdict')} | status={r.get('signoff_status') or r.get('status')}"
            )
        return 0

    if args.action == 'dossier':
        if not args.casebook_id:
            raise SystemExit('[ERROR] --casebook-id is required for dossier export.')
        _, _, raw = client.request_raw(
            'GET', f'/api/v2/clinical/casebook/dossier.html?casebook_id={urllib.parse.quote(args.casebook_id)}', timeout=60
        )
        out_p = Path(args.out or f'dossier_{args.casebook_id}.html')
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_bytes(raw)
        if args.json:
            _emit({'ok': True, 'casebook_id': args.casebook_id, 'path': str(out_p), 'bytes': len(raw)}, True)
        else:
            print(f"[DOSSIER SAVED] {out_p} ({len(raw)/1024:.1f} KB)")
        return 0

    if args.action == 'signoff':
        if not args.casebook_id:
            raise SystemExit('[ERROR] --casebook-id is required for signoff.')
        res = client.request_json(
            'POST',
            '/api/v2/clinical/casebook/signoff',
            json_body={
                'casebook_id': args.casebook_id,
                'status': args.status,
                'signer_role': args.role,
                'notes': args.notes or '',
            },
            timeout=30,
        )
        if args.json:
            _emit(res, True)
        else:
            print(f"[SIGNOFF OK] {args.casebook_id} | role={args.role} | status={args.status}")
        return 0

    raise SystemExit(f'[ERROR] Unknown casebooks action: {args.action}')


def cmd_leaderboard(client: SynriseClient, args: argparse.Namespace) -> int:
    doc = client.request_json('GET', '/api/v2/benchmark/leaderboard', timeout=30)
    if args.json:
        _emit(doc, True)
        return 0
    rows = doc.get('rows') or []
    if args.cohort:
        rows = [r for r in rows if r.get('cohort_id') == args.cohort]
    print(f"=== Synrise Model Leaderboard ({len(rows)} models) ===")
    for r in rows:
        name = str(r.get('name') or r.get('model_id') or '')[:34]
        cid = str(r.get('cohort_id') or '')
        b_dice = r.get('babel_dice')
        p_dice = r.get('public_dice')
        foc = r.get('babel_focus_mm') if r.get('babel_focus_mm') is not None else r.get('public_focus_mm')
        gate = r.get('gate_status') or '-'
        comm = 'COMM' if r.get('commercial_deployable') else 'NC'
        d_str = f'{b_dice:.4f}' if isinstance(b_dice, (int, float)) else (f'{p_dice:.4f}(pub)' if isinstance(p_dice, (int, float)) else '-')
        f_str = f'{foc:.2f}mm' if isinstance(foc, (int, float)) else '-'
        print(f"  - {name:<34} | {cid:<16} | Dice={d_str:<11} | foc={f_str:<7} | gate={gate:<7} | {comm}")
    return 0


def _build_fp16_submission_zip(
    pred_dir: Path,
    *,
    model_id: str,
    name: str,
    author: str,
    cohort_id: str,
    pressure_kind: str,
    unit: str,
    paradigm: str,
    typical_ms: float,
    mlflow_run_id: str = '',
    use_fp16: bool = True,
) -> tuple[bytes, dict[str, Any]]:
    try:
        import numpy as np
    except ImportError as exc:
        raise SystemExit('[ERROR] `numpy` is required for `submit-model` FP16 packing. Install with `pip install numpy`.') from exc

    files = sorted([p for p in pred_dir.rglob('*') if p.is_file() and p.suffix.lower() in ('.npy', '.npz')])
    if not files:
        raise SystemExit(f'[ERROR] No .npy or .npz prediction files found in {pred_dir}')

    cases: dict[str, str] = {}
    expected_shape: list[int] | None = None
    dimensions = 3
    raw_total = 0
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            raw_total += f.stat().st_size
            if f.suffix.lower() == '.npy':
                arr = np.asarray(np.load(f, allow_pickle=False), dtype=np.float32)
            else:
                with np.load(f, allow_pickle=False) as d:
                    key = next((k for k in ('p_max', 'pred', 'pressure', 'arr_0') if k in d), d.files[0])
                    arr = np.asarray(d[key], dtype=np.float32)
            if not np.isfinite(arr).all():
                raise SystemExit(f'[ERROR] Non-finite values (NaN/Inf) in {f.name}')
            arr = np.maximum(arr, 0.0)
            if expected_shape is None:
                expected_shape = [int(x) for x in arr.shape]
                dimensions = int(arr.ndim)
            stem = f.stem
            case_key = stem.replace('__', '/') if cohort_id == 'tfuscapes-3d' else stem
            rel_name = f'predictions/{stem}.npz'
            npz_buf = io.BytesIO()
            if use_fp16:
                scale = float(arr.max())
                norm_fp16 = (arr / max(scale, 1e-12)).astype(np.float16) if scale > 0.0 else arr.astype(np.float16)
                np.savez_compressed(npz_buf, p_max=norm_fp16, p_scale=np.float32(scale))
            else:
                np.savez_compressed(npz_buf, p_max=arr.astype(np.float32))
            zf.writestr(rel_name, npz_buf.getvalue())
            cases[rel_name] = case_key

        manifest: dict[str, Any] = {
            'schema_version': 'tfus-io-v2',
            'id': model_id,
            'name': name,
            'author': author,
            'paradigm': paradigm,
            'cohort_id': cohort_id,
            'dimensions': dimensions,
            'expected_shape': expected_shape or [220, 163, 163],
            'pressure_kind': pressure_kind,
            'unit': unit,
            'storage_dtype': 'float16_npz' if use_fp16 else 'float32_npz',
            'typical_ms': typical_ms,
            'cases': cases,
        }
        if mlflow_run_id:
            ml_meta: dict[str, Any] = {
                'run_id': mlflow_run_id,
                'model_uri': f'runs:/{mlflow_run_id}/model',
            }
            ml_uri = os.environ.get('SYNRISE_MLFLOW_URI', '').strip()
            if ml_uri:
                ml_meta['tracking_uri'] = ml_uri
            manifest['mlflow'] = ml_meta
        zf.writestr('submission.json', json.dumps(manifest, indent=2, ensure_ascii=False))

    zip_bytes = buf.getvalue()
    manifest['_pack_stats'] = {
        'cases': len(cases),
        'raw_bytes': raw_total,
        'zip_bytes': len(zip_bytes),
        'compression_ratio': round(raw_total / max(len(zip_bytes), 1), 2),
    }
    return zip_bytes, manifest


def cmd_submit_model(client: SynriseClient, args: argparse.Namespace) -> int:
    model_id = args.id or f'custom-{uuid.uuid4().hex[:8]}'
    zip_bytes, manifest = _build_fp16_submission_zip(
        Path(args.dir),
        model_id=model_id,
        name=args.name,
        author=args.author,
        cohort_id=args.cohort,
        pressure_kind=args.pressure_kind,
        unit=args.unit,
        paradigm=args.paradigm,
        typical_ms=float(args.typical_ms),
        mlflow_run_id=args.mlflow_run_id or '',
        use_fp16=not args.fp32,
    )
    if args.out_zip:
        out_p = Path(args.out_zip)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_bytes(zip_bytes)
        out = {'ok': True, 'mode': 'pack_only', 'out_zip': str(out_p), 'pack_stats': manifest['_pack_stats']}
        if args.json:
            _emit(out, True)
        else:
            st = manifest['_pack_stats']
            print(
                f"[PACKED] {st['cases']} cases | {st['raw_bytes']/1e6:.2f} MB -> {st['zip_bytes']/1e6:.2f} MB "
                f"({st['compression_ratio']}x) | saved={out_p}"
            )
        return 0

    body, ctype = _multipart_body('file', f'{model_id}.zip', zip_bytes)
    insp = client.request_json('POST', '/api/v2/models/submissions/inspect', raw_body=body, content_type=ctype, timeout=180)
    result: dict[str, Any] = {'pack_stats': manifest['_pack_stats'], 'inspect': insp, 'committed': False}

    if args.commit:
        commit_payload = {
            'staging_id': insp['staging_id'],
            'id': model_id,
            'name': args.name,
            'author': args.author,
            'cohort_id': args.cohort,
            'paradigm': args.paradigm,
            'pressure_kind': args.pressure_kind,
            'unit': args.unit,
            'typical_ms': float(args.typical_ms),
            'strict_mode': True,
        }
        res = client.request_json('POST', '/api/v2/models/submissions/commit', json_body=commit_payload, timeout=180)
        result['committed'] = True
        result['commit'] = res

    if args.json:
        _emit(result, True)
        return 0

    st = manifest['_pack_stats']
    print(f"[PACKED] {st['cases']} cases | {st['raw_bytes']/1e6:.2f} MB -> {st['zip_bytes']/1e6:.2f} MB ({st['compression_ratio']}x)")
    print(
        f"[INSPECT] staging_id={insp.get('staging_id')} | strict_ready={insp.get('strict_ready')} | "
        f"tensors={len(insp.get('tensor_files') or [])}"
    )
    if args.commit:
        print(f"[COMMITTED] model_id={model_id} -> leaderboard updated!")
    else:
        print('[DRY-RUN] Inspect only (not committed). Pass `--commit` to publish onto the leaderboard.')
    return 0


def cmd_samd_export(client: SynriseClient, args: argparse.Namespace) -> int:
    _, _, raw = client.request_raw('GET', '/api/v2/clinical/samd/dhf-bundle.zip', timeout=90)
    out_p = Path(args.out)

    verified = 0
    mismatches: list[str] = []
    missing_entries: list[str] = []
    files_list: list[str] = []
    manifest_present = False
    with zipfile.ZipFile(io.BytesIO(raw), 'r') as zf:
        files_list = zf.namelist()
        if 'MANIFEST_SHA256.json' in files_list:
            manifest_present = True
            man = json.loads(zf.read('MANIFEST_SHA256.json').decode('utf-8'))
            entries = man.get('files') or man.get('sha256') or {}
            if isinstance(entries, dict):
                for fname, expected in entries.items():
                    exp_hex = expected.get('sha256') if isinstance(expected, dict) else str(expected)
                    if fname not in files_list:
                        missing_entries.append(fname)
                    else:
                        actual = hashlib.sha256(zf.read(fname)).hexdigest()
                        if actual.lower() == exp_hex.lower():
                            verified += 1
                        else:
                            mismatches.append(fname)
            elif isinstance(entries, list):
                for item in entries:
                    fname = item.get('file') or item.get('filename') or item.get('name')
                    exp_hex = str(item.get('sha256') or '')
                    if fname:
                        if fname not in files_list:
                            missing_entries.append(fname)
                        else:
                            actual = hashlib.sha256(zf.read(fname)).hexdigest()
                            if actual.lower() == exp_hex.lower():
                                verified += 1
                            else:
                                mismatches.append(fname)

    ok = manifest_present and verified > 0 and len(mismatches) == 0 and len(missing_entries) == 0
    if ok:
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_bytes(raw)

    out = {
        'ok': ok,
        'path': str(out_p) if ok else '',
        'bytes': len(raw),
        'file_count': len(files_list),
        'files': files_list,
        'manifest_present': manifest_present,
        'sha256_verified': verified,
        'mismatches': mismatches,
        'missing_entries': missing_entries,
    }
    if args.json:
        _emit(out, True)
    else:
        tag = 'SAMD DHF SAVED' if ok else 'SAMD DHF VERIFICATION FAILED'
        print(f"[{tag}] {out_p if ok else '(not saved)'} ({len(raw)/1024:.1f} KB, {len(files_list)} files)")
        print(f"  SHA-256 Check : manifest={manifest_present}, verified={verified}, mismatches={len(mismatches)}, missing={len(missing_entries)}")
        for f in files_list:
            print(f'    - {f}')
    return 0 if ok else 2


def cmd_hardware_export(client: SynriseClient, args: argparse.Namespace) -> int:
    q = urllib.parse.urlencode({'job_id': args.job_id, 'vendor': args.vendor, 'hv_vpp': args.hv_vpp})
    _, hdrs, raw = client.request_raw('GET', f'/api/v2/clinical/hardware/drive-export?{q}', timeout=60)
    ext = 'csv' if args.vendor in ('synrise_fpga', 'csv') else 'json'
    out_p = Path(args.out or f'{args.job_id}-{args.vendor}.{ext}')
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()[:16]
    out = {'ok': True, 'job_id': args.job_id, 'vendor': args.vendor, 'path': str(out_p), 'bytes': len(raw), 'sha256': sha}
    if args.json:
        _emit(out, True)
    else:
        print(f"[HARDWARE EXPORT OK] {args.vendor} -> {out_p} ({len(raw)/1024:.1f} KB, sha256={sha})")
    return 0


def cmd_hydrophone_calibrate(client: SynriseClient, args: argparse.Namespace) -> int:
    if args.scan_csv:
        p = Path(args.scan_csv)
        if not p.is_file():
            raise SystemExit(f'[ERROR] Scan CSV not found: {p}')
        boundary = f'----SynriseBoundary{uuid.uuid4().hex}'
        fields = {
            'job_id': args.job_id,
            'target_peak_mpa': str(args.target_mpa),
            'water_temp_c': str(args.water_temp_c),
            'hydrophone_sn': args.hydrophone_sn,
        }
        parts: list[bytes] = []
        for k, v in fields.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode('utf-8'))
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="scan_csv"; filename="{p.name}"\r\n'
            f'Content-Type: text/csv\r\n\r\n'.encode('utf-8')
        )
        parts.append(p.read_bytes())
        parts.append(f'\r\n--{boundary}--\r\n'.encode('utf-8'))
        res = client.request_json(
            'POST',
            '/api/v2/clinical/hardware/closed-loop-calibrate',
            raw_body=b''.join(parts),
            content_type=f'multipart/form-data; boundary={boundary}',
            timeout=90,
        )
    else:
        payload: dict[str, Any] = {
            'job_id': args.job_id,
            'target_peak_mpa': float(args.target_mpa),
            'water_temp_c': float(args.water_temp_c),
            'hydrophone_sn': args.hydrophone_sn,
        }
        if args.measured_mpa is not None:
            payload['measured_peak_mpa'] = float(args.measured_mpa)
        if args.shift_mm:
            vals = [float(x) for x in args.shift_mm.split(',')]
            if len(vals) != 3:
                raise SystemExit('[ERROR] --shift-mm must be dx,dy,dz (e.g. 0.4,-0.3,1.4)')
            payload['shift_xyz_mm'] = vals
        res = client.request_json('POST', '/api/v2/clinical/hardware/closed-loop-calibrate', json_body=payload, timeout=90)

    saved: list[str] = []
    cal_id = res.get('cal_id')
    if args.out_dir and cal_id:
        od = Path(args.out_dir)
        od.mkdir(parents=True, exist_ok=True)
        for v, ext in (('synrise_fpga', 'csv'), ('verasonics', 'json'), ('sonic_tpo', 'json')):
            q = urllib.parse.urlencode({'job_id': cal_id, 'vendor': v})
            _, _, raw = client.request_raw('GET', f'/api/v2/clinical/hardware/drive-export?{q}', timeout=60)
            fp = od / f'{cal_id}_{v}.{ext}'
            fp.write_bytes(raw)
            saved.append(str(fp))
        _, _, cert_html = client.request_raw(
            'GET', f'/api/v2/clinical/hardware/calibration-cert.html?cal_id={urllib.parse.quote(str(cal_id))}', timeout=60
        )
        cp = od / f'{cal_id}_certificate.html'
        cp.write_bytes(cert_html)
        saved.append(str(cp))

    if args.json:
        _emit({**res, 'saved_files': saved}, True)
        return 0
    m = res.get('metrics') or {}
    print(f"[CLOSED-LOOP CAL OK] cal_id={cal_id} (from {res.get('source_job_id')}) | verdict={m.get('verdict')}")
    print(
        f"  Focus    : {m.get('pre_shift_norm_mm')} mm -> residual {m.get('post_predicted_residual_mm')} mm "
        f"(mean |dphi|={m.get('mean_abs_phase_corr_deg')} deg)"
    )
    print(
        f"  Pressure : meas={m.get('measured_peak_mpa')} MPa | gain={m.get('applied_amp_gain_factor')}x "
        f"(clamped={m.get('safety_clamped')}) -> post={m.get('predicted_post_peak_mpa')} MPa (MI={m.get('predicted_post_mi')})"
    )
    for sf in saved:
        print(f'  Saved    : {sf}')
    return 0


def _multipart_form(fields: dict[str, str], files: list[tuple[str, str, bytes, str]]) -> tuple[bytes, str]:
    b = f'----SynriseBoundary{uuid.uuid4().hex}'
    parts: list[bytes] = []
    for k, v in fields.items():
        if v is None or v == '':
            continue
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode('utf-8'))
    for ffield, fname, fbytes, ctype in files:
        parts.append(
            f'--{b}\r\nContent-Disposition: form-data; name="{ffield}"; filename="{fname}"\r\n'
            f'Content-Type: {ctype}\r\n\r\n'.encode('utf-8')
        )
        parts.append(fbytes)
        parts.append(b'\r\n')
    parts.append(f'--{b}--\r\n'.encode('utf-8'))
    return b''.join(parts), f'multipart/form-data; boundary={b}'


def cmd_mri_sct(client: SynriseClient, args: argparse.Namespace) -> int:
    if args.action == 'status':
        res = client.request_json('GET', '/api/v2/clinical/mri-sct/status', timeout=30)
        if args.json:
            _emit(res, True)
        else:
            print(f"[MRI->sCT STATUS] ready={res.get('ready')} | samples={len(res.get('samples') or [])} | ood_guard={res.get('ood_guard')}")
        return 0

    fields = {'sample_id': args.sample_id or ''}
    files: list[tuple[str, str, bytes, str]] = []
    if args.mr_file:
        p = Path(args.mr_file)
        if not p.is_file():
            raise SystemExit(f'[ERROR] MRI file not found: {p}')
        files.append(('mr_file', p.name, p.read_bytes(), 'application/gzip'))
    body, ctype = _multipart_form(fields, files)
    res = client.request_json('POST', '/api/v2/clinical/mri-sct/run', raw_body=body, content_type=ctype, timeout=180)
    saved: list[str] = []
    jid = res.get('job_id') or res.get('sct_job_id')
    if args.out_dir and jid:
        od = Path(args.out_dir)
        od.mkdir(parents=True, exist_ok=True)
        try:
            _, _, nii_raw = client.request_raw('GET', f'/api/v2/clinical/mri-sct/download?job_id={urllib.parse.quote(str(jid))}', timeout=120)
            np_out = od / f'{jid}_sct.nii.gz'
            np_out.write_bytes(nii_raw)
            saved.append(str(np_out))
        except SystemExit:
            pass
    if args.json:
        compact = {k: v for k, v in res.items() if not k.endswith('_b64')}
        compact['saved_files'] = saved
        _emit(compact, True)
        return 0
    ood = res.get('ood_gate') or res.get('ood') or {}
    print(f"[MRI->sCT OK] job_id={jid} | ood={ood.get('status') or ood.get('verdict')} | metrics={json.dumps(res.get('metrics') or {}, ensure_ascii=False)[:180]}")
    for sf in saved:
        print(f'  Saved : {sf}')
    return 0


def cmd_screen_window(client: SynriseClient, args: argparse.Namespace) -> int:
    fields = {
        'case_id': args.case_id or '',
        'sct_job_id': args.sct_job_id or '',
        'duty_cycle': str(args.duty_cycle),
        'sonication_s': str(args.sonication_s),
        'target_pressure_mpa': str(args.target_mpa),
        'skull_limit_mpa': str(args.skull_limit_mpa),
    }
    files: list[tuple[str, str, bytes, str]] = []
    if args.ct_file:
        p = Path(args.ct_file)
        if not p.is_file():
            raise SystemExit(f'[ERROR] CT file not found: {p}')
        files.append(('ct_file', p.name, p.read_bytes(), 'application/gzip'))
    body, ctype = _multipart_form(fields, files)
    res = client.request_json('POST', '/api/v2/clinical/screen-window', raw_body=body, content_type=ctype, timeout=120)
    saved = ''
    rid = res.get('report_id')
    if args.out_html and rid:
        _, _, hraw = client.request_raw('GET', f'/api/v2/clinical/report.html?report_id={urllib.parse.quote(str(rid))}', timeout=60)
        hp = Path(args.out_html)
        hp.parent.mkdir(parents=True, exist_ok=True)
        hp.write_bytes(hraw)
        saved = str(hp)
    if args.json:
        compact = {k: v for k, v in res.items() if not k.endswith('_b64')}
        compact['saved_html'] = saved
        _emit(compact, True)
        return 0
    print(f"[WINDOW SCREEN OK] report_id={rid} | verdict={res.get('verdict') or (res.get('summary') or {}).get('verdict')} | sdr={res.get('sdr') or (res.get('skull_metrics') or {}).get('sdr')}")
    if saved:
        print(f'  Report : {saved}')
    return 0


def cmd_cohort_screen(client: SynriseClient, args: argparse.Namespace) -> int:
    res = client.request_json('POST', '/api/v2/clinical/cohort/screen', json_body={'max_cases': int(args.max_cases)}, timeout=180)
    saved: list[str] = []
    cid = res.get('cohort_id')
    if args.out_dir and cid:
        od = Path(args.out_dir)
        od.mkdir(parents=True, exist_ok=True)
        for fmt in ('csv', 'html'):
            _, _, raw = client.request_raw('GET', f'/api/v2/clinical/cohort/report.{fmt}?cohort_id={urllib.parse.quote(str(cid))}', timeout=60)
            fp = od / f'{cid}_cohort.{fmt}'
            fp.write_bytes(raw)
            saved.append(str(fp))
    if args.json:
        _emit({**res, 'saved_files': saved}, True)
        return 0
    s = res.get('summary') or {}
    print(f"[COHORT SCREEN OK] cohort_id={cid} | total={s.get('total') or len(res.get('rows') or [])} | favorable={s.get('favorable')} | borderline={s.get('borderline')}")
    for sf in saved:
        print(f'  Saved : {sf}')
    return 0


def cmd_bioheat(client: SynriseClient, args: argparse.Namespace) -> int:
    case_id = args.case_id
    if not case_id and not args.plan_id:
        cases = (client.request_json('GET', '/api/v2/clinical/cases', timeout=20).get('cases') or [])
        if cases:
            case_id = str(cases[0].get('id') or '')
    if args.optimize_fda:
        payload: dict[str, Any] = {
            'frequency_hz': float(args.freq_khz) * 1000.0,
            'target_brain_mpa': float(args.target_mpa),
            'n_trains': int(args.n_trains),
            'cool_s': float(args.cool_s),
        }
        if args.plan_id:
            payload['plan_id'] = args.plan_id
        if case_id:
            payload['case_id'] = case_id
        res = client.request_json('POST', '/api/v2/clinical/safety/optimize-protocol', json_body=payload, timeout=90)
        if args.json:
            _emit({k: v for k, v in res.items() if not k.endswith('_b64')}, True)
        else:
            print(f"[FDA SAFETY OPT OK] overall={res.get('overall') or (res.get('fda_itrusst_matrix') or {}).get('overall')}")
        return 0

    payload = {
        'frequency_hz': float(args.freq_khz) * 1000.0,
        'duty_cycle': float(args.duty_cycle),
        'on_s': float(args.on_s),
        'cool_s': float(args.cool_s),
        'n_trains': int(args.n_trains),
    }
    if args.plan_id:
        payload['plan_id'] = args.plan_id
    if case_id:
        payload['case_id'] = case_id
    res = client.request_json('POST', '/api/v2/clinical/bioheat3d/run', json_body=payload, timeout=120)
    if args.json:
        _emit({k: v for k, v in res.items() if not k.endswith('_b64')}, True)
        return 0
    m = res.get('metrics') or {}
    print(f"[BIOHEAT 3D OK] dT_skull={m.get('skull_peak_dt_c') or m.get('max_skull_dt_c')} C | dT_brain={m.get('brain_peak_dt_c') or m.get('max_brain_dt_c')} C | cem43={m.get('cem43_max_min')}")
    return 0


def cmd_nav_export(client: SynriseClient, args: argparse.Namespace) -> int:
    q = urllib.parse.urlencode({'plan_id': args.plan_id, 'vendor': args.vendor})
    _, hdrs, raw = client.request_raw('GET', f'/api/v2/clinical/navigation/export?{q}', timeout=60)
    out_p = Path(args.out or f'{args.plan_id}_{args.vendor}_nav.txt')
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_bytes(raw)
    if args.json:
        _emit({'ok': True, 'plan_id': args.plan_id, 'vendor': args.vendor, 'path': str(out_p), 'bytes': len(raw)}, True)
    else:
        print(f"[NAV EXPORT OK] vendor={args.vendor} -> {out_p} ({len(raw)/1024:.1f} KB)")
    return 0


def cmd_dataset_compiler(client: SynriseClient, args: argparse.Namespace) -> int:
    if args.action == 'sources':
        res = client.request_json('GET', '/api/v2/datasets/compiler/sources', timeout=30)
        if args.json:
            _emit(res, True)
        else:
            srcs = res.get('sources') or res.get('simulations') or []
            print(f"[COMPILER SOURCES] count={len(srcs)}")
        return 0
    body: dict[str, Any] = {
        'simulation_ids': [s.strip() for s in args.sim_ids.split(',') if s.strip()] if args.sim_ids else [],
        'recipe_id': args.recipe,
        'commercial_only': not args.include_noncommercial,
    }
    if getattr(args, 'grid_size', None) is not None:
        body['grid_size'] = int(args.grid_size)
    if args.action == 'preview':
        res = client.request_json('POST', '/api/v2/datasets/compiler/preview', json_body=body, timeout=60)
        if args.json:
            _emit(res, True)
        else:
            print(f"[COMPILER PREVIEW] recipe={args.recipe} | commercial_only={body['commercial_only']} | {json.dumps(res, ensure_ascii=False)[:220]}")
        return 0
    _, _, raw = client.request_raw('POST', '/api/v2/datasets/compiler/export.zip', json_body=body, timeout=180)
    out_p = Path(args.out or f'synrise_compiled_{args.recipe}.zip')
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_bytes(raw)
    if args.json:
        _emit({'ok': True, 'path': str(out_p), 'bytes': len(raw)}, True)
    else:
        print(f"[COMPILER EXPORT OK] {out_p} ({len(raw)/1024:.1f} KB)")
    return 0


def cmd_mlflow(client: SynriseClient, args: argparse.Namespace) -> int:
    if args.action == 'sync':
        res = client.request_json('POST', '/api/v2/mlflow/sync', timeout=90)
    else:
        res = client.request_json('GET', '/api/v2/mlflow/status', timeout=30)
    if args.json:
        _emit(res, True)
    else:
        c = res.get('counts') or {}
        print(f"[MLFLOW {args.action.upper()}] synced={c.get('synced')}/{c.get('total')} | pending={c.get('pending')} | last_sync={res.get('last_sync_utc')}")
    return 0


def cmd_cross_solver(client: SynriseClient, args: argparse.Namespace) -> int:
    res = client.request_json('GET', '/api/v2/benchmark/cross-solver', timeout=30)
    saved: list[str] = []
    if args.out_dir:
        od = Path(args.out_dir)
        od.mkdir(parents=True, exist_ok=True)
        _, _, hraw = client.request_raw('GET', '/api/v2/benchmark/cross-solver/report.html', timeout=60)
        hp = od / 'cross_solver_vv_report.html'
        hp.write_bytes(hraw)
        saved.append(str(hp))
    if args.json:
        _emit({**res, 'saved_files': saved}, True)
    else:
        print(f"[CROSS-SOLVER] {json.dumps({k: v for k, v in res.items() if k != 'cases'}, ensure_ascii=False)[:260]}")
        for sf in saved:
            print(f'  Saved : {sf}')
    return 0


def cmd_audit_log(client: SynriseClient, args: argparse.Namespace) -> int:
    _, _, raw = client.request_raw('GET', '/api/v2/clinical/audit-log.csv', timeout=60)
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_bytes(raw)
    if args.json:
        _emit({'ok': True, 'path': str(out_p), 'bytes': len(raw)}, True)
    else:
        print(f"[AUDIT LOG SAVED] {out_p} ({len(raw)/1024:.1f} KB)")
    return 0


def cmd_train(client: SynriseClient, args: argparse.Namespace) -> int:
    if args.action == 'catalog':
        res = client.request_json('GET', '/api/v2/multimodal/catalog', timeout=30)
        if args.json:
            _emit(res, True)
        else:
            print('=== Multimodal Training Blueprints ===')
            for bp in res.get('training_blueprints') or []:
                print(f"  - {bp['id']:<28} | {bp['title']} | metric={bp['primary_metric']}")
        return 0
    if args.action == 'list':
        res = client.request_json('GET', '/api/v2/multimodal/train/jobs', timeout=30)
        if args.json:
            _emit(res, True)
        else:
            jobs = res.get('jobs') or []
            print(f'=== Multimodal GPU Training Jobs ({len(jobs)}) ===')
            for j in jobs[:15]:
                print(f"  {j.get('job_id')} | {j.get('blueprint'):<26} | {j.get('status'):<10} | ep={j.get('epoch')}/{j.get('total_epochs')} | best={j.get('best_metric')} | {j.get('device')}")
        return 0
    if args.action == 'status':
        if not args.job_id:
            raise SystemExit('[ERROR] --job-id is required for `train status`.')
        res = client.request_json('GET', f'/api/v2/multimodal/train/jobs/{urllib.parse.quote(args.job_id)}', timeout=30)
        if args.json:
            _emit(res, True)
        else:
            print(f"[TRAIN {res.get('status','').upper()}] {res.get('job_id')} | {res.get('blueprint')} | ep={res.get('epoch')}/{res.get('total_epochs')} | best={res.get('best_metric')} ({res.get('metric_name')}) | {res.get('device')}")
        return 0
    if args.action == 'cancel':
        if not args.job_id:
            raise SystemExit('[ERROR] --job-id is required for `train cancel`.')
        res = client.request_json('POST', f'/api/v2/multimodal/train/jobs/{urllib.parse.quote(args.job_id)}/cancel', timeout=30)
        if args.json:
            _emit(res, True)
        else:
            print(f"[TRAIN CANCELLED] {res.get('job_id')} -> status={res.get('status')}")
        return 0

    # start
    payload = {
        'blueprint': args.blueprint,
        'name': args.name or '',
        'epochs': int(args.epochs),
        'lr': float(args.lr),
        'seed': int(args.seed),
        'dataset_tier': args.dataset_tier,
        'allow_noncommercial_research': bool(args.allow_noncommercial_research),
    }
    res = client.request_json('POST', '/api/v2/multimodal/train/start', json_body=payload, timeout=60)
    jid = res.get('job_id')
    if args.wait and jid:
        for _ in range(120):
            time.sleep(1.5)
            res = client.request_json('GET', f'/api/v2/multimodal/train/jobs/{urllib.parse.quote(str(jid))}', timeout=30)
            if res.get('status') in ('completed', 'failed', 'cancelled'):
                break
    if args.json:
        _emit(res, True)
    else:
        print(f"[TRAIN {str(res.get('status')).upper()}] job_id={jid} | blueprint={res.get('blueprint')} | ep={res.get('epoch')}/{res.get('total_epochs')} | best={res.get('best_metric')} | device={res.get('device')} | elapsed={res.get('elapsed_seconds')}s")
    return 0


def cmd_signal_analyze(client: SynriseClient, args: argparse.Namespace) -> int:
    if args.csv:
        p = Path(args.csv)
        if not p.is_file():
            raise SystemExit(f'[ERROR] Signal CSV not found: {p}')
        fields = {
            'modality': args.modality,
            'casebook_id': args.casebook_id or '',
            'acoustic_peak_mpa': str(args.acoustic_mpa),
            'acoustic_ispta_mw_cm2': str(args.ispta),
            'sim_dt_c': str(args.sim_dt_c),
            'fs_hz': str(args.fs_hz),
        }
        body, ctype = _multipart_form(fields, [('signal_csv', p.name, p.read_bytes(), 'text/csv')])
        res = client.request_json('POST', '/api/v2/multimodal/signals/analyze', raw_body=body, content_type=ctype, timeout=90)
    else:
        payload: dict[str, Any] = {
            'modality': args.modality,
            'casebook_id': args.casebook_id or '',
            'acoustic_peak_mpa': float(args.acoustic_mpa),
            'acoustic_ispta_mw_cm2': float(args.ispta),
            'sim_dt_c': float(args.sim_dt_c),
            'fs_hz': float(args.fs_hz),
        }
        if args.fmri_peak_mm:
            payload['fmri_peak_xyz_mm'] = [float(x) for x in args.fmri_peak_mm.split(',')]
        if args.sim_focus_mm:
            payload['sim_focus_xyz_mm'] = [float(x) for x in args.sim_focus_mm.split(',')]
        res = client.request_json('POST', '/api/v2/multimodal/signals/analyze', json_body=payload, timeout=90)

    saved: list[str] = []
    if args.out_dir:
        od = Path(args.out_dir)
        od.mkdir(parents=True, exist_ok=True)
        aid = res.get('analysis_id', args.modality)
        compact = {k: v for k, v in res.items() if not k.endswith('_b64')}
        jp = od / f'{aid}_{args.modality}.json'
        jp.write_text(json.dumps(compact, indent=2, ensure_ascii=False), encoding='utf-8')
        saved.append(str(jp))
        png = _decode_b64_png(res.get('plot_png_b64') or '')
        if png:
            pp = od / f'{aid}_{args.modality}.png'
            pp.write_bytes(png)
            saved.append(str(pp))

    if args.json:
        compact = {k: v for k, v in res.items() if not k.endswith('_b64')}
        compact['saved_files'] = saved
        _emit(compact, True)
        return 0
    m = res.get('metrics') or {}
    print(f"[SIGNAL {args.modality.upper()} OK] analysis_id={res.get('analysis_id')} | verdict={m.get('verdict')}")
    print(f"  Metrics : {json.dumps(m, ensure_ascii=False)[:320]}")
    for sf in saved:
        print(f'  Saved   : {sf}')
    return 0


def _zip_local_dir(dir_path: Path) -> bytes:
    """Pack a local dataset or model code directory into an in-memory .zip (excluding git/venv/caches)."""
    skip_dirs = {'.git', '__pycache__', '.venv', 'venv', 'node_modules', '.mypy_cache', '.pytest_cache'}
    buf = io.BytesIO()
    count = 0
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(dir_path.rglob('*')):
            if not p.is_file():
                continue
            rel = p.relative_to(dir_path)
            if any(part in skip_dirs for part in rel.parts) or p.suffix.lower() in ('.pyc', '.pyo'):
                continue
            zf.write(p, arcname=rel.as_posix())
            count += 1
    if count == 0:
        raise SystemExit(f'[ERROR] Directory contains no packable files: {dir_path}')
    return buf.getvalue()


def cmd_validate_dataset(client: SynriseClient, args: argparse.Namespace) -> int:
    if args.list:
        res = client.request_json('GET', '/api/v2/datasets/ingest/list', timeout=30)
        if args.json:
            _emit(res, True)
        else:
            print(f"[INGESTED DATASETS] total={res.get('total_packs')} | commercial_safe={res.get('total_commercial_safe')}")
            for pk in (res.get('packs') or [])[:15]:
                print(f"  - {pk.get('pack_id')} | solver={pk.get('solver')} | lic={pk.get('license')} | comm={pk.get('commercial_safe')} | split={pk.get('assigned_split')}")
        return 0

    if not args.path:
        raise SystemExit('[ERROR] Provide --path <dataset.npz|dataset.zip|folder> or --list.')
    p = Path(args.path)
    if not p.exists():
        raise SystemExit(f'[ERROR] Path not found: {p}')
    if p.is_dir():
        raw = _zip_local_dir(p)
        fname = f'{p.name}.zip'
        ctype = 'application/zip'
    else:
        raw = p.read_bytes()
        fname = p.name
        ctype = 'application/zip' if p.suffix.lower() == '.zip' else 'application/octet-stream'

    body, mtype = _multipart_body('file', fname, raw, content_type=ctype)
    res = client.request_json('POST', '/api/v2/datasets/ingest/inspect', raw_body=body, content_type=mtype, timeout=180)
    passed = bool(res.get('passed'))
    comm_safe = bool(res.get('commercial_safe'))
    committed_res = None
    if args.commit:
        if not (passed and comm_safe):
            raise SystemExit(
                f"[BLOCKED] Refusing to commit dataset: passed={passed}, commercial_safe={comm_safe}, "
                f"errors={res.get('errors')}"
            )
        committed_res = client.request_json(
            'POST',
            '/api/v2/datasets/ingest/commit',
            json_body={'staging_id': res['staging_id'], 'notes': args.notes or ''},
            timeout=120,
        )

    out = {'inspect': res, 'committed': committed_res is not None, 'commit': committed_res}
    if args.json:
        _emit(out, True)
        return 0 if (passed and comm_safe) else 2

    verdict = 'PASS (UPLOAD & COMMERCIAL SPEC OK)' if (passed and comm_safe) else 'FAIL / BLOCKED'
    print(f'[DATASET VALIDATE] {verdict} | file={fname} ({len(raw)/1024:.1f} KB)')
    print(f"  Staging ID : {res.get('staging_id')} | solver={res.get('solver')} | freq={res.get('frequency_hz')} Hz | split={res.get('assigned_split')}")
    print(f"  Commercial : safe={comm_safe} | {res.get('license_message') or res.get('license')}")
    p2 = res.get('physics_v2_audit') or {}
    if p2:
        print(
            f"  Physics v2 : compliant={p2.get('compliant')} | mode={p2.get('interpolation_mode')} | "
            f"isotropic={p2.get('isotropic_ok')} (ratio={p2.get('anisotropy_ratio')}) | "
            f"spacing_mm={p2.get('spacing_zyx_mm')} | peak_pres={p2.get('peak_preservation_ratio')}"
        )
        if p2.get('missing_fields'):
            print(f"  [V2 MISS]  : {', '.join(p2['missing_fields'])}")
    for err in res.get('errors') or []:
        print(f'  [ERR]      : {err}')
    for warn in res.get('warnings') or []:
        print(f'  [WARN]     : {warn}')
    if committed_res:
        print(f"  [COMMITTED]: pack_id={committed_res.get('pack_id')}")
    elif passed and comm_safe:
        print('  [DRY-RUN]  : Validation only. Pass `--commit` to register into the staged training pool.')
    return 0 if (passed and comm_safe) else 2


def _local_model_preflight(p: Path, raw_zip: bytes | None) -> list[str]:
    """Static local AST / JSON pre-flight checks on infer.py and submission.json before uploading."""
    local_errors: list[str] = []
    if p.is_dir():
        inf = p / 'infer.py'
        if inf.is_file():
            try:
                ast.parse(inf.read_text(encoding='utf-8'))
            except SyntaxError as exc:
                local_errors.append(f'local infer.py syntax error at line {exc.lineno}: {exc.msg}')
        sub = p / 'submission.json'
        if sub.is_file():
            try:
                json.loads(sub.read_text(encoding='utf-8'))
            except Exception as exc:
                local_errors.append(f'local submission.json invalid JSON: {exc}')
    elif raw_zip is not None and p.suffix.lower() == '.zip':
        try:
            with zipfile.ZipFile(io.BytesIO(raw_zip), 'r') as zf:
                for name in zf.namelist():
                    low = name.lower()
                    if low.endswith('infer.py'):
                        try:
                            ast.parse(zf.read(name).decode('utf-8', errors='replace'))
                        except SyntaxError as exc:
                            local_errors.append(f'{name} syntax error at line {exc.lineno}: {exc.msg}')
                    elif low.endswith('submission.json'):
                        try:
                            json.loads(zf.read(name).decode('utf-8'))
                        except Exception as exc:
                            local_errors.append(f'{name} invalid JSON: {exc}')
        except zipfile.BadZipFile:
            local_errors.append('Corrupt .zip archive')
    return local_errors


def cmd_validate_model(client: SynriseClient, args: argparse.Namespace) -> int:
    p = Path(args.path)
    if not p.exists():
        raise SystemExit(f'[ERROR] Path not found: {p}')
    if p.is_dir():
        raw = _zip_local_dir(p)
        fname = f'{p.name}.zip'
        ctype = 'application/zip'
    else:
        raw = p.read_bytes()
        fname = p.name
        ctype = 'application/zip' if p.suffix.lower() == '.zip' else 'application/octet-stream'

    local_errs = _local_model_preflight(p, raw if fname.endswith('.zip') else None)
    body, mtype = _multipart_body('file', fname, raw, content_type=ctype)
    insp = client.request_json('POST', '/api/v2/models/submissions/inspect', raw_body=body, content_type=mtype, timeout=180)
    strict_ok = bool(insp.get('strict_ready')) and len(local_errs) == 0

    committed_res = None
    if args.commit:
        if not strict_ok:
            raise SystemExit(
                f"[BLOCKED] Model package failed strict spec check: local_errors={local_errs}, "
                f"missing={insp.get('missing_required_fields')}, strict_errors={insp.get('strict_errors')}"
            )
        inf = insp.get('inferred') or {}
        commit_payload = {
            'staging_id': insp['staging_id'],
            'id': inf.get('id') or f'custom-{uuid.uuid4().hex[:8]}',
            'name': inf.get('name') or p.stem,
            'author': inf.get('author') or 'researcher',
            'cohort_id': inf.get('cohort_id') or 'babelbrain-local',
            'paradigm': inf.get('paradigm') or 'dl_pure',
            'pressure_kind': inf.get('pressure_kind') or 'p_max',
            'unit': inf.get('unit') or 'Pa',
            'typical_ms': float(inf.get('typical_ms') or 120.0),
            'strict_mode': True,
        }
        committed_res = client.request_json('POST', '/api/v2/models/submissions/commit', json_body=commit_payload, timeout=180)

    out = {
        'strict_compliant': strict_ok,
        'local_preflight_errors': local_errs,
        'inspect': insp,
        'committed': committed_res is not None,
        'commit': committed_res,
    }
    if args.json:
        _emit(out, True)
        return 0 if strict_ok else 2

    verdict = 'PASS (UPLOAD & EVAL SPEC COMPLIANT)' if strict_ok else 'NEEDS FIX (SPEC CHECK FAILED)'
    print(f'[MODEL VALIDATE] {verdict} | package={fname} ({len(raw)/1024:.1f} KB)')
    print(
        f"  Mode       : {insp.get('mode')} | policy={insp.get('execution_policy')} | "
        f"manifest={insp.get('manifest_found')} | infer.py={insp.get('has_infer_py')}"
    )
    print(
        f"  Artifacts  : checkpoints={len(insp.get('checkpoint_files') or [])} | "
        f"tensors={len(insp.get('tensor_files') or [])} | env_files={insp.get('env_files') or []}"
    )
    inf = insp.get('inferred') or {}
    print(
        f"  Eval Spec  : cohort={inf.get('cohort_id')} | pressure_kind={inf.get('pressure_kind')} ({inf.get('unit')}) | "
        f"license={inf.get('training_license_tier')} | staging_id={insp.get('staging_id')}"
    )
    if insp.get('missing_required_fields'):
        print(f"  [MISSING]  : {', '.join(insp['missing_required_fields'])}")
    for err in local_errs + list(insp.get('strict_errors') or []):
        print(f'  [ERR]      : {err}')
    for warn in (inf.get('warnings') or []):
        print(f'  [WARN]     : {warn}')
    if committed_res:
        print(f"  [COMMITTED]: published to leaderboard!")
    elif strict_ok:
        print('  [DRY-RUN]  : Validation only. Pass `--commit` to submit to the shared leaderboard.')
    return 0 if strict_ok else 2


def cmd_download_template(client: SynriseClient, args: argparse.Namespace) -> int:
    _, _, raw = client.request_raw('GET', '/api/v2/models/submission-template.zip', timeout=60)
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_bytes(raw)
    if args.json:
        _emit({'ok': True, 'path': str(out_p), 'bytes': len(raw)}, True)
    else:
        print(f'[TEMPLATE SAVED] {out_p} ({len(raw)/1024:.1f} KB)')
    return 0


def cmd_run_custom(client: SynriseClient, args: argparse.Namespace) -> int:
    if args.action == 'list':
        res = client.request_json('GET', '/api/v2/multimodal/custom/jobs', timeout=30)
        if args.json:
            _emit(res, True)
        else:
            jobs = res.get('jobs') or []
            print(f'=== Custom Multimodal GPU Runs ({len(jobs)}) ===')
            for j in jobs[:15]:
                print(
                    f"  {j.get('job_id')} | {j.get('status'):<10} | {j.get('device','-'):<7} | "
                    f"modalities={j.get('detected_modalities')} | metrics={json.dumps(j.get('eval_metrics') or {}, ensure_ascii=False)[:100]}"
                )
        return 0

    if args.action == 'status':
        if not args.job_id:
            raise SystemExit('[ERROR] --job-id is required for `run-custom status`.')
        res = client.request_json('GET', f'/api/v2/multimodal/custom/jobs/{urllib.parse.quote(args.job_id)}', timeout=30)
        if args.json:
            _emit(res, True)
        else:
            print(f"[CUSTOM RUN {str(res.get('status')).upper()}] {res.get('job_id')} | device={res.get('device')} | modalities={res.get('detected_modalities')}")
            print(f"  Metrics : {json.dumps(res.get('eval_metrics') or {}, ensure_ascii=False)}")
            if res.get('error'):
                print(f"  Error   : {res.get('error')}")
        return 0

    # start
    if not args.dataset or not args.model:
        raise SystemExit('[ERROR] Both --dataset <path> and --model <path> are required for `run-custom start`.')
    ds_p, mod_p = Path(args.dataset), Path(args.model)
    if not ds_p.exists():
        raise SystemExit(f'[ERROR] Dataset path not found: {ds_p}')
    if not mod_p.exists():
        raise SystemExit(f'[ERROR] Model path not found: {mod_p}')

    ds_raw = _zip_local_dir(ds_p) if ds_p.is_dir() else ds_p.read_bytes()
    ds_name = f'{ds_p.name}.zip' if ds_p.is_dir() else ds_p.name
    mod_raw = _zip_local_dir(mod_p) if mod_p.is_dir() else mod_p.read_bytes()
    mod_name = f'{mod_p.name}.zip' if mod_p.is_dir() else mod_p.name

    # Fast local AST pre-flight before uploading
    local_errs = _local_model_preflight(mod_p, mod_raw if mod_name.endswith('.zip') else None)
    if local_errs:
        raise SystemExit(f'[LOCAL PREFLIGHT FAILED] {"; ".join(local_errs)}')

    fields = {
        'entry_script': args.entry or '',
        'allow_noncommercial_research': 'true' if args.allow_noncommercial_research else 'false',
        'timeout_s': str(args.timeout_s),
    }
    files = [
        ('dataset_file', ds_name, ds_raw, 'application/zip' if ds_name.endswith('.zip') else 'application/octet-stream'),
        ('model_file', mod_name, mod_raw, 'application/zip' if mod_name.endswith('.zip') else 'application/octet-stream'),
    ]
    body, mtype = _multipart_form(fields, files)
    res = client.request_json('POST', '/api/v2/multimodal/custom/run', raw_body=body, content_type=mtype, timeout=180)
    jid = res.get('job_id')

    if args.wait and jid:
        for _ in range(120):
            time.sleep(1.2)
            res = client.request_json('GET', f'/api/v2/multimodal/custom/jobs/{urllib.parse.quote(str(jid))}', timeout=30)
            if res.get('status') in ('completed', 'failed'):
                break

    saved_zip = ''
    if args.out_dir and jid and res.get('status') == 'completed':
        od = Path(args.out_dir)
        od.mkdir(parents=True, exist_ok=True)
        _, _, zraw = client.request_raw('GET', f'/api/v2/multimodal/custom/jobs/{urllib.parse.quote(str(jid))}/outputs.zip', timeout=90)
        zp = od / f'{jid}_outputs.zip'
        zp.write_bytes(zraw)
        saved_zip = str(zp)

    if args.json:
        _emit({**res, 'saved_outputs_zip': saved_zip}, True)
        return 0 if res.get('status') != 'failed' else 2

    print(f"[CUSTOM RUN {str(res.get('status')).upper()}] job_id={jid} | device={res.get('device')} | elapsed={res.get('elapsed_seconds')}s")
    print(f"  Modalities : {res.get('detected_modalities')}")
    print(f"  Eval       : {json.dumps(res.get('eval_metrics') or {}, ensure_ascii=False)}")
    if res.get('error'):
        print(f"  Error      : {res.get('error')}")
    if saved_zip:
        print(f'  Outputs    : {saved_zip}')
    return 0 if res.get('status') != 'failed' else 2


# =============================================================================
# CLI Parser
# =============================================================================

RESEARCH_ACTIONS = (
    'check', 'progress', 'gpu', 'activity', 'workspace', 'studies', 'status',
    'compare', 'repeats', 'variants', 'angles', 'criteria', 'pair', 'field',
    'probe', 'sweep', 'recheck', 'explain', 'handoff', 'verify', 'open',
)


def research_client() -> Path:
    """Only a user-provisioned client may execute. Never search the project or PATH."""
    binding = Path.home() / '.synrise-tfus' / 'research.json'
    if not binding.exists():
        raise FileNotFoundError
    if binding.resolve(strict=True) != binding or not binding.is_file():
        raise ValueError
    with binding.open('rb') as stream:
        raw = stream.read(8193)
    if len(raw) > 8192:
        raise ValueError
    config = json.loads(raw.decode('utf-8-sig'))
    if not isinstance(config, dict) or set(config) != {'client', 'sha256'}:
        raise ValueError
    client = Path(config['client'])
    if not client.is_absolute() or client.suffix != '.py' or str(client).startswith(('\\\\', '//')):
        raise ValueError
    if not client.is_file() or client.resolve(strict=True) != client:
        raise ValueError
    with client.open('rb') as stream:
        code = stream.read(1024 * 1024 + 1)
    if not 0 < len(code) <= 1024 * 1024 or hashlib.sha256(code).hexdigest() != config['sha256']:
        raise ValueError
    return client


def research_command(args: argparse.Namespace) -> int:
    if args.action == 'check' and args.options not in ([], ['--json']):
        print('Use research check [--json].', file=sys.stderr)
        return 2
    if args.local and '--both' in args.options:
        print('Choose --local or --both.', file=sys.stderr)
        return 2
    try:
        client = research_client()
    except FileNotFoundError:
        print(json.dumps(dict(state='not_connected', complete=False,
                              reason='No approved research client configured.')))
        return 2
    except (OSError, ValueError, TypeError, RuntimeError):
        print(json.dumps(dict(state='unverified', complete=False,
                              reason='Check the installed research client and its approved digest.')))
        return 2
    options = [args.action, *args.options] if args.action != 'check' else ['--version', '--json']
    if args.local:
        options.insert(0, '--local')
    command = [sys.executable, '-E', '-s', '-B', '-X', 'utf8', str(client), *options]
    # Inherit stdout and status, including partial observations on exit code 2.
    return subprocess.call(command, env=dict(os.environ, TFUS_REVIEW_EXPECT_SAVED='1'))


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog='synrise-tfus',
        description='Synrise tFUS Workbench and research review CLI',
    )
    ap.add_argument('--version', action='version', version=f'synrise-tfus {__version__}')
    ap.add_argument('--server', default=None, help=f'Workbench base URL (default: cached or {DEFAULT_SERVER})')
    ap.add_argument('--connect-host', default=None, help='Pin TCP connection to this IP while keeping TLS SNI/Host (bypasses Clash/Meta Fake-IP)')
    ap.add_argument('--no-proxy', action='store_true', default=None, help='Bypass local HTTP/HTTPS proxy (recommended on corporate VPN/TUN)')
    ap.add_argument('--insecure', action='store_true', default=None, help='Skip TLS verification for internal self-signed certs')
    ap.add_argument('--json', action='store_true', default=False, help='Output machine-readable JSON')

    # Allow global flags both BEFORE and AFTER any subcommand (e.g. `synrise-tfus login --server ...`)
    sub_common = argparse.ArgumentParser(add_help=False)
    sub_common.add_argument('--server', default=argparse.SUPPRESS, help=f'Workbench base URL (default: cached or {DEFAULT_SERVER})')
    sub_common.add_argument('--connect-host', default=argparse.SUPPRESS, help='Pin TCP connection to this IP while keeping TLS SNI/Host')
    sub_common.add_argument('--no-proxy', action='store_true', default=argparse.SUPPRESS, help='Bypass local HTTP/HTTPS proxy (recommended on corporate VPN/TUN)')
    sub_common.add_argument('--insecure', action='store_true', default=argparse.SUPPRESS, help='Skip TLS verification for internal self-signed certs')
    sub_common.add_argument('--json', action='store_true', default=argparse.SUPPRESS, help='Output machine-readable JSON')

    sub = ap.add_subparsers(dest='command', required=True)
    research = sub.add_parser('research', help='Query an approved research workspace or reopen a view')
    research.add_argument('--local', action='store_true', help='Only read workstation records')
    research.add_argument('action', choices=RESEARCH_ACTIONS)
    research.add_argument('options', nargs=argparse.REMAINDER, help='Review client arguments')

    p_login = sub.add_parser('login', parents=[sub_common], help='Authenticate and store session cookie + CSRF token locally')
    p_login.add_argument('--username', default='', help='Workbench username (or env SYNRISE_TFUS_USER)')
    p_login.add_argument('--password', default='', help='Workbench password (or env SYNRISE_TFUS_PASS)')
    p_login.set_defaults(func=cmd_login)

    p_who = sub.add_parser('whoami', parents=[sub_common], help='Check active authenticated user session')
    p_who.set_defaults(func=cmd_whoami)

    p_out = sub.add_parser('logout', parents=[sub_common], help='Revoke session and delete local cookie cache')
    p_out.set_defaults(func=cmd_logout)

    p_st = sub.add_parser('status', parents=[sub_common], help='Show Workbench health, 54/54 CI status, and v3.2 physics-exact benchmarks')
    p_st.set_defaults(func=cmd_status)

    p_dcm = sub.add_parser('dicom-ingest', parents=[sub_common], help='Upload hospital DICOM .zip (or --sample) for server-side PHI de-id')
    p_dcm.add_argument('--zip', default='', help='Path to local hospital DICOM .zip archive')
    p_dcm.add_argument('--sample', action='store_true', help='Fetch built-in synthetic hospital DICOM sample and ingest it')
    p_dcm.add_argument('--save-sample', default='', help='Optional local path to save downloaded sample .zip')
    p_dcm.set_defaults(func=cmd_dicom_ingest)

    p_plan = sub.add_parser('plan', parents=[sub_common], help='Run end-to-end clinical GPU acoustic planning pipeline')
    p_plan.add_argument('--target', default='vim_thalamus', help='Anatomical target ID (e.g. vim_thalamus, gpi, stn, dACC, hippocampus)')
    p_plan.add_argument('--freq-khz', type=float, default=500.0, help='Ultrasound frequency in kHz (250, 500, 650)')
    p_plan.add_argument('--dicom-id', default='', help='Uploaded hospital DICOM intake_id (dcm-...)')
    p_plan.add_argument('--case-id', default='', help='Built-in reference CT case_id')
    p_plan.add_argument('--alias', default='', help='De-identified patient alias for casebook')
    p_plan.add_argument('--target-mpa', type=float, default=0.55, help='Target intracranial pressure in MPa')
    p_plan.add_argument('--duty-cycle', type=float, default=0.05)
    p_plan.add_argument('--on-s', type=float, default=30.0)
    p_plan.add_argument('--cool-s', type=float, default=45.0)
    p_plan.add_argument('--n-trains', type=int, default=3)
    p_plan.add_argument('--phased-array', action='store_true', help='Enable 128-element Diff-CBS phased-array skull hotspot suppression')
    p_plan.add_argument('--physics-exact', action='store_true', help='Run v3.0 Physics-Exact live 3D k-Wave CUDA verification')
    p_plan.add_argument('--out-dir', default='', help='Local directory to save JSON, dossier HTML, drive CSV, and PNGs')
    p_plan.set_defaults(func=cmd_plan)

    p_pa = sub.add_parser('phased-array', parents=[sub_common], help='Run standalone GPU Differentiable CBS 64/128/256-ch phased-array optimizer')
    p_pa.add_argument('--n-elements', type=int, default=128, choices=[64, 128, 256])
    p_pa.add_argument('--freq-khz', type=float, default=500.0)
    p_pa.add_argument('--dicom-id', default='')
    p_pa.add_argument('--case-id', default='')
    p_pa.add_argument('--skull-weight', type=float, default=0.85)
    p_pa.add_argument('--iters', type=int, default=28)
    p_pa.add_argument('--dual-target', action='store_true', help='Optimize dual-target focus simultaneously')
    p_pa.add_argument('--out-dir', default='', help='Local directory to save drive CSV, transducer JSON, and comparison PNG')
    p_pa.set_defaults(func=cmd_phased_array)

    p_kw = sub.add_parser('kwave-verify', parents=[sub_common], help='Run on-demand 3D k-Wave CUDA v1.3 independent physics verification')
    p_kw.add_argument('--freq-khz', type=float, default=500.0)
    p_kw.add_argument('--dicom-id', default='')
    p_kw.add_argument('--case-id', default='')
    p_kw.add_argument('--casebook-id', default='')
    p_kw.add_argument('--out-dir', default='', help='Local directory to save metrics JSON and verification slice PNG')
    p_kw.set_defaults(func=cmd_kwave_verify)

    p_cb = sub.add_parser('casebooks', parents=[sub_common], help='List casebooks, export hospital dossier HTML, or record dual-role sign-off')
    p_cb.add_argument('action', choices=['list', 'dossier', 'signoff'])
    p_cb.add_argument('--casebook-id', default='')
    p_cb.add_argument('--role', default='clinician', choices=['clinician', 'physicist'])
    p_cb.add_argument('--status', default='SIGNED_OFF', choices=['SIGNED_OFF', 'APPROVED', 'REVIEWED', 'REJECTED'])
    p_cb.add_argument('--notes', default='')
    p_cb.add_argument('--out', default='', help='Output path for dossier HTML')
    p_cb.add_argument('--limit', type=int, default=15)
    p_cb.set_defaults(func=cmd_casebooks)

    p_lb = sub.add_parser('leaderboard', parents=[sub_common], help='Display multi-model benchmark leaderboard')
    p_lb.add_argument('--cohort', default='', help='Filter by cohort_id (e.g. babelbrain-local, tfuscapes-3d, tusnet-2d)')
    p_lb.set_defaults(func=cmd_leaderboard)

    p_sub = sub.add_parser('submit-model', parents=[sub_common], help='Pack local .npy/.npz predictions to FP16 .npz and inspect/commit to leaderboard')
    p_sub.add_argument('--dir', required=True, help='Directory containing .npy/.npz prediction volumes')
    p_sub.add_argument('--cohort', required=True, choices=['babelbrain-local', 'tfuscapes-3d', 'tusnet-2d'])
    p_sub.add_argument('--name', required=True, help='Model display name')
    p_sub.add_argument('--id', default='', help='Optional unique model_id')
    p_sub.add_argument('--author', default='researcher')
    p_sub.add_argument('--paradigm', default='dl_pure', choices=['dl_pure', 'hybrid', 'physics_fast'])
    p_sub.add_argument('--pressure-kind', default='p_max', choices=['p_max', 'log1p_norm', 'p_rms', 'relative_amp'])
    p_sub.add_argument('--unit', default='Pa')
    p_sub.add_argument('--typical-ms', type=float, default=120.0)
    p_sub.add_argument('--mlflow-run-id', default='', help='Optional 32-hex MLflow run ID for lineage tracking')
    p_sub.add_argument('--fp32', action='store_true', help='Disable FP16 compression and store float32')
    p_sub.add_argument('--out-zip', default='', help='Pack zip locally without uploading')
    p_sub.add_argument('--commit', action='store_true', help='Actually commit to leaderboard (omit for safe /inspect dry-run)')
    p_sub.set_defaults(func=cmd_submit_model)

    p_samd = sub.add_parser('samd-export', parents=[sub_common], help='Download IEC 62304 / YY/T 0664 SaMD DHF zip and verify SHA-256 manifest')
    p_samd.add_argument('--out', default='synrise_samd_dhf_bundle.zip', help='Output .zip path')
    p_samd.set_defaults(func=cmd_samd_export)

    p_hw = sub.add_parser('hardware-export', parents=[sub_common], help='Export 128/256-ch phased-array drive protocol (Synrise FPGA / Verasonics / Sonic TPO / CSV)')
    p_hw.add_argument('--job-id', required=True, help='Phased-array job_id (dcbs-...) or calibrated revision (cal-...)')
    p_hw.add_argument('--vendor', default='synrise_fpga', choices=['synrise_fpga', 'verasonics', 'sonic_tpo', 'csv'])
    p_hw.add_argument('--hv-vpp', type=float, default=48.0, help='Nominal peak-to-peak rail voltage (clamped safely)')
    p_hw.add_argument('--out', default='', help='Local output file path')
    p_hw.set_defaults(func=cmd_hardware_export)

    p_hc = sub.add_parser('hydrophone-calibrate', parents=[sub_common], help='Close water-tank hydrophone loop: back-fill 3D phase steering & FDA-clamped amplitude gain')
    p_hc.add_argument('--job-id', required=True, help='Phased-array job_id (dcbs-...) to calibrate')
    p_hc.add_argument('--scan-csv', default='', help='Optional water-tank hydrophone scan CSV (x_mm,y_mm,z_mm,pressure_mpa)')
    p_hc.add_argument('--measured-mpa', type=float, default=None, help='Measured peak pressure in MPa (if not using --scan-csv)')
    p_hc.add_argument('--target-mpa', type=float, default=0.65, help='Planned target peak pressure in MPa')
    p_hc.add_argument('--shift-mm', default='', help='Measured 3D focal offset dx,dy,dz in mm (e.g. 0.4,-0.3,1.4)')
    p_hc.add_argument('--water-temp-c', type=float, default=22.0, help='Water tank temperature in C')
    p_hc.add_argument('--hydrophone-sn', default='Onda-HGL-0200', help='Hydrophone model / serial number')
    p_hc.add_argument('--out-dir', default='', help='Save calibrated FPGA/Verasonics/Sonic files + HTML bench certificate')
    p_hc.set_defaults(func=cmd_hydrophone_calibrate)

    # v3.3 Full Workbench Parity + Multimodal Experiment Subcommands
    p_sct = sub.add_parser('mri-sct', parents=[sub_common], help='MRI -> pseudo-CT (sCT) cross-modal synthesis & OOD guard')
    p_sct.add_argument('action', choices=['status', 'run'])
    p_sct.add_argument('--sample-id', default='', help='Built-in MRI sample ID')
    p_sct.add_argument('--mr-file', default='', help='Local T1 MRI .nii.gz file')
    p_sct.add_argument('--out-dir', default='', help='Download synthesized sCT .nii.gz locally')
    p_sct.set_defaults(func=cmd_mri_sct)

    p_sw = sub.add_parser('screen-window', parents=[sub_common], help='Pre-op skull acoustic window screening & clinical report')
    p_sw.add_argument('--case-id', default='')
    p_sw.add_argument('--sct-job-id', default='')
    p_sw.add_argument('--ct-file', default='', help='Optional local CT .nii.gz')
    p_sw.add_argument('--duty-cycle', type=float, default=0.05)
    p_sw.add_argument('--sonication-s', type=float, default=30.0)
    p_sw.add_argument('--target-mpa', type=float, default=0.60)
    p_sw.add_argument('--skull-limit-mpa', type=float, default=1.05)
    p_sw.add_argument('--out-html', default='', help='Optional path to save screening HTML report')
    p_sw.set_defaults(func=cmd_screen_window)

    p_cs = sub.add_parser('cohort-screen', parents=[sub_common], help='Batch multi-patient acoustic window screening & CSV/HTML export')
    p_cs.add_argument('--max-cases', type=int, default=12)
    p_cs.add_argument('--out-dir', default='')
    p_cs.set_defaults(func=cmd_cohort_screen)

    p_bh = sub.add_parser('bioheat', parents=[sub_common], help='Run 3D Bioheat thermal solver or FDA/ITRUSST safe protocol optimizer')
    p_bh.add_argument('--case-id', default='')
    p_bh.add_argument('--plan-id', default='')
    p_bh.add_argument('--freq-khz', type=float, default=250.0)
    p_bh.add_argument('--duty-cycle', type=float, default=0.05)
    p_bh.add_argument('--on-s', type=float, default=30.0)
    p_bh.add_argument('--cool-s', type=float, default=45.0)
    p_bh.add_argument('--n-trains', type=int, default=3)
    p_bh.add_argument('--target-mpa', type=float, default=0.55)
    p_bh.add_argument('--optimize-fda', action='store_true', help='Run FDA/ITRUSST safety envelope optimizer')
    p_bh.set_defaults(func=cmd_bioheat)

    p_nav = sub.add_parser('nav-export', parents=[sub_common], help='Export surgical neuronavigation file (Slicer / Brainsight / StealthStation / Brainlab)')
    p_nav.add_argument('--plan-id', required=True)
    p_nav.add_argument('--vendor', default='slicer', choices=['slicer', 'brainsight', 'stealthstation', 'brainlab'])
    p_nav.add_argument('--out', default='')
    p_nav.set_defaults(func=cmd_nav_export)

    p_dc = sub.add_parser('dataset-compiler', parents=[sub_common], help='Compile & export commercial-safe training datasets (synrise-physics-3d-v2 / tfuscapes-3d / tusnet-2d)')
    p_dc.add_argument('action', choices=['sources', 'preview', 'export'])
    p_dc.add_argument('--recipe', default='synrise-physics-3d-v2', choices=['synrise-physics-3d-v2', 'tfuscapes-3d', 'tusnet-2d'])
    p_dc.add_argument('--grid-size', type=int, default=0, help='Grid size: 0 = native zero-interpolation (recommended for v2), or 128/192/224/256 isotropic pad')
    p_dc.add_argument('--sim-ids', default='', help='Comma-separated simulation IDs')
    p_dc.add_argument('--include-noncommercial', action='store_true', help='Include NC research data (never for commercial release)')
    p_dc.add_argument('--out', default='')
    p_dc.set_defaults(func=cmd_dataset_compiler)

    p_ml = sub.add_parser('mlflow', parents=[sub_common], help='Check or trigger MLflow experiment ledger sync')
    p_ml.add_argument('action', choices=['status', 'sync'])
    p_ml.set_defaults(func=cmd_mlflow)

    p_xs = sub.add_parser('cross-solver', parents=[sub_common], help='Inspect 3-way FDTD / k-Wave / Surrogate benchmark and export V&V report')
    p_xs.add_argument('--out-dir', default='')
    p_xs.set_defaults(func=cmd_cross_solver)

    p_au = sub.add_parser('audit-log', parents=[sub_common], help='Download clinical compliance audit trail CSV')
    p_au.add_argument('--out', default='synrise_clinical_audit_log.csv')
    p_au.set_defaults(func=cmd_audit_log)

    p_tr = sub.add_parser('train', parents=[sub_common], help='Launch & monitor managed PyTorch GPU multimodal training jobs')
    p_tr.add_argument('action', choices=['catalog', 'start', 'list', 'status', 'cancel'])
    p_tr.add_argument('--blueprint', default='multimodal_acoustic_fusion', choices=['mri_to_sct_3d', 'multimodal_acoustic_fusion', 'neuromod_response_mlp'])
    p_tr.add_argument('--name', default='')
    p_tr.add_argument('--epochs', type=int, default=8)
    p_tr.add_argument('--lr', type=float, default=2e-3)
    p_tr.add_argument('--seed', type=int, default=42)
    p_tr.add_argument('--dataset-tier', default='commercial_synrise_internal')
    p_tr.add_argument('--allow-noncommercial-research', action='store_true')
    p_tr.add_argument('--job-id', default='')
    p_tr.add_argument('--wait', action='store_true', help='Wait for training job to complete')
    p_tr.set_defaults(func=cmd_train)

    p_sig = sub.add_parser('signal-analyze', parents=[sub_common], help='Analyze non-acoustic multimodal signals (EEG / fMRI / IR Thermal / CT-MRI) aligned with tFUS dose')
    p_sig.add_argument('--modality', required=True, choices=['eeg', 'fmri', 'thermal_ir', 'ct_mri'])
    p_sig.add_argument('--csv', default='', help='Optional local signal CSV (omit to run built-in phantom sample)')
    p_sig.add_argument('--casebook-id', default='')
    p_sig.add_argument('--acoustic-mpa', type=float, default=0.62)
    p_sig.add_argument('--ispta', type=float, default=340.0)
    p_sig.add_argument('--sim-dt-c', type=float, default=0.42)
    p_sig.add_argument('--fs-hz', type=float, default=250.0)
    p_sig.add_argument('--fmri-peak-mm', default='', help='Measured fMRI peak x,y,z in mm')
    p_sig.add_argument('--sim-focus-mm', default='', help='Simulated acoustic focus x,y,z in mm')
    p_sig.add_argument('--out-dir', default='', help='Save metrics JSON and scientific plot PNG locally')
    p_sig.set_defaults(func=cmd_signal_analyze)

    # v3.3.1 Local Dataset & Model Code Package Spec Compliance Validators
    p_vd = sub.add_parser('validate-dataset', parents=[sub_common], help='Upload local dataset (.npz/.zip/folder) to validate upload & commercial-license spec')
    p_vd.add_argument('--path', default='', help='Local dataset .npz, .zip, or folder')
    p_vd.add_argument('--list', action='store_true', help='List previously ingested training packs')
    p_vd.add_argument('--notes', default='', help='Optional notes when committing')
    p_vd.add_argument('--commit', action='store_true', help='Commit validated commercial-safe pack (omit for dry-run inspection)')
    p_vd.set_defaults(func=cmd_validate_dataset)

    p_vm = sub.add_parser('validate-model', parents=[sub_common], help='Upload local model code/weights/predictions (.zip/folder/.npy) to validate upload & eval spec')
    p_vm.add_argument('--path', required=True, help='Local model code directory, .zip archive, or .npy/.nii.gz file')
    p_vm.add_argument('--commit', action='store_true', help='Commit strict-compliant package to leaderboard (omit for dry-run validation)')
    p_vm.set_defaults(func=cmd_validate_model)

    p_dt = sub.add_parser('download-template', parents=[sub_common], help='Download official model submission template .zip (tfus-io-v2)')
    p_dt.add_argument('--out', default='tfus-model-submission-template.zip', help='Output .zip path')
    p_dt.set_defaults(func=cmd_download_template)

    # v3.4 Sandboxed Custom Multimodal Dataset + Model Code/Weights GPU Runner
    p_rc = sub.add_parser('run-custom', parents=[sub_common], help='Upload local multimodal dataset + model code/weights (.py/.zip/.ts/.pt) to run & auto-evaluate on server GPU')
    p_rc.add_argument('action', choices=['start', 'list', 'status'])
    p_rc.add_argument('--dataset', default='', help='Local multimodal dataset (.npz, .zip, or folder with CT/MRI/EEG/fMRI/Thermal/GT)')
    p_rc.add_argument('--model', default='', help='Local model code directory, .zip (infer.py/train.py + weights), or standalone TorchScript (.ts/.pt)')
    p_rc.add_argument('--entry', default='', help='Optional entry script name (default auto-detects infer.py / train.py)')
    p_rc.add_argument('--allow-noncommercial-research', action='store_true', help='Explicitly mark isolated NC research run')
    p_rc.add_argument('--timeout-s', type=int, default=120)
    p_rc.add_argument('--job-id', default='', help='Job ID for `run-custom status`')
    p_rc.add_argument('--wait', action='store_true', help='Wait for GPU execution and print quantitative evaluation metrics')
    p_rc.add_argument('--out-dir', default='', help='Download outputs.zip (predictions.npz, metrics.json, run.log) locally')
    p_rc.set_defaults(func=cmd_run_custom)

    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if args.command == 'research':
        return research_command(args)
    client = SynriseClient(
        server=args.server,
        connect_host=args.connect_host,
        no_proxy=args.no_proxy,
        insecure=args.insecure,
    )
    return int(args.func(client, args))


if __name__ == '__main__':
    raise SystemExit(main())
