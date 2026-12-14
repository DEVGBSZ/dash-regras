"""Inicia o dashboard e permite reiniciá-lo digitando r no terminal."""

import subprocess
import sys
import os
from pathlib import Path


APP_DIR = Path(__file__).resolve().parent


def start():
    env = os.environ.copy()
    env["DASHBOARD_RESTART_CHILD"] = "1"
    return subprocess.Popen([sys.executable, "-u", str(APP_DIR / "app.py")], cwd=APP_DIR, env=env)


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def main():
    process = start()
    print("Dashboard iniciado. Digite r e Enter para reiniciar; q e Enter para sair.", flush=True)
    try:
        while True:
            command = input().strip().lower()
            if command == "r":
                print("Reiniciando dashboard...", flush=True)
                stop(process)
                process = start()
            elif command in {"q", "sair"}:
                break
            elif process.poll() is not None:
                print("O dashboard encerrou. Digite r e Enter para iniciá-lo novamente.", flush=True)
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        stop(process)


if __name__ == "__main__":
    main()
