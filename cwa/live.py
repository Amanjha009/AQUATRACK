import queue
import threading
from datetime import datetime, timezone

MAX_SSE_TOTAL = 50
MAX_SSE_PER_IP = 3

_LOCK = threading.Lock()
_SUBSCRIBERS = {}  # queue -> client_ip
_IP_COUNTS = {}


def _now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def subscribe(client_ip="local"):
    with _LOCK:
        if len(_SUBSCRIBERS) >= MAX_SSE_TOTAL:
            return None
        if _IP_COUNTS.get(client_ip, 0) >= MAX_SSE_PER_IP:
            return None
        q = queue.Queue(maxsize=50)
        _SUBSCRIBERS[q] = client_ip
        _IP_COUNTS[client_ip] = _IP_COUNTS.get(client_ip, 0) + 1
        return q


def unsubscribe(q):
    if q is None:
        return
    with _LOCK:
        ip = _SUBSCRIBERS.pop(q, None)
        if ip is not None:
            cnt = _IP_COUNTS.get(ip, 1) - 1
            if cnt <= 0:
                _IP_COUNTS.pop(ip, None)
            else:
                _IP_COUNTS[ip] = cnt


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
        subs = list(_SUBSCRIBERS.keys())
    for q in subs:
        try:
            q.put_nowait(event)
        except queue.Full:
            unsubscribe(q)
