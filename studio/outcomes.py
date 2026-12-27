"""Offline, user-reported Instagram results at a common 24-hour observation age.

Retention is the percentage of starts still watching at three seconds. The
comparison never uses reference metrics, project creation times or link times.
"""
import time

from . import instagram


_LABELS = {
    "topic": ("relatable", "fitness", "mindset", "source"),
    "layout": ("standard", "reaction", "podcast", "speaker", "fitness"),
}
_UNKNOWN = "unclassified"


def _posts(db):
    """Use publication records only. A missing local thumbnail need not hide a post."""
    from .delivery import shortcode

    rows, seen = {}, set()

    def add(key, title, link, posted=None, media_id="", **labels):
        if not isinstance(key, str) or not key or key in rows:
            return
        if link:
            try:
                identity = ("code", shortcode(link))
            except (TypeError, ValueError):
                return
        elif media_id and str(media_id).isascii() and str(media_id).isdigit():
            # A confirmed Meta upload may still be waiting for its public link.
            identity = ("media", str(media_id))
        else:
            return
        if identity in seen:
            return
        seen.add(identity)
        rows[key] = dict(id=key, title=title, permalink=link, published_at=posted,
                         topic=_UNKNOWN, layout=_UNKNOWN)
        rows[key].update(labels)

    for stem, title, _, code in db.ARCHIVE:
        add(stem, title, f"https://www.instagram.com/{instagram.USERNAME}/reel/{code}/")

    for path in sorted(db.JOBS.glob("*/project.json")):
        project = db.read(path)
        if project.get("kind") not in ("local", "youtube"):
            continue
        for reel in project["reels"]:
            if reel.get("state") != "published":
                continue
            owners = (project, reel, reel.get("approval") or {}, reel.get("delivery") or {})
            if any(owner.get("account", instagram.USERNAME) != instagram.USERNAME for owner in owners):
                continue
            plan, style = reel.get("plan") or {}, project.get("style") or {}
            labels = {}
            for name, options in _LABELS.items():
                labels[name] = next((v for v in (plan.get(name), style.get(name)) if v in options), _UNKNOWN)
            # Prefer the encoded revision. Caption-only edits may have changed the library title.
            if reel.get("render_info"):
                labels.update(render_info=reel["render_info"], revision=reel["render_info"].get("revision",reel.get("rev")))
            # Manual completion timestamps record when the link was pasted.
            meta = reel.get("method") == "meta" and not reel.get("manual")
            posted = reel.get("published_at") if meta else None
            if type(posted) not in (int, float) or not 0 < posted < float("inf"):
                posted = None
            add(reel.get("id"), plan.get("title") or project.get("title") or "Untitled Reel",
                reel.get("permalink") or "", posted, reel.get("media_id") if meta else "", **labels)
    return rows


def _metrics(data):
    if data.get("age_hours") != 24:
        raise ValueError("Enter only results measured at 24 hours after publication.")
    result = {}
    for key in ("views", "shares", "saves"):
        value = data.get(key)
        if key != "views" and value in (None, ""):
            value = None
        elif type(value) is not int or not 0 <= value < 2**53:
            raise ValueError(f"Enter {key} as a nonnegative whole number.")
        result[key] = value
    retention = data.get("retention")
    if retention in (None, ""):
        result["retention"] = None
    elif type(retention) in (int, float) and 0 <= retention <= 100:
        result["retention"] = float(retention)
    else:
        raise ValueError("Enter three-second retention as a percentage from 0 to 100.")
    return result


def _read(db):
    path = db.DATA / "outcomes.json"
    records = db.read(path) if path.is_file() else {}
    if not isinstance(records, dict) or not all(isinstance(v, dict) for v in records.values()):
        raise ValueError("The saved Instagram results could not be read.")
    return records


def _snapshot(posts, records):
    rows = []
    for key, post in posts.items():
        entry = records.get(key, {})
        row = dict(post, metrics=None)
        for name, options in _LABELS.items():
            if entry.get(name) in (*options, _UNKNOWN):
                row[name] = entry[name]
        sample = entry.get("metrics")
        if isinstance(sample, dict) and sample.get("age_hours") == 24:
            row["metrics"] = _metrics(sample)
        rows.append(row)
    rows.sort(key=lambda row: row["published_at"] or 0, reverse=True)
    return {"rows": rows}


def snapshot():
    from . import projects as db
    with db.LOCK:
        return _snapshot(_posts(db), _read(db))


def action(data):
    """Replace one observation or clear it. Labels are independent of the numbers."""
    from . import projects as db
    if not isinstance(data, dict) or data.get("op") not in ("save", "remove"):
        raise ValueError("Choose save or remove for this 24-hour result.")
    with db.LOCK:
        posts = _posts(db)
        key = data.get("id")
        if not isinstance(key, str) or key not in posts:
            raise ValueError(f"Choose a published Reel from @{instagram.USERNAME}.")
        records = _read(db)
        entry = records.get(key, {})
        if data["op"] == "save":
            posted = posts[key]["published_at"]
            if posted is not None and time.time() < posted + 24 * 3600:
                raise ValueError("This Reel has not yet reached 24 hours.")
            entry["metrics"] = dict(_metrics(data), age_hours=24)
            for name, options in _LABELS.items():
                if name in data:
                    if data[name] not in (*options, _UNKNOWN):
                        raise ValueError(f"Choose a supported {name}.")
                    entry[name] = data[name]
        else:
            entry.pop("metrics", None)
        if entry:
            records[key] = entry
        else:
            records.pop(key, None)
        result = _snapshot(posts, records)
        db.write(db.DATA / "outcomes.json", records)
        return result
