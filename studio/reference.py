"""Local visual estimates for a reference edit. No audio, text extraction, or upload."""
from __future__ import annotations

import json
import math
import stat
import subprocess
from pathlib import Path

import numpy as np

from . import source


MAX_BYTES = 256 * 1024**2
MAX_SECONDS = 180
_MAX_PIXELS = 4096 * 2160
_CODECS = ("h264","hevc","mpeg4","vp8","vp9","av1")
_W, _H, _FPS = 160, 256, 5
_LUMA = _W * _H
_BYTES = _LUMA * 3 // 2   # YUV 4:2:0, at most 53 MiB even for a 3-minute reference
_BAD_FILE = "Choose a playable local MP4, MOV or WebM reference video."


def _input(path):
    # Force a single container demuxer. Never autodetect playlists or numbered
    # image sequences, and never follow links embedded in a QuickTime movie.
    if str(path).startswith(("//", "\\\\")) or ":" in path.name or path.is_symlink():
        raise ValueError(_BAD_FILE)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_size < 12:
        raise ValueError(_BAD_FILE)
    if info.st_size > MAX_BYTES:
        raise ValueError("Reference videos must be 256 MiB or smaller.")
    with path.open("rb") as handle:
        signature = handle.read(12)
    if signature[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free"):
        demuxer = ["-f", "mov", "-enable_drefs", "0", "-use_absolute_path", "0"]
    elif signature[:4] == b"\x1aE\xdf\xa3":
        demuxer = ["-f", "matroska"]
    else:
        raise ValueError(_BAD_FILE)
    return ["-v", "quiet", "-protocol_whitelist", "file,pipe", "-threads", "2",
            "-max_alloc", str(64*1024**2), "-max_pixels", str(_MAX_PIXELS), "-max_streams", "12",
            "-probesize", "4194304", "-analyzeduration", "3000000", *demuxer,
            "-i", str(path.resolve())]


def _inspect(args):
    p = source.command([source.TOOLS / "ffprobe.exe", "-select_streams", "V:0",
                        "-show_entries", "stream=codec_name,width,height,duration,nb_frames:"
                        "stream_side_data=rotation:format=duration", "-of", "json", *args],
                       timeout=8)
    if p.returncode:
        raise ValueError(_BAD_FILE)
    try:
        data = json.loads(p.stdout)
        stream = data["streams"][0]
        seconds = float(stream.get("duration") or data["format"]["duration"])
        w, h = int(stream["width"]), int(stream["height"])
        frames = int(stream.get("nb_frames") or 0)
        rotation = next((int(s["rotation"]) for s in stream.get("side_data_list", [])
                         if "rotation" in s), 0)
    except (TypeError, ValueError, KeyError, IndexError, OverflowError) as exc:
        raise ValueError(_BAD_FILE) from exc
    if not .5 <= seconds <= MAX_SECONDS:
        raise ValueError("Use a reference between 0.5 seconds and 3 minutes long.")
    if (stream.get("codec_name") not in _CODECS or
            min(w, h) < 32 or max(w, h) > 4096 or w*h > _MAX_PIXELS or
            frames > 120*MAX_SECONDS):
        raise ValueError("Choose a short reference with a supported video track up to 4K.")
    if rotation % 180:
        w, h = h, w
    return seconds, "portrait" if h > w else "landscape" if w > h else "square"


def _frames(args, seconds):
    # Fixed-rate and fixed-size output with an independent frame cap. Discard
    # unrelated tracks on both input and output, even if the file has sound.
    limit = math.ceil(seconds * _FPS) + 1
    p = source.command([source.FF, "-nostdin", "-xerror", "-filter_threads", "1",
                        "-codec_whitelist", ",".join((*_CODECS,"libaom-av1")),
                        "-an", "-sn", "-dn", *args, "-map", "0:V:0", "-an", "-sn", "-dn",
                        "-vf", f"fps={_FPS},scale={_W}:{_H}:flags=bilinear,format=yuv420p",
                        "-frames:v", str(limit), "-f", "rawvideo", "-"], timeout=40)
    n, extra = divmod(len(p.stdout), _BYTES)
    if p.returncode or extra or n < 2 or abs(n - seconds*_FPS) > 1.5:
        raise ValueError(_BAD_FILE)
    return np.frombuffer(p.stdout, np.uint8).reshape(n, _BYTES)


def _shots(frames, seconds):
    """Find isolated strong changes, suppressing gradual motion and single flashes."""
    n = len(frames)
    # Average 8x8 blocks so individual words and compression noise contribute
    # little. Include chroma so equally bright, different colours still cut.
    y = frames[:, :_LUMA].reshape(n, 32, 8, 20, 8).mean((2,4),dtype=np.float32)
    uv = frames[:, _LUMA:].reshape(n, 2, 32, 4, 20, 4).mean((3,5),dtype=np.float32)
    blocks = np.concatenate((y[:,None], .55*uv), axis=1)[:, :, 2:28]

    def difference(a,b):
        return np.abs(a-b).sum(axis=1).mean(axis=(1,2))

    scores = difference(blocks[:-1], blocks[1:])
    # During a one-sample flash both jumps have similar magnitude and the
    # view on either side is unchanged. Exclude both jumps from the count.
    flash = difference(blocks[:-2],blocks[2:]) < .4 * np.minimum(scores[:-1],scores[1:])
    scores[np.r_[flash,False] | np.r_[False,flash]] = 0
    times = []
    for i in np.flatnonzero(scores >= 12):
        t = (i+1) / _FPS
        window = scores[max(0,i-4):i+5]
        if t < .4 or seconds-t < .35 or scores[i] < 2.1*np.quantile(window,.35):
            continue
        if not times or i - times[-1] >= 2:
            times.append(i)
        elif scores[i] > scores[times[-1]]:
            times[-1] = i
    spans = np.diff([0., *((i+1)/_FPS for i in times), seconds])
    return len(times), round(float(np.median(spans)), 2)


def _caption_position(frames):
    """Estimate the repeated band of high-contrast glyphs, without recognizing words."""
    votes = np.zeros(_H, dtype=np.int32)
    changes = np.zeros_like(votes)
    previous = None
    for frame in frames:
        y = frame[:_LUMA].reshape(_H,_W)[:, 10:-10]
        # Repeated alternating strokes over several scan lines distinguish a
        # caption from a single bright object or an isolated straight edge.
        ink = y > 161
        difference = ink ^ previous if previous is not None else np.zeros_like(ink)
        previous = ink
        edges = np.count_nonzero(ink[:,1:] != ink[:,:-1],axis=1)
        width = ink.sum(axis=1)
        rows = np.flatnonzero((edges >= 14) & (width >= 10) & (width <= 113))
        if len(rows) < 3:
            continue
        occupied = np.zeros(_H, dtype=bool)
        changed = np.zeros_like(occupied)
        for line in np.split(rows,np.flatnonzero(np.diff(rows)>2)+1):
            if len(line) < 3 or line[-1]-line[0] > 20:
                continue
            center = (line[0]+line[-1])//2
            if .07*_H < center < .93*_H:
                occupied[center-13:center+14] = True
                if difference[line].mean() > .08:
                    changed[center-13:center+14] = True
        votes += occupied
        changes += changed
    # Prefer changing words over a fixed channel name or persistent headline.
    repeated = votes >= max(3,.2*len(frames))
    if not repeated.any():
        return "unknown", 0.
    scores = np.where(repeated, votes + np.minimum(votes,changes*5), 0)
    locations = np.flatnonzero(scores == scores.max())
    best = locations[len(locations)//2]
    center = float(best) / _H
    band = "upper" if center < .36 else "middle" if center < .62 else "lower"
    return band, round(int(votes[best]) / len(frames), 2)


def analyze(path: Path) -> dict:
    """Measure a local video. Only JSON-safe summary values leave the analyzer."""
    try:
        args = _input(Path(path))
        duration, orientation = _inspect(args)
        frames = _frames(args,duration)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Reference analysis timed out. Try a shorter or smaller video.") from exc
    except OSError as exc:
        raise ValueError(_BAD_FILE) from exc
    cuts, shot = _shots(frames,duration)
    band, coverage = _caption_position(frames)
    pace = "relaxed" if not cuts or shot > 4.5 else "fast" if shot <= 2 else "balanced"
    return dict(duration=round(duration,3),cuts=cuts,median_shot=shot,pace=pace,
                caption_band=band,caption_coverage=coverage,orientation=orientation)
