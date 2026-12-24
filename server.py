#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
7249 多人小世界服务器 —— 纯 Python 标准库实现，无需安装任何第三方包。
同一个 7249 端口同时提供 HTTP 静态页面与 WebSocket 实时通信，方便内网穿透。
默认监听 0.0.0.0:7249，本机、192.168 局域网、内网穿透三种访问方式同时可用。

运行：python server.py                   # 本机 + 局域网 + 内网穿透全部开放
      python server.py --lan             # 只绑定本机 192.168 局域网网卡
      python server.py --host 192.168.1.5 # 指定绑定到某个局域网 IP
      也可设置环境变量 HOST=192.168.1.5
运行后 CMD 控制台默认拥有 OP4（服主）权限，可直接输入 /op、/lan、/save-all、/stop 等指令。
玩家需注册游戏号与密码后登录；账号保存在服主本机 accounts.json。
聊天消息只保存在内存中，服务器重启即清空；权限/封禁配置与存档保存在服主本机 JSON 文件。
"""
import base64
import hashlib
import hmac
import json
import math
import os
import random
import re
import secrets
import shutil
import socket
import socketserver
import struct
import sys
import threading
import time
import uuid
from datetime import datetime
from urllib.parse import parse_qs, unquote, urlparse

PORT = int(os.environ.get("PORT", "7249"))
HOST = os.environ.get("HOST", "0.0.0.0")
ROOT = os.path.dirname(os.path.abspath(__file__))
PUBLIC_DIR = os.path.abspath(os.environ.get("PUBLIC_DIR") or os.path.join(ROOT, "public"))
ACCOUNTS_FILE = os.path.abspath(os.environ.get("ACCOUNTS_FILE") or os.path.join(ROOT, "accounts.json"))
CONFIG_FILE = os.path.abspath(os.environ.get("CONFIG_FILE") or os.path.join(ROOT, "server_config.json"))
SAVE_FILE = os.path.abspath(os.environ.get("SAVE_FILE") or os.path.join(ROOT, "world_save.json"))
SINGLE_PLAYER = os.environ.get("SINGLE_PLAYER") == "1"     # 桌面客户端单人模式：仅本人可进入
SINGLE_CHEATS = os.environ.get("SINGLE_CHEATS") == "1"     # 单人存档开启作弊：本人默认 OP4
SINGLE_ACCOUNT = os.environ.get("SINGLE_ACCOUNT", "Player")
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_CHAT_HISTORY = 120
MAX_CHAT_LEN = 300
CHAT_COOLDOWN = 0.25
HEARTBEAT_SEC = 15
SCHEDULE_TICK = 5

COLORS = [
    "#ff6b6b", "#4ecdc4", "#ffd93d", "#a78bfa", "#60a5fa",
    "#f472b6", "#4ade80", "#fb923c", "#38bdf8", "#e879f9",
    "#facc15", "#2dd4bf", "#fb7185", "#818cf8", "#a3e635",
]
MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
}


# ========================= 网络地址（本机 / 192.168 局域网 / 内网穿透） =========================
def default_route_ip():
    """借系统路由表取默认出口 IP（UDP connect 不发包）"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        return ip if ip and ip != "0.0.0.0" else None
    except OSError:
        return None
    finally:
        s.close()


def get_lan_ips():
    """探测本机局域网 IPv4：默认主网卡优先，其次 192.168.* / 10.* / 172.16-31.*"""
    primary = default_route_ip()
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:
        ips.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    if primary:
        ips.add(primary)

    def rank(ip):
        p = ip.split(".")
        if len(p) != 4:
            return 99
        try:
            a, b = int(p[0]), int(p[1])
        except ValueError:
            return 99
        if ip == primary:
            return -1
        if a == 192 and b == 168:
            return 0
        if a == 10:
            return 1
        if a == 172 and 16 <= b <= 31:
            return 2
        return 99

    valid = [ip for ip in ips if rank(ip) < 99]
    valid.sort(key=lambda ip: (rank(ip), tuple(int(x) for x in ip.split("."))))
    return valid


def get_bind_host():
    """监听地址：默认 0.0.0.0（本机 + 局域网 + 内网穿透），支持 --lan / --host / HOST"""
    host = os.environ.get("HOST", "0.0.0.0").strip() or "0.0.0.0"
    argv = sys.argv[1:]
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--host" and i + 1 < len(argv):
            host = argv[i + 1].strip()
            i += 2
            continue
        if a.startswith("--host="):
            host = a.split("=", 1)[1].strip()
            i += 1
            continue
        if a == "--lan":
            lan = get_lan_ips()
            if lan:
                host = lan[0]
            else:
                print("[警告] 未检测到 192.168 等私网 IP，仍监听 0.0.0.0", flush=True)
                host = "0.0.0.0"
            i += 1
            continue
        i += 1
    return host or "0.0.0.0"


def network_info():
    lan_ips = get_lan_ips()
    if HOST not in ("0.0.0.0", "127.0.0.1", "localhost") and HOST not in lan_ips:
        lan_ips = [HOST] + lan_ips
    primary = default_route_ip()
    if primary not in lan_ips:
        primary = lan_ips[0] if lan_ips else None
    return {
        "bind": HOST,
        "port": PORT,
        "local_urls": [f"http://localhost:{PORT}"],
        "lan_urls": [f"http://{ip}:{PORT}" for ip in lan_ips],
        "primary_lan": f"http://{primary}:{PORT}" if primary else None,
        "tunnel_hint": f"内网穿透：将本机 {PORT} 端口映射为 HTTP 即可",
    }


def network_lines():
    info = network_info()
    if HOST in ("0.0.0.0", "127.0.0.1"):
        local = f"本机访问: http://localhost:{PORT}"
        if HOST == "127.0.0.1":
            local += "（仅本机，局域网不可访问）"
    else:
        local = f"绑定地址访问: http://{HOST}:{PORT}（已限定网卡，localhost 不可用）"
    lines = [local]
    primary = info["primary_lan"] if HOST == "0.0.0.0" else (info["lan_urls"][0] if info["lan_urls"] else None)
    others = [u for u in info["lan_urls"] if u != primary]
    if primary:
        lines.append(f"局域网访问: {primary} （主网卡 · 推荐，同一 WiFi / 路由器的设备用这个）")
    if others:
        lines.append("其他私网网卡: " + "、".join(others))
    if not primary and not others:
        lines.append("局域网访问: 未检测到 192.168 私网 IP（可用 --host 或 HOST 指定）")
    lines.append(info["tunnel_hint"])
    return lines


lock = threading.RLock()
clients = {}          # id -> Client
chat_history = []     # 仅内存，不落盘；服务器重开即清空
color_index = 0
server_instance = None
stopping = False


# ========================= 配置文件（服主本机 JSON） =========================
def default_config():
    return {
        "owner_name": None,
        "owner_uid": None,
        "ops": {},           # lower_name -> {"name", "level", "uid"}
        "bans": {},          # lower_name -> {"name", "by", "by_level", "at", "uid"}
        "ip_bans": {},       # ip -> {"target", "by", "by_level", "at"}
        "ban_history": [],   # 历史普通封禁 / IP 封禁记录
        "schedules": {"global": None, "players": {}},
        "auto_save": True,
        "jfr": False,        # 禁止游戏内飞行
    }


def load_json_file(path, fallback):
    empty = fallback() if callable(fallback) else dict(fallback)
    if not os.path.isfile(path):
        return empty
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            empty.update(data)
            return empty
    except (OSError, ValueError):
        pass
    return empty


def atomic_write(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


# ========================= 账号与会话（服主本机 accounts.json） =========================
def default_accounts():
    return {"secret": secrets.token_hex(32), "accounts": {}}


def load_accounts():
    data = load_json_file(ACCOUNTS_FILE, default_accounts)
    if not isinstance(data.get("accounts"), dict):
        data["accounts"] = {}
    if not isinstance(data.get("secret"), str) or len(data["secret"]) < 32:
        data["secret"] = secrets.token_hex(32)
    return data


accounts_db = load_accounts()


def save_accounts():
    atomic_write(ACCOUNTS_FILE, accounts_db)


if not os.path.isfile(ACCOUNTS_FILE):
    save_accounts()


def hash_password(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000).hex()


def make_token(rec):
    msg = (rec["account"] + "|" + rec["hash"]).encode("utf-8")
    sig = hmac.new(accounts_db["secret"].encode("utf-8"), msg, hashlib.sha256).hexdigest()[:40]
    return base64.urlsafe_b64encode(rec["account"].encode("utf-8")).decode("ascii").rstrip("=") + "." + sig


def account_from_token(token):
    if not isinstance(token, str) or "." not in token:
        return None
    b64, sig = token.rsplit(".", 1)
    try:
        name = base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4)).decode("utf-8")
    except (ValueError, UnicodeError):
        return None
    with lock:
        rec = accounts_db["accounts"].get(name.lower())
    if not rec or not hmac.compare_digest(make_token(rec), token):
        return None
    return rec


