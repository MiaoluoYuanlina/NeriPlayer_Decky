"""Decky backend: shared playlists and range-based audio through the configured relay."""
import asyncio
import base64
import hashlib
import hmac
from html import unescape
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import zip_longest
from threading import Thread
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPSHandler, HTTPRedirectHandler, ProxyHandler, Request, build_opener


IDS = {
    "netease": r"[1-9][0-9]{0,17}", "bilibili": r"BV[A-Za-z0-9]{10}",
    "youtube": r"[A-Za-z0-9_-]{11}", "qq": r"[A-Za-z0-9]{1,32}",
    "kugou": r"[a-fA-F0-9]{32}", "kuwo": r"[0-9]{1,19}",
    "qishui": r"[0-9]{1,32}", "spotify": r"[A-Za-z0-9]{22}",
}
REFERERS = {
    "netease": "https://music.163.com/", "bilibili": "https://www.bilibili.com/",
    "youtube": "https://music.youtube.com/", "qq": "https://y.qq.com/",
    "kugou": "https://www.kugou.com/", "kuwo": "https://www.kuwo.cn/",
    "spotify": "https://open.spotify.com/",
}
ARTWORK_HOSTS = {
    "netease": r"p[0-9]+\.music\.126\.net",
    "bilibili": r"i[0-9]+\.hdslb\.com",
    "youtube": r"i\.ytimg\.com",
    "qq": r"(?:y\.qq\.com|y\.gtimg\.cn)",
    "kugou": r"(?:imge|imgessl|singerimg)\.kugou\.com",
    "kuwo": r"img[0-9]+\.(?:kuwo\.cn|kwcdn\.kuwo\.cn)",
    "spotify": r"(?:i\.scdn\.co|image-cdn-[a-z0-9-]+\.spotifycdn\.com)",
}
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
MAX_JSON = 2 * 1024 * 1024
QQ_GUID = str(10**9 + secrets.randbelow(9 * 10**9))
KUWO_DEVICE = secrets.token_hex(8)
PLATFORM_NAMES = {"qq": "QQ 音乐", "kuwo": "酷我音乐", "kugou": "酷狗音乐", "bilibili": "哔哩哔哩",
                  "youtube": "YouTube Music"}
QUALITY_LEVELS = ("standard", "exhigh", "lossless", "hires")
PLATFORM_QUALITIES = {
    "netease": QUALITY_LEVELS, "qq": QUALITY_LEVELS, "kugou": QUALITY_LEVELS,
    "kuwo": QUALITY_LEVELS[:3], "bilibili": ("high", "standard"), "youtube": ("high", "standard"),
    "spotify": ("preview",),
}


class RelayError(Exception):
    pass


class RelayRuleError(RelayError):
    def __init__(self, message, host=""):
        super().__init__(message)
        self.host = host


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def connection(address, key):
    address = address.strip().rstrip("/")
    if not re.match(r"^https?://", address, re.I):
        address = "https://" + address
    try:
        u = urlsplit(address)
        port = u.port
        if not u.hostname or u.username is not None or port == 0:
            raise ValueError()
        if len(address) > 512 or re.search(r"[\s\\\\\x00-\x1f]", address):
            raise ValueError()
        path = u.path.rstrip("/")
        endpoint = re.search(r"/(?:api|relay|index|admin)\.php$", path, flags=re.I)
        if (u.query or u.fragment) and not endpoint:
            raise ValueError()
    except ValueError as exc:
        raise RelayError("服务器地址无效，请填写中转服务的根地址。") from exc
    if endpoint:
        path = path[:endpoint.start()]
    key = key.strip()
    if not re.fullmatch(r"[!-~]{1,512}", key):
        raise RelayError("请填写有效的中转密钥。")
    return urlunsplit((u.scheme, u.netloc, path, "", "")), key


def save_settings(path, config):
    save_json(path, {"server": config[0], "key": config[1]})


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".connection-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def read_settings(path):
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        server, key = saved["server"], saved["key"]
        if isinstance(server, str) and isinstance(key, str):
            return server, key
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


LAN_PORT = 20509
LAN_PROTOCOL = "NERI-LAN/1"


def read_lan_settings(path):
    defaults = {"active": False, "key": "", "last": ""}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("key"), str) and isinstance(data.get("last"), str):
            return {"active": data.get("active") is True, "key": data["key"], "last": data["last"]}
    except (OSError, ValueError):
        pass
    return defaults


def lan_broadcasts(sock):
    addresses = {"255.255.255.255"}
    try:
        import fcntl
        import struct
    except ImportError:
        return addresses
    for _, name in socket.if_nameindex():
        argument = struct.pack("256s", name.encode()[:15])
        try:
            flags = struct.unpack_from("H", fcntl.ioctl(sock, 0x8913, argument), 16)[0]
            if (flags & 3) == 3:  # IFF_UP and IFF_BROADCAST
                addresses.add(socket.inet_ntoa(fcntl.ioctl(sock, 0x8919, argument)[20:24]))
        except OSError:
            continue
    return addresses


def discover_lan(key, previous):
    nonce = secrets.token_hex(16)
    request = f"{LAN_PROTOCOL} {nonce}".encode("ascii")
    previous_ip = previous.split(":")[0]
    candidates = set()
    mismatched = False
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind(("", 0))
        destinations = lan_broadcasts(sock)
        try:
            last = ipaddress.IPv4Address(previous_ip)
            if last.is_private:
                destinations.add(str(last))
        except ValueError:
            pass
        for _ in range(2):
            for destination in destinations:
                try:
                    sock.sendto(request, (destination, LAN_PORT))
                except OSError:
                    continue
            deadline = time.monotonic() + 0.65
            while time.monotonic() < deadline:
                sock.settimeout(max(0.01, deadline - time.monotonic()))
                try:
                    data, (ip, port) = sock.recvfrom(256)
                except TimeoutError:
                    break
                except (ConnectionResetError, ConnectionRefusedError):
                    continue  # Another probe may have hit a device without a listener.
                reply = re.fullmatch(rb"NERI-LAN/1 ([0-9a-f]{32}) (open|key) ([0-9a-f]{64})", data)
                if not reply or reply[1].decode() != nonce or port != LAN_PORT or not ipaddress.IPv4Address(ip).is_private:
                    continue
                proof = hmac.new(key.encode(), request + f" {ip} {port}".encode("ascii"), hashlib.sha256).hexdigest() if key else ""
                if (key and hmac.compare_digest(reply[3].decode(), proof)) or (not key and reply[2] == b"open"):
                    candidates.add(ip)
                else:
                    mismatched = True
    return sorted(candidates, key=lambda ip: (ip != previous_ip, ipaddress.IPv4Address(ip))), mismatched


def verify_lan_candidate(ip, key):
    config = (f"http://{ip}:{LAN_PORT}", key)
    info = json_document(read_response(open_relay(config, "/api.php?a=info", timeout=2, follow_redirects=False)))
    if info.get("lan") is not True:
        raise RelayError("此地址未提供 NeriPlayer 本地中转。")
    return config, playlist_from(config, timeout=3, follow_redirects=False)


@lru_cache(maxsize=1)
def relay_tls():
    context = ssl.create_default_context()
    try:
        import certifi
        context.load_verify_locations(cafile=certifi.where())
    except (ImportError, OSError):
        pass  # Keep the system trust store when the Decky bundle has no certifi.
    return context


def allowed_redirect(current, target):
    before, after = urlsplit(current), urlsplit(target)
    if after.scheme not in ("http", "https") or after.username is not None or before.hostname != after.hostname:
        return False
    if before.scheme == after.scheme:
        default = 443 if before.scheme == "https" else 80
        return (before.port or default) == (after.port or default)
    return before.scheme == "http" and (before.port or 80) == 80 and (after.port or 443) == 443


def request_error(reason):
    if isinstance(reason, socket.gaierror):
        return "Steam Deck 无法解析中转服务器域名。请检查域名和网络的 DNS。"
    if isinstance(reason, ssl.SSLCertVerificationError):
        return "HTTPS 证书校验失败。请检查服务器证书链、访问域名和 Steam Deck 的系统时间。"
    if isinstance(reason, ssl.SSLError):
        return "HTTPS 握手失败。请确认地址的协议和端口。"
    if isinstance(reason, TimeoutError):
        return "连接中转服务器超时。请确认 Steam Deck 能访问服务器端口。"
    if isinstance(reason, ConnectionRefusedError):
        return "中转端口拒绝连接。请检查服务器是否在该端口提供 HTTP 或 HTTPS 服务。"
    if isinstance(reason, ValueError):
        return "服务器地址格式无效，请检查协议、域名和端口。"
    return "Steam Deck 无法连接中转服务器。请检查网络和服务器端口。"


def relay_failure(response):
    try:
        value = json.loads(response.read(4096))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def diagnostic_host(value):
    if isinstance(value, str) and len(value) <= 253 and re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*", value):
        return value
    return ""


