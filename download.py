#!/usr/bin/env python3
"""
汽水音乐下载器
用法:
  python3 download.py "分享链接"
  python3 download.py "track_id"
  python3 download.py "链接1" "链接2"
  python3 download.py --file links.txt
  python3 download.py --api "分享链接"        # 强制使用第三方API
"""

import re
import json
import sys
import os
import ssl
import time
import struct
import base64
import subprocess
import html as html_mod
from pathlib import Path
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from urllib.parse import urlparse, parse_qs, unquote, quote, urlencode
from urllib.error import HTTPError, URLError

OUTPUT_DIR = Path.home() / "Downloads" / "Music"
COOKIE_FILE = Path(__file__).parent / ".cookie"
SESSIONID_FILE = Path(__file__).parent / ".sessionid"

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)

HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": "https://music.douyin.com/",
}

CTX = ssl.create_default_context()


# ── Cookie ───────────────────────────────────────────────────

def load_cookie():
    if COOKIE_FILE.exists():
        c = COOKIE_FILE.read_text().strip()
        if c:
            return c
    return None


def load_sessionid():
    if SESSIONID_FILE.exists():
        s = SESSIONID_FILE.read_text().strip()
        if s:
            return s
    return None


def login_flow():
    print("=== 汽水音乐VIP认证 ===")
    print("1. 在Windows上安装汽水音乐PC客户端 + Fiddler")
    print("2. Fiddler开启HTTPS解密，打开汽水音乐并登录VIP")
    print("3. 播放任意歌曲，在Fiddler中找 qishui.com 的请求")
    print("4. 从Cookie中复制 sessionid 的值")
    print()
    sid = input("粘贴sessionid: ").strip()
    if not sid:
        print("✗ 未输入")
        return
    SESSIONID_FILE.write_text(sid)
    print(f"✓ SessionID已保存，付费歌曲将使用VIP通道下载")


def logout_flow():
    removed = False
    if SESSIONID_FILE.exists():
        SESSIONID_FILE.unlink()
        removed = True
    if COOKIE_FILE.exists():
        COOKIE_FILE.unlink()
        removed = True
    print("✓ 认证信息已清除" if removed else "没有保存的认证信息")


# ── HTTP helpers ──────────────────────────────────────────────

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def http_get(url, headers=None, allow_redirects=True, timeout=15):
    hdrs = {**HEADERS, **(headers or {})}
    cookie = load_cookie()
    if cookie and "Cookie" not in hdrs:
        hdrs["Cookie"] = cookie
    req = Request(url, headers=hdrs)
    try:
        if allow_redirects:
            return urlopen(req, context=CTX, timeout=timeout)
        else:
            opener = build_opener(NoRedirect)
            return opener.open(req, timeout=timeout)
    except HTTPError as e:
        if not allow_redirects and e.code in (301, 302, 303, 307, 308):
            return e
        raise


def http_get_text(url, **kw):
    resp = http_get(url, **kw)
    data = resp.read()
    charset = resp.headers.get_content_charset() or "utf-8"
    return data.decode(charset, errors="replace")


def http_get_json(url, **kw):
    return json.loads(http_get_text(url, **kw))


# ── URL / track_id 解析 ──────────────────────────────────────

def resolve_short_link(url):
    """跟随短链接重定向，获取最终URL"""
    try:
        resp = http_get(url, allow_redirects=False)
        location = resp.headers.get("Location", "")
        if location:
            return location
    except Exception:
        pass
    try:
        resp = http_get(url)
        return resp.url
    except Exception:
        return url


def extract_track_id(text):
    """从各种输入格式中提取 track_id"""
    text = text.strip()

    if re.match(r"^\d{15,25}$", text):
        return text

    m = re.search(r"track_id=(\d+)", text)
    if m:
        return m.group(1)

    if "qishui.douyin.com/s/" in text or "qishui.com/s/" in text:
        resolved = resolve_short_link(text)
        m = re.search(r"track_id=(\d+)", resolved)
        if m:
            return m.group(1)

    urls = re.findall(r"https?://[^\s<>\"']+", text)
    for u in urls:
        if "qishui" in u or "music.douyin" in u:
            m = re.search(r"track_id=(\d+)", u)
            if m:
                return m.group(1)
            if "/s/" in u:
                resolved = resolve_short_link(u)
                m = re.search(r"track_id=(\d+)", resolved)
                if m:
                    return m.group(1)

    return None