NAME_ADJECTIVES = (
    "Swift", "Quiet", "Brave", "Bright", "Calm", "Clever", "Gentle", "Happy",
    "Lucky", "Merry", "Nimble", "Proud", "Sharp", "Silver", "Sunny", "Wild",
    "Amber", "Cobalt", "Copper", "Crimson", "Emerald", "Golden", "Indigo", "Jade",
)
NAME_NOUNS = (
    "Fox", "Owl", "Hawk", "Wolf", "Bear", "Deer", "Lynx", "Otter", "Robin",
    "Sparrow", "Tiger", "Badger", "Falcon", "Heron", "Panda", "Raven",
    "Comet", "Meteor", "River", "Stone", "Maple", "Cedar", "Cloud", "Star",
)


def random_english_name():
    """默认随机英文角色名（不再使用中文「旅人XXX」）"""
    return random.choice(NAME_ADJECTIVES) + random.choice(NAME_NOUNS) + str(random.randint(100, 999))


config = load_json_file(CONFIG_FILE, default_config)
if not isinstance(config.get("schedules"), dict):
    config["schedules"] = {"global": None, "players": {}}
if not isinstance(config["schedules"].get("players"), dict):
    config["schedules"]["players"] = {}


def save_config():
    atomic_write(CONFIG_FILE, config)


def save_world(reason="manual"):
    """保存世界存档到服主本机，覆盖上一次存档；累积所有已登录玩家状态，聊天不落盘。"""
    with lock:
        merged = dict(saved_players)
        for c in clients.values():
            key = "uid:" + c.uid
            merged[key] = {
                "id": c.id, "uid": c.uid, "name": c.player["name"],
                "account": c.account, "nickname": c.nickname,
                "color": c.color, "x": c.player["x"], "y": c.player["y"],
                "z": c.player["z"], "yaw": c.player["yaw"],
                "pitch": c.player["pitch"], "gamemode": c.gamemode,
            }
            saved_players[key] = merged[key]
        data = {
            "version": 2,
            "saved_at": int(time.time()),
            "saved_at_str": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "reason": reason,
            "auto_save": bool(config.get("auto_save", True)),
            "jfr": bool(config.get("jfr", False)),
            "online_count": len(clients),
            "players": list(merged.values()),
        }
    atomic_write(SAVE_FILE, data)
    print(f"[存档] 已保存 {len(data['players'])} 名玩家状态 -> {SAVE_FILE}（当前在线 {len(clients)}）", flush=True)
    return SAVE_FILE


world_save = load_json_file(SAVE_FILE, lambda: {"players": []})
saved_players = {}
for sp in (world_save.get("players") or []):
    if isinstance(sp, dict) and sp.get("name"):
        key = "uid:" + str(sp.get("uid")) if sp.get("uid") else "name:" + str(sp["name"]).lower()
        saved_players[key] = sp


# ========================= 工具函数 =========================
def clean_name(raw):
    if not isinstance(raw, str):
        return None
    s = "".join(ch for ch in raw if ord(ch) >= 32 and ord(ch) != 127).strip()[:20]
    return s or None


def clean_text(raw):
    if not isinstance(raw, str):
        return None
    s = "".join(ch if ord(ch) >= 32 and ord(ch) != 127 else " " for ch in raw).strip()[:MAX_CHAT_LEN]
    return s or None


def clean_account(raw):
    """游戏号：2-20 个字符，支持中英文/数字/下划线/连字符，不含空白与标点"""
    if not isinstance(raw, str):
        return None
    s = raw.strip()[:20]
    if len(s) < 2 or not re.fullmatch(r"[\w\u4e00-\u9fff-]+", s, re.UNICODE):
        return None
    if s.lower() in ("系统", "服主控制台", "console", "server", "system"):
        return None
    return s


def clean_uid(raw):
    if not isinstance(raw, str):
        return None
    s = re.sub(r"[^A-Za-z0-9_-]", "", raw)[:48]
    return s or None


def now_sec():
    return int(time.time())


def parse_clock(text):
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", text.strip())
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    return h * 60 + mi


def window_contains(win, when=None):
    if not isinstance(win, dict):
        return True
    s = parse_clock(str(win.get("start", "")))
    e = parse_clock(str(win.get("end", "")))
    if s is None or e is None:
        return True
    dt = when or datetime.now()
    t = dt.hour * 60 + dt.minute
    return (s <= t < e) if s <= e else (t >= s or t < e)


def schedule_for(name, uid):
    """返回该玩家适用的时间段（个人优先于全局），None 表示不受限制。"""
    sc = config.get("schedules") or {}
    if name:
        p = (sc.get("players") or {}).get(name.lower())
        if p:
            return p
    if uid:
        for p in (sc.get("players") or {}).values():
            if isinstance(p, dict) and p.get("uid") == uid:
                return p
    return sc.get("global")


def access_denied(ip, name=None, uid=None):
    """检查 IP 封禁、普通封禁与时间段限制，返回拒绝原因或 None。"""
    with lock:
        if ip and ip in config.get("ip_bans", {}):
            return "你的 IP 已被加入黑名单，无法访问"
        bans = config.get("bans", {})
        if name and name.lower() in bans:
            return "你已被加入黑名单，无法访问"
        if uid:
            for rec in bans.values():
                if isinstance(rec, dict) and rec.get("uid") == uid:
                    return "你已被加入黑名单，无法访问"
        win = schedule_for(name, uid)
        if win and not window_contains(win) and level_for(name, uid) < 4:
            return f"当前不在允许进入的时间段（{win.get('start')}-{win.get('end')}），已自动封禁"
    return None


def level_for(name=None, uid=None):
    if SINGLE_PLAYER and SINGLE_CHEATS:
        return 4
    with lock:
        ops = config.get("ops", {})
        if uid:
            for rec in ops.values():
                if isinstance(rec, dict) and rec.get("uid") == uid:
                    return int(rec.get("level", 1))
        if name:
            rec = ops.get(name.lower())
            if isinstance(rec, dict):
                return int(rec.get("level", 1))
    return 1


def is_owner(name=None, uid=None):
    if SINGLE_PLAYER and SINGLE_CHEATS:
        return True
    with lock:
        oname = config.get("owner_name")
        ouid = config.get("owner_uid")
        if ouid and uid and ouid == uid:
            return True
        if oname and name and oname.lower() == name.lower():
            return True
        rec = (config.get("ops") or {}).get((name or "").lower())
        if isinstance(rec, dict) and int(rec.get("level", 1)) >= 4:
            return True
    return False


def set_level(name, level, uid=None, actor_name=None):
    with lock:
        key = name.lower()
        ops = config["ops"]
        old = ops.get(key, {})
        ops[key] = {"name": name, "level": int(level), "uid": uid or old.get("uid")}
        if int(level) >= 4 and not config.get("owner_name"):
            config["owner_name"] = name
            config["owner_uid"] = uid or old.get("uid")
        save_config()
    with lock:
        for c in clients.values():
            if getattr(c, "account", c.name).lower() == key or (uid and c.uid == uid):
                c.level = int(level)
                c.send({"type": "perm", "level": c.level,
                        "owner": is_owner(getattr(c, "account", c.name), c.uid)})
    return old


def change_nickname(client, raw):
    """修改显示昵称；游戏号、uid、权限、封禁记录一律不变"""
    nick = clean_name(raw)
    if not nick:
        client.msg("昵称不能为空（1-20 个字符）", False)
        return False
    denied = access_denied(client.ip, client.account, client.uid)
    if denied:
        client.kick("banned", denied)
        return False
    changed = client.nickname != nick
    client.nickname = nick
    client.name = nick
    client.player["name"] = nick
    client.player["nickname"] = nick
    with lock:
        rec = accounts_db["accounts"].get(client.account.lower())
        if rec is not None:
            rec["nickname"] = nick
            save_accounts()
    broadcast({"type": "rename", "id": client.id, "name": nick,
               "account": client.account, "nickname": nick})
    client.msg(f"昵称已改为「{nick}」；游戏号 {client.account} 与 OP{client.level} 权限不变", True)
    if changed:
        sys_chat("改名为 " + nick, nick)
    return True