def open_relay(config, route, method="GET", body=None, headers=None, timeout=15, follow_redirects=True):
    base, key = config
    url = base + route
    request_headers = {
        "User-Agent": UA, "Accept-Encoding": "identity", **(headers or {}),
    }
    if key:
        request_headers["X-Neri-Key"] = key
    opener = build_opener(ProxyHandler({}), NoRedirects(), HTTPSHandler(context=relay_tls()))
    for _ in range(4):
        try:
            request = Request(url, data=body, method=method, headers=request_headers)
            return opener.open(request, timeout=timeout)
        except HTTPError as exc:
            with exc:
                status = exc.code
                if status in (301, 302, 303, 307, 308):
                    if not follow_redirects:
                        raise RelayError("本地中转地址返回重定向。") from None
                    target = urljoin(url, exc.headers.get("Location") or "")
                    try:
                        if target != url and allowed_redirect(url, target) and (
                            method in ("GET", "HEAD") or status in (307, 308)
                        ):
                            url = target
                            continue
                    except ValueError:
                        pass
                    raise RelayError("中转服务跳转到了其他地址，请直接填写最终的服务器根地址。") from None
                if status == 401:
                    error = relay_failure(exc).get("error")
                    if error == "key_expired":
                        raise RelayError("中转密钥已过期。") from None
                    if error == "bad_key":
                        raise RelayError("中转服务拒绝此密钥。请检查密钥是否正确、是否启用。") from None
                    raise RelayError("服务器返回 HTTP 401。请检查密钥及反向代理是否转发 X-Neri-Key。") from None
                if status == 404 and route == "/api.php?a=playlist":
                    if relay_failure(exc).get("error") == "unknown_action":
                        raise RelayError("已连接中转服务器，但 PHP 服务旧版缺少共享歌单接口。") from None
                    raise RelayError("找不到共享歌单接口（HTTP 404）。请检查中转服务的部署目录。") from None
                if status == 404 and route.startswith("/api.php?a=youtube_audio&"):
                    raise RelayError("PHP 中转尚未部署 YouTube 音源解析接口。") from None
                if status == 403:
                    failure = relay_failure(exc)
                    if failure.get("error") == "not_allowed":
                        host = diagnostic_host(failure.get("host"))
                        target = f"域名 {host}" if host else "该请求地址"
                        raise RelayRuleError(f"PHP 中转规则未放行{target}（HTTP 403）。", host) from None
                    raise RelayError("服务器或音乐平台拒绝了请求（HTTP 403）。") from None
                if status == 502:
                    detail = relay_failure(exc).get("detail")
                    if isinstance(detail, str):
                        error, _, value = detail.partition(":")
                        if error == "redirect_not_allowed":
                            host = diagnostic_host(value)
                            target = f"域名 {host}" if host else "该跳转地址"
                            raise RelayRuleError(f"PHP 中转规则未放行跳转目标：{target}（HTTP 502）。", host) from None
                raise RelayError(f"中转服务器返回 HTTP {status}。") from None
        except URLError as exc:
            raise RelayError(request_error(exc.reason)) from None
        except (OSError, ValueError) as exc:
            raise RelayError(request_error(exc)) from None
    raise RelayError("中转地址重复跳转，请直接填写最终的服务器根地址。")


def read_response(response):
    try:
        with response:
            content = response.read(MAX_JSON + 1)
    except OSError:
        raise RelayError("读取中转服务器响应时超时或连接中断。") from None
    if len(content) > MAX_JSON:
        raise RelayError("中转服务器返回的数据过大。")
    return content.decode("utf-8-sig", errors="replace")


def json_document(raw):
    try:
        value = json.loads(raw)
    except ValueError:
        value = None
    if not isinstance(value, dict):
        raise RelayError("中转服务返回了无法识别的数据。")
    return value


def relay_route(platform, url):
    encoded = base64.urlsafe_b64encode(url.encode()).decode().rstrip("=")
    return "/relay.php?" + urlencode({"p": platform, "t": encoded})


def api(config, platform, url, data=None, form=None, raw=False, headers=None):
    headers = {"Referer": REFERERS[platform], **(headers or {})}
    body = None
    if data is not None:
        body = json.dumps(data, separators=(",", ":")).encode()
        headers["Content-Type"] = "application/json"
    if form is not None:
        body = urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    text = read_response(open_relay(config, relay_route(platform, url), "GET" if body is None else "POST",
                                    body, headers))
    return text if raw else json_document(text)


def first(items):
    return items[0] if isinstance(items, list) and items else {}


def netease(config, track):
    level = track.get("quality", "standard")
    url, preview = netease_source(config, track["id"], level)
    if level != "standard" and (not url or preview):
        fallback = netease_source(config, track["id"], "standard")
        if fallback[0] and not fallback[1]:
            return fallback
    return url, preview


