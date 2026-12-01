"""Per-request switches and small loop-local caches; never cache generated answers."""
import asyncio
import copy
import time
import weakref
from collections import OrderedDict
from contextvars import ContextVar
from .config import settings

variant=ContextVar('huiyan_performance_variant',default=None)

def enabled(feature):
    if variant.get()=='baseline':return False
    return settings.performance.get(feature,False) is True


class AsyncCache:
    def __init__(self,capacity=256,ttl=300):
        self.capacity=capacity;self.ttl=ttl;self.loops=weakref.WeakKeyDictionary()

    def state(self):
        return self.loops.setdefault(asyncio.get_running_loop(),{'values':OrderedDict(),'pending':{}})

    async def get(self,key,compute,valid=lambda value:True):
        state=self.state();values=state['values'];now=time.monotonic()
        cached=values.get(key)
        if cached and now-cached[0]<self.ttl:
            values.move_to_end(key)
            return copy.deepcopy(cached[1]),'hit'
        values.pop(key,None)
        shared=key in state['pending']
        if not shared:
            async def run():
                try:
                    value=await compute()
                    if valid(value):
                        values[key]=(time.monotonic(),copy.deepcopy(value));values.move_to_end(key)
                        while len(values)>self.capacity:values.popitem(last=False)
                    return value
                finally:state['pending'].pop(key,None)
            task=asyncio.create_task(run())
            # Background completion may outlive a cancelled HTTP caller.
            task.add_done_callback(lambda t:None if t.cancelled() else t.exception())
            state['pending'][key]=task
        value=await asyncio.shield(state['pending'][key])
        return copy.deepcopy(value),'joined' if shared else 'miss'


async def collect(task,budget_ms=350):
    """Only bound extra waiting at generation, not the overlapped operation itself."""
    started=time.monotonic()
    try:
        value=await asyncio.wait_for(asyncio.shield(task),timeout=budget_ms/1000)
        return {**value,'extra_wait_ms':round((time.monotonic()-started)*1000,2),'overlapped':True}
    except asyncio.TimeoutError:
        task.add_done_callback(lambda t:None if t.cancelled() else t.exception())
        return {'status':'background','connected':False,'facts':[],'overlapped':True,
                'extra_wait_ms':round((time.monotonic()-started)*1000,2),'fallback':'confirmed_local_context'}
    except Exception as exc:
        return {'status':'unavailable','connected':False,'facts':[],'overlapped':True,
                'error_code':type(exc).__name__,'extra_wait_ms':round((time.monotonic()-started)*1000,2)}
