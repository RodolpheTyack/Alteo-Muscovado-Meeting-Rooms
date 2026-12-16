#!/usr/bin/env python3
"""Fetch a published Outlook calendar (ICS) and write a slimmed, deterministic copy.

Env:  ICS_URL (required, keep it in an Actions secret)   OUT (default Test/calendar.ics)
      HIDE_TITLES=true  -> every booking title becomes "Booked"
      KEEP_DAYS=7       -> drop one-off bookings that ended more than N days ago
Only the fields the room display needs are kept (no attendees, organisers, descriptions, locations).
"""
import os, sys, time, datetime as dt, urllib.request

KEEP = ("UID", "SUMMARY", "DTSTART", "DTEND", "RRULE", "EXDATE", "RECURRENCE-ID", "STATUS", "TRANSP")

def fetch(url):
    last = None
    for i in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "room-display-sync/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:                      # retry transient errors
            last = e; time.sleep(3 * (i + 1))
    sys.exit(f"Fetch failed: {last}")

def unfold(text):
    out = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line[:1] in (" ", "\t") and out: out[-1] += line[1:]
        else: out.append(line)
    return out

def day(value):                                     # first 8 digits of an ICS date/time
    v = value.split(":", 1)[-1].strip()
    try: return dt.datetime.strptime(v[:8], "%Y%m%d").date()
    except ValueError: return None

def main():
    url = os.environ.get("ICS_URL")
    if not url: sys.exit("ICS_URL is not set")
    out_path = os.environ.get("OUT", "Test/calendar.ics")
    hide = os.environ.get("HIDE_TITLES", "").lower() == "true"
    cutoff = dt.date.today() - dt.timedelta(days=int(os.environ.get("KEEP_DAYS", "7")))
    lines = unfold(fetch(url))
    if not any(l.startswith("BEGIN:VCALENDAR") for l in lines):
        sys.exit("Response is not an ICS calendar")
    events, cur = [], None
    for l in lines:
        if l == "BEGIN:VEVENT": cur = []; continue
        if l == "END:VEVENT":
            if cur is not None: events.append(cur)
            cur = None; continue
        if cur is not None and ":" in l:
            name = l.split(":", 1)[0].split(";", 1)[0].upper()
            if name in KEEP: cur.append((name, l))
    kept = []
    for props in events:
        d = {}
        for n, l in props: d.setdefault(n, []).append(l)
        if "DTSTART" not in d: continue
        start = day(d["DTSTART"][0]); end = day(d["DTEND"][0]) if "DTEND" in d else start
        if not start: continue
        rr = d.get("RRULE", [""])[0]
        if rr:
            until = [p.split("=", 1)[1] for p in rr.split(":", 1)[-1].split(";") if p.startswith("UNTIL=")]
            if until and (day(until[0]) or cutoff) < cutoff: continue     # recurrence finished long ago
        elif (end or start) < cutoff: continue                            # one-off, long past
        if hide and "SUMMARY" in d: d["SUMMARY"] = ["SUMMARY:Booked"]
        body = [x for n in KEEP for x in d.get(n, [])]
        kept.append((d["DTSTART"][0], d.get("UID", [""])[0], body))
    kept.sort(key=lambda k: (k[0], k[1]))
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//room-display-sync//EN"]
    for _, _, body in kept: out += ["BEGIN:VEVENT", *body, "END:VEVENT"]
    out.append("END:VCALENDAR")
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f: f.write("\n".join(out) + "\n")
    print(f"Wrote {out_path}: {len(kept)} of {len(events)} events")

if __name__ == "__main__": main()
