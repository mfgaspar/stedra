import asyncio

from stedra.engines.base import MessageEvent, NoticeEvent, with_stall_notices


async def _slow():
    yield MessageEvent("a")
    await asyncio.sleep(0.35)
    yield MessageEvent("b")


def test_stall_notice_between_events():
    async def go():
        return [e async for e in with_stall_notices(_slow(), after=0.1)]

    events = asyncio.run(go())
    kinds = [type(e) for e in events]
    assert kinds[0] is MessageEvent and kinds[-1] is MessageEvent
    stalls = [e for e in events if isinstance(e, NoticeEvent)]
    assert stalls and stalls[0].severity == "warning" and "No activity" in stalls[0].label