def ban_record(kind, target, actor, extra=None):
    rec = {
        "type": kind,
        "name": target,
        "by": actor.name,
        "by_level": actor.level,
        "at": now_sec(),
        "at_str": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    if extra:
        rec.update(extra)
    with lock:
        config["ban_history"].append(rec)
        if len(config["ban_history"]) > 500:
            config["ban_history"] = config["ban_history"][-500:]
        save_config()
    return rec


def may_undo_ban(actor, rec):
    """OP4 封禁的，OP3 无法解封；同级 OP4 允许由 OP4 解封。"""
    if actor.level < 4 and int(rec.get("by_level", 4)) >= 4:
        return False
    return actor.level > int(rec.get("by_level", 1)) or actor.level >= 4


def broadcast(obj, except_id=None):
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    with lock:
        targets = [c.ws for c in clients.values() if c.id != except_id]
    for ws in targets:
        ws.send_frame(0x1, data)


def push_chat(entry):
    """聊天只在内存里保留，服务器重启即消失，绝不写入文件。"""
    with lock:
        chat_history.append(entry)
        if len(chat_history) > MAX_CHAT_HISTORY:
            chat_history.pop(0)
    broadcast({"type": "chat", "message": entry})


def sys_chat(text, name="系统"):
    push_chat({"t": now_sec(), "name": name, "color": "#9fb3d1", "text": text, "system": True})


def api_register(body):
    account = clean_account(body.get("account"))
    password = body.get("password")
    if not account:
        return {"ok": False, "message": "游戏号需为 2-20 个中英文、数字、下划线或连字符，且不能是系统保留名"}
    if not isinstance(password, str) or len(password) < 4 or len(password) > 64:
        return {"ok": False, "message": "密码长度需为 4-64 个字符"}
    with lock:
        if account.lower() in accounts_db["accounts"]:
            return {"ok": False, "message": "该游戏号已被注册，请直接登录"}
        salt = secrets.token_hex(16)
        rec = {
            "account": account,
            "nickname": account,
            "uid": "u" + uuid.uuid4().hex[:16],
            "salt": salt,
            "hash": hash_password(password, salt),
            "created_at": now_sec(),
        }
        accounts_db["accounts"][account.lower()] = rec
        save_accounts()
        token = make_token(rec)
    print(f"[注册] 新账号 {account} ({rec['uid']})", flush=True)
    return {"ok": True, "token": token, "name": account, "nickname": rec["nickname"],
            "uid": rec["uid"], "level": level_for(account, rec["uid"])}


def api_login(body):
    account = clean_account(body.get("account"))
    password = body.get("password")
    if not account or not isinstance(password, str):
        return {"ok": False, "message": "请输入游戏号和密码"}
    with lock:
        rec = accounts_db["accounts"].get(account.lower())
    if not rec or not hmac.compare_digest(hash_password(password, rec["salt"]), rec["hash"]):
        return {"ok": False, "message": "游戏号或密码错误"}
    denied = access_denied(None, rec["account"], rec["uid"])
    if denied:
        return {"ok": False, "message": denied}
    return {"ok": True, "token": make_token(rec), "name": rec["account"],
            "nickname": rec.get("nickname") or rec["account"], "uid": rec["uid"],
            "level": level_for(rec["account"], rec["uid"])}


def http_response(conn, status, body, ctype="text/html; charset=utf-8", extra=b""):
    if isinstance(body, str):
        body = body.encode("utf-8")
    head = (
        "HTTP/1.1 " + status + "\r\n"
        "Content-Type: " + ctype + "\r\n"
        "Cache-Control: no-cache\r\n"
        "Connection: close\r\n" + extra.decode("latin-1") +
        "Content-Length: " + str(len(body)) + "\r\n\r\n"
    ).encode("latin-1")
    try:
        conn.sendall(head + body)
    except OSError:
        pass


BLOCK_PAGE = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">
<title>无法访问</title><style>
*{box-sizing:border-box;margin:0;padding:0}body{height:100vh;display:flex;align-items:center;justify-content:center;
background:#0e1420;color:#eef3ff;font-family:"Microsoft YaHei",system-ui,sans-serif}
.box{background:#182236;border:1px solid rgba(255,255,255,.15);border-radius:16px;padding:36px 42px;text-align:center;max-width:460px}
h1{font-size:26px;color:#ff8b8b;margin-bottom:14px}p{color:#a6b3cc;font-size:14px;line-height:1.8}
</style></head><body><div class="box"><h1>无法访问</h1><p>__REASON__</p><p>如需申诉请联系服务器服主。</p></div></body></html>"""


# ========================= WebSocket 实现 =========================
class WSConn:
    """最小 RFC 6455 WebSocket 实现（recv 阻塞式，每连接一个线程）"""
    def __init__(self, sock, initial=b""):
        self.sock = sock
        self.buf = bytearray(initial)
        self.alive = True
        self.closed = False
        self.frag_opcode = None
        self.frag_chunks = []
        self.on_message = None
        self.on_close = None

    def send_frame(self, opcode, payload=b""):
        if self.closed:
            return
        n = len(payload)
        if n < 126:
            header = bytes([0x80 | opcode, n])
        elif n < 65536:
            header = bytes([0x80 | opcode, 126]) + struct.pack("!H", n)
        else:
            header = bytes([0x80 | opcode, 127]) + struct.pack("!Q", n)
        try:
            self.sock.sendall(header + payload)
        except OSError:
            self.finish()

    def send(self, obj):
        self.send_frame(0x1, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def ping(self):
        self.send_frame(0x9)

    def finish(self):
        with lock:
            if self.closed:
                return
            self.closed = True
        if self.on_close:
            self.on_close()
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass

    def close(self):
        if self.closed:
            return
        self.send_frame(0x8)
        self.finish()

    def pump(self):
        try:
            while not self.closed:
                chunk = self.sock.recv(4096)
                if not chunk:
                    break
                self.buf.extend(chunk)
                if not self._parse():
                    break
        except OSError:
            pass
        self.finish()

    def _parse(self):
        while True:
            if len(self.buf) < 2:
                return True
            b0, b1 = self.buf[0], self.buf[1]
            fin = bool(b0 & 0x80)
            opcode = b0 & 0x0F
            masked = bool(b1 & 0x80)
            length = b1 & 0x7F
            offset = 2
            if length == 126:
                if len(self.buf) < offset + 2:
                    return True
                length = struct.unpack_from("!H", self.buf, offset)[0]
                offset += 2
            elif length == 127:
                if len(self.buf) < offset + 8:
                    return True
                length = struct.unpack_from("!Q", self.buf, offset)[0]
                if length > 1048576:
                    self.close()
                    return False
                offset += 8
            mask_len = 4 if masked else 0
            if len(self.buf) < offset + mask_len + length:
                return True
            payload = bytes(self.buf[offset + mask_len: offset + mask_len + length])
            if masked:
                mask = self.buf[offset: offset + 4]
                payload = bytes(payload[i] ^ mask[i & 3] for i in range(length))
            del self.buf[:offset + mask_len + length]

            if opcode == 0x8:
                self.close()
                return False
            if opcode == 0x9:
                self.send_frame(0xA, payload)
                continue
            if opcode == 0xA:
                self.alive = True
                continue
            if opcode not in (0x0, 0x1, 0x2):
                continue

            if opcode in (0x1, 0x2):
                if fin:
                    if opcode == 0x1 and self.on_message:
                        self.on_message(payload.decode("utf-8", errors="replace"))
                else:
                    self.frag_opcode = opcode
                    self.frag_chunks = [payload]
            else:
                if self.frag_opcode is None:
                    continue
                self.frag_chunks.append(payload)
                if fin:
                    data = b"".join(self.frag_chunks).decode("utf-8", errors="replace")
                    op = self.frag_opcode
                    self.frag_chunks = []
                    self.frag_opcode = None
                    if op == 0x1 and self.on_message:
                        self.on_message(data)


# ========================= 玩家 / 指令执行者 =========================
class ConsoleActor:
    is_console = True
    id = "CONSOLE"
    level = 4
    ip = None

    def __init__(self):
        self.name = "服主控制台"

    def msg(self, text, ok=True):
        print(("[OK] " if ok else "[错误] ") + text, flush=True)

    def send(self, obj):
        if obj.get("type") == "cmd_result":
            self.msg(obj.get("text", ""), obj.get("ok", True))


class Client:
    def __init__(self, ws, account_rec, ip):
        global color_index
        self.ws = ws
        self.ip = ip
        self.is_console = False
        with lock:
            color_index += 1
            my_color = COLORS[(color_index - 1) % len(COLORS)]
        self.id = uuid.uuid4().hex[:10]
        self.uid = account_rec["uid"]
        self.color = my_color
        self.account = account_rec["account"]
        self.nickname = account_rec.get("nickname") or self.account
        self.name = self.nickname  # 显示昵称（游戏号另存于 self.account，权限/封禁只认游戏号与 uid）
        self.level = level_for(self.account, self.uid)
        self.gamemode = "s"
        self.last_chat = 0.0

        # 尝试从世界存档恢复位置与游戏模式
        saved = (saved_players.get("uid:" + self.uid)
                 or saved_players.get("account:" + self.account.lower())
                 or saved_players.get("name:" + self.account.lower()))
        if saved:
            self.color = saved.get("color") or self.color
            self.gamemode = "c" if saved.get("gamemode") == "c" else "s"
            sx, sy, sz = saved.get("x", 0), saved.get("y", 0), saved.get("z", 0)
            syaw, spitch = saved.get("yaw", 0), saved.get("pitch", 0)
            sx = max(-5000, min(5000, float(sx)))
            sy = max(0, min(500, float(sy)))
            sz = max(-5000, min(5000, float(sz)))
        else:
            angle = random.random() * math.pi * 2
            radius = 1.5 + random.random() * 3
            sx, sy, sz = round(math.cos(angle) * radius, 2), 0, round(math.sin(angle) * radius, 2)
            syaw, spitch = round(angle - math.pi / 2, 3), 0

        self.player = {
            "id": self.id, "name": self.name, "nickname": self.nickname,
            "account": self.account, "color": self.color,
            "x": sx, "y": sy, "z": sz, "yaw": syaw, "pitch": spitch,
            "moving": False, "ts": now_sec(),
        }
        ws.on_message = self.handle
        ws.on_close = self.remove

    def send(self, obj):
        self.ws.send(obj)

    def msg(self, text, ok=True):
        self.send({"type": "cmd_result", "ok": bool(ok), "text": text})

    def kick(self, kind, reason):
        """踢出 / 封禁：发送 specialized 消息后关闭连接（不自动重连由客户端处理）"""
        self.send({"type": kind, "reason": reason})
        with lock:
            clients.pop(self.id, None)
        try:
            self.ws.send_frame(0x8)
            self.ws.finish()
        except OSError:
            pass

    def remove(self):
        with lock:
            if self.id not in clients:
                return
            del clients[self.id]
            name = self.player["name"]
            color = self.player["color"]
            online = len(clients)
        broadcast({"type": "leave", "id": self.id})
        sys_chat("离开了世界", name)
        print(f"[离开] {name} ({self.id}) 当前在线 {online}", flush=True)

    def handle(self, text):
        try:
            msg = json.loads(text)
        except (ValueError, TypeError):
            return
        if not isinstance(msg, dict) or not isinstance(msg.get("type"), str):
            return
        t = msg["type"]
        p = self.player

        if t == "hello":
            self.level = level_for(self.account, self.uid)
            self.send({"type": "perm", "level": self.level,
                       "owner": is_owner(self.account, self.uid),
                       "gamemode": self.gamemode, "jfr": bool(config.get("jfr"))})

        elif t == "rename":
            change_nickname(self, msg.get("name"))

        elif t == "move":
            for field, lo, hi in (("x", -5000, 5000), ("y", -20, 500), ("z", -5000, 5000)):
                v = msg.get(field)
                if isinstance(v, (int, float)) and math.isfinite(v):
                    p[field] = max(lo, min(hi, float(v)))
            yaw = msg.get("yaw")
            if isinstance(yaw, (int, float)) and math.isfinite(yaw):
                p["yaw"] = float(yaw)
            pitch = msg.get("pitch")
            if isinstance(pitch, (int, float)) and math.isfinite(pitch):
                p["pitch"] = max(-1.5, min(1.5, float(pitch)))
            p["moving"] = bool(msg.get("moving"))
            p["ts"] = now_sec()
            broadcast({
                "type": "move", "id": self.id,
                "x": p["x"], "y": p["y"], "z": p["z"],
                "yaw": p["yaw"], "pitch": p["pitch"],
                "moving": p["moving"],
            }, self.id)

        elif t == "chat":
            text = clean_text(msg.get("text"))
            if not text:
                return
            now = time.monotonic()
            if now - self.last_chat < CHAT_COOLDOWN:
                return
            self.last_chat = now
            if text.startswith("/"):
                execute_command(text[1:].strip(), self)
            else:
                push_chat({"t": now_sec(), "name": p["name"], "color": p["color"], "text": text,
                           "level": self.level})

        elif t == "command":
            text = clean_text(msg.get("text"))
            if text:
                execute_command(text.lstrip("/").strip(), self)

        elif t == "ping":
            self.send({"type": "pong", "t": msg.get("t")})


# ========================= 指令系统 =========================
def find_player(query, strict=False):
    """按名字精确/包含、或 ID 查找在线玩家；返回 (target, error)"""
    if not query:
        return None, "请指定玩家名"
    q = query.strip().strip('"').strip("'").lower()
    with lock:
        items = list(clients.values())
    exact = [c for c in items if c.name.lower() == q
             or getattr(c, "account", "").lower() == q or c.id.lower() == q]
    if len(exact) == 1:
        return exact[0], None
    if strict:
        return None, f"找不到在线玩家「{query}」"
    partial = [c for c in items if q in c.name.lower() or q in getattr(c, "account", "").lower()]
    if len(partial) == 1:
        return partial[0], None
    if len(partial) > 1:
        return None, "匹配到多个玩家：" + "、".join(c.name for c in partial[:6]) + "，请写全名"
    return None, f"找不到在线玩家「{query}」"


class OfflinePlayer:
    """已注册但当前不在线的账号：可赋予/撤销权限、封禁或设置时间段"""
    online = False
    is_console = False
    id = None
    ip = None
    player = None

    def __init__(self, rec):
        self.name = rec["account"]
        self.account = rec["account"]
        self.uid = rec["uid"]
        self.level = level_for(self.name, self.uid)

    def send(self, obj):
        pass

    def msg(self, text, ok=True):
        pass

    def kick(self, kind, reason):
        pass


def resolve_target(query, allow_offline=False):
    """先按在线玩家精确/部分匹配；allow_offline=True 时再按已注册游戏号精确匹配"""
    target, err = find_player(query)
    if target:
        return target, None
    if allow_offline:
        q = query.strip().strip('"').strip("'").lower()
        with lock:
            rec = accounts_db["accounts"].get(q)
            if not rec:
                matches = [r for r in accounts_db["accounts"].values()
                           if q == (r.get("nickname") or r["account"]).lower()]
                if len(matches) == 1:
                    rec = matches[0]
        if rec:
            return OfflinePlayer(rec), None
    return None, err


def find_banned_target(query):
    """在未在线的情况下也能按名字定位封禁记录"""
    q = query.strip().strip('"').strip("'").lower()
    with lock:
        for key, rec in config.get("bans", {}).items():
            if key == q or q in key:
                return rec
    return None


def require_level(actor, need):
    return actor.level >= need


def can_target(actor, target):
    """等级高者可作用于等级低者；OP4(服主) 可作用于其他 OP4。"""
    if actor.is_console or is_owner(getattr(actor, "account", actor.name), getattr(actor, "uid", None)):
        return True
    return actor.level > target.level


def parse_args(text):
    return [a.strip().strip('"').strip("'") for a in text.split() if a.strip()]


COMMAND_HELP = [
    (1, "/list", "查看在线玩家与已注册游戏号（控制台找名字用这个）"),
    (1, "/lan", "查看本机 / 192.168 局域网 / 内网穿透访问地址"),
    (1, "/nick <昵称>", "修改自己的显示昵称（不影响游戏号和权限）"),
    (1, "/help <玩家名>", "向对方发送帮助请求，对方屏幕显示你的名字与坐标 3 秒"),
    (2, "/tp <玩家名>", "把自己传送到该玩家旁边"),
    (2, "/teleport <玩家名>", "把该玩家传送到你旁边"),
    (2, "/gamemode c|s [玩家名]", "切换创造/生存模式（创造模式连按两下跳跃可飞行）"),
    (3, "/op <玩家名> [1-4]", "赋予权限，默认 OP3（OP4 默认赋予 OP4）"),
    (3, "/deop <玩家名>", "取消权限，恢复 OP1；对 OP4 无效"),
    (3, "/kick <玩家名>", "踢回主界面，可重新连接"),
    (3, "/ban <玩家名>", "加入网页与游戏黑名单"),
    (3, "/ban-ip <玩家名>", "封禁对方 IP；取不到 IP 则普通封禁"),
    (3, "/pardon <玩家名>", "解除普通封禁；无法解 OP4 的封禁"),
    (3, "/pardon-ip <玩家名>", "解除 IP 封禁；无法解 OP4 的 IP 封禁"),
    (3, "/banlist", "让浏览器下载历史封禁记录 txt"),
    (3, "/setidletimeout <玩家名> <HH:MM-HH:MM>", "仅在该时间段允许进入，其余时间封禁（也支持省略玩家名设为全局）"),
    (4, "/stop", "关闭服务器（自动存档，除非 /save-off）"),
    (4, "/save-all", "立刻保存世界存档到服主本机"),
    (4, "/save-off", "关闭自动保存"),
    (4, "/save-on", "开启自动保存"),
    (4, "/jfr", "切换禁止游戏内飞行"),
]


def execute_command(raw, actor):
    args = parse_args(raw)
    if not args:
        return
    cmd = args[0].lower()
    rest = args[1:]

    def fail(text):
        actor.msg(text, False)

    def ok(text):
        actor.msg(text, True)

    # ---- OP1: /list ----
    if cmd == "list":
        with lock:
            online = [(getattr(c, "account", c.name), c.name, c.level, c.gamemode)
                      for c in clients.values()]
            names = sorted(r["account"] for r in accounts_db["accounts"].values())
        def label(acc, nick):
            return acc if acc == nick else f"{acc}[昵称:{nick}]"
        lines = [f"在线玩家（{len(online)}）：" +
                 ("、".join(f"{label(acc, nk)}(OP{lv},{gm})" for acc, nk, lv, gm in online) or "无")]
        lines.append(f"已注册游戏号（{len(names)}）：" + ("、".join(names) or "无"))
        ok("\n".join(lines))
        return

    # ---- OP1: /lan ----
    if cmd == "lan":
        ok("\n".join(network_lines()))
        return

    # ---- OP1: /nick ----
    if cmd == "nick":
        if actor.is_console:
            fail("控制台不能修改游戏昵称")
            return
        change_nickname(actor, " ".join(rest))
        return

    # ---- OP1: /help ----
    if cmd == "help":
        if not rest:
            lines = [f"═══ 指令帮助（你的权限 OP{actor.level}）═══"]
            for lv, syntax, desc in COMMAND_HELP:
                if lv <= actor.level:
                    lines.append(f"[OP{lv}] {syntax} — {desc}")
            lines.append("提示：指令在聊天栏 T 中直接输入；控制台默认 OP4。")
            ok("\n".join(lines))
            return
        target, err = find_player(rest[0])
        if err:
            fail(err)
            return
        target.send({
            "type": "help_request",
            "from": actor.name,
            "level": actor.level,
            "x": round(actor.player["x"], 1) if not actor.is_console else 0,
            "y": round(actor.player["y"], 1) if not actor.is_console else 0,
            "z": round(actor.player["z"], 1) if not actor.is_console else 0,
        })
        ok(f"已向 {target.name} 发出帮助请求，对方屏幕将显示你的名字与坐标 3 秒")
        sys_chat(f"{actor.name} 向 {target.name} 请求了帮助", "系统")
        return

    # ---- OP2: /tp /teleport ----
    if cmd in ("tp", "teleport"):
        if not require_level(actor, 2):
            fail("权限不足：需要 OP2")
            return
        if not rest:
            fail("用法：/tp <玩家名>（你传送过去） 或 /teleport <玩家名>（对方传送到你旁边）；控制台可用 /tp <玩家名> <目标玩家名>")
            return
        target, err = find_player(rest[0])
        if err:
            fail(err)
            return
        # /tp 是自己去找对方，不需要压制对方等级；/teleport 是拉动对方，需要等级更高
        if not actor.is_console and cmd == "teleport" and not can_target(actor, target):
            fail("权限不足：不能传送权限高于或等于你的玩家")
            return
        if actor.is_console:
            if len(rest) < 2:
                fail("控制台请指定两个玩家：/tp <玩家名> <目标玩家名>")
                return
            dst, err2 = find_player(rest[1])
            if err2:
                fail(err2)
                return
            src = target
        elif cmd == "tp":
            src, dst = actor, target
        else:
            src, dst = target, actor
        # 落在目标旁边 2 米处
        ang = src.player.get("yaw", 0) if cmd == "teleport" else dst.player.get("yaw", 0)
        tx = dst.player["x"] + math.sin(ang) * 2.0
        tz = dst.player["z"] - math.cos(ang) * 2.0
        ty = max(0.0, dst.player["y"])
        src.player["x"], src.player["y"], src.player["z"] = round(tx, 2), round(ty, 2), round(tz, 2)
        src.player["ts"] = now_sec()
        broadcast({"type": "teleport", "id": src.id,
                   "x": src.player["x"], "y": src.player["y"], "z": src.player["z"]})
        ok(f"已将 {src.name} 传送到 {dst.name} 旁边 ({tx:.1f}, {ty:.1f}, {tz:.1f})")
        sys_chat(f"{actor.name} 传送了 {src.name} 到 {dst.name} 旁边", "系统")
        return

    # ---- OP2: /gamemode ----
    if cmd in ("gamemode", "gm"):
        if not require_level(actor, 2):
            fail("权限不足：需要 OP2")
            return
        if not rest or rest[0].lower() not in ("c", "s", "creative", "survival"):
            fail("用法：/gamemode c|s [玩家名]")
            return
        mode = "c" if rest[0].lower() in ("c", "creative") else "s"
        target = actor
        if len(rest) >= 2:
            target, err = find_player(rest[1])
            if err:
                fail(err)
                return
            if not actor.is_console and not can_target(actor, target):
                fail("权限不足：不能修改权限高于或等于你的玩家")
                return
        elif actor.is_console:
            fail("控制台请指定玩家名：/gamemode c|s <玩家名>")
            return
        target.gamemode = mode
        target.send({"type": "gamemode", "mode": mode, "jfr": bool(config.get("jfr"))})
        broadcast({"type": "gamemode_state", "id": target.id, "mode": mode}, target.id)
        label = "创造模式" if mode == "c" else "生存模式"
        ok(f"{target.name} 已切换为{label}")
        sys_chat(f"{actor.name} 将 {target.name} 切换为{label}", "系统")
        return

    # ---- OP3: /op ----
    if cmd == "op":
        if not require_level(actor, 3):
            fail("权限不足：需要 OP3")
            return
        if not rest:
            fail("用法：/op <游戏号> [1-4]（支持在线玩家或已注册游戏号）")
            return
        target, err = resolve_target(rest[0], allow_offline=True)
        if err:
            fail(err)
            return
        if not actor.is_console and not can_target(actor, target):
            fail("权限不足：不能修改权限高于或等于你的玩家")
            return
        new_level = actor.level if len(rest) < 2 else None
        if len(rest) >= 2:
            if not re.fullmatch(r"[1-4]", rest[1]):
                fail("权限等级必须是 1 到 4 的数字")
                return
            new_level = int(rest[1])
            if new_level > actor.level:
                fail(f"权限不足：你最高只能赋予 OP{actor.level}")
                return
        set_level(target.account or target.name, new_level, target.uid, actor.name)
        if actor.is_console and new_level >= 4:
            with lock:
                if not config.get("owner_name"):
                    config["owner_name"] = target.name
                    config["owner_uid"] = target.uid
                    save_config()
        ok(f"已赋予 {target.name} OP{new_level} 权限")
        sys_chat(f"{actor.name} 将 {target.name} 设为 OP{new_level}", "系统")
        print(f"[权限] {target.name} -> OP{new_level} (by {actor.name})", flush=True)
        return

    # ---- OP3: /deop ----
    if cmd == "deop":
        if not require_level(actor, 3):
            fail("权限不足：需要 OP3")
            return
        if not rest:
            fail("用法：/deop <游戏号>")
            return
        target, err = resolve_target(rest[0], allow_offline=True)
        if err:
            fail(err)
            return
        if target.level >= 4:
            fail("无效：无法取消 OP4（服主级）权限")
            return
        if not actor.is_console and not can_target(actor, target):
            fail("权限不足：目标权限不低于你")
            return
        set_level(target.account or target.name, 1, target.uid, actor.name)
        ok(f"已取消 {target.name} 的权限，恢复 OP1")
        sys_chat(f"{actor.name} 撤销了 {target.name} 的权限", "系统")
        return

    # ---- OP3: /kick ----
    if cmd == "kick":
        if not require_level(actor, 3):
            fail("权限不足：需要 OP3")
            return
        if not rest:
            fail("用法：/kick <玩家名>")
            return
        target, err = find_player(rest[0])
        if err:
            fail(err)
            return
        if not actor.is_console and not can_target(actor, target):
            fail("权限不足：不能踢出权限高于或等于你的玩家")
            return
        target.kick("kick", f"你被 {actor.name} 踢出了服务器，可在主界面点击服务器重连")
        ok(f"已将 {target.name} 踢回主界面")
        sys_chat(f"{target.name} 被 {actor.name} 踢出服务器", "系统")
        print(f"[踢出] {target.name} (by {actor.name})", flush=True)
        return

    # ---- OP3: /ban ----
    if cmd == "ban":
        if not require_level(actor, 3):
            fail("权限不足：需要 OP3")
            return
        if not rest:
            fail("用法：/ban <游戏号>")
            return
        target, err = resolve_target(rest[0], allow_offline=True)
        if target and not actor.is_console and not can_target(actor, target):
            fail("无效：不能封禁权限高于或等于你的玩家")
            return
        name = (getattr(target, "account", None) or target.name) if target else rest[0].strip('"').strip("'")[:20]
        with lock:
            key = name.lower()
            if key in config["bans"]:
                fail(f"{name} 已在黑名单中")
                return
            config["bans"][key] = {
                "name": name, "by": actor.name, "by_level": actor.level,
                "at": now_sec(), "uid": target.uid if target else None,
            }
            save_config()
        ban_record("ban", name, actor, {"uid": target.uid if target else None})
        if target:
            target.kick("banned", "你已被加入黑名单，无法连接游戏或访问网页")
        ok(f"已将 {name} 加入网页与游戏黑名单")
        sys_chat(f"{name} 被 {actor.name} 加入黑名单", "系统")
        print(f"[封禁] {name} (by {actor.name}, OP{actor.level})", flush=True)
        return

    # ---- OP3: /ban-ip ----
    if cmd == "ban-ip":
        if not require_level(actor, 3):
            fail("权限不足：需要 OP3")
            return
        if not rest:
            fail("用法：/ban-ip <游戏号>")
            return
        target, err = resolve_target(rest[0], allow_offline=True)
        if target and not actor.is_console and not can_target(actor, target):
            fail("无效：不能封禁权限高于或等于你的玩家")
            return
        ip = target.ip if target else None
        name = (getattr(target, "account", None) or target.name) if target else rest[0].strip('"').strip("'")[:20]
        if not ip:
            # 取不到 IP 则降级为普通封禁
            fail(f"无法获取 {name} 的 IP，已改为执行普通封禁")
            execute_command("ban " + name, actor)
            return
        with lock:
            if ip in config["ip_bans"]:
                fail(f"IP {ip} 已在封禁列表中")
                return
            config["ip_bans"][ip] = {
                "target": name, "by": actor.name, "by_level": actor.level, "at": now_sec()
            }
            save_config()
        ban_record("ban-ip", name, actor, {"ip": ip})
        with lock:
            victims = [c for c in clients.values() if c.ip == ip]
        for v in victims:
            v.kick("banned", "你的 IP 已被加入黑名单，无法连接游戏或访问网页")
        ok(f"已封禁 {name} 的 IP ({ip})，同 IP 访问一律封禁")
        sys_chat(f"{name} 的 IP 被 {actor.name} 封禁", "系统")
        print(f"[IP封禁] {name} {ip} (by {actor.name}, OP{actor.level})", flush=True)
        return

    # ---- OP3: /pardon ----
    if cmd == "pardon":
        if not require_level(actor, 3):
            fail("权限不足：需要 OP3")
            return
        if not rest:
            fail("用法：/pardon <玩家名>")
            return
        key = rest[0].strip('"').strip("'").lower()
        with lock:
            rec = config["bans"].get(key)
            if not rec and len(args) == 1:
                # 允许按当前昵称解封（若昵称与封禁时的游戏号不同）
                for c in clients.values():
                    if c.name.lower() == key or getattr(c, "account", "").lower() == key:
                        rec = config["bans"].get(c.account.lower())
                        break
            if not rec:
                fail(f"{rest[0]} 不在普通封禁列表中")
                return
            if not may_undo_ban(actor, rec):
                fail(f"无效：该封禁由 OP{rec.get('by_level', 4)} ({rec.get('by')}) 执行，OP3 无法解封")
                return
            del config["bans"][key]
            save_config()
        ok(f"已解除 {rec.get('name', rest[0])} 的普通封禁")
        sys_chat(f"{rec.get('name', rest[0])} 的封禁被 {actor.name} 解除", "系统")
        return

    # ---- OP3: /pardon-ip ----
    if cmd == "pardon-ip":
        if not require_level(actor, 3):
            fail("权限不足：需要 OP3")
            return
        if not rest:
            fail("用法：/pardon-ip <玩家名或IP>")
            return
        q = rest[0].strip('"').strip("'")
        with lock:
            ip = q if q in config["ip_bans"] else None
            if not ip:
                for k, rec in config["ip_bans"].items():
                    if str(rec.get("target", "")).lower() == q.lower():
                        ip = k
                        break
            if not ip:
                fail(f"找不到 {q} 的 IP 封禁记录")
                return
            rec = config["ip_bans"][ip]
            if not may_undo_ban(actor, rec):
                fail(f"无效：该 IP 封禁由 OP{rec.get('by_level', 4)} ({rec.get('by')}) 执行，OP3 无法解封")
                return
            del config["ip_bans"][ip]
            save_config()
        ok(f"已解除 {rec.get('target', q)} 的 IP 封禁 ({ip})")
        sys_chat(f"{rec.get('target', q)} 的 IP 封禁被 {actor.name} 解除", "系统")
        return

    # ---- OP3: /banlist ----
    if cmd == "banlist":
        if not require_level(actor, 3):
            fail("权限不足：需要 OP3")
            return
        with lock:
            lines = ["7249 小世界 · 历史封禁记录", f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", "=" * 50]
            lines.append(f"当前普通封禁（{len(config['bans'])}）：")
            for name, r in config["bans"].items():
                lines.append(f"  - {name} | 执行者 {r.get('by')} (OP{r.get('by_level')}) | {datetime.fromtimestamp(r.get('at', 0)).strftime('%Y-%m-%d %H:%M:%S')}")
            lines.append("")
            lines.append(f"当前 IP 封禁（{len(config['ip_bans'])}）：")
            for ip, r in config["ip_bans"].items():
                lines.append(f"  - {ip} ({r.get('target')}) | 执行者 {r.get('by')} (OP{r.get('by_level')})")
            lines.append("")
            lines.append(f"历史封禁流水（{len(config['ban_history'])}）：")
            for r in config["ban_history"]:
                lines.append(f"  - [{r.get('at_str')}] {r.get('type')} {r.get('name')} {r.get('ip','')} by {r.get('by')} (OP{r.get('by_level')})")
            lines.append("")
            lines.append("时间段限制（setidletimeout）：")
            sc = config.get("schedules") or {}
            if sc.get("global"):
                lines.append(f"  - 全局：{sc['global'].get('start')}-{sc['global'].get('end')}")
            for name, w in (sc.get("players") or {}).items():
                lines.append(f"  - {name}：{w.get('start')}-{w.get('end')}")
            text = "\n".join(lines) + "\n"
        if actor.is_console:
            print(text, flush=True)
            with open(os.path.join(ROOT, "banlist.txt"), "w", encoding="utf-8") as f:
                f.write(text)
            ok("已输出封禁列表并写入 banlist.txt")
        else:
            actor.send({"type": "download", "filename": "banlist.txt", "content": text})
            ok("封禁记录已开始下载（banlist.txt）")
        return

    # ---- OP3: /setidletimeout ----
    if cmd == "setidletimeout":
        if not require_level(actor, 3):
            fail("权限不足：需要 OP3")
            return
        if not rest:
            fail("用法：/setidletimeout <玩家名> <HH:MM-HH:MM> 或 /setidletimeout <HH:MM-HH:MM> 或 /setidletimeout off [玩家名]")
            return
        if rest[0].lower() == "off":
            target_name = rest[1] if len(rest) > 1 else None
            with lock:
                if target_name:
                    config["schedules"]["players"].pop(target_name.lower(), None)
                else:
                    config["schedules"]["global"] = None
                    config["schedules"]["players"].clear()
                save_config()
            ok("已清除" + (f" {target_name} 的" if target_name else "全部") + "进入时间段限制")
            return
        win_str = rest[-1]
        m = re.fullmatch(r"(\d{1,2}:\d{2})\s*-\s*(\d{1,2}:\d{2})", win_str)
        if not m or parse_clock(m.group(1)) is None or parse_clock(m.group(2)) is None:
            fail("时间格式应为 HH:MM-HH:MM，例如 08:00-22:00")
            return
        win = {"start": m.group(1), "end": m.group(2)}
        if len(rest) >= 2:
            target, err = resolve_target(rest[0], allow_offline=True)
            if err:
                fail(err)
                return
            if not actor.is_console and not can_target(actor, target):
                fail("权限不足：不能对权限高于或等于你的玩家设置时间限制")
                return
            with lock:
                w = dict(win)
                w["uid"] = target.uid
                config["schedules"]["players"][(getattr(target, "account", None) or target.name).lower()] = w
                save_config()
            ok(f"已限制 {target.name} 仅在 {win['start']}-{win['end']} 可进入，其余时间自动封禁")
        else:
            with lock:
                config["schedules"]["global"] = win
                save_config()
            ok(f"已设置全局进入时间段 {win['start']}-{win['end']}，其余时间自动封禁")
        enforce_schedules()
        return

    # ---- OP4: /stop ----
    if cmd == "stop":
        if not require_level(actor, 4):
            fail("权限不足：需要 OP4")
            return
        path = None
        if config.get("auto_save", True):
            path = save_world("stop")
        ok("服务器即将关闭" + (f"，世界存档已保存至 {path}" if path else "（自动保存已关闭，未保存存档）"))
        sys_chat("服务器已关闭", "系统")
        print("[停止] 服务器正在关闭…", flush=True)
        threading.Thread(target=request_stop, daemon=True).start()
        return

    # ---- OP4: /save-all ----
    if cmd == "save-all":
        if not require_level(actor, 4):
            fail("权限不足：需要 OP4")
            return
        path = save_world("save-all")
        ok(f"世界存档已保存至服主本机：{path}（覆盖旧存档，不包含聊天记录）")
        # 注意：无论谁输入，都只保存到运行 server.py 的服主本机
        return

    # ---- OP4: /save-off ----
    if cmd == "save-off":
        if not require_level(actor, 4):
            fail("权限不足：需要 OP4")
            return
        with lock:
            config["auto_save"] = False
            save_config()
        ok("已关闭自动保存：/stop 关闭服务器时不会保存存档")
        return

    # ---- OP4: /save-on ----
    if cmd == "save-on":
        if not require_level(actor, 4):
            fail("权限不足：需要 OP4")
            return
        with lock:
            config["auto_save"] = True
            save_config()
        ok("已开启自动保存：/stop 关闭服务器时会自动保存存档")
        return

    # ---- OP4: /jfr ----
    if cmd == "jfr":
        if not require_level(actor, 4):
            fail("权限不足：需要 OP4")
            return
        with lock:
            config["jfr"] = not bool(config.get("jfr"))
            val = bool(config["jfr"])
            save_config()
        broadcast({"type": "rules", "jfr": val})
        ok("已禁止游戏内飞行（创造模式连按两下跳跃无法飞行）" if val else "已恢复游戏内飞行")
        return

    fail(f"未知指令：/{cmd}。输入 /help 查看可用指令")


def enforce_schedules():
    """定时检查进入时间段：到结束时间自动封禁在线玩家，到开始时间自动解封。"""
    with lock:
        items = list(clients.values())
    for c in items:
        if c.level >= 4:
            continue  # OP4 不受时间段限制
        win = schedule_for(getattr(c, "account", c.name), c.uid)
        if not win:
            continue
        if not window_contains(win):
            c.kick("banned", f"已到限制结束时间（{win['start']}-{win['end']}），你已被自动封禁")
            print(f"[时间段] {c.name} 进入封禁时段，已自动封禁", flush=True)
        else:
            c.send({"type": "cmd_result", "ok": True,
                    "text": f"已进入允许时间段（{win['start']}-{win['end']}），访问限制已自动解除"})


def request_stop():
    global stopping
    stopping = True
    if server_instance:
        server_instance.shutdown()
        server_instance.server_close()


# ========================= HTTP + WebSocket =========================
def read_post_body(conn, headers, initial=b""):
    try:
        length = int(headers.get("content-length", "0"))
    except ValueError:
        return {}
    if length <= 0 or length > 65536:
        return {}
    buf = bytearray(initial)
    conn.settimeout(5)
    while len(buf) < length:
        chunk = conn.recv(min(4096, length - len(buf)))
        if not chunk:
            break
        buf.extend(chunk)
    conn.settimeout(None)
    try:
        data = json.loads(bytes(buf[:length]).decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except (ValueError, UnicodeError):
        return {}


def serve_http(conn, method, target, headers=None, initial=b""):
    headers = headers or {}
    parsed = urlparse(target)
    path = unquote(parsed.path)
    query = parse_qs(parsed.query)
    ip = conn.getpeername()[0] if hasattr(conn, "getpeername") else None

    if path == "/api/suggest":
        body = json.dumps({"name": random_english_name()}, ensure_ascii=False).encode("utf-8")
        http_response(conn, "200 OK", body, "application/json; charset=utf-8")
        return

    if path in ("/api/register", "/api/login") and method == "POST":
        body = read_post_body(conn, headers, initial)
        result = api_register(body) if path == "/api/register" else api_login(body)
        http_response(conn, "200 OK", json.dumps(result, ensure_ascii=False).encode("utf-8"),
                      "application/json; charset=utf-8")
        return

    token = (query.get("token") or [None])[0]
    rec = account_from_token(token) if token else None
    name = rec["account"] if rec else None
    uid = rec["uid"] if rec else None

    if path == "/api/single" and SINGLE_PLAYER:
        with lock:
            srec = accounts_db["accounts"].get(SINGLE_ACCOUNT.lower())
            if not srec:
                salt = secrets.token_hex(16)
                srec = {
                    "account": SINGLE_ACCOUNT, "nickname": SINGLE_ACCOUNT,
                    "uid": "u" + uuid.uuid4().hex[:16], "salt": salt,
                    "hash": hash_password(secrets.token_hex(12), salt),
                    "created_at": now_sec(),
                }
                accounts_db["accounts"][SINGLE_ACCOUNT.lower()] = srec
                save_accounts()
            token = make_token(srec)
        http_response(conn, "200 OK", json.dumps({
            "ok": True, "token": token, "name": srec["account"],
            "nickname": srec.get("nickname") or srec["account"],
            "uid": srec["uid"], "level": level_for(srec["account"], srec["uid"]),
            "single": True,
        }, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
        return

    if path == "/api/check":
        denied = access_denied(ip, name, uid)
        body = json.dumps({
            "ok": denied is None and rec is not None,
            "authenticated": rec is not None,
            "reason": denied or ("登录已失效，请重新登录" if rec is None else ""),
            "name": name or "",
            "single": SINGLE_PLAYER,
        }, ensure_ascii=False).encode("utf-8")
        http_response(conn, "200 OK", body, "application/json; charset=utf-8")
        return

    # 未登录也允许加载登录页；但 IP 封禁 / 已登录账号封禁则拒绝访问网页
    denied = access_denied(ip, name, uid)
    if denied:
        http_response(conn, "403 Forbidden", BLOCK_PAGE.replace("__REASON__", denied))
        return

    if path == "/health":
        with lock:
            body = json.dumps({"ok": True, "online": len(clients), "port": PORT}).encode("utf-8")
        http_response(conn, "200 OK", body, "application/json; charset=utf-8")
        return

    if path == "/api/network":
        body = json.dumps({"ok": True, **network_info()}, ensure_ascii=False).encode("utf-8")
        http_response(conn, "200 OK", body, "application/json; charset=utf-8")
        return

    if path in ("/", ""):
        path = "/index.html"
    file_path = os.path.abspath(os.path.join(PUBLIC_DIR, "." + path))
    try:
        common = os.path.commonpath([PUBLIC_DIR, file_path])
    except ValueError:
        common = ""
    if common != PUBLIC_DIR or not os.path.isfile(file_path):
        http_response(conn, "404 Not Found", "Not Found", "text/plain; charset=utf-8")
        return
    with open(file_path, "rb") as f:
        data = f.read()
    ext = os.path.splitext(file_path)[1].lower()
    http_response(conn, "200 OK", data, MIME.get(ext, "application/octet-stream"))


class GameHandler(socketserver.BaseRequestHandler):
    def handle(self):
        handle_connection(self.request, self.client_address)


class GameServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    # Windows 下 SO_REUSEADDR 会让第二个实例也绑上同一端口、导致「关了一个还有另一个在服务」的假象
    allow_reuse_address = False
    daemon_threads = True
    request_queue_size = 64


def handle_connection(conn, addr):
    buf = bytearray()
    ip = addr[0] if addr else None
    try:
        conn.settimeout(30)
        while b"\r\n\r\n" not in buf:
            chunk = conn.recv(4096)
            if not chunk:
                return
            buf.extend(chunk)
            if len(buf) > 65536:
                return
        conn.settimeout(None)
        raw_head, rest = bytes(buf).split(b"\r\n\r\n", 1)
        lines = raw_head.decode("latin-1").split("\r\n")
        parts = lines[0].split(" ")
        if len(parts) < 3:
            return
        method, target = parts[0], parts[1]
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()

        query = parse_qs(urlparse(target).query)

        if headers.get("upgrade", "").lower() == "websocket" and \
           "upgrade" in headers.get("connection", "").lower():
            token = (query.get("token") or [None])[0]
            rec = account_from_token(token)
            if not rec:
                http_response(conn, "403 Forbidden", BLOCK_PAGE.replace("__REASON__", "请先注册游戏号并登录后再进入游戏"))
                return
            denied = access_denied(ip, rec["account"], rec["uid"])
            if denied:
                http_response(conn, "403 Forbidden", BLOCK_PAGE.replace("__REASON__", denied))
                return
            if SINGLE_PLAYER:
                with lock:
                    others = [c for c in clients.values() if c.uid != rec["uid"]]
                    if others:
                        http_response(conn, "403 Forbidden", BLOCK_PAGE.replace(
                            "__REASON__", "单人存档仅限你一人游玩，其他玩家无法加入"))
                        return
                    # 同一账号刷新页面时替换旧连接，避免刷新被拒
                    for old in list(clients.values()):
                        if old.uid == rec["uid"]:
                            try: old.ws.close()
                            except Exception: pass
                            clients.pop(old.id, None)
            key = headers.get("sec-websocket-key")
            if not key:
                conn.close()
                return
            accept = base64.b64encode(
                hashlib.sha1((key + WS_GUID).encode("ascii")).digest()
            ).decode("ascii")
            conn.sendall((
                "HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                "Sec-WebSocket-Accept: " + accept + "\r\n\r\n"
            ).encode("ascii"))
            ws = WSConn(conn, rest)
            client = Client(ws, rec, ip)
            with lock:
                clients[client.id] = client
                snapshot = [dict(c.player, level=c.level, gamemode=c.gamemode)
                            for c in clients.values()]
                history = list(chat_history)
                online = len(clients)
            ws.send({
                "type": "init", "id": client.id, "uid": client.uid,
                "name": client.player["name"], "nickname": client.nickname,
                "account": client.account, "color": client.player["color"],
                "spawn": {k: client.player[k] for k in ("x", "y", "z", "yaw")},
                "players": snapshot, "chat": history, "online": online,
                "level": client.level, "gamemode": client.gamemode,
                "owner": is_owner(client.account, client.uid),
                "jfr": bool(config.get("jfr")), "auto_save": bool(config.get("auto_save", True)),
            })
            broadcast({"type": "join", "player": dict(client.player, level=client.level,
                                                       gamemode=client.gamemode)}, client.id)
            sys_chat("加入了世界", client.player["name"])
            print(f"[加入] {client.player['name']} ({client.id}, OP{client.level}) 当前在线 {online}", flush=True)
            ws.pump()
        else:
            serve_http(conn, method, target, headers, rest)
    except (OSError, UnicodeError, ValueError) as exc:
        if not stopping:
            print("[连接异常]", exc, flush=True)
    finally:
        try:
            conn.close()
        except OSError:
            pass


def heartbeat():
    while not stopping:
        time.sleep(HEARTBEAT_SEC)
        with lock:
            dead, alive = [], []
            for c in clients.values():
                if c.ws.alive:
                    c.ws.alive = False
                    alive.append(c)
                else:
                    dead.append(c)
        for c in alive:
            c.ws.ping()
        for c in dead:
            c.ws.close()


def schedule_loop():
    last_closed = {}
    last_opened = {}
    while not stopping:
        time.sleep(SCHEDULE_TICK)
        now = datetime.now()
        with lock:
            items = list(clients.values())
            sched = config.get("schedules") or {}
            scopes = [("global", None, sched.get("global"))]
            for name, w in (sched.get("players") or {}).items():
                scopes.append((name, name, w))
        for key, name, win in scopes:
            if not win:
                continue
            inside = window_contains(win, now)
            for c in items:
                if c.level >= 4:
                    continue  # OP4 服主不受进入时间段限制，始终可管理服务器
                if name and c.name.lower() != name.lower():
                    continue
                if not inside and last_closed.get(key) != now.strftime("%Y-%m-%d"):
                    last_closed[key] = now.strftime("%Y-%m-%d")
                    c.kick("banned", f"已到限制结束时间（{win['start']}-{win['end']}），你已被自动封禁")
                elif inside and last_opened.get(key) != now.strftime("%Y-%m-%d"):
                    last_opened[key] = now.strftime("%Y-%m-%d")
                    c.send({"type": "cmd_result", "ok": True,
                            "text": f"已到允许进入时间（{win['start']}-{win['end']}），限制自动解除"})


def start_background():
    """嵌入式启动（桌面客户端单人模式）：在后台线程运行服务器"""
    global server_instance
    if not os.path.isdir(PUBLIC_DIR):
        raise RuntimeError("缺少 public 目录：" + PUBLIC_DIR)
    if not os.path.isfile(CONFIG_FILE):
        save_config()
    server_instance = GameServer((HOST, PORT), GameHandler)
    threading.Thread(target=heartbeat, daemon=True).start()
    threading.Thread(target=schedule_loop, daemon=True).start()
    threading.Thread(target=server_instance.serve_forever, daemon=True).start()
    return server_instance


def stop_background():
    """停止嵌入式服务器并保存当前单人世界存档"""
    global server_instance
    srv = server_instance
    server_instance = None
    if srv is None:
        return
    try:
        if config.get("auto_save", True):
            save_world("single_stop")
    finally:
        try:
            srv.shutdown()
            srv.server_close()
        except OSError:
            pass


def console_loop():
    """服主控制台：默认 OP4，可直接输入 /op、/list、/ban、/save-all、/stop 等指令"""
    print("控制台已就绪（OP4 服主权限）。输入 /list 查看游戏号，/help 查看全部指令，/stop 关闭服务器。", flush=True)
    for stream in (sys.stdin, sys.stdout):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, OSError, ValueError):
            pass
    actor = ConsoleActor()
    while not stopping:
        try:
            line = sys.stdin.readline()
        except (OSError, ValueError):
            break
        if not line:
            time.sleep(0.2)
            continue
        line = line.strip()
        if not line:
            continue
        execute_command(line.lstrip("/"), actor)
        if stopping:
            break


def main():
    global server_instance, HOST
    HOST = get_bind_host()
    if not os.path.isfile(CONFIG_FILE):
        save_config()
    try:
        server_instance = GameServer((HOST, PORT), GameHandler)
    except OSError as exc:
        print(f"[启动失败] 无法监听 {HOST}:{PORT}：{exc}", flush=True)
        print("该端口可能已有服务器在运行。请先在旧控制台输入 /stop 或按 Ctrl+C 关闭，再重新启动。", flush=True)
        return
    threading.Thread(target=heartbeat, daemon=True).start()
    threading.Thread(target=schedule_loop, daemon=True).start()
    threading.Thread(target=console_loop, daemon=True).start()
    print("=" * 56, flush=True)
    print(f" {PORT} 多人小世界服务器已启动 (Python)", flush=True)
    for line in network_lines():
        print(f" {line}", flush=True)
    print(f" 监听地址: {HOST}:{PORT} (HTTP + WebSocket 同端口)", flush=True)
    if HOST == "0.0.0.0":
        print(f" 防火墙提示: 局域网设备打不开时，请在 Windows 防火墙放行 TCP {PORT}（专用网络）", flush=True)
    print(f" 账号密码文件: {ACCOUNTS_FILE}", flush=True)
    print(f" 权限/封禁配置: {CONFIG_FILE}", flush=True)
    print(f" 世界存档文件: {SAVE_FILE}", flush=True)
    print(" 玩家需注册游戏号与密码后登录；聊天仅存于内存，重启即清空", flush=True)
    print(" 控制台默认 OP4 权限，可直接输入指令；按 Ctrl+C 停止", flush=True)
    print("=" * 56, flush=True)
    if not config.get("owner_name"):
        print("[提示] 在网页注册游戏号后，控制台输入 /list 查看游戏号，再输入 /op <游戏号> 4 设为 OP4 服主", flush=True)
    try:
        server_instance.serve_forever()
    except KeyboardInterrupt:
        print("\n服务器已停止", flush=True)
        if config.get("auto_save", True):
            print("自动保存：", save_world("ctrl_c"), flush=True)
    finally:
        server_instance.server_close()
        print("服务器已停止", flush=True)


if __name__ == "__main__":
    main()
