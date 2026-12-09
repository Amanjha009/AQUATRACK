import queue
import threading
from datetime import datetime, timezone

_LOCK = threading.Lock()
_SUBSCRIBERS = set()


def _now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def subscribe():
    q = queue.Queue(maxsize=50)
    with _LOCK:
        _SUBSCRIBERS.add(q)
    return q


def unsubscribe(q):
    with _LOCK:
        _SUBSCRIBERS.discard(q)


def subscriber_count():
    with _LOCK:
        return len(_SUBSCRIBERS)


def publish_change(water_point_id, at=None):
    event = {
        "type": "changed",
        "water_point_id": water_point_id,
        "at": at or _now_iso(),
    }
    with _LOCK:
        subs = list(_SUBSCRIBERS)
    for q in subs:
        try:
            q.put_nowait(event)
        except queue.Full:
            unsubscribe(q)
