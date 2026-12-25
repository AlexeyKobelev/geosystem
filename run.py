"""Запуск трёх независимых процессов локально. Остановка по Ctrl+C."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parent


def wait_ready(proc, url, seconds=120):
    client = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"Процесс завершился до готовности {url}")
        try:
            with client.open(url, timeout=2) as res:
                if res.status == 200:
                    return
        except (URLError, TimeoutError):
            pass
        time.sleep(0.25)
    raise RuntimeError(f"Время ожидания истекло {url}")


def stop(processes):
    for proc in reversed(processes):
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def start(processes):
    api = int(os.getenv("API_PORT", "8080"))
    collector = int(os.getenv("COLLECTOR_PORT", "8002"))
    ml = int(os.getenv("MODEL_PORT", "8001"))
    env = {
        "SYNC_MINUTES": "60",
        **os.environ,
        "COLLECTOR_URL": f"http://127.0.0.1:{collector}",
        "WORKER_URL": f"http://127.0.0.1:{ml}",
        "LOKY_MAX_CPU_COUNT": "2",
        "OMP_NUM_THREADS": "2",
        "OPENBLAS_NUM_THREADS": "1",
    }
    for module, port, check in [
        ("worker", ml, "/ready"),
        ("collector", collector, "/ready"),
        ("api", api, "/health/ready"),
    ]:
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                f"server.{module}:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=ROOT,
            env=env,
        )
        processes.append(proc)
        wait_ready(proc, f"http://127.0.0.1:{port}{check}")
    print(f"GeoSystem готов. Откройте http://127.0.0.1:{api}/", flush=True)


if __name__ == "__main__":
    children = []

    def interrupt(*args):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    try:
        start(children)
        while all(p.poll() is None for p in children):
            time.sleep(1)
        raise SystemExit("Один из процессов остановлен")
    except KeyboardInterrupt:
        pass
    finally:
        stop(children)