def build_share_url(track_id):
    return f"https://music.douyin.com/qishui/share/track?track_id={track_id}"


# ── AES 解密（PC客户端加密音频）────────────────────────────────

def _spade_bitcount(n):
    n = n & 0xFFFFFFFF
    n = n - ((n >> 1) & 0x55555555)
    n = (n & 0x33333333) + ((n >> 2) & 0x33333333)
    return ((n + (n >> 4) & 0xF0F0F0F) * 0x1010101) >> 24


def _spade_decodebase36(c):
    if 48 <= c <= 57: return c - 48
    if 97 <= c <= 122: return c - 97 + 10
    return 0xFF


def spade_extract_key(play_auth_str):
    raw = base64.b64decode(play_auth_str)
    bd = bytearray(raw)
    if len(bd) < 3:
        return None
    padding_len = (bd[0] ^ bd[1] ^ bd[2]) - 48
    if len(bd) < padding_len + 2:
        return None
    inner = bd[1:len(bd) - padding_len]
    buf = bytearray([0xFA, 0x55]) + inner
    result = bytearray(len(inner))
    for i in range(len(inner)):
        v = (inner[i] ^ buf[i]) - _spade_bitcount(i) - 21
        while v < 0:
            v += 255
        result[i] = v
    skip = _spade_decodebase36(result[0])
    msg_len = len(bd) - padding_len - 2
    end = 1 + msg_len - skip
    return result[1:end].decode("utf-8")


def _mp4_find_box(data, box_type, start=0, end=None):
    if end is None:
        end = len(data)
    pos = start
    while pos + 8 <= end:
        size = struct.unpack(">I", data[pos:pos + 4])[0]
        if size < 8:
            break
        tag = data[pos + 4:pos + 8].decode("ascii", errors="ignore")
        if tag == box_type:
            return {"offset": pos, "size": size, "data": data[pos + 8:pos + size]}
        pos += size
    return None


def decrypt_audio(file_data, spade_a):
    hex_key = spade_extract_key(spade_a)
    if not hex_key:
        return None
    fd = bytearray(file_data)
    moov = _mp4_find_box(fd, "moov")
    mdat = _mp4_find_box(fd, "mdat")
    if not moov or not mdat:
        return None
    trak = _mp4_find_box(fd, "trak", moov["offset"] + 8, moov["offset"] + moov["size"])
    if not trak:
        return None
    mdia = _mp4_find_box(fd, "mdia", trak["offset"] + 8, trak["offset"] + trak["size"])
    if not mdia:
        return None
    minf = _mp4_find_box(fd, "minf", mdia["offset"] + 8, mdia["offset"] + mdia["size"])
    if not minf:
        return None
    stbl = _mp4_find_box(fd, "stbl", minf["offset"] + 8, minf["offset"] + minf["size"])
    if not stbl:
        return None

    senc = _mp4_find_box(fd, "senc", moov["offset"] + 8, moov["offset"] + moov["size"])
    if not senc:
        senc = _mp4_find_box(fd, "senc", stbl["offset"] + 8, stbl["offset"] + stbl["size"])
    if not senc:
        return None

    stsz = _mp4_find_box(fd, "stsz", stbl["offset"] + 8, stbl["offset"] + stbl["size"])
    if not stsz:
        return None
    sz_data = stsz["data"]
    fixed = struct.unpack(">I", sz_data[4:8])[0]
    count = struct.unpack(">I", sz_data[8:12])[0]
    if fixed:
        sizes = [fixed] * count
    else:
        sizes = [struct.unpack(">I", sz_data[12 + i * 4:16 + i * 4])[0] for i in range(count)]

    sb = senc["data"]
    flags = struct.unpack(">I", sb[0:4])[0] & 0x00FFFFFF
    sc = struct.unpack(">I", sb[4:8])[0]
    ivs, p = [], 8
    has_sub = (flags & 0x02) != 0
    for _ in range(sc):
        ivs.append(sb[p:p + 8] + b"\x00" * 8)
        p += 8
        if has_sub:
            ns = struct.unpack(">H", sb[p:p + 2])[0]
            p += 2 + ns * 6

    total_sample_size = sum(sizes)
    mdat_data_size = mdat["size"] - 8
    sample_start = mdat["offset"] + 8 + (mdat_data_size - total_sample_size)

    try:
        from Crypto.Cipher import AES as _AES
        key = bytes.fromhex(hex_key)
        dec = bytearray()
        rp = sample_start
        for i, sz in enumerate(sizes):
            if i < len(ivs):
                c = _AES.new(key, _AES.MODE_CTR, nonce=b"", initial_value=ivs[i])
                dec.extend(c.decrypt(fd[rp:rp + sz]))
            else:
                dec.extend(fd[rp:rp + sz])
            rp += sz
    except ImportError:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        key = bytes.fromhex(hex_key)
        dec = bytearray()
        rp = sample_start
        for i, sz in enumerate(sizes):
            if i < len(ivs):
                c = Cipher(algorithms.AES(key), modes.CTR(ivs[i]))
                d = c.decryptor()
                dec.extend(d.update(fd[rp:rp + sz]) + d.finalize())
            else:
                dec.extend(fd[rp:rp + sz])
            rp += sz

    stsd = _mp4_find_box(fd, "stsd", stbl["offset"] + 8, stbl["offset"] + stbl["size"])
    if stsd:
        o, l = stsd["offset"], stsd["size"]
        has_flac = b"dfLa" in fd[o:o + l]
        codec_tag = b"fLaC" if has_flac else b"mp4a"
        fd[o:o + l] = fd[o:o + l].replace(b"enca", codec_tag, 1)

    if len(dec) == total_sample_size:
        fd[sample_start:sample_start + total_sample_size] = dec

    return bytes(fd)


