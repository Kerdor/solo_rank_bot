import asyncio
from types import SimpleNamespace

from dungeon.recovery import _idle_sleep


def test_idle_sleep_releases_activity_lock_for_trade_and_waits_for_it_to_finish():
    async def scenario():
        lock = asyncio.Lock()
        await lock.acquire()
        chat = SimpleNamespace(activity_lock=lock)
        trade_started = asyncio.Event()
        trade_finished = asyncio.Event()

        async def recovery_wait():
            await _idle_sleep(chat, 0.02)
            assert trade_finished.is_set()
            assert lock.locked()
            lock.release()

        async def trade():
            await asyncio.sleep(0)
            await lock.acquire()
            trade_started.set()
            await asyncio.sleep(0.02)
            trade_finished.set()
            lock.release()

        recovery = asyncio.create_task(recovery_wait())
        transfer = asyncio.create_task(trade())
        await asyncio.wait_for(trade_started.wait(), 1)
        await asyncio.gather(recovery, transfer)

    asyncio.run(scenario())
