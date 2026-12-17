import asyncio

_epoch = 0
_requests = set()


def epoch():
    return _epoch


def invalidate():
    global _epoch
    _epoch += 1
    for task in tuple(_requests):
        if not task.done() and not task.get_loop().is_closed():
            task.get_loop().call_soon_threadsafe(task.cancel)


async def send(post, *args, **kwargs):
    task = asyncio.create_task(post(*args, **kwargs))
    _requests.add(task)
    try:
        return await task
    finally:
        _requests.discard(task)
