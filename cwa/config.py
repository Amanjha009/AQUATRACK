from datetime import datetime, time, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

TIMETABLE_BREAKS = (
    {"name": "Short Break", "start": "10:45", "end": "11:00"},
    {"name": "Lunch Break", "start": "12:00", "end": "12:50"},
)


def _parse_hhmm(hhmm):
    hour, minute = map(int, hhmm.split(":"))
    return time(hour, minute)


def get_current_break_status(now_dt=None):
    current = now_dt.astimezone(IST) if now_dt else datetime.now(IST)
    weekday = current.weekday()  # 0=Mon .. 4=Fri, 5=Sat, 6=Sun

    if weekday < 5:
        now_time = current.time()
        for win in TIMETABLE_BREAKS:
            start_t = _parse_hhmm(win["start"])
            end_t = _parse_hhmm(win["end"])
            if start_t <= now_time < end_t:
                end_dt = current.replace(
                    hour=end_t.hour, minute=end_t.minute, second=0, microsecond=0
                )
                minutes_left = max(1, int((end_dt - current).total_seconds() // 60))
                return {
                    "in_break": True,
                    "name": win["name"],
                    "ends_at": win["end"],
                    "minutes_left": minutes_left,
                    "windows": list(TIMETABLE_BREAKS),
                }

    return {
        "in_break": False,
        "name": None,
        "ends_at": None,
        "minutes_left": None,
        "windows": list(TIMETABLE_BREAKS),
    }