# ── PC客户端API ─────────────────────────────────────────────

PC_API_PARAMS = {
    "aid": "386088", "app_name": "luna_pc", "device_platform": "windows",
    "device_id": "1088932190113307", "version_name": "3.0.0",
    "version_code": "30000000", "channel": "official",
}


def strategy_pc_api(track_id):
    """策略0: PC客户端API → 加密音频 + 解密"""
    params = {"track_id": track_id, "media_type": "track", "queue_type": "", **PC_API_PARAMS}
    url = "https://api.qishui.com/luna/pc/track_v2?" + urlencode(params)

    headers = {"User-Agent": UA}
    sid = load_sessionid()
    if sid:
        headers["Cookie"] = f"sessionid={sid}"

    data = http_get_json(url, headers=headers)

    track = data.get("track", {})
    tp = data.get("track_player", {})
    vm_raw = tp.get("video_model", "")
    if not vm_raw:
        return None, "", "", "", None

    vm = json.loads(vm_raw) if isinstance(vm_raw, str) else vm_raw
    vlist = vm.get("video_list", [])
    if not vlist:
        return None, "", "", "", None

    best = sorted(vlist, key=lambda x: x.get("video_meta", {}).get("bitrate", 0), reverse=True)[0]
    duration = vm.get("video_duration", 0)
    main_url = best.get("main_url") or best.get("backup_url", "")
    enc = best.get("encrypt_info", {})
    spade_a = enc.get("spade_a", "")
    quality = best.get("video_meta", {}).get("vtype", "m4a")
    bitrate = best.get("video_meta", {}).get("bitrate", 0)

    title = track.get("name", "")
    artists = track.get("artists", [])
    artist = ", ".join(a.get("name", "") for a in artists if isinstance(a, dict) and a.get("name"))
    cover_obj = track.get("album", {}).get("url_cover", {})
    cover_urls = cover_obj.get("urls", [])
    cover_uri = cover_obj.get("uri", "")
    cover = (cover_urls[0] if cover_urls else "") + cover_uri + "~c5_375x375.jpg" if cover_uri else ""

    encrypt_info = None
    if enc.get("encrypt") and spade_a:
        encrypt_info = {"spade_a": spade_a}

    is_vip_only = track.get("label_info", {}).get("only_vip_playable", False)
    if duration < 60 and is_vip_only:
        if sid:
            print(f"  ⚠ VIP歌曲，sessionid可能已过期，只返回{duration:.0f}秒预览")
        else:
            print(f"  ⚠ 付费歌曲（需要VIP），API只返回{duration:.0f}秒预览")
            print(f"    运行 qs --login 配置VIP认证")
        return "VIP_BLOCKED", title, artist, cover, None

    if duration > 60:
        print(f"  ♫ {quality} {bitrate//1000}kbps {duration:.0f}s")

    return main_url, title, artist, cover, encrypt_info


# ── 解析策略 ─────────────────────────────────────────────────

