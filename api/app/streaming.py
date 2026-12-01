"""Keep long retrieval/verification stages alive without altering SSE events."""
import asyncio
import json
from contextvars import ContextVar
from contextlib import suppress

progress_sink=ContextVar('huiyan_stream_progress',default=None)

async def progress(stage,label):
    sink=progress_sink.get()
    if sink is not None:
        await sink.put(('item','event: progress\ndata: '+json.dumps({'stage':stage,'label':label},ensure_ascii=False)+'\n\n'))

async def heartbeat(stream,interval=10):
    queue=asyncio.Queue(maxsize=1)
    async def produce():
        # All iterations MUST use the same task/context: the model measurement
        # ContextVar token is created before streaming and reset in its finally.
        token=progress_sink.set(queue)
        try:
            async for item in stream:await queue.put(('item',item))
            await queue.put(('done',None))
        except Exception as exc:await queue.put(('error',exc))
        finally:
            try:await stream.aclose()
            finally:progress_sink.reset(token)
    worker=asyncio.create_task(produce())
    try:
        while True:
            try:kind,item=await asyncio.wait_for(queue.get(),timeout=interval)
            except asyncio.TimeoutError:
                yield ': keep-alive\n\n'
                continue
            if kind=='done':return
            if kind=='error':raise item
            yield item
    finally:
        if not worker.done():worker.cancel()
        with suppress(asyncio.CancelledError):await worker
