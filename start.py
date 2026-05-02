#!/usr/bin/env python3
"""一键启动脚本：同时启动后端和前端开发服务器"""

import os
import signal
import subprocess
import sys

BACKEND_PORT = 8000
FRONTEND_PORT = 5173


def check_dependencies():
    """检查后端依赖是否已安装"""
    missing = []
    for module in ["fastapi", "uvicorn", "aiosqlite", "openpyxl", "httpx",
                   "bcrypt", "jose", "PIL", "aiosmtplib", "cryptography",
                   "email_validator", "tzdata"]:
        try:
            __import__(module)
        except ImportError:
            missing.append(module)
    if missing:
        print("=" * 60)
        print("错误：缺少以下 Python 依赖包")
        for m in missing:
            print(f"  - {m}")
        print()
        print("请先在项目根目录安装依赖：")
        print("  pip install -r backend/requirements.txt")
        print("=" * 60)
        sys.exit(1)


def print_banner():
    backend_url = f"http://localhost:{BACKEND_PORT}"
    frontend_url = f"http://localhost:{FRONTEND_PORT}"
    bar = "=" * 60

    print()
    print(bar)
    print("  📚  文中背单词 已启动")
    print(bar)
    print(f"  🌐  用户前端     {frontend_url}")
    print(f"  🔧  后端 API     {backend_url}")
    print(f"  📖  API 文档     {backend_url}/docs")
    print()
    print(f"  🛡️   管理员后台   {frontend_url}/admin/login")
    print("       默认账号：admin")
    print("       默认密码：admin123  （首次登录后必须修改）")
    print()
    print("  按 Ctrl+C 停止全部服务")
    print(bar)
    print()


def main():
    check_dependencies()

    base_dir = os.path.dirname(os.path.abspath(__file__))
    backend_dir = os.path.join(base_dir, "backend")
    frontend_dir = os.path.join(base_dir, "frontend")

    backend_cmd = [
        sys.executable, "-m", "uvicorn", "main:app",
        "--reload", "--port", str(BACKEND_PORT),
    ]
    backend_proc = subprocess.Popen(backend_cmd, cwd=backend_dir)

    frontend_cmd = ["npm", "run", "dev"]
    frontend_proc = subprocess.Popen(
        frontend_cmd,
        cwd=frontend_dir,
        shell=(sys.platform == "win32"),
    )

    print_banner()

    try:
        backend_proc.wait()
        frontend_proc.wait()
    except KeyboardInterrupt:
        print("\n正在停止服务...")
        if sys.platform == "win32":
            backend_proc.terminate()
            frontend_proc.terminate()
        else:
            backend_proc.send_signal(signal.SIGTERM)
            frontend_proc.send_signal(signal.SIGTERM)
        backend_proc.wait()
        frontend_proc.wait()
        print("已停止")


if __name__ == "__main__":
    main()