def _deep_search(obj, keys, depth=0):
    """在嵌套JSON中递归搜索指定key"""
    if depth > 15:
        return None
    if isinstance(obj, dict):
        for k in keys:
            if k in obj and obj[k]:
                return obj[k]
        for v in obj.values():
            result = _deep_search(v, keys, depth + 1)
            if result:
                return result
    elif isinstance(obj, list):
        for item in obj:
            result = _deep_search(item, keys, depth + 1)
            if result:
                return result
    return None


def _extract_meta(obj):
    """从JSON对象中提取元数据"""
    title = (_deep_search(obj, ["track_name", "trackName", "title", "name", "song_name"]) or "")
    artist = (_deep_search(obj, ["artist_name", "artistName", "author", "artist", "singer"]) or "")
    cover = (_deep_search(obj, ["cover_url", "coverUrl", "cover", "cover_image", "pic"]) or "")

    if isinstance(artist, list):
        artist = ", ".join(str(a.get("name", a)) if isinstance(a, dict) else str(a) for a in artist)
    if isinstance(artist, dict):
        artist = artist.get("name", artist.get("nickname", str(artist)))

    if isinstance(cover, dict):
        cover = cover.get("url_list", [cover.get("url", "")])[0] if "url_list" in cover else cover.get("url", "")
    if isinstance(cover, list):
        cover = cover[0] if cover else ""

    return str(title), str(artist), str(cover)


def strategy_page_parse(track_id):
    """策略1: 从分享页面 _ROUTER_DATA 提取音频信息"""
    url = build_share_url(track_id)
    page = http_get_text(url)

    audio_url = None
    title, artist, cover = "", "", ""

    # Pattern A: _ROUTER_DATA（主策略，已验证可用）
    m = re.search(r"_ROUTER_DATA\s*=\s*", page)
    if m:
        try:
            decoder = json.JSONDecoder()
            data, _ = decoder.raw_decode(page, m.end())
            audio_info = (
                data.get("loaderData", {})
                .get("track_page", {})
                .get("audioWithLyricsOption", {})
            )
            if audio_info:
                audio_url = audio_info.get("url", "")
                title = audio_info.get("trackName", "")
                artist = audio_info.get("artistName", "")
                cover = audio_info.get("coverURL", "")
        except (json.JSONDecodeError, ValueError):
            pass

    # Pattern B: 百度结构化数据 fallback（页面中的cambrian jsonld）
    if not title:
        m = re.search(r'"@context"\s*:\s*"https://ziyuan\.baidu\.com[^}]*"title"\s*:\s*"([^"]+)"', page)
        if m:
            raw = html_mod.unescape(m.group(1))
            raw = re.sub(r'[《》]', '', raw)
            raw = re.sub(r'@汽水音乐$', '', raw).strip()
            if not title:
                title = raw

    # Pattern C: meta description fallback（提取歌手名）
    if not artist:
        m = re.search(r'name="description"\s+content="汽水音乐为您提供([^"]*?)(?:歌曲|下载)', page)
        if m:
            raw = m.group(1)
            parts = re.split(r'[,，]', raw)
            if parts:
                artist = parts[0].strip()

    # Pattern D: 直接正则匹配CDN URL（最后降级）
    if not audio_url:
        m = re.search(r'"url"\s*:\s*"(https?:\\u002F\\u002F[^"]*luna\.douyinvod\.com[^"]*)"', page)
        if m:
            audio_url = m.group(1)

    if audio_url:
        audio_url = audio_url.replace("\\u002F", "/").replace("\\/", "/")

    return audio_url, title, artist, cover


def strategy_api_fallback(track_id, original_url=None):
    """策略2: 第三方解析API"""
    share_url = original_url or build_share_url(track_id)

    apis = [
        {
            "name": "hewoyi",
            "url": f"https://api.hewoyi.com/api/musicqs/get?key=free&url={quote(share_url, safe='')}",
            "audio_key": ["download_url", "url", "play_url"],
            "title_key": ["track_name", "title", "name"],
            "artist_key": ["artist_name", "artist", "author"],
        },
        {
            "name": "avdgw",
            "url": f"https://api.avdgw.com/api/qishui?url={quote(share_url, safe='')}",
            "audio_key": ["download_url", "url", "play_url", "mp3"],
            "title_key": ["title", "name", "track_name"],
            "artist_key": ["artist", "author", "artist_name"],
        },
    ]

    for api in apis:
        try:
            data = http_get_json(api["url"], timeout=10)
            if isinstance(data, dict):
                inner = data.get("data", data)
                audio_url = None
                for k in api["audio_key"]:
                    if k in inner and inner[k]:
                        audio_url = inner[k]
                        break
                if not audio_url:
                    audio_url = _deep_search(data, api["audio_key"])

                title = ""
                for k in api["title_key"]:
                    if k in inner and inner[k]:
                        title = inner[k]
                        break
                artist = ""
                for k in api["artist_key"]:
                    if k in inner and inner[k]:
                        artist = inner[k]
                        break
                cover = inner.get("cover", inner.get("cover_image", inner.get("pic", "")))

                if audio_url:
                    return audio_url, title, artist, cover
        except Exception:
            continue

    return None, "", "", ""


