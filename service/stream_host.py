"""Windows launcher and cross-platform entry point. Keep both local services in one terminal."""

import os
from pathlib import Path
import subprocess
import sys

import uvicorn


def main():
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    os.environ.setdefault("MLFLOW_ENABLE_TELEMETRY", "false")
    os.environ.setdefault("MLFLOW_ENABLE_ASYNC_LOGGING", "false")
    from stream_api import app
    from history_model import ARCHIVE

    directory = (
        Path.home()
        / ".reelshift"
        / "stream"
        / ("movielens" if ARCHIVE.is_file() else "fiction")
    )
    directory.mkdir(parents=True, exist_ok=True)
    uri = "sqlite:///" + (directory / "registry.db").as_posix()
    # Start after MLflow has created its tracking tables to avoid racing migrations.
    original = app.router.lifespan_context
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def with_ui(app):
        async with original(app):
            ui = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "mlflow",
                    "server",
                    "--backend-store-uri",
                    uri,
                    "--no-serve-artifacts",
                    "--workers",
                    "1",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "5084",
                ],
                cwd=directory,
            )
            try:
                yield
            finally:
                if ui.poll() is None:
                    ui.terminate()
                    try:
                        ui.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        ui.kill()
                        ui.wait()

    app.router.lifespan_context = with_ui
    uvicorn.run(app, host="127.0.0.1", port=8804, workers=1, access_log=False)


if __name__ == "__main__":
    main()
