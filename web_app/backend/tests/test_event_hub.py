import asyncio
import unittest

from app.services.events import EventHub


class EventHubTests(unittest.IsolatedAsyncioTestCase):
    async def test_subscriber_receives_events_in_order(self):
        hub = EventHub()
        stream = hub.subscribe()
        first = asyncio.ensure_future(stream.__anext__())
        await asyncio.sleep(0)
        await hub.publish_async({'type': 'a'})
        await hub.publish_async({'type': 'b'})
        self.assertEqual((await first)['type'], 'a')
        self.assertEqual((await stream.__anext__())['type'], 'b')
        await stream.aclose()

    async def test_overflowing_subscriber_stream_ends(self):
        hub = EventHub()
        stream = hub.subscribe()
        first = asyncio.ensure_future(stream.__anext__())
        await asyncio.sleep(0)
        await hub.publish_async({'type': 'first'})
        self.assertEqual((await first)['type'], 'first')
        # The client stops reading until the queue overflows.
        for index in range(301):
            await hub.publish_async({'type': 'backlog', 'index': index})
        with self.assertRaises(StopAsyncIteration):
            await asyncio.wait_for(stream.__anext__(), timeout=1)
        self.assertEqual(hub._subscribers, {})

    async def test_other_subscribers_keep_streaming(self):
        hub = EventHub()
        slow, fast = hub.subscribe(), hub.subscribe()
        slow_first = asyncio.ensure_future(slow.__anext__())
        fast_first = asyncio.ensure_future(fast.__anext__())
        await asyncio.sleep(0)
        await hub.publish_async({'type': 'start'})
        await slow_first, await fast_first
        for index in range(301):
            await hub.publish_async({'type': 'backlog', 'index': index})
            self.assertEqual((await fast.__anext__())['index'], index)
        with self.assertRaises(StopAsyncIteration):
            await asyncio.wait_for(slow.__anext__(), timeout=1)
        await hub.publish_async({'type': 'after'})
        self.assertEqual((await fast.__anext__())['type'], 'after')
        await fast.aclose()

    async def test_keepalive_yields_none_when_idle(self):
        hub = EventHub()
        stream = hub.subscribe(keepalive=0.05)
        self.assertIsNone(await asyncio.wait_for(stream.__anext__(), timeout=1))
        await hub.publish_async({'type': 'a'})
        self.assertEqual((await stream.__anext__())['type'], 'a')
        await stream.aclose()

    async def test_cancelled_reader_unsubscribes(self):
        # A browser that closes the tab cancels the response task mid-wait.
        hub = EventHub()

        async def read():
            async for _event in hub.subscribe(keepalive=10):
                pass

        reader = asyncio.ensure_future(read())
        await asyncio.sleep(0.05)
        self.assertEqual(len(hub._subscribers), 1)
        reader.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await reader
        self.assertEqual(hub._subscribers, {})


if __name__ == '__main__':
    unittest.main()