def netease_source(config, song_id, level):
    params = {"ids": "[" + song_id + "]", "level": level,
              "encodeType": "flac" if level in ("lossless", "hires") else "mp3"}
    path = "/song/enhance/player/url/v1"
    # SteamOS ships OpenSSL; EAPI parameters use the same envelope as NeriPlayer.
    payload = json.dumps(params, separators=(",", ":"))
    digest = hashlib.md5(f"nobody/api{path}use{payload}md5forencrypt".encode()).hexdigest()
    message = f"/api{path}-36cd479b6b5-{payload}-36cd479b6b5-{digest}"
    try:
        encrypted = subprocess.run(
            ["openssl", "enc", "-aes-128-ecb", "-K", b"e82ckenh8dichen8".hex()],
            input=message.encode(), capture_output=True, timeout=4, check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        response = api(config, "netease", "https://music.163.com/api" + path + "?" + urlencode(params))
    else:
        response = api(config, "netease", "https://interface.music.163.com/eapi" + path,
                       form={"params": encrypted.hex().upper()})
    row = first(response.get("data"))
    return row.get("url"), bool(row.get("freeTrialInfo"))


def qq(config, track):
    song_id = track["id"]
    media_id = track.get("media_id") or song_id
    if not re.fullmatch(IDS["qq"], media_id):
        media_id = song_id
    options = {"guid": QQ_GUID, "songmid": [song_id], "songtype": [0],
               "uin": "0", "loginflag": 1, "platform": "20"}
    payload = {"req_0": {"module": "vkey.GetVkeyServer", "method": "CgiGetVkey", "param": options},
               "comm": {"uin": "0", "format": "json", "ct": 24, "cv": 0}}
    variants = (("M500", "mp3"), ("M800", "mp3"), ("F000", "flac"), ("RS01", "flac"))
    limit = QUALITY_LEVELS.index(track.get("quality", "standard")) + 1
    filenames = [f"{prefix}{media_id}{media_id}.{ext}" for prefix, ext in reversed(variants[:limit])]
    media_error = None
    for variant in [*filenames, None]:
        if variant is None:
            options.pop("filename", None)
        else:
            options["filename"] = [variant]
        query = urlencode({"format": "json", "data": json.dumps(payload, separators=(",", ":"))})
        result = api(config, "qq", "https://u.y.qq.com/cgi-bin/musicu.fcg?" + query)
        request = result.get("req_0") or {}
        audio = request.get("data") or {}
        path = first(audio.get("midurlinfo")).get("purl")
        if isinstance(path, str) and path:
            default_host = "https://dl.stream.qqmusic.qq.com/"
            supplied = audio.get("sip")
            hosts = [host for host in supplied if isinstance(host, str) and host] if isinstance(supplied, list) else []
            urls = set()
            for host in (hosts or [default_host])[:2]:
                url = urljoin(urljoin(default_host, host), path)
                if url.startswith("http://"):
                    url = "https://" + url.removeprefix("http://")
                if url in urls:
                    continue
                urls.add(url)
                try:
                    return verify_audio(config, "qq", url), False
                except RelayError as exc:
                    media_error = exc
    if media_error:
        raise media_error
    raise RelayError("平台未返回播放地址。请确认中转服务器的 QQ 音乐账号可用，并有此歌曲的播放权限。")


def has_relay_login(config, platform):
    info = json_document(read_response(open_relay(config, "/api.php?a=info")))
    logins = info.get("logins")
    return isinstance(logins, dict) and logins.get(platform) is True


def kugou_variants(config, track, public, quality):
    params = {"area_code": "1", "data": json.dumps([{"hash": track["id"]}], separators=(",", ":")),
              "fields": "album_audio_id,audio_info,album_id,songname,author_name",
              "show_album_info": "1", "show_privilege": "1", "appid": "1005", "clientver": "20889"}
    salt = "OIlwieks28dk2k092lksi2UIkp"
    ordered = "".join(f"{key}={params[key]}" for key in sorted(params))
    params["signature"] = hashlib.md5(f"{salt}{ordered}{salt}".encode()).hexdigest()
    album_id = track.get("album_id") or ""
    info = {}
    try:
        metadata = api(config, "kugou", "https://kmrcdn.service.kugou.com/v4/album_audio/audio?" + urlencode(params))
        row = first(first(metadata.get("data")))
        if isinstance(row, dict):
            info = row.get("audio_info") or {}
            album_id = album_id or str(row.get("album_id") or "")
    except RelayError:
        pass  # The public web reply may still provide usable quality hashes.
    extra = public.get("extra") or {}
    if not isinstance(info, dict):
        info = {}
    if not isinstance(extra, dict):
        extra = {}
    keys = (("hash_128", "128hash"), ("hash_320", "320hash"), ("hash_flac", "sqhash"),
            ("hash_high", "highhash"))
    hashes = [info.get("hash_super")] if quality == "hires" else []
    for app_key, web_key in reversed(keys[:QUALITY_LEVELS.index(quality) + 1]):
        hashes.extend((info.get(app_key), extra.get(web_key)))
    alternatives = list(dict.fromkeys(value.lower() for value in hashes
                                      if isinstance(value, str) and re.fullmatch(IDS["kugou"], value)))[:4]
    original = track["id"].lower()
    if original not in alternatives:
        alternatives.append(original)
    return alternatives, album_id


def kugou(config, track):
    quality = track.get("quality", "standard")
    query = urlencode({"cmd": "playInfo", "hash": track["id"]})
    public = {}
    last_error = None
    blocked = None
    try:
        public = api(config, "kugou", "https://m.kugou.com/app/i/getSongInfo.php?" + query)
    except RelayError as exc:
        last_error = exc

    def check_sources(primary, backups):
        nonlocal last_error, blocked
        alternatives = backups if isinstance(backups, list) else [backups]
        sources = [url for url in [primary, *alternatives[:2]] if isinstance(url, str) and url]
        for url in dict.fromkeys(sources):
            try:
                return verify_audio(config, "kugou", url)
            except RelayRuleError as exc:
                blocked = exc
            except RelayError as exc:
                last_error = exc
        return None

    def public_audio():
        if str(public.get("is_free_part", 0)).lower() not in ("1", "true"):
            return check_sources(public.get("url"), public.get("backup_url"))
        return None

    if quality == "standard":
        source = public_audio()
        if source:
            return source, False
    account = has_relay_login(config, "kugou")
    preview_only = False
    code = ""
    if account:
        hashes, album_id = kugou_variants(config, track, public, quality)
        # The PHP relay supplies the selected authorized account and computes the signature.
        device = hashlib.md5(b"").hexdigest()
        params = {"platid": "4", "srcappid": "2919", "clientver": "20000", "appid": "1014",
                  "mid": device, "uuid": device, "dfid": "-", "token": "", "userid": "", "signature": ""}
        if re.fullmatch(r"[0-9]{1,18}", album_id):
            params["album_id"] = album_id
        for value in hashes:
            params.update(hash=value, clienttime=str(int(time.time() * 1000)))
            result = api(config, "kugou", "https://wwwapi.kugou.com/play/songinfo?" + urlencode(params))
            data = result.get("data") or {}
            code = str(result.get("err_code") or result.get("error_code") or result.get("errcode") or "")
            if code in ("20017", "20018"):
                break
            sample = str(data.get("is_free_part", 0)).lower() in ("1", "true")
            preview_only |= sample
            if not sample:
                source = check_sources(data.get("play_url"), data.get("backup_url"))
                if source:
                    return source, False
    if quality != "standard":
        source = public_audio()
        if source:
            return source, False
    if blocked:
        raise blocked
    if code in ("20017", "20018"):
        raise RelayError(f"中转服务器上的酷狗网页登录已失效或被平台拒绝（{code}）。")
    if preview_only:
        raise RelayError("酷狗只返回了试听片段。当前中转账号可能没有完整播放权限。")
    if last_error:
        raise last_error
    if not account:
        raise RelayError("公开接口未返回完整音源，当前中转密钥也没有可用的酷狗网页登录。")
    suffix = f"（错误 {code}）" if code.isdigit() and code != "0" else ""
    raise RelayError(f"酷狗未返回完整音源{suffix}。请检查中转账号是否有这首歌的播放权限。")


def kuwo(config, track):
    rid = track["id"]
    quality = track.get("quality", "standard")
    query = urlencode({"type": "music", "httpsStatus": 1, "plat": "web_www", "mid": rid})
    failure = None
    link = None
    try:
        result = api(config, "kuwo", "https://wapi.kuwo.cn/api/v1/www/music/playUrl?" + query)
        link = (result.get("data") or {}).get("url")
        if link and quality == "standard":
            return verify_audio(config, "kuwo", link), False
    except RelayError as exc:
        failure = exc
    if not has_relay_login(config, "kuwo"):
        if link and quality != "standard":
            return verify_audio(config, "kuwo", link), False
        reason = "当前中转密钥没有可用的酷我账号，网页接口未返回公开音源。"
        raise RelayError(f"{reason} 网页接口：{failure}" if failure else reason)
    common = {"newver": "3", "vipver": "12.2.2.4", "source": "kwplayer_ar_12.2.2.4_18.apk", "uid": "", "sid": ""}
    authorization = {**common, "op": "query", "action": "play", "ids": rid, "signver": "new", "kwapp": "1"}
    auth = api(config, "kuwo", "http://musicpay.kuwo.cn/music.pay?" + urlencode(authorization))
    tokens = first(auth.get("songs")).get("token")
    if not isinstance(tokens, dict):
        tokens = {}
    params = {**common, "user": KUWO_DEVICE, "android_id": KUWO_DEVICE, "prod": "kwplayer_ar_12.2.2.4",
              "corp": "kuwo", "p2p": "1", "approval": "false", "loginUid": "", "loginSid": "", "appuid": "",
              "allpay": "1", "notrace": "0", "vipMode": "0", "type": "convert_url_with_sign",
              "format": "flac|mp3|aac", "sig": "0", "rid": rid, "priority": "bitrate",
              "network": "WIFI", "mode": "play", "bc_token": tokens.get("BCMS", ""),
              "timestamp": auth.get("timestamp", "0"), "surl": "1", "apiv": "1", "dev_type": "PLK110"}
    rungs = (("H", "128kmp3"), ("S", "320kmp3"), ("F", "2000kflac"))
    for token, bitrate in reversed(rungs[:QUALITY_LEVELS.index(quality) + 1]):
        if not tokens.get(token):
            continue
        result = api(config, "kuwo", "http://mobi.kuwo.cn/mobi.s?" +
                     urlencode({**params, "br": bitrate, "token": tokens[token]}))
        data = result.get("data") or {}
        if data.get("url") and str(data.get("rid", rid)).lstrip("0") == rid.lstrip("0"):
            try:
                return verify_audio(config, "kuwo", data["url"]), False
            except RelayError as exc:
                failure = exc
    if link and quality != "standard":
        return verify_audio(config, "kuwo", link), False
    if failure:
        raise failure
    raise RelayError("酷我未返回所选歌曲的音源。请检查中转账号和歌曲权限。")


def bilibili(config, track):
    cid = track.get("sub_audio_id", "")
    bvid = track["id"]
    if not re.fullmatch(r"[1-9][0-9]{0,17}", cid):
        view = api(config, "bilibili", "https://api.bilibili.com/x/web-interface/view?" + urlencode({"bvid": bvid}))
        cid = str((view.get("data") or {}).get("cid", ""))
        if not re.fullmatch(r"[1-9][0-9]{0,17}", cid):
            return None, False
    params = {"bvid": bvid, "cid": cid, "fnval": 16, "fnver": 0, "fourk": 0}
    result = api(config, "bilibili", "https://api.bilibili.com/x/player/playurl?" + urlencode(params))
    audio = ((result.get("data") or {}).get("dash") or {}).get("audio") or []
    order = -1 if track.get("quality") == "standard" else 1
    # AAC-LC is the compatible choice for Steam's embedded browser. Keep the requested
    # bitrate preference within each codec and try the CDN mirrors for every representation.
    audio.sort(key=lambda item: (item.get("codecs") == "mp4a.40.2", order * number(item.get("bandwidth"))), reverse=True)
    checked = set()
    failure = None
    for item in audio[:4]:
        mirrors = item.get("backupUrl") or item.get("backup_url") or []
        if not isinstance(mirrors, list):
            mirrors = []
        for url in [item.get("baseUrl") or item.get("base_url"), *mirrors[:2]]:
            if not isinstance(url, str) or not url or url in checked:
                continue
            checked.add(url)
            try:
                return verify_audio(config, "bilibili", url, mp4=True), False
            except RelayError as exc:
                if failure is None or isinstance(exc, RelayRuleError):
                    failure = exc
    if failure:
        raise failure
    code = result.get("code")
    if isinstance(code, int) and code != 0:
        raise RelayError(f"平台拒绝返回此视频分P的音频（错误 {code}）。")
    return None, False


def spotify(config, track):
    page = api(config, "spotify", "https://open.spotify.com/embed/track/" + track["id"], raw=True)
    found = re.search(r'"audioPreview"\s*:\s*\{\s*"url"\s*:\s*("(?:\\.|[^"\\])*")', page)
    return (json.loads(found[1]) if found else None), True


def youtube(config, track):
    route = "/api.php?" + urlencode({"a": "youtube_audio", "v": track["id"], "quality": track["quality"]})
    resolved = json_document(read_response(open_relay(config, route, timeout=32)))
    outcome = resolved.get("result")
    if outcome == "ok":
        stream = metadata_object(first(resolved.get("audio")))
        if valid_audio_url(stream.get("url")):
            return stream["url"], False
    explanations = {
        "busy": "中转的 YouTube 解析队列繁忙，请稍后重试。",
        "upstream_unavailable": "PHP 中转无法读取 YouTube 播放接口，请检查中转服务器的网络出口。",
        "media_unavailable": "YouTube 返回了音轨，但 PHP 中转无法读取音频。",
        "video_unavailable": "YouTube 返回「视频不可播放」（Video unavailable），没有提供音轨。",
        "session_video_unavailable": "已发送中转保存的 YouTube Cookie，但平台返回「视频不可播放」（Video unavailable）。",
        "cipher_only": "YouTube 只返回了需要进一步解析签名的音轨，没有提供可直接播放的地址。",
        "session_cipher_only": "已发送中转保存的 YouTube Cookie，但平台只返回了需要进一步解析签名的音轨。",
        "sign_in_required": "当前中转密钥没有可用的 YouTube 登录会话，平台要求登录或验证。",
        "session_rejected": "已发送中转保存的 YouTube Cookie，但平台仍要求重新登录或验证。",
        "session_no_audio": "已发送中转保存的 YouTube Cookie，但平台未返回可直接播放的音轨。",
        "session_fallback_blocked": "登录请求没有可播放音轨，匿名备用线路也被 YouTube 要求验证。",
        "player_reload_required": "YouTube 要求重新加载播放器，没有返回音轨。",
        "session_reload_required": "YouTube 收到登录会话后仍要求重新加载播放器，没有返回音轨。",
        "session_unverified": "已尝试使用中转保存的 YouTube 会话，暂时无法完成登录验证。",
        "disabled": "PHP 中转仍使用旧版解析，请更新服务端文件。",
    }
    raise RelayError(explanations.get(outcome, "YouTube 未向中转返回可直接播放的音轨。"))


RESOLVERS = {"netease": netease, "qq": qq, "kugou": kugou, "kuwo": kuwo,
             "bilibili": bilibili, "spotify": spotify, "youtube": youtube}


def playable(config, track, quality=None, warm=False):
    platform = track["platform"]
    resolver = RESOLVERS.get(platform)
    if resolver is None:
        raise RelayError("汽水音乐曲目需要原 App 发起签名请求，Decky 可查看这首歌。")
    try:
        allowed = PLATFORM_QUALITIES[platform]
        selected = quality if isinstance(quality, str) and quality in allowed else allowed[0]
        url, preview = resolver(config, {**track, "quality": selected})
        if valid_audio_url(url):
            if warm and platform not in PLATFORM_NAMES:
                verify_audio(config, platform, url)
            return url, preview
    except RelayError:
        raise
    except (AttributeError, TypeError, ValueError, UnicodeError):
        raise RelayError("平台返回的取流数据格式异常。") from None
    raise RelayError("平台未返回可用音源，可能需要账号权限或歌曲已下架。")


def audio_content_type(response):
    media_type = response.headers.get_content_type()
    return media_type.startswith(("audio/", "video/")) or media_type in (
        "application/octet-stream", "binary/octet-stream", "application/ogg",
    )


def valid_audio_url(url):
    if not isinstance(url, str):
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and parts.hostname and parts.username is None and not parts.fragment


def verify_audio(config, platform, url, mp4=False):
    if isinstance(url, str) and url.startswith("//"):
        url = "https:" + url
    if not valid_audio_url(url):
        raise RelayError("平台返回的音源地址无效。")
    headers = {"Referer": REFERERS[platform], "Range": "bytes=0-15" if mp4 else "bytes=0-0"}
    try:
        with open_relay(config, relay_route(platform, url), headers=headers) as response:
            if not audio_content_type(response):
                raise RelayError("上游返回了网页或错误信息。")
            start = response.read(16 if mp4 else 1)
            if not start:
                raise RelayError("服务器返回了空的音频响应。")
            if mp4 and start[4:8] != b"ftyp":
                raise RelayError("CDN 未返回可播放的 MP4 音频文件头。")
            return url
    except RelayRuleError as exc:
        host = diagnostic_host(urlsplit(url).hostname)
        source = f"（音源域名 {host}）" if host and host != exc.host else ""
        raise RelayRuleError(f"平台返回了音源{source}，但中转读取音频失败。{exc}", exc.host or host) from None
    except RelayError as exc:
        raise RelayError(f"平台返回了音源，但中转读取音频失败。{exc}") from None
    except OSError:
        raise RelayError("平台返回了音源，但读取中转音频时超时或连接中断。") from None


def artwork_url(platform, value):
    if not isinstance(value, str) or len(value) > 2048 or re.search(r"[\s\\\x00-\x1f]", value):
        return None
    try:
        parts = urlsplit("https:" + value if value.startswith("//") else value)
        if (parts.scheme not in ("http", "https") or parts.username is not None or parts.port is not None
                or not re.fullmatch(ARTWORK_HOSTS[platform], parts.hostname or "") or not parts.path):
            return None
    except ValueError:
        return None
    path = parts.path.replace("{size}", "400")
    return urlunsplit(("https", parts.hostname, path, "param=240y240" if platform == "netease" else "", ""))


def metadata_object(value):
    return value if isinstance(value, dict) else {}


SEARCH_PLATFORMS = ("netease", "qq", "kugou", "kuwo", "spotify", "youtube", "bilibili")
DEFAULT_SEARCH_PLATFORMS = SEARCH_PLATFORMS[:-1]
COMBINED_SEARCH = "all"
LYRIC_PLATFORMS = ("netease", "qq", "kugou", "kuwo")
SEARCH_LIMIT = 24
BILIBILI_WBI_ORDER = (46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
                      27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13)
YOUTUBE_MUSIC_VERSION = "1.20261130.07.00"


def provider_query(config, source, url, **params):
    return api(config, source, url + "?" + urlencode(params))


def search_text(value, limit=384):
    return re.sub(r"<[^<>]*>", "", unescape(str(value or ""))).strip()[:limit]


def number(value):
    try:
        return float(value)
    except (ValueError, TypeError):
        return 0


def artist_names(rows):
    if not isinstance(rows, list):
        return ()
    return tuple(search_text(metadata_object(row).get("name"), None) for row in rows)


def credit_parts(text):
    """Yield text outside and inside balanced ASCII or full-width parentheses."""
    cursor = depth = opening = 0
    for index, char in enumerate(text):
        if char in "(（":
            if depth == 0:
                opening = index
            depth += 1
        elif char in ")）" and depth:
            depth -= 1
            if depth == 0:
                yield text[cursor:opening], False
                yield text[opening:index + 1], True
                cursor = index + 1
    yield text[cursor:], False


def comparison_name(text):
    base = "".join(part for part, parenthesized in credit_parts(text) if not parenthesized)
    return " ".join(base.split()) or text


def split_artist_credit(text, separator):
    names = [""]
    for part, parenthesized in credit_parts(text):
        if parenthesized:
            names[-1] += part
        else:
            first, *rest = part.split(separator)
            names[-1] += first
            names.extend(rest)
    return tuple(name.strip() for name in names)


def search_result(platform, song_id, name, artist, album, duration, album_id="", media_id="", cover=None):
    title = search_text(name, None)
    if isinstance(artist, tuple):
        names = artist
        artist = " / ".join(filter(None, names))
    else:
        artist = search_text(artist, None)
        separator = {"kugou": "、", "kuwo": "&"}.get(platform)
        names = split_artist_credit(artist, separator) if separator else (artist,)
    result = {"id": str(song_id or ""), "platform": platform,
            "name": title[:384], "artist": artist[:384], "credits": (title, names), "album": search_text(album),
            "duration": round(duration) if math.isfinite(duration) and 0 < duration < 2**31 else 0,
            "album_id": str(album_id or "")[:64], "media_id": str(media_id or "")[:64],
            "sub_audio_id": "", "supported": True}
    if image := artwork_url(platform, cover):
        result["cover"] = image
    return result


def duration_text(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,4}(?::[0-9]{1,2}){1,2}", value):
        return 0
    seconds = 0
    for part in value.split(":"):
        seconds = seconds * 60 + int(part)
    return seconds * 1000


def bilibili_search(config, query):
    base = "https://api.bilibili.com/x/web-interface/"
    params = {"search_type": "video", "keyword": query, "order": "totalrank", "page": 1}
    try:
        nav = api(config, "bilibili", base + "nav")
    except RelayRuleError:
        # Older relays allow the legacy endpoint without requiring an upgrade for existing users.
        result = provider_query(config, "bilibili", base + "search/type", **params)
    else:
        images = metadata_object(metadata_object(nav.get("data")).get("wbi_img"))
        keys = []
        for field in ("img_url", "sub_url"):
            match = re.search(r"/([0-9a-f]{32})\.[a-z]+$", str(images.get(field, "")))
            if not match:
                raise RelayError("哔哩哔哩未返回搜索签名所需的公钥。")
            keys.append(match[1])
        public_keys = "".join(keys)
        mixin = "".join(public_keys[index] for index in BILIBILI_WBI_ORDER)
        params["keyword"] = re.sub(r"[!'()*]", "", query)
        params["wts"] = int(time.time())
        signed = urlencode(sorted(params.items()))
        signature = hashlib.md5((signed + mixin).encode()).hexdigest()
        result = api(config, "bilibili", f"{base}wbi/search/type?{signed}&w_rid={signature}")
    if result.get("code") != 0:
        raise RelayError("哔哩哔哩拒绝了视频搜索请求。请检查 PHP 中转规则和平台连接。")
    for row in metadata_object(result.get("data")).get("result") or []:
        if isinstance(row, dict) and row.get("type", "video") == "video":
            yield search_result("bilibili", row.get("bvid"), row.get("title"), row.get("author"), "",
                                duration_text(row.get("duration")), cover=row.get("pic"))


def object_path(value, *keys):
    for key in keys:
        value = metadata_object(value).get(key)
    return value


def youtube_list_items(response):
    pending = [response.get("contents")]
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            item = node.get("musicResponsiveListItemRenderer")
            if isinstance(item, dict):
                yield item
            else:
                pending.extend(reversed(node.values()))
        elif isinstance(node, list):
            pending.extend(reversed(node))


def youtube_column_runs(column, kind):
    runs = object_path(column, f"musicResponsiveListItem{kind}ColumnRenderer", "text", "runs")
    return runs if isinstance(runs, list) else []


def youtube_music_search(config, query):
    origin = "https://music.youtube.com"
    result = api(config, "youtube", origin + "/youtubei/v1/search?prettyPrint=false", data={
        "context": {"client": {"clientName": "WEB_REMIX", "clientVersion": YOUTUBE_MUSIC_VERSION,
                               "hl": "zh-CN", "gl": "HK", "platform": "DESKTOP"}},
        "query": query, "params": "EgWKAQIIAWoKEAkQBRAKEAMQBA%3D%3D",
    }, headers={"Origin": origin, "X-Origin": origin, "X-YouTube-Client-Name": "67",
                "X-YouTube-Client-Version": YOUTUBE_MUSIC_VERSION})
    if not isinstance(result.get("contents"), dict):
        raise RelayError("YouTube Music 未返回歌曲搜索结果，请检查中转到平台的连接。")
    for item in youtube_list_items(result):
        columns = item.get("flexColumns")
        if not isinstance(columns, list) or not columns:
            continue
        title = youtube_column_runs(columns[0], "Flex")
        song_id = object_path(item, "playlistItemData", "videoId") or object_path(
            item, "overlay", "musicItemThumbnailOverlayRenderer", "content", "musicPlayButtonRenderer",
            "playNavigationEndpoint", "watchEndpoint", "videoId")
        if not song_id:
            song_id = next((video_id for run in title
                if (video_id := object_path(run, "navigationEndpoint", "watchEndpoint", "videoId"))), None)
        if not song_id or not title:
            continue
        artists, album, duration = [], "", 0
        for run in youtube_column_runs(columns[1] if len(columns) > 1 else None, "Flex"):
            label = search_text(metadata_object(run).get("text"))
            if not label or label in ("•", "·", "&", ",", "、") or label.lower() in ("song", "歌曲", "歌曲內容", "曲"):
                continue
            browse_id = object_path(run, "navigationEndpoint", "browseEndpoint", "browseId")
            if parsed_duration := duration_text(label):
                duration = parsed_duration
            elif isinstance(browse_id, str) and browse_id.startswith("MPRE"):
                album = label
            else:
                artists.append(label)
        if not duration:
            for column in item.get("fixedColumns") or []:
                for run in youtube_column_runs(column, "Fixed"):
                    duration = duration or duration_text(metadata_object(run).get("text"))
        name = "".join(str(metadata_object(run).get("text") or "") for run in title)
        yield search_result("youtube", song_id, name, tuple(artists), album, duration)


def search_tracks(config, platform, query):
    def get(url, **params):
        return provider_query(config, platform, url, **params)

    out = []
    if platform == "netease":
        result = api(config, platform, "https://music.163.com/api/search/get/web",
                     form={"type": 1, "s": query, "limit": SEARCH_LIMIT, "offset": 0})
        for row in metadata_object(result.get("result")).get("songs") or []:
            album = metadata_object(row.get("album") or row.get("al"))
            out.append(search_result(platform, row.get("id"), row.get("name"),
                                     artist_names(row.get("artists") or row.get("ar")), album.get("name"),
                                     number(row.get("duration") or row.get("dt")), album.get("id"),
                                     cover=album.get("picUrl")))
    elif platform == "qq":
        result = get("https://c.y.qq.com/soso/fcgi-bin/client_search_cp",
                     format="json", n=SEARCH_LIMIT, p=1, w=query, cr=1, g_tk=5381)
        data = metadata_object(result.get("data"))
        for row in metadata_object(data.get("song")).get("list") or []:
            album, file = metadata_object(row.get("album")), metadata_object(row.get("file"))
            mid = row.get("songmid") or row.get("mid")
            media_id = row.get("strMediaMid") or file.get("media_mid") or mid
            out.append(search_result(platform, mid, row.get("songname") or row.get("name"),
                                     artist_names(row.get("singer")), row.get("albumname") or album.get("name"),
                                     number(row.get("interval")) * 1000, row.get("albummid") or album.get("mid"), media_id))
    elif platform == "kugou":
        result = get("https://songsearch.kugou.com/song_search_v2", keyword=query, page=1, pagesize=SEARCH_LIMIT,
                     platform="WebFilter", filter=2, iscorrection=1, privilege_filter=0)
        for row in metadata_object(result.get("data")).get("lists") or []:
            names = artist_names(row.get("Singers"))
            artist = names if names and all(names) else row.get("SingerName")
            out.append(search_result(platform, row.get("FileHash"), row.get("SongName"), artist,
                                     row.get("AlbumName"), number(row.get("Duration")) * 1000, row.get("AlbumID")))
    elif platform == "kuwo":
        result = get("https://search.kuwo.cn/r.s", client="kt", cluster=0, strategy=2012, ver="mbox",
                     encoding="utf8", rformat="json", mobi=1, vipver=1, ft="music", newver=1, vermerge=1,
                     show_copyright_off=1, issubtitle=1, correct=1, pn=0, rn=SEARCH_LIMIT, all=query)
        for row in result.get("abslist") or []:
            out.append(search_result(platform, row.get("DC_TARGETID"), row.get("SONGNAME") or row.get("NAME"),
                                     row.get("ARTIST"), row.get("ALBUM"), number(row.get("DURATION")) * 1000,
                                     row.get("ALBUMID")))
    elif platform == "spotify":
        if not has_relay_login(config, platform):
            raise RelayError("当前中转密钥没有可用的 Spotify 账号，请在中转服务配置可用账号。")
        result = get("https://api.spotify.com/v1/search", q=query, type="track", limit=10)
        for row in metadata_object(result.get("tracks")).get("items") or []:
            album = metadata_object(row.get("album"))
            cover = metadata_object(first(album.get("images"))).get("url")
            out.append(search_result(platform, row.get("id"), row.get("name"), artist_names(row.get("artists")),
                                     album.get("name"), number(row.get("duration_ms")), cover=cover))
    elif platform == "bilibili":
        out.extend(bilibili_search(config, query))
    elif platform == "youtube":
        out.extend(youtube_music_search(config, query))
    unique = {}
    for track in out:
        if re.fullmatch(IDS[platform], track["id"]):
            unique.setdefault(track["id"], track)
    return list(unique.values())[:SEARCH_LIMIT]


def merge_search_group(matches):
    if len(matches) == 1:
        return matches[0]

    sources = {}
    for track in matches:
        sources.setdefault(track["platform"], track)
    # Use a full playback source as the default when Spotify also offers a preview.
    primary = next((track for platform, track in sources.items() if platform != "spotify"), matches[0])
    title, names = primary["credits"]
    full_names = list(names)
    # Align each source's credits by the name outside parentheses, keeping the primary artist order.
    positions = sorted(range(len(names)), key=lambda index: comparison_name(names[index]))
    for track in matches:
        other_title, other_names = track["credits"]
        if len(other_title) > len(title):
            title = other_title
        for index, name in zip(positions, sorted(other_names, key=comparison_name)):
            if len(name) > len(full_names[index]):
                full_names[index] = name

    merged = {**primary, "name": title[:384]}
    if tuple(full_names) != names:
        merged["artist"] = " / ".join(full_names)[:384]
    merged["credits"] = (title, tuple(full_names))
    if len(sources) > 1:
        merged["sources"] = sources
    return merged


async def combined_search_tracks(config, query, platforms):
    responses = await asyncio.gather(
        *(asyncio.to_thread(search_tracks, config, platform, query) for platform in platforms),
        return_exceptions=True,
    )
    available = []
    unavailable = []
    for platform, response in zip(platforms, responses):
        if isinstance(response, BaseException):
            unavailable.append(platform)
        else:
            available.append(response)
    if not available:
        detail = next((str(response) for response in responses if isinstance(response, RelayError)), "")
        raise RelayError("综合搜索失败，所有平台均未能返回结果。" + detail)

    groups = []
    by_credits = {}
    # Interleave provider rankings so the first pages show results from several platforms.
    for group in zip_longest(*available):
        for track in group:
            if track is None:
                continue
            title, names = track["credits"]
            if not title or not names or not all(names):
                groups.append([track])
                continue
            key = (comparison_name(title), tuple(sorted(map(comparison_name, names))))
            if key not in by_credits:
                by_credits[key] = []
                groups.append(by_credits[key])
            by_credits[key].append(track)
    return [merge_search_group(matches) for matches in groups], unavailable


LRC_TIME = re.compile(r"\[(\d{1,4}):(\d{1,2})(?:[.:](\d{1,3}))?\]")


def parse_lrc(value):
    if not isinstance(value, str):
        return []
    offset_match = re.search(r"(?im)^\[offset:\s*([+-]?\d{1,6})\s*\]", value)
    offset = (int(offset_match[1]) / 1000) if offset_match else 0
    rows = []
    for line in value.splitlines():
        matches = list(LRC_TIME.finditer(line))
        if not matches:
            continue
        text = search_text(line[matches[-1].end():])
        if text:
            for match in matches:
                fraction = match[3] or ""
                time_at = int(match[1]) * 60 + int(match[2]) + int(fraction.ljust(3, "0")) / 1000
                rows.append({"at": max(0, time_at - offset), "text": text})
    return sorted(rows, key=lambda row: row["at"])[:1500]


def decoded_lrc(value):
    if not isinstance(value, str):
        return ""
    if value.startswith("["):
        return value
    try:
        return base64.b64decode(value).decode("utf-8-sig", errors="replace")
    except ValueError:
        return ""


def track_lyrics(config, track):
    platform, song_id = track["platform"], track["id"]

    def get(url, **params):
        return provider_query(config, platform, url, **params)

    if platform == "netease":
        result = get("https://music.163.com/api/song/lyric", id=song_id, lv=-1, kv=-1, tv=-1)
        return parse_lrc(metadata_object(result.get("lrc")).get("lyric"))
    if platform == "qq":
        result = get("https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg", songmid=song_id,
                     format="json", g_tk=5381)
        return parse_lrc(decoded_lrc(result.get("lyric")))
    if platform == "kugou":
        result = get("https://krcs.kugou.com/search", ver=1, man="yes", client="mobi", keyword="",
                     duration=track["duration"], hash=song_id.upper())
        best = metadata_object(first(result.get("candidates")))
        if best.get("id") and best.get("accesskey"):
            result = get("https://lyrics.kugou.com/download", ver=1, client="pc", fmt="lrc", charset="utf8",
                         id=best["id"], accesskey=best["accesskey"])
            return parse_lrc(decoded_lrc(result.get("content")))
    if platform == "kuwo":
        result = get("https://www.kuwo.cn/openapi/v1/www/lyric/getlyric", musicId=song_id)
        rows = []
        for row in metadata_object(result.get("data")).get("lrclist") or []:
            text = search_text(row.get("lineLyric"))
            at = number(row.get("time"))
            if text and math.isfinite(at) and at >= 0:
                rows.append({"at": at, "text": text})
        return sorted(rows, key=lambda row: row["at"])[:1500]
    return []


def lookup_artwork(config, track):
    platform, song_id = track["platform"], track["id"]
    album_id = track["album_id"]
    if cover := track.get("cover"):
        return cover

    def get(url, query=None):
        return api(config, platform, url + ("?" + urlencode(query) if query else ""))

    if platform == "netease":
        result = get("https://music.163.com/api/song/detail/", {"ids": f"[{song_id}]"})
        album = metadata_object(metadata_object(first(result.get("songs"))).get("album"))
        value = album.get("picUrl")
    elif platform == "qq":
        if not re.fullmatch(r"[A-Za-z0-9]{14}", album_id):
            result = get("https://c.y.qq.com/v8/fcg-bin/fcg_play_single_song.fcg", {
                "songmid": song_id, "tpl": "yqq_song_detail", "format": "json", "g_tk": "5381",
            })
            album = metadata_object(metadata_object(first(result.get("data"))).get("album"))
            album_id = str(album.get("mid") or "")
        value = (f"https://y.gtimg.cn/music/photo_new/T002R300x300M000{album_id}.jpg"
                 if re.fullmatch(r"[A-Za-z0-9]{14}", album_id) else None)
    elif platform == "kugou":
        if re.fullmatch(r"[1-9][0-9]{0,17}", album_id):
            try:
                album = get("http://mobilecdn.kugou.com/api/v3/album/info", {"albumid": album_id})
                cover = artwork_url(platform, metadata_object(album.get("data")).get("imgurl"))
                if cover:
                    return cover
            except RelayError:
                pass  # Older relays or albums without artwork can fall back to the song details.
        result = get("https://m.kugou.com/app/i/getSongInfo.php", {"cmd": "playInfo", "hash": song_id})
        return artwork_url(platform, result.get("album_img")) or artwork_url(platform, result.get("imgUrl"))
    elif platform == "kuwo" and re.fullmatch(r"[1-9][0-9]{0,18}", album_id):
        album = get("https://search.kuwo.cn/r.s", {
            "stype": "albuminfo", "albumid": album_id, "show_copyright_off": 1, "alflac": 1,
            "vipver": 1, "sortby": 1, "newver": 1, "mobi": 1, "encoding": "utf8", "rformat": "json",
        })
        value = album.get("hts_img")
        if isinstance(value, str) and re.fullmatch(r"[0-9]+/[A-Za-z0-9._/-]+\.(?:jpe?g|png|webp)", value, re.I):
            value = "https://img4.kuwo.cn/star/albumcover/240/" + value.split("/", 1)[1]
    elif platform == "bilibili":
        result = get("https://api.bilibili.com/x/web-interface/view", {"bvid": song_id})
        value = metadata_object(result.get("data")).get("pic")
    elif platform == "youtube":
        value = f"https://i.ytimg.com/vi/{song_id}/hqdefault.jpg"
    elif platform == "spotify":
        result = get("https://open.spotify.com/oembed", {"url": "https://open.spotify.com/track/" + song_id})
        value = result.get("thumbnail_url")
    else:
        return None
    return artwork_url(platform, value)


def download_artwork(config, platform, url):
    def read_image(response):
        with response:
            if not response.headers.get_content_type().startswith("image/"):
                return None
            data = response.read(3 * 1024 * 1024 + 1)
            return data if 0 < len(data) <= 3 * 1024 * 1024 else None

    target = artwork_url(platform, url)
    if not target:
        return None
    headers = {"User-Agent": UA, "Referer": REFERERS[platform], "Accept": "image/*"}
    opener = build_opener(ProxyHandler({}), NoRedirects(), HTTPSHandler(context=relay_tls()))
    try:
        for _ in range(3):
            try:
                image = read_image(opener.open(Request(target, headers=headers), timeout=6))
                if image:
                    return image
                break
            except HTTPError as error:
                with error:
                    location = error.headers.get("Location")
                    if error.code not in (301, 302, 303, 307, 308) or not location:
                        break
                    target = artwork_url(platform, urljoin(target, location))
                    if not target:
                        break
    except (OSError, ValueError):
        pass
    try:
        return read_image(open_relay(config, relay_route(platform, url), headers=headers, timeout=8))
    except (RelayError, OSError):
        return None


def track_from_record(track):
    if not isinstance(track, dict):
        return None
    platform, song_id = track.get("platform"), track.get("id")
    if not isinstance(platform, str) or platform not in IDS or not isinstance(song_id, str):
        return None
    if not re.fullmatch(IDS[platform], song_id):
        return None
    duration = track.get("duration")
    row = {key: track[key][:384] if isinstance(track.get(key), str) else ""
           for key in ("name", "artist", "album", "sub_audio_id", "media_id", "album_id")}
    names = split_artist_credit(row["artist"], " / ")
    if len(names) == 1:
        names = split_artist_credit(row["artist"], "、")
    if len(names) == 1 and platform in ("qq", "kuwo"):
        names = split_artist_credit(row["artist"], "/" if platform == "qq" else "&")
    row["artists"] = [name for name in names if name]
    row.update({"id": song_id, "platform": platform, "duration": duration if isinstance(duration, int) else 0,
                "supported": platform in RESOLVERS})
    if platform in ARTWORK_HOSTS:
        for field in ("cover", "coverUrl", "picUrl", "artwork", "albumArtUrl", "albumPicUrl"):
            if cover := artwork_url(platform, track.get(field)):
                row["cover"] = cover
                break
    return row


def playlist_from(config, timeout=15, follow_redirects=True):
    raw = read_response(open_relay(config, "/api.php?a=playlist", timeout=timeout, follow_redirects=follow_redirects))
    if raw.lstrip().startswith("<"):
        raise RelayError("该地址返回了网页。请检查中转服务部署目录、登录页或反向代理。")
    reply = json_document(raw)
    if "playlist" not in reply:
        raise RelayError("服务器没有返回共享歌单。")
    playlist = reply["playlist"]
    if playlist is None:
        return None
    if not isinstance(playlist, dict) or not isinstance(playlist.get("tracks"), list):
        raise RelayError("共享歌单格式错误。")
    output = [row for track in playlist["tracks"][:1500] if (row := track_from_record(track)) is not None]
    return {"name": str(playlist.get("name") or "共享歌单")[:384],
            "revision": str(playlist.get("revision") or "")[:64], "tracks": output}


class StreamHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_HEAD(self):
        self.stream(False)

    def do_GET(self):
        self.stream(True)

    def stream(self, send_body):
        # Only a ticket minted for the current playlist can reach the relay.
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            self.send_error(400)
            return
        ticket = self.server.tickets.get(self.path.removeprefix("/stream/")) if self.path.startswith("/stream/") else None
        if ticket is None:
            self.send_error(404)
            return
        config, platform, target = ticket
        headers = {"Referer": REFERERS[platform]}
        byte_range = self.headers.get("Range")
        if byte_range:
            if not re.fullmatch(r"bytes=(?:\d{1,16}-\d{0,16}|-\d{1,16})", byte_range):
                self.send_error(416)
                return
            headers["Range"] = byte_range
        # Some CDNs reject HEAD even though GET works. Probe one byte to
        # obtain the full size when a browser asks for the stream's headers.
        probe_head = platform in ("bilibili", "youtube") and self.command == "HEAD"
        if probe_head:
            headers.setdefault("Range", "bytes=0-0")
        try:
            remote = open_relay(config, relay_route(platform, target), "GET" if probe_head else self.command,
                                headers=headers)
        except RelayError:
            self.send_error(502)
            return
        with remote:
            if not audio_content_type(remote):
                self.send_error(502)
                return
            status = remote.status
            fields = {name: remote.headers.get(name) for name in
                      ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges")}
            if platform == "bilibili":
                fields["Content-Type"] = "audio/mp4"
            if probe_head and not byte_range and status == 206:
                total = re.fullmatch(r"bytes [0-9]+-[0-9]+/([0-9]+)", fields["Content-Range"] or "")
                if not total:
                    self.send_error(502)
                    return
                status = 200
                fields.update({"Content-Length": total[1], "Content-Range": None, "Accept-Ranges": "bytes"})
            self.send_response(status)
            for field, value in fields.items():
                if value:
                    self.send_header(field, value)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if send_body:
                try:
                    while data := remote.read(64 * 1024):
                        self.wfile.write(data)
                except OSError:
                    pass


class Plugin:
    def __init__(self, settings_dir=None):
        self.desktop_autostart = None
        self.desktop_task = None
        self.desktop_error = ""
        self.desktop_progress = None
        if settings_dir is None:
            import decky

            settings_dir = decky.DECKY_PLUGIN_SETTINGS_DIR
            if sys.platform == "linux" and os.geteuid() != 0 and Path("/usr/bin/python3").is_file():
                home = Path(getattr(decky, "DECKY_USER_HOME", Path.home()))
                self.desktop_data = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")
                if not self.desktop_data.is_absolute():
                    self.desktop_data = home / ".local/share"
                config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
                if not config.is_absolute():
                    config = home / ".config"
                self.desktop_autostart = config / "autostart/io.github.miaoluoyuanlina.NeriPlayerDecky-decky.desktop"
        directory = Path(settings_dir)
        self.connection_file = directory / "connection.json"
        self.draft_file = directory / "connection-draft.json"
        self.lan_file = directory / "lan-connection.json"
        self.config = None
        self.manual_config = None
        self.draft = None
        self.lan = {"active": False, "key": "", "last": ""}
        self.lan_error = ""
        self.lan_servers = []
        self.connection_lock = asyncio.Lock()
        self.artwork_slot = asyncio.Lock()
        self.artwork_cache = {}
        self.search_results = {}
        self.active_search = None
        self.playlist = None
        self.streams = None
        self.generation = 0

    async def _main(self):
        self.draft = read_settings(self.draft_file)
        self.lan = read_lan_settings(self.lan_file)
        try:
            saved = read_settings(self.connection_file)
            if saved:
                self.manual_config = connection(*saved)
        except RelayError:
            pass
        if self.lan["active"]:
            try:
                await self.connect_lan(self.lan["key"])
            except RelayError:
                pass
        else:
            self.config = self.manual_config

    async def _unload(self):
        if self.desktop_task and not self.desktop_task.done():
            self.desktop_task.cancel()
            await asyncio.gather(self.desktop_task, return_exceptions=True)
        self.generation += 1
        server, self.streams = self.streams, None
        if server is not None:
            server.tickets.clear()
            await asyncio.to_thread(server.shutdown)
            server.server_close()

    async def _uninstall(self):
        if self.desktop_autostart is not None:
            await self.configure_desktop("uninstall")
        self.connection_file.unlink(missing_ok=True)
        self.draft_file.unlink(missing_ok=True)
        self.lan_file.unlink(missing_ok=True)
        (self.connection_file.parent / "desktop-appearance.json").unlink(missing_ok=True)

    async def save_desktop_appearance(self, accent, record, platform=""):
        colors = (accent, record) if platform == "" else (accent, record, platform)
        if any(not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color) for color in colors):
            raise RelayError("无效的桌面主题颜色。")
        path = self.connection_file.parent / "desktop-appearance.json"
        await asyncio.to_thread(save_json, path, {"accent": accent, "record": record, "platform": platform})

    async def desktop_support_status(self):
        return {
            "available": self.desktop_autostart is not None,
            "enabled": self.desktop_autostart is not None and self.desktop_autostart.is_file(),
            "busy": self.desktop_task is not None and not self.desktop_task.done(),
            "error": self.desktop_error,
            "progress": self.desktop_progress,
        }

    async def set_desktop_support(self, enabled):
        if self.desktop_autostart is None or type(enabled) is not bool:
            raise RelayError("桌面支持仅能由 SteamOS 上的普通用户启用。")
        if self.desktop_task is None or self.desktop_task.done():
            self.desktop_error = ""
            self.desktop_progress = None
            self.desktop_task = asyncio.create_task(self.configure_desktop("enable" if enabled else "disable"))
        return await self.desktop_support_status()

    async def read_desktop_progress(self, process):
        async for line in process.stdout:
            try:
                item = json.loads(line)
                if (isinstance(item, dict) and isinstance(item.get("label"), str)
                        and all(type(item.get(key)) is int and item[key] >= 0 for key in ("received", "total"))):
                    self.desktop_progress = item
            except (ValueError, UnicodeError):
                continue
        return await process.wait()

    async def configure_desktop(self, action):
        installer = Path(__file__).resolve().parent / "desktop/install.py"
        enabled = action == "enable"
        env = os.environ.copy()
        # Decky can be bundled with private Python and shared libraries. Use the host interpreter's environment.
        for key in ("PYTHONHOME", "PYTHONPATH", "LD_LIBRARY_PATH"):
            env.pop(key, None)
        try:
            process = await asyncio.create_subprocess_exec(
                "/usr/bin/python3", str(installer), action,
                str(self.desktop_data), str(self.desktop_autostart), str(self.connection_file.parent),
                stdout=asyncio.subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True, env=env,
            )
            try:
                result = await asyncio.wait_for(self.read_desktop_progress(process), timeout=1200 if enabled else 15)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await process.wait()
                raise
            if result != 0:
                stage = self.desktop_progress["label"].removeprefix("正在") if self.desktop_progress else "安装桌面组件"
                self.desktop_error = (f"{stage}失败。请检查网络和用户目录空间，然后重试。" if enabled
                                      else "无法清理桌面启动项，请重试。")
        except asyncio.TimeoutError:
            self.desktop_error = "桌面支持设置超时，请重试。"
        except OSError:
            self.desktop_error = "无法启动桌面安装程序，请检查系统 Python 和用户目录权限。"
        finally:
            self.desktop_progress = None

    async def status(self):
        form = self.draft or self.manual_config
        return {"server": self.config[0] if self.config else "", "configured": self.config is not None,
                "inputServer": form[0] if form else "", "hasSavedKey": bool(form and form[1]),
                "hasDraft": self.draft is not None, "connectionMode": "lan" if self.lan["active"] else "manual",
                "lanError": self.lan_error, "lanServers": self.lan_servers}

    def use_connection(self, config, playlist):
        self.generation += 1
        self.config = config
        self.playlist = playlist
        self.artwork_cache.clear()
        self.search_results.clear()
        self.active_search = None
        if self.streams:
            self.streams.tickets.clear()

    async def connect_lan(self, key):
        if not isinstance(key, str) or not re.fullmatch(r"[!-~]{0,128}", key.strip()):
            raise RelayError("请输入有效的局域网密钥，免密服务器可留空。")
        key = key.strip()
        async with self.connection_lock:
            draft = {**self.lan, "active": True, "key": key}
            self.lan_servers = []
            self.lan_error = ""
            try:
                await asyncio.to_thread(save_json, self.lan_file, draft)
                self.lan = draft
                candidates, mismatch = await asyncio.to_thread(discover_lan, key, draft["last"])
                if not candidates:
                    if mismatch:
                        raise RelayError("找到了本地中转服务器，但密钥不匹配，或服务器未开启免密连接。")
                    raise RelayError(f"未找到本地中转服务器。请确认手机和 Steam Deck 在同一局域网，且本地中转正在监听 {LAN_PORT}。")

                limit = asyncio.Semaphore(8)

                async def verify(peer):
                    async with limit:
                        try:
                            return await asyncio.to_thread(verify_lan_candidate, peer, key)
                        except RelayError:
                            return None

                found = [(peer, result) for peer, result in zip(candidates, await asyncio.gather(*(verify(peer) for peer in candidates)))
                         if result is not None]
                if not found:
                    raise RelayError("已发现本地中转，但无法读取歌单接口。请检查手机的本地网络权限或网络隔离设置。")
                selected, (config, playlist) = next((item for item in found if item[1][1] is not None), found[0])
                # Try the previous device first. Prefer a device with a mapped playlist when that device is empty.
                next_settings = {**draft, "last": f"{selected}:{LAN_PORT}"}
                await asyncio.to_thread(save_json, self.lan_file, next_settings)
                self.lan = next_settings
                self.lan_servers = [f"{ip}:{LAN_PORT}" for ip, _ in found]
                self.use_connection(config, playlist)
                return playlist
            except OSError as error:
                self.lan_error = "无法查找本地中转或保存局域网设置。"
                raise RelayError(self.lan_error) from error
            except RelayError as error:
                self.lan_error = str(error)
                raise

    async def set_connection(self, server, key):
        if not isinstance(server, str) or (key is not None and not isinstance(key, str)):
            raise RelayError("请输入服务器地址和密钥。")
        if len(server) > 2048 or (key is not None and len(key) > 1024):
            raise RelayError("中转地址或密钥过长。")
        async with self.connection_lock:
            key_error = None
            if key is None:
                saved = self.draft or self.manual_config
                key = saved[1] if saved else ""
                if saved and key and server.strip() != saved[0].strip():
                    try:
                        previous, _ = connection(saved[0], key)
                        target, _ = connection(server, key)
                        reuse = allowed_redirect(previous, target)
                    except (RelayError, ValueError):
                        reuse = False
                    if not reuse:
                        key = ""
                        key_error = "服务器域名、端口或协议已变更，请重新输入密钥。"
            try:
                await asyncio.to_thread(save_settings, self.draft_file, (server, key))
            except OSError:
                raise RelayError("无法保存连接资料，请检查 配置目录权限。") from None
            self.draft = (server, key)
            if key_error:
                raise RelayError(key_error)
            config = connection(server, key)
            current = await asyncio.to_thread(playlist_from, config)
            try:
                await asyncio.to_thread(save_settings, self.connection_file, config)
                if self.lan["active"]:
                    mode = {**self.lan, "active": False}
                    await asyncio.to_thread(save_json, self.lan_file, mode)
                    self.lan = mode
                self.draft_file.unlink(missing_ok=True)
            except OSError:
                raise RelayError("已连接服务器，但无法保存配置，请检查 配置目录权限。") from None
            self.manual_config = config
            self.draft = None
            self.lan_error = ""
            self.lan_servers = []
            self.use_connection(config, current)
            return current

    async def get_playlist(self):
        if self.config is None:
            raise RelayError("请先设置中转服务器。")
        config = self.config
        generation = self.generation
        current = await asyncio.to_thread(playlist_from, config)
        if generation != self.generation:
            raise RelayError("中转服务器设置已变更，请重新刷新。")
        if (current or {}).get("revision") != (self.playlist or {}).get("revision"):
            self.artwork_cache.clear()
        self.playlist = current
        return current

    async def get_artwork(self, revision, index, source=None):
        playlist, config = self.find_queue(revision), self.config
        generation = self.generation
        if not config or not playlist or playlist["revision"] != revision:
            return None
        track = self.queue_track(playlist, index, source)
        if track is None:
            return None
        platform = track["platform"]
        identifier = track["album_id"] if platform in ("netease", "qq", "kugou", "kuwo") else ""
        key = (platform, "album", identifier) if identifier and identifier != "0" else (platform, "track", track["id"])
        async with self.artwork_slot:
            if generation != self.generation or self.find_queue(revision) is None:
                return None
            if key not in self.artwork_cache:
                url = await asyncio.to_thread(lookup_artwork, config, track)
                if generation != self.generation or self.find_queue(revision) is None:
                    return None
                if url:
                    if len(self.artwork_cache) >= 1500:
                        self.artwork_cache.pop(next(iter(self.artwork_cache)))
                    self.artwork_cache[key] = url
                return url
            return self.artwork_cache[key]

    def find_queue(self, revision):
        if not isinstance(revision, str):
            return None
        if self.playlist and self.playlist["revision"] == revision:
            return self.playlist
        if self.active_search and self.active_search["revision"] == revision:
            return self.active_search
        return self.search_results.get(revision)

    @staticmethod
    def queue_track(playlist, index, source):
        if type(index) is not int or not 0 <= index < len(playlist["tracks"]):
            return None
        track = playlist["tracks"][index]
        if source is None or source == track["platform"]:
            return track
        return track.get("sources", {}).get(source) if isinstance(source, str) else None

    async def restore_track(self, server, snapshot):
        if not self.config or server != self.config[0]:
            return None
        track = track_from_record(snapshot)
        if not track or not track["supported"]:
            return None
        return self.save_search_queue("上次播放", [track])

    def save_search_queue(self, name, tracks, unavailable=None):
        revision = "search-" + secrets.token_hex(16)
        result = {"name": name, "revision": revision, "tracks": tracks}
        if unavailable:
            result["unavailablePlatforms"] = unavailable
        self.search_results[revision] = result
        if len(self.search_results) > 16:
            self.search_results.pop(next(iter(self.search_results)))
        return result

    async def search_music(self, platform, query, included_platforms=None):
        if not self.config:
            raise RelayError("请先设置中转服务器。")
        if (platform != COMBINED_SEARCH and platform not in SEARCH_PLATFORMS
                or not isinstance(query, str) or not 1 <= len(query.strip()) <= 100):
            raise RelayError("请选择搜索平台，并输入 1 至 100 字的关键词。")
        generation = self.generation
        query = query.strip()
        if platform == COMBINED_SEARCH:
            selected = DEFAULT_SEARCH_PLATFORMS
            if included_platforms is not None:
                if not isinstance(included_platforms, list) or any(id not in SEARCH_PLATFORMS for id in included_platforms):
                    raise RelayError("综合搜索包含未知平台。")
                selected = tuple(id for id in SEARCH_PLATFORMS if id in included_platforms)
            if not selected:
                raise RelayError("请在设置中为综合搜索至少开启一个平台。")
            tracks, unavailable = await combined_search_tracks(self.config, query, selected)
        else:
            tracks = await asyncio.to_thread(search_tracks, self.config, platform, query)
            unavailable = []
        if generation != self.generation:
            raise RelayError("中转服务器设置已变更，请重新搜索。")
        for track in tracks:
            _, names = track.pop("credits")
            track["artists"] = [name[:384] for name in names if name]
            for source in track.get("sources", {}).values():
                del source["credits"]
        return self.save_search_queue(query, tracks, unavailable)

    async def get_lyrics(self, revision, index, source=None):
        playlist, config = self.find_queue(revision), self.config
        if not config or not playlist:
            return []
        track = self.queue_track(playlist, index, source)
        if track is None or track["platform"] not in LYRIC_PLATFORMS:
            return []
        generation = self.generation
        rows = await asyncio.to_thread(track_lyrics, config, track)
        return rows if generation == self.generation else []

    async def resolve_track(self, revision, index, quality=None, warm=False, source=None):
        playlist, config = self.find_queue(revision), self.config
        if not config or not playlist or playlist["revision"] != revision:
            return {"error": "歌单已变更，请刷新后再播放。"}
        track = self.queue_track(playlist, index, source)
        if track is None:
            return {"error": "曲目或所选播放平台不存在。"}
        generation = self.generation
        try:
            url, preview = await asyncio.to_thread(playable, config, track, quality, warm is True)
        except RelayError as exc:
            platform = PLATFORM_NAMES.get(track["platform"], track["platform"])
            return {"error": f"{platform} · {exc}"}
        current = self.find_queue(revision)
        if generation != self.generation or current is None:
            return {"error": "歌单已变更，请刷新后再播放。"}
        if warm is not True and revision.startswith("search-"):
            self.active_search = current
        if self.streams is None:
            self.streams = ThreadingHTTPServer(("127.0.0.1", 0), StreamHandler)
            self.streams.tickets = {}
            Thread(target=self.streams.serve_forever, daemon=True).start()
        ticket = secrets.token_urlsafe(32)
        if len(self.streams.tickets) >= 6:
            self.streams.tickets.pop(next(iter(self.streams.tickets)))
        self.streams.tickets[ticket] = (config, track["platform"], url)
        return {"url": f"http://127.0.0.1:{self.streams.server_port}/stream/{ticket}", "preview": preview}