# ── 下载 ─────────────────────────────────────────────────────

def sanitize(name):
    name = re.sub(r'[\\/:*?"<>|]', "", name)
    name = name.strip(". ")
    return name or "unknown"


def is_audio_file(filepath):
    """检查文件前几个字节判断是否为音频"""
    try:
        with open(filepath, "rb") as f:
            header = f.read(12)
        if header[:4] == b"ftyp" or header[4:8] == b"ftyp":
            return True
        if header[:3] == b"ID3" or header[:2] == b"\xff\xfb":
            return True
        if header[:4] == b"fLaC":
            return True
        if header[:4] == b"OggS":
            return True
        return False
    except Exception:
        return False


def download_file(url, filepath):
    filepath = Path(filepath)
    filepath.parent.mkdir(parents=True, exist_ok=True)

    req = Request(url, headers={"User-Agent": UA, "Referer": "https://music.douyin.com/"})
    resp = urlopen(req, context=CTX, timeout=30)
    total = int(resp.headers.get("Content-Length", 0))

    downloaded = 0
    with open(filepath, "wb") as f:
        while True:
            chunk = resp.read(8192)
            if not chunk:
                break
            f.write(chunk)
            downloaded += len(chunk)
            if total:
                pct = downloaded * 100 // total
                print(f"\r  ↓ {downloaded // 1024}KB / {total // 1024}KB ({pct}%)", end="", flush=True)

    if total:
        print()

    size = filepath.stat().st_size
    if size < 10240:
        filepath.unlink()
        return False

    if not is_audio_file(filepath):
        filepath.unlink()
        return False

    return True


def download_cover(cover_url, filepath):
    if not cover_url:
        return
    try:
        cover_path = filepath.with_suffix(".jpg")
        req = Request(cover_url, headers={"User-Agent": UA})
        resp = urlopen(req, context=CTX, timeout=10)
        with open(cover_path, "wb") as f:
            f.write(resp.read())
    except Exception:
        pass


# ── 主流程 ────────────────────────────────────────────────────

