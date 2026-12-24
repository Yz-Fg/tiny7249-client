#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重新打包 Windows 客户端 exe（含 server.py 动态加载所需的全部标准库隐藏导入）"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# server.py 由 launcher.py 在运行时通过 importlib 动态加载，
# PyInstaller 静态分析看不到它的依赖，必须显式声明隐藏导入。
HIDDEN = [
    "base64", "ctypes", "hashlib", "_hashlib", "hmac", "json", "math", "os",
    "random", "re", "secrets", "shutil", "socket", "socketserver",
    "struct", "sys", "threading", "time", "uuid", "datetime",
    "urllib.parse", "urllib.request", "http.client", "mimetypes",
]

cmd = [
    sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
    "--onefile", "--windowed", "--name", "Tiny7249",
    "--distpath", os.path.join(HERE, "build", "dist"),
    "--workpath", os.path.join(HERE, "build", "work"),
    "--specpath", os.path.join(HERE, "build"),
    "--add-data", os.path.join(HERE, "server.py") + ";.",
    "--add-data", os.path.join(HERE, "public") + ";public",
    "--icon", os.path.join(HERE, "build", "icon.ico"),
]
for mod in HIDDEN:
    cmd += ["--hidden-import", mod]
cmd.append(os.path.join(HERE, "launcher.py"))

print("Running:", " ".join(cmd), flush=True)
raise SystemExit(subprocess.call(cmd, cwd=HERE))
