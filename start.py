#!/usr/bin/env python3
"""一键启动脚本：同时启动后端和前端开发服务器"""

import subprocess
import sys
import os


def check_dependencies():
    """检查后端依赖是否已安装"""
    missing = []
    for module in ["fastapi", "uvicorn", "aiosqlite", "openpyxl", "httpx"]:
        try:
            __import__(module)
        except ImportError:
            missing.append(module)
    if missing:
        print("=" * 50)
        print("错误：缺少以下 Python 依赖包")
        for m in missing:
            print(f"  - {m}")
        print()
        print("请先在项目根目录安装依赖：")
        print("  pip install -r backend/requirements.txt")
        print("=" * 50)
        sys.exit(1)


def main():
    check_dependencies()

    backend_dir = os.path.join(os.path.dirname(__file__), "backend")
    frontend_dir = os.path.join(os.path.dirname(__file__), "frontend")

    # 启动后端
    backend_cmd = [sys.executable, "-m", "uvicorn", "main:app", "--reload", "--port", "8000"]
    backend_proc = subprocess.Popen(
        backend_cmd,
        cwd=backend_dir,
    )

    # 启动前端
    frontend_cmd = ["npm", "run", "dev"]
    frontend_proc = subprocess.Popen(
        frontend_cmd,
        cwd=frontend_dir,
        shell=True if sys.platform == "win32" else False,
    )

    print("=" * 50)
    print("Vocab Recite 已启动")
    print("后端: http://localhost:8000")
    print("前端: http://localhost:5173")
    print("按 Ctrl+C 停止")
    print("=" * 50)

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