def process_one(input_text, force_api=False):
    track_id = extract_track_id(input_text)
    if not track_id:
        print(f"✗ 无法从输入中提取 track_id: {input_text[:80]}")
        return False

    audio_url, title, artist, cover, encrypt_info = None, "", "", "", None

    # 策略0: PC客户端API（优先，支持解密完整音频）
    if not force_api:
        try:
            audio_url, title, artist, cover, encrypt_info = strategy_pc_api(track_id)
            if audio_url == "VIP_BLOCKED":
                title = sanitize(title) if title else track_id
                artist = sanitize(artist) if artist else "未知歌手"
                print(f"  {artist} - {title}")
                print(f"✗ 此歌曲需要VIP会员才能下载完整版")
                return False
        except Exception as e:
            print(f"  PC API失败 ({e})，降级到网页解析...")

    # 策略1: 网页解析
    if not audio_url and not force_api:
        try:
            url1, t1, a1, c1 = strategy_page_parse(track_id)
            if url1:
                audio_url, encrypt_info = url1, None
                title = title or t1
                artist = artist or a1
                cover = cover or c1
        except Exception as e:
            print(f"  页面解析失败 ({e})，尝试API降级...")

    # 策略2: 第三方API
    if not audio_url:
        try:
            url2, t2, a2, c2 = strategy_api_fallback(track_id, input_text)
            if url2:
                audio_url, encrypt_info = url2, None
                title = title or t2
                artist = artist or a2
                cover = cover or c2
        except Exception as e:
            print(f"  API解析也失败: {e}")

    if not audio_url:
        print(f"✗ 无法获取音频URL (track_id={track_id})")
        print(f"  手动降级: 浏览器打开 {build_share_url(track_id)}")
        print(f"  F12 → Network → 过滤 luna → 点播放 → 复制音频URL")
        return False

    title = sanitize(title) if title else track_id
    artist = sanitize(artist) if artist else "未知歌手"

    mp3_path = OUTPUT_DIR / f"{title}.mp3"
    m4a_path = OUTPUT_DIR / f"{title}.m4a"

    if mp3_path.exists() or m4a_path.exists():
        print(f"⊘ 已存在: {mp3_path if mp3_path.exists() else m4a_path}")
        return True

    print(f"  {artist} - {title}")

    tmp_path = OUTPUT_DIR / f".{track_id}.m4a"

    if encrypt_info:
        if not download_file(audio_url, tmp_path):
            print(f"✗ 下载失败或文件过小")
            return False
        with open(tmp_path, "rb") as f:
            enc_data = f.read()
        dec_data = decrypt_audio(enc_data, encrypt_info["spade_a"])
        if not dec_data:
            print(f"✗ 解密失败")
            tmp_path.unlink(missing_ok=True)
            return False
        with open(tmp_path, "wb") as f:
            f.write(dec_data)
        print(f"  ✓ 解密完成")
    else:
        if not download_file(audio_url, tmp_path):
            print(f"✗ 下载失败或文件过小")
            return False

    try:
        result = subprocess.run(
            ["ffmpeg", "-y", "-i", str(tmp_path), "-q:a", "2", str(mp3_path)],
            capture_output=True, timeout=60,
        )
        if result.returncode != 0 or not mp3_path.exists() or mp3_path.stat().st_size < 10240:
            mp3_path.unlink(missing_ok=True)
            raise RuntimeError("ffmpeg conversion failed")
        tmp_path.unlink(missing_ok=True)
    except Exception:
        if tmp_path.exists():
            tmp_path.rename(m4a_path)
        mp3_path = m4a_path

    final_path = mp3_path if mp3_path.exists() else m4a_path
    download_cover(cover, final_path)

    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "csv=p=0", str(final_path)],
            capture_output=True, text=True, timeout=10,
        )
        dur = float(probe.stdout.strip()) if probe.stdout.strip() else 0
        if 0 < dur < 65:
            final_path.unlink(missing_ok=True)
            final_path.with_suffix(".jpg").unlink(missing_ok=True)
            print(f"✗ 付费歌曲，只有{dur:.0f}秒预览，已删除")
            return False
    except Exception:
        pass

    print(f"✓ {final_path}")
    return True


def main():
    args = sys.argv[1:]

    if not args:
        print("用法: python3 download.py <分享链接或track_id> [更多链接...]")
        print("      python3 download.py --file links.txt")
        print("      python3 download.py --login     # 保存会员Cookie")
        print("      python3 download.py --logout    # 清除Cookie")
        sys.exit(1)

    if args[0] == "--login":
        login_flow()
        return
    if args[0] == "--logout":
        logout_flow()
        return

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if load_sessionid():
        print("🔑 VIP模式")
    elif load_cookie():
        print("🔑 Cookie模式")

    force_api = False
    inputs = []
    file_args = []

    i = 0
    while i < len(args):
        if args[i] == "--api":
            force_api = True
        elif args[i] == "--file":
            i += 1
            if i < len(args):
                with open(args[i]) as f:
                    inputs.extend(line.strip() for line in f if line.strip())
        else:
            file_args.append(args[i])
        i += 1

    # 把所有非flag参数合并，提取其中的URL和track_id
    combined = " ".join(file_args)
    urls = re.findall(r"https?://[^\s<>\"']+", combined)
    bare_ids = re.findall(r"(?<!\d)\d{15,25}(?!\d)", combined)

    if urls:
        inputs.extend(urls)
    elif bare_ids:
        inputs.extend(bare_ids)
    elif file_args:
        inputs.extend(file_args)

    if not inputs:
        print("✗ 没有输入")
        sys.exit(1)

    ok, fail = 0, 0
    for inp in inputs:
        if process_one(inp, force_api):
            ok += 1
        else:
            fail += 1
        if len(inputs) > 1:
            time.sleep(0.5)

    if len(inputs) > 1:
        print(f"\n{'─' * 30}")
        print(f"完成: {ok} 成功, {fail} 失败")


if __name__ == "__main__":
    main()
