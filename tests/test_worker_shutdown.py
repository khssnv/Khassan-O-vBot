import asyncio
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from khassan_o_vbot import __main__ as app
from khassan_o_vbot.shutdown import run_until_shutdown

PROJECT_ROOT = Path(__file__).resolve().parents[1]
WORKERS = ("client", "bot")


@pytest.mark.asyncio
@pytest.mark.parametrize("failed_worker", WORKERS)
async def test_worker_failure_waits_for_other_worker_shutdown(
    monkeypatch, failed_worker
):
    ready = asyncio.Event()
    stopped = []

    async def run_worker(name):
        if name == failed_worker:
            await ready.wait()
            raise RuntimeError(f"{name} failed")
        ready.set()
        try:
            await asyncio.Future()
        finally:
            await asyncio.sleep(0)
            stopped.append(name)

    async def run_client(settings, credentials):
        await run_worker("client")

    async def run_bot(me, credentials, *, shutdown):
        await run_until_shutdown(run_worker("bot"), shutdown)

    monkeypatch.setattr(app.client, "forward_channel_posts", run_client)
    monkeypatch.setattr(app.bot, "serve", run_bot)

    result = await asyncio.wait_for(app.serve(SimpleNamespace(me=1), None, None), 5)

    assert result == 1
    assert stopped == [name for name in WORKERS if name != failed_worker]


async def serve(directory, name):
    (directory / f"{name}.started").touch()
    try:
        await asyncio.Future()
    finally:
        (directory / f"{name}.stopping").touch()
        while not (directory / "release").exists():
            await asyncio.sleep(0.01)
        (directory / f"{name}.stopped").touch()


async def run(directory):
    loop = asyncio.get_running_loop()

    async def run_client(settings, credentials):
        assert asyncio.get_running_loop() is loop
        await serve(directory, "client")

    async def run_bot(me, credentials, *, shutdown):
        assert asyncio.get_running_loop() is loop
        await run_until_shutdown(serve(directory, "bot"), shutdown)

    app.client.forward_channel_posts = run_client
    app.bot.serve = run_bot
    return await app.serve(SimpleNamespace(me=1), None, None)


def wait_for_workers(directory, state, process):
    deadline = time.monotonic() + 10
    while not all((directory / f"{name}.{state}").exists() for name in WORKERS):
        assert process.poll() is None, f"Supervisor exited before workers {state}"
        assert time.monotonic() < deadline, f"Workers did not report {state}"
        time.sleep(0.01)


@pytest.mark.skipif(os.name != "posix", reason="POSIX process group signals")
@pytest.mark.parametrize(
    ("group", "signum"),
    [
        pytest.param(True, signal.SIGINT, id="terminal"),
        pytest.param(False, signal.SIGINT, id="compose"),
        pytest.param(False, signal.SIGTERM, id="sigterm"),
    ],
)
def test_signal_waits_for_both_workers_to_stop(tmp_path, group, signum):
    with subprocess.Popen(
        [sys.executable, __file__, str(tmp_path)],
        env={"PYTHONPATH": str(PROJECT_ROOT), "PYTHONDONTWRITEBYTECODE": "1"},
        start_new_session=True,
        stderr=subprocess.PIPE,
        text=True,
    ) as process:
        try:
            wait_for_workers(tmp_path, "started", process)
            if group:
                os.killpg(process.pid, signum)
            else:
                process.send_signal(signum)
            wait_for_workers(tmp_path, "stopping", process)
            assert process.poll() is None
            (tmp_path / "release").touch()
            _, stderr = process.communicate(timeout=10)
            assert process.returncode == 0, stderr
            assert all((tmp_path / f"{name}.stopped").exists() for name in WORKERS)
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run(Path(sys.argv[1]))))
