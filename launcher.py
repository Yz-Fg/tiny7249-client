#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
7249 小世界 · Windows 桌面客户端
- 启动后选择「单人游戏」或「多人游戏」
- 单人游戏：创建/选择本地存档，开启作弊则该存档默认 OP4，且仅限单人游玩
- 多人游戏：类似 Minecraft 的服务器列表（名称仅本地有效）+ 直接连接
游戏窗口使用系统 Edge / Chrome 的 app 模式打开（无地址栏、可全屏）。
"""
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
import urllib.error
import urllib.parse
import urllib.request
from urllib.parse import urlparse

APP_NAME = "7249 小世界"
APP_DATA = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Tiny7249")
SAVES_DIR = os.path.join(APP_DATA, "saves")
SERVERS_FILE = os.path.join(APP_DATA, "servers.json")
AUTH_FILE = os.path.join(APP_DATA, "auth.json")


def resource_path(rel):
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, rel)


def ensure_dirs():
    os.makedirs(SAVES_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(SERVERS_FILE), exist_ok=True)


def safe_name(text):
    text = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", (text or "").strip()).strip(". ")
    return text[:40]


def load_servers():
    try:
        with open(SERVERS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        items = data.get("servers", []) if isinstance(data, dict) else []
        return [x for x in items if isinstance(x, dict) and x.get("url")]
    except Exception:
        return []


def save_servers(items):
    with open(SERVERS_FILE, "w", encoding="utf-8") as f:
        json.dump({"servers": items}, f, ensure_ascii=False, indent=2)


def load_auth():
    """按服务器链接分开保存登录凭据，避免多个服务器之间串号"""
    try:
        with open(AUTH_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("servers"), dict):
            return data
    except Exception:
        pass
    return {"servers": {}}


def save_auth(data):
    with open(AUTH_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def auth_for(url):
    return load_auth()["servers"].get(normalize_url(url)) or {}


def clear_auth():
    save_auth({"servers": {}})


def verify_login(server_url, account, password):
    """向目标服务器校验游戏号和密码；成功返回 (登录结果, None)，失败返回 (None, 原因)"""
    url = normalize_url(server_url)
    if not url:
        return None, "请输入有效的服务器链接"
    account = (account or "").strip()
    if not password and not auth_for(url).get("token"):
        return None, "请输入密码（或先登录一次保存凭据）"
    if password:
        if not account:
            return None, "请输入游戏号"
        req = urllib.request.Request(
            url + "/api/login",
            data=json.dumps({"account": account, "password": password}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=4) as resp:
            res = json.loads(resp.read().decode("utf-8"))
        if not res.get("ok"):
            return None, res.get("message") or "游戏号或密码错误"
        return res, None
    saved = auth_for(url)
    qs = urllib.parse.urlencode({"token": saved.get("token", "")})
    with urllib.request.urlopen(url + "/api/check?" + qs, timeout=4) as resp:
        chk = json.loads(resp.read().decode("utf-8"))
    if not chk.get("authenticated"):
        return None, "已保存的登录已失效，请输入密码重新登录"
    return {"ok": True, "token": saved["token"], "name": chk.get("name") or saved.get("account"),
            "nickname": saved.get("nickname"), "level": saved.get("level", 1)}, None


def normalize_url(raw):
    url = (raw or "").strip()
    if not url:
        return ""
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", url):
        url = "http://" + url
    p = urlparse(url)
    if not p.netloc:
        return ""
    return url.rstrip("/")


def list_saves():
    ensure_dirs()
    out = []
    for name in sorted(os.listdir(SAVES_DIR)):
        folder = os.path.join(SAVES_DIR, name)
        meta_path = os.path.join(folder, "meta.json")
        if not os.path.isdir(folder) or not os.path.isfile(meta_path):
            continue
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
            out.append((name, bool(meta.get("cheats")), meta.get("created_at", "")))
        except Exception:
            continue
    return out


def create_save(name, cheats):
    name = safe_name(name)
    if not name:
        raise ValueError("请输入存档名称")
    folder = os.path.join(SAVES_DIR, name)
    if os.path.exists(folder):
        raise ValueError("已存在同名存档")
    os.makedirs(folder, exist_ok=True)
    meta = {"name": name, "cheats": bool(cheats), "created_at": time.strftime("%Y-%m-%d %H:%M")}
    with open(os.path.join(folder, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    for fn in ("accounts.json", "server_config.json", "world_save.json"):
        p = os.path.join(folder, fn)
        if not os.path.exists(p):
            with open(p, "w", encoding="utf-8") as f:
                f.write("{}")
    return folder


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def enable_dpi_awareness():
    """让窗口尺寸与居中坐标使用系统物理像素，避免缩放屏下 Edge 位置偏移"""
    try:
        import ctypes
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def screen_size():
    try:
        import ctypes
        u32 = ctypes.windll.user32
        return u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)
    except Exception:
        return 1920, 1080


def centered_geometry(w, h):
    sw, sh = screen_size()
    return f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 2)}"


def center_window(win, w, h):
    win.update_idletasks()
    win.geometry(centered_geometry(w, h))


def open_game_window(url, use_saved_auth=True):
    """用 Edge / Chrome 的 app 模式启动居中的中等无地址栏窗口，失败则退回系统浏览器"""
    if use_saved_auth:
        token = auth_for(url).get("token")
        if token:
            sep = "&" if "#" in url else "#"
            url = url + sep + "token=" + urllib.parse.quote(token, safe="")
    sw, sh = screen_size()
    w = max(720, min(1080, int(sw * 0.65)))
    h = max(480, min(680, int(sh * 0.68)))
    x, y = max(0, (sw - w) // 2), max(0, (sh - h) // 2)
    urls = []
    for candidates in (
        [os.path.join(os.environ.get("PROGRAMFILES(X86)", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
         os.path.join(os.environ.get("PROGRAMFILES", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
         shutil.which("msedge")],
        [os.path.join(os.environ.get("PROGRAMFILES", ""), "Google", "Chrome", "Application", "chrome.exe"),
         os.path.join(os.environ.get("PROGRAMFILES(X86)", ""), "Google", "Chrome", "Application", "chrome.exe"),
         shutil.which("chrome")],
    ):
        exe = next((c for c in candidates if c and os.path.isfile(c)), None)
        if exe:
            urls.append([exe, "--app=" + url, f"--window-size={w},{h}",
                         f"--window-position={x},{y}", "--disable-features=Translate"])
    for argv in urls:
        try:
            subprocess.Popen(argv)
            return True
        except OSError:
            continue
    import webbrowser
    webbrowser.open(url)
    return False


class App:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_NAME + " · 客户端")
        center_window(self.root, 700, 480)
        self.root.minsize(560, 400)
        self.root.resizable(True, True)
        self.root.bind("<F11>", self.toggle_fullscreen)
        self.root.bind("<Escape>", self.exit_fullscreen)
        self.server_mod = None
        self.single_name = None
        self.single_port = None
        self.single_url = None
        self.single_lan = None

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("Title.TLabel", font=("Microsoft YaHei", 18, "bold"))
        style.configure("Sub.TLabel", font=("Microsoft YaHei", 10), foreground="#666")
        style.configure("Big.TButton", font=("Microsoft YaHei", 13, "bold"), padding=12)

        self.main = tk.Frame(root, padx=30, pady=30)
        self.single = tk.Frame(root, padx=24, pady=20)
        self.multi = tk.Frame(root, padx=24, pady=20)
        self.running = tk.Frame(root, padx=24, pady=24)
        for f in (self.main, self.single, self.multi, self.running):
            f.place(relx=0, rely=0, relwidth=1, relheight=1)

        self.build_main()
        self.build_single()
        self.build_multi()
        self.build_running()
        self.show("main")
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    def toggle_fullscreen(self, _event=None):
        self.root.attributes("-fullscreen", not bool(self.root.attributes("-fullscreen")))
        return "break"

    def exit_fullscreen(self, _event=None):
        if self.root.attributes("-fullscreen"):
            self.root.attributes("-fullscreen", False)
            return "break"

    def show(self, which):
        frames = {"main": self.main, "single": self.single, "multi": self.multi, "running": self.running}
        frames[which].tkraise()
        if which == "single":
            self.refresh_saves()
        elif which == "multi":
            self.refresh_servers()

    # ---------------- 主菜单 ----------------
    def build_main(self):
        f = self.main
        ttk.Label(f, text=APP_NAME, style="Title.TLabel").pack(pady=(40, 4))
        ttk.Label(f, text="选择游戏模式", style="Sub.TLabel").pack(pady=(0, 34))
        ttk.Button(f, text="单人游戏", style="Big.TButton", command=lambda: self.show("single")).pack(fill="x", pady=8)
        ttk.Button(f, text="多人游戏", style="Big.TButton", command=lambda: self.show("multi")).pack(fill="x", pady=8)
        self.auth_status = ttk.Label(f, text="", style="Sub.TLabel", justify="center")
        self.auth_status.pack(pady=(20, 4))
        auth_ops = tk.Frame(f)
        auth_ops.pack()
        ttk.Button(auth_ops, text="登录 / 切换账号", command=self.open_login_dialog).pack(side="left", padx=4)
        ttk.Button(auth_ops, text="清除已保存登录", command=self.clear_saved_login).pack(side="left", padx=4)
        self.refresh_auth_status()
        ttk.Label(f, text="单人存档保存在本机；开启作弊即为 OP4 且仅限一人游玩", style="Sub.TLabel").pack(pady=(18, 0))
        ttk.Label(f, text="窗口可最大化，按 F11 全屏（Esc 退出全屏）", style="Sub.TLabel").pack(pady=(6, 0))

    def refresh_auth_status(self):
        servers = load_auth()["servers"]
        if not servers:
            self.auth_status.config(text="未保存服务器登录（可跳过，不影响游玩）")
        else:
            items = [f"{v.get('account', '?')} @ {k}" for k, v in servers.items()]
            self.auth_status.config(text="已保存登录：" + "；".join(items) + "\n（按服务器分开保存，不会互相串号）")

    def open_login_dialog(self):
        LoginDialog(self.root)
        self.refresh_auth_status()

    def clear_saved_login(self):
        if not load_auth()["servers"]:
            messagebox.showinfo("提示", "当前没有已保存的登录凭据")
            return
        if messagebox.askyesno("清除登录", "确定清除本机已保存的所有服务器登录凭据吗？"):
            clear_auth()
            self.refresh_auth_status()

    # ---------------- 单人游戏 ----------------
    def build_single(self):
        f = self.single
        head = tk.Frame(f)
        head.pack(fill="x")
        ttk.Button(head, text="← 返回", command=lambda: self.show("main")).pack(side="left")
        ttk.Label(head, text="单人游戏 · 本地存档", style="Title.TLabel").pack(side="left", padx=14)

        body = tk.Frame(f)
        body.pack(fill="both", expand=True, pady=14)
        ttk.Label(body, text="选择存档或创建新存档：").pack(anchor="w", pady=(0, 6))
        row = tk.Frame(body)
        row.pack(fill="both", expand=True)
        self.save_list = tk.Listbox(row, font=("Microsoft YaHei", 11), activestyle="none")
        self.save_list.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(row, orient="vertical", command=self.save_list.yview)
        sb.pack(side="right", fill="y")
        self.save_list.config(yscrollcommand=sb.set)
        self.save_list.bind("<Double-1>", lambda _e: self.start_single())

        ops = tk.Frame(body)
        ops.pack(fill="x", pady=10)
        ttk.Button(ops, text="创建新存档", command=self.new_save_dialog).pack(side="left", padx=(0, 8))
        ttk.Button(ops, text="切换作弊", command=self.toggle_cheats).pack(side="left", padx=(0, 8))
        ttk.Button(ops, text="删除存档", command=self.delete_save).pack(side="left", padx=(0, 8))
        ttk.Button(ops, text="进入存档", command=self.start_single).pack(side="right")

        ttk.Label(f, text="作弊开启时：进入即 OP4 权限（创造、飞行、管理指令全部可用），且仅限单人游玩",
                  style="Sub.TLabel").pack(anchor="w")

    def refresh_saves(self):
        self.save_list.delete(0, "end")
        for name, cheats, created in list_saves():
            flag = "作弊开 · OP4" if cheats else "作弊关"
            self.save_list.insert("end", f"{name}   [{flag}]   {created}")

    def selected_save(self):
        sel = self.save_list.curselection()
        if not sel:
            return None
        name = list_saves()[sel[0]][0]
        return name

    def new_save_dialog(self):
        d = tk.Toplevel(self.root)
        d.title("创建新存档")
        center_window(d, 380, 230)
        d.transient(self.root)
        d.grab_set()
        ttk.Label(d, text="存档名称", font=("Microsoft YaHei", 11)).pack(anchor="w", padx=18, pady=(18, 4))
        name_var = tk.StringVar()
        e = ttk.Entry(d, textvariable=name_var, font=("Microsoft YaHei", 11))
        e.pack(fill="x", padx=18)
        e.focus_set()
        cheat_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(d, text="开启作弊（默认 OP4 权限，仅限单人游玩）", variable=cheat_var).pack(anchor="w", padx=18, pady=14)

        def ok():
            try:
                create_save(name_var.get(), cheat_var.get())
                d.destroy()
                self.refresh_saves()
            except ValueError as exc:
                messagebox.showerror("无法创建", str(exc), parent=d)

        ttk.Button(d, text="创建", command=ok).pack(fill="x", padx=18, pady=8)
        e.bind("<Return>", lambda _ev: ok())

    def toggle_cheats(self):
        name = self.selected_save()
        if not name:
            messagebox.showwarning("未选择存档", "请先选择一个存档")
            return
        meta_path = os.path.join(SAVES_DIR, name, "meta.json")
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
        meta["cheats"] = not bool(meta.get("cheats"))
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
        self.refresh_saves()
        messagebox.showinfo("已切换", f"存档「{name}」作弊已{'开启' if meta['cheats'] else '关闭'}，下次进入生效")

    def delete_save(self):
        name = self.selected_save()
        if not name:
            messagebox.showwarning("未选择存档", "请先选择一个存档")
            return
        if not messagebox.askyesno("删除存档", f"确定删除存档「{name}」吗？此操作不可恢复。"):
            return
        shutil.rmtree(os.path.join(SAVES_DIR, name), ignore_errors=True)
        self.refresh_saves()

    def start_single(self):
        name = self.selected_save()
        if not name:
            messagebox.showwarning("未选择存档", "请先选择或创建一个存档")
            return
        meta_path = os.path.join(SAVES_DIR, name, "meta.json")
        with open(meta_path, "r", encoding="utf-8") as f:
            cheats = bool(json.load(f).get("cheats"))
        folder = os.path.join(SAVES_DIR, name)
        port = free_port()
        env = dict(os.environ)
        env.update({
            "SINGLE_PLAYER": "1",
            "SINGLE_CHEATS": "1" if cheats else "0",
            "SINGLE_ACCOUNT": "Player",
            "HOST": "0.0.0.0",
            "PORT": str(port),
            "PUBLIC_DIR": resource_path("public"),
            "ACCOUNTS_FILE": os.path.join(folder, "accounts.json"),
            "CONFIG_FILE": os.path.join(folder, "server_config.json"),
            "SAVE_FILE": os.path.join(folder, "world_save.json"),
        })
        os.environ.update(env)
        try:
            spec = importlib.util.spec_from_file_location("single_server_mod", resource_path("server.py"))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.start_background()
        except Exception as exc:
            messagebox.showerror("启动失败", f"无法启动单人世界：{exc}")
            return
        self.server_mod = mod
        self.single_name = name
        self.single_port = port
        self.single_url = f"http://127.0.0.1:{port}"
        lan = mod.get_lan_ips()
        self.single_lan = f"http://{lan[0]}:{port}" if lan else "未检测到局域网 IP"
        self.running_title.config(text=f"单人世界运行中：{name}" + ("（作弊开 · OP4）" if cheats else ""))
        self.running_addr.config(text=f"本机：{self.single_url}\n局域网（手机可连，同时仅限一人）：{self.single_lan}")
        self.show("running")
        open_game_window(self.single_url, use_saved_auth=False)

    def stop_single(self):
        if self.server_mod:
            try:
                self.server_mod.stop_background()
            except Exception:
                pass
            self.server_mod = None
        self.single_name = None
        self.show("single")

    # ---------------- 运行中页面 ----------------
    def build_running(self):
        f = self.running
        self.running_title = ttk.Label(f, text="单人世界运行中", style="Title.TLabel")
        self.running_title.pack(anchor="w", pady=(40, 8))
        self.running_addr = ttk.Label(f, text="", font=("Microsoft YaHei", 11), justify="left")
        self.running_addr.pack(anchor="w", pady=(0, 26))
        ttk.Button(f, text="重新打开游戏窗口", command=lambda: open_game_window(self.single_url)).pack(fill="x", pady=6)
        ttk.Button(f, text="停止世界并保存存档（返回单人列表）", command=self.stop_single).pack(fill="x", pady=6)
        ttk.Label(f, text="关闭本客户端窗口也会自动保存并停止单人世界", style="Sub.TLabel").pack(anchor="w", pady=(20, 0))

    # ---------------- 多人游戏 ----------------
    def build_multi(self):
        f = self.multi
        head = tk.Frame(f)
        head.pack(fill="x")
        ttk.Button(head, text="← 返回", command=lambda: self.show("main")).pack(side="left")
        ttk.Label(head, text="多人游戏 · 服务器列表", style="Title.TLabel").pack(side="left", padx=14)

        body = tk.Frame(f)
        body.pack(fill="both", expand=True, pady=14)
        cols = ("name", "url")
        self.srv_tree = ttk.Treeview(body, columns=cols, show="headings", selectmode="browse")
        self.srv_tree.heading("name", text="服务器名称（仅对你有效）")
        self.srv_tree.heading("url", text="服务器链接")
        self.srv_tree.column("name", width=220)
        self.srv_tree.column("url", width=460)
        self.srv_tree.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(body, orient="vertical", command=self.srv_tree.yview)
        sb.pack(side="right", fill="y")
        self.srv_tree.config(yscrollcommand=sb.set)
        self.srv_tree.bind("<Double-1>", lambda _e: self.connect_selected())

        ops = tk.Frame(f)
        ops.pack(fill="x", pady=(0, 8))
        ttk.Button(ops, text="添加服务器", command=self.add_server_dialog).pack(side="left", padx=(0, 8))
        ttk.Button(ops, text="编辑", command=self.edit_server_dialog).pack(side="left", padx=(0, 8))
        ttk.Button(ops, text="删除", command=self.delete_server).pack(side="left", padx=(0, 8))
        ttk.Button(ops, text="直接连接", command=self.direct_connect_dialog).pack(side="left")
        ttk.Button(ops, text="加入服务器", command=self.connect_selected).pack(side="right")
        ttk.Label(f, text="名称只保存在你的电脑上，不会改变服务器对其他玩家显示的名字；双击列表可直接进入",
                  style="Sub.TLabel").pack(anchor="w")

    def refresh_servers(self):
        for item in self.srv_tree.get_children():
            self.srv_tree.delete(item)
        for row in load_servers():
            self.srv_tree.insert("", "end", values=(row.get("name") or row["url"], row["url"]))

    def selected_server_index(self):
        sel = self.srv_tree.selection()
        if not sel:
            return None
        idx = self.srv_tree.index(sel[0])
        items = load_servers()
        return idx if 0 <= idx < len(items) else None

    def add_server_dialog(self):
        self.server_dialog(None)

    def edit_server_dialog(self):
        idx = self.selected_server_index()
        if idx is None:
            messagebox.showwarning("未选择服务器", "请先选中一个服务器")
            return
        self.server_dialog(load_servers()[idx], idx)

    def server_dialog(self, existing, idx=None):
        d = tk.Toplevel(self.root)
        d.title("添加服务器" if existing is None else "编辑服务器")
        center_window(d, 460, 220)
        d.transient(self.root)
        d.grab_set()
        ttk.Label(d, text="服务器名称（可随意填写，仅对你可见）", font=("Microsoft YaHei", 11)).pack(anchor="w", padx=18, pady=(16, 4))
        name_var = tk.StringVar(value=(existing or {}).get("name", ""))
        ttk.Entry(d, textvariable=name_var, font=("Microsoft YaHei", 11)).pack(fill="x", padx=18)
        ttk.Label(d, text="服务器链接（例如 http://192.168.1.3:7249）", font=("Microsoft YaHei", 11)).pack(anchor="w", padx=18, pady=(12, 4))
        url_var = tk.StringVar(value=(existing or {}).get("url", ""))
        ue = ttk.Entry(d, textvariable=url_var, font=("Microsoft YaHei", 11))
        ue.pack(fill="x", padx=18)
        ue.focus_set()

        def ok():
            url = normalize_url(url_var.get())
            if not url:
                messagebox.showerror("链接无效", "请输入有效的服务器链接（IP:端口 或完整网址）", parent=d)
                return
            name = name_var.get().strip() or url
            items = load_servers()
            rec = {"name": name, "url": url}
            if idx is None:
                items.append(rec)
            else:
                items[idx] = rec
            save_servers(items)
            d.destroy()
            self.refresh_servers()

        ttk.Button(d, text="保存", command=ok).pack(fill="x", padx=18, pady=16)
        ue.bind("<Return>", lambda _ev: ok())

    def delete_server(self):
        idx = self.selected_server_index()
        if idx is None:
            messagebox.showwarning("未选择服务器", "请先选中一个服务器")
            return
        items = load_servers()
        if not messagebox.askyesno("删除服务器", f"确定删除「{items[idx].get('name')}」吗？"):
            return
        items.pop(idx)
        save_servers(items)
        self.refresh_servers()

    def direct_connect_dialog(self):
        d = tk.Toplevel(self.root)
        d.title("直接连接")
        center_window(d, 440, 160)
        d.transient(self.root)
        d.grab_set()
        ttk.Label(d, text="输入服务器链接（不会保存）", font=("Microsoft YaHei", 11)).pack(anchor="w", padx=18, pady=(18, 4))
        var = tk.StringVar()
        e = ttk.Entry(d, textvariable=var, font=("Microsoft YaHei", 11))
        e.pack(fill="x", padx=18)
        e.focus_set()

        def ok():
            url = normalize_url(var.get())
            if not url:
                messagebox.showerror("链接无效", "请输入有效的服务器链接", parent=d)
                return
            d.destroy()
            open_game_window(url)

        ttk.Button(d, text="连接", command=ok).pack(fill="x", padx=18, pady=16)
        e.bind("<Return>", lambda _ev: ok())

    def connect_selected(self):
        idx = self.selected_server_index()
        if idx is None:
            messagebox.showwarning("未选择服务器", "请先选中一个服务器，或使用「直接连接」")
            return
        open_game_window(load_servers()[idx]["url"])

    def on_close(self):
        if self.server_mod:
            try:
                self.server_mod.stop_background()
            except Exception:
                pass
        self.root.destroy()


class LoginDialog:
    """进入 EXE 时的可选登录校验：按服务器链接分别保存凭据，可跳过"""

    def __init__(self, parent):
        self.parent = parent
        self.d = tk.Toplevel(parent)
        self.d.title("登录校验（可选）")
        center_window(self.d, 480, 390)
        self.d.resizable(False, False)
        self.d.transient(parent)
        self.d.grab_set()
        self.d.lift()
        self.d.focus_force()
        self.d.protocol("WM_DELETE_WINDOW", self.skip)

        saved_servers = load_servers()
        default_url = saved_servers[0]["url"] if saved_servers else "http://localhost:7249"
        saved = auth_for(default_url)

        ttk.Label(self.d, text="登录服务器账号（可选）", font=("Microsoft YaHei", 14, "bold")).pack(anchor="w", padx=20, pady=(18, 4))
        ttk.Label(self.d, text="输入某个服务器中的游戏号与密码进行校验；凭据按服务器分开保存，不会互相串号。",
                  font=("Microsoft YaHei", 9), foreground="#666", justify="left").pack(anchor="w", padx=20)

        form = tk.Frame(self.d, padx=20, pady=12)
        form.pack(fill="x")
        ttk.Label(form, text="服务器链接", font=("Microsoft YaHei", 10)).pack(anchor="w", pady=(0, 3))
        self.url_var = tk.StringVar(value=default_url)
        ttk.Entry(form, textvariable=self.url_var, font=("Microsoft YaHei", 11)).pack(fill="x")

        ttk.Label(form, text="游戏号", font=("Microsoft YaHei", 10)).pack(anchor="w", pady=(10, 3))
        self.account_var = tk.StringVar(value=saved.get("account", ""))
        ttk.Entry(form, textvariable=self.account_var, font=("Microsoft YaHei", 11)).pack(fill="x")

        ttk.Label(form, text="密码", font=("Microsoft YaHei", 10)).pack(anchor="w", pady=(10, 3))
        self.password_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.password_var, show="*", font=("Microsoft YaHei", 11)).pack(fill="x")
        self.password_var.set("")

        self.status = ttk.Label(self.d, text="", font=("Microsoft YaHei", 9), foreground="#c0392b", justify="left")
        self.status.pack(anchor="w", padx=20)
        if saved:
            self.status.config(text=f"已保存 {saved.get('account')} 的登录凭据；留空密码可直接沿用，或输入密码重新验证",
                               foreground="#2c7a4b")

        ops = tk.Frame(self.d, padx=20, pady=12)
        ops.pack(fill="x")
        self.login_btn = ttk.Button(ops, text="登录并保存", command=self.do_login)
        self.login_btn.pack(side="left", padx=(0, 8))
        self.skip_btn = ttk.Button(ops, text="不登录，直接进入", command=self.skip)
        self.skip_btn.pack(side="left")

        ttk.Label(self.d, text="仅保存服务器签发的会话凭据到本地 JSON，不保存明文密码；随时可在主菜单清除。",
                  font=("Microsoft YaHei", 9), foreground="#888", justify="left").pack(anchor="w", padx=20, pady=(4, 0))
        self.account_entry = None
        self.d.bind("<Return>", lambda _e: self.do_login())

    def set_busy(self, busy):
        state = "disabled" if busy else "normal"
        self.login_btn.config(state=state)
        self.skip_btn.config(state=state)

    def do_login(self):
        url = self.url_var.get().strip()
        account = self.account_var.get().strip()
        password = self.password_var.get()
        self.status.config(text="正在校验...", foreground="#666")
        self.set_busy(True)

        def work():
            try:
                res, err = verify_login(url, account, password)
            except urllib.error.HTTPError as exc:
                res, err = None, f"服务器返回错误 {exc.code}（链接可能不是本游戏服务器）"
            except Exception:
                res, err = None, f"无法连接服务器 {url}，请确认服务已启动且链接正确"
            self.d.after(0, finish, res, err)

        def finish(res, err):
            self.set_busy(False)
            if err:
                self.status.config(text=err, foreground="#c0392b")
                return
            key = normalize_url(url)
            data = load_auth()
            data["servers"][key] = {
                "account": res["name"],
                "token": res["token"],
                "nickname": res.get("nickname") or res["name"],
                "level": res.get("level", 1),
                "saved_at": time.strftime("%Y-%m-%d %H:%M"),
            }
            save_auth(data)
            self.d.destroy()

        threading.Thread(target=work, daemon=True).start()

    def skip(self):
        self.d.destroy()


def window_test():
    """窗口自检：验证启动居中、中等尺寸、可最大化与 F11 全屏切换"""
    enable_dpi_awareness()
    root = tk.Tk()
    root.withdraw()
    sw, sh = screen_size()
    w, h = 700, 480
    geo = centered_geometry(w, h)
    expect = f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 2)}"
    assert geo == expect, (geo, expect)
    root.geometry(geo)
    root.minsize(560, 400)
    root.resizable(True, True)
    assert tuple(root.resizable()) == (1, 1), root.resizable()
    assert not root.attributes("-fullscreen")
    root.update_idletasks()
    root.deiconify()
    root.update()
    assert root.geometry().startswith(f"{w}x{h}+"), root.geometry()
    root.attributes("-fullscreen", True)
    root.update()
    assert root.attributes("-fullscreen")
    root.attributes("-fullscreen", False)
    root.update()
    assert not root.attributes("-fullscreen")
    # 真实启动流程：主窗口可见后再弹模态登录框，两者都必须已映射可见
    app = App(root)
    dlg = LoginDialog(root)
    root.update()
    assert root.winfo_ismapped() == 1 and root.winfo_viewable() == 1, "主窗口未映射"
    assert dlg.d.winfo_ismapped() == 1 and dlg.d.winfo_viewable() == 1, "登录弹窗未映射"
    login_geo = dlg.d.geometry()
    assert login_geo.startswith("480x390+"), login_geo
    dlg.skip()
    root.destroy()
    print(json.dumps({"ok": True, "window": expect, "screen": f"{sw}x{sh}",
                      "login_dialog": login_geo,
                      "game_window": "max 1080x680 centered", "f11": True}, ensure_ascii=False))
    return 0


def selftest():
    """打包自检：不打开界面，直接验证内嵌单人服务端能否在冻结环境中启动"""
    import traceback
    import urllib.request
    import tempfile

    result = {"ok": False}
    mod = None
    tmp = None
    try:
        ensure_dirs()
        tmp = tempfile.mkdtemp(prefix="tiny7249_selftest_")
        port = free_port()
        env = dict(os.environ)
        env.update({
            "SINGLE_PLAYER": "1",
            "SINGLE_CHEATS": "1",
            "SINGLE_ACCOUNT": "Player",
            "HOST": "127.0.0.1",
            "PORT": str(port),
            "PUBLIC_DIR": resource_path("public"),
            "ACCOUNTS_FILE": os.path.join(tmp, "accounts.json"),
            "CONFIG_FILE": os.path.join(tmp, "server_config.json"),
            "SAVE_FILE": os.path.join(tmp, "world_save.json"),
        })
        os.environ.update(env)
        spec = importlib.util.spec_from_file_location("single_server_mod", resource_path("server.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.start_background()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/single", timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        result["ok"] = bool(data.get("ok"))
        result["level"] = data.get("level")
    except Exception as exc:
        result["error"] = repr(exc)
        result["traceback"] = traceback.format_exc()
    finally:
        if mod:
            try:
                mod.stop_background()
            except Exception:
                pass
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    out = os.path.join(tempfile.gettempdir(), "tiny7249_selftest.txt")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    return 0 if result["ok"] else 1


def main():
    if "--selftest" in sys.argv:
        code = selftest()
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)  # 内嵌服务的非 daemon 线程可能仍存活，强制退出避免残留进程
    if "--window-test" in sys.argv:
        raise SystemExit(window_test())
    enable_dpi_awareness()
    ensure_dirs()
    root = tk.Tk()
    # 先让主窗口正常映射并居中，再弹出模态登录框；
    # 若先 withdraw 隐藏主窗口，Windows 上 transient 登录弹窗会不被映射而“看不见”。
    app = App(root)
    dlg = LoginDialog(root)
    root.wait_window(dlg.d)
    app.refresh_auth_status()
    root.mainloop()


if __name__ == "__main__":
    main()
