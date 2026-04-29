#!/usr/bin/env python3
"""一键启动脚本：同时启动后端和前端开发服务器"""

import subprocess
import sys
import os
import signal


def main():
    backend_dir = os.path.join(os.path.dirname(__file__), "backend")
    frontend_dir = os.path.join(os.path.dirname(__file__), "frontend")

    # 启动后端
    backend_cmd = [sys.executable, "-m", "uvicorn", "main:app", "--reload", "--port", "8000"]
    backend_proc = subprocess.Popen(
        backend_cmd,
        cwd=backend_dir,
        creationflags=subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0,
    )

    # 启动前端
    frontend_cmd = ["npm", "run", "dev"]
    frontend_proc = subprocess.Popen(
        frontend_cmd,
        cwd=frontend_dir,
        shell=True if sys.platform == "win32" else False,
        creationflags=subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0,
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
