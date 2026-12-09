import asyncio


async def run_until_shutdown(work, shutdown: asyncio.Event, *, stop=None) -> None:
    if shutdown.is_set():
        work.close()
        return

    async with asyncio.TaskGroup() as tasks:
        worker = tasks.create_task(work)
        request = tasks.create_task(shutdown.wait())
        await asyncio.wait((worker, request), return_when=asyncio.FIRST_COMPLETED)

        if not worker.done():
            if stop is None:
                worker.cancel()
            else:
                await stop()
        request.cancel()
