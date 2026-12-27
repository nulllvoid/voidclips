"""Local, opt-in speaker framing. Face geometry is used only during analysis."""
from __future__ import annotations

from bisect import bisect_right
import math
import os
from pathlib import Path
import struct
import subprocess

import av
import numpy as np
from PIL import Image

from . import shots, source


OPTIONS = ('follow_speaker', 'smart_zoom')
_ASPECTS = {'standard': 1080/1920, 'speaker': 1080/910, 'podcast': 1080/1340}
_RATE = 6
# Fixed script only. Send grayscale pixels, never filenames or user text, over stdin.
# The Windows SDK's local detector returns rectangles, not identity information.
_DETECT = r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Media.FaceAnalysis.FaceDetector, Windows.Media.FaceAnalysis, ContentType=WindowsRuntime] > $null
[Windows.Media.FaceAnalysis.DetectedFace, Windows.Media.FaceAnalysis, ContentType=WindowsRuntime] > $null
[Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime] > $null
$ct=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetGenericArguments().Count -eq 1
} | Select-Object -First 1
$open=$ct.MakeGenericMethod([Windows.Media.FaceAnalysis.FaceDetector])
$check=$ct.MakeGenericMethod([System.Collections.Generic.IList[Windows.Media.FaceAnalysis.DetectedFace]])
$detector=$open.Invoke($null,@([Windows.Media.FaceAnalysis.FaceDetector]::CreateAsync())).GetAwaiter().GetResult()
$reader=[System.IO.BinaryReader]::new([Console]::OpenStandardInput())
$w=$reader.ReadInt32()
$h=$reader.ReadInt32()
while (($pixels=$reader.ReadBytes($w*$h)).Length -eq $w*$h) {
 $buf=[System.Runtime.InteropServices.WindowsRuntime.WindowsRuntimeBufferExtensions]::AsBuffer($pixels)
 $bmp=[Windows.Graphics.Imaging.SoftwareBitmap]::CreateCopyFromBuffer($buf,[Windows.Graphics.Imaging.BitmapPixelFormat]::Gray8,$w,$h)
 $result=$check.Invoke($null,@($detector.DetectFacesAsync($bmp))).GetAwaiter().GetResult()
 $boxes=foreach ($face in $result) {
  $b=$face.FaceBox
  '{0},{1},{2},{3}' -f $b.X,$b.Y,$b.Width,$b.Height
 }
 [Console]::WriteLine(($boxes -join ' '))
 $bmp.Dispose()
}
"""


def options(data):
    values = {k:data[k] for k in OPTIONS if k in data}
    if any(type(v) is not bool for v in values.values()):
        raise ValueError('Choose on or off for speaker tracking and smart zoom.')
    return values


def _detect(frames):
    root = os.environ.get('SYSTEMROOT')
    if not root:
        raise OSError('Windows face detection unavailable')
    ps = Path(root)/'System32/WindowsPowerShell/v1.0/powershell.exe'
    h,w = frames[0].shape
    raw = struct.pack('<ii',w,h) + b''.join(f.tobytes() for f in frames)
    result = source.command([ps,'-NoLogo','-NoProfile','-NonInteractive','-Command',_DETECT],
                            input=raw,timeout=45)
    rows = result.stdout.splitlines()
    if result.returncode or len(rows)!=len(frames):
        raise ValueError('Face detection unavailable')
    boxes = []
    for line in rows:
        faces = []
        for fields in line.split():
            x,y,bw,bh = map(int,fields.split(b','))
            if 0<=x<=w-bw and 0<=y<=h-bh and bw>=16 and bh>=20:
                faces.append((x,y,bw,bh))
        boxes.append(faces)
    return boxes


def _speech_levels(path, a, b, times):
    audio = source.command([source.FF,'-v','error','-ss',str(a),'-protocol_whitelist','file,pipe',
                            '-i',path,'-t',str(b-a),'-vn','-ac','1','-ar','8000','-af',
                            'highpass=f=160,lowpass=f=3400','-f','f32le','-'], timeout=45)
    if audio.returncode:
        raise ValueError('No readable speech track')
    pcm = np.frombuffer(audio.stdout,dtype='<f4')
    levels = []
    for t in times:
        pos = round((t-a)*8000)
        window = pcm[max(0,pos-640):pos+640]
        levels.append(float(np.sqrt(np.mean(window**2))) if window.size else 0.)
    loud = max(.003, float(np.quantile(levels,.85)))
    return np.where(np.array(levels)>=max(.002,.12*loud),np.minimum(1.,np.array(levels)/loud),0.)


def _observations(path, rows):
    """Sample on source time, retaining only small monochrome images until scoring."""
    samples = []
    with shots._open_video(path) as video:
        stream = video.streams.video[0]
        stream.codec_context.thread_count = 4
        origin = float((stream.start_time or 0)*stream.time_base)
        for a,b in shots.merged_windows(rows):
            window = []
            video.seek(int((origin+a)/stream.time_base),stream=stream)
            due = a
            for frame in video.decode(stream):
                if frame.time is None or frame.time-origin<due-.0001:
                    continue
                t = frame.time-origin
                if t>=b:
                    break
                angle = frame.rotation % 360
                aspect = frame.height/frame.width if angle%180 else frame.width/frame.height
                if not 1.24<=aspect<=2.5:
                    return []
                w,h = 512,round(512/aspect)
                if angle%180:
                    w,h = h,w
                gray = frame.reformat(width=w,height=h,format='gray',interpolation='BILINEAR')
                window.append((t,np.rot90(gray.to_ndarray(),angle//90)))
                due = a+(math.floor((t-a+.0001)*_RATE)+1)/_RATE
            if window:
                levels = _speech_levels(path,a,b,[t for t,_ in window])
                samples.extend((t,im,float(v)) for (t,im),v in zip(window,levels))
    if not samples or len({im.shape for _,im,_ in samples})>1:
        return []
    boxes = _detect([im for _,im,_ in samples])
    return [(*sample,faces) for sample,faces in zip(samples,boxes)]


def _mouth(previous, current):
    """Fit a small head translation to the upper face before measuring lip motion."""
    best = math.inf
    motion = 0.
    for dy in range(-2,3):
        for dx in range(-2,3):
            diff = np.abs(previous[3:45,3:37]-current[3+dy:45+dy,3+dx:37+dx])
            still = float(diff[3:22,3:31].mean())
            # Favor the unshifted patch when the upper face lacks detail.
            cost = still+.12*(dx*dx+dy*dy)
            if cost<best:
                best = cost
                motion = float(diff[26:39,7:27].mean())-still
    return min(25.,max(0.,motion-1.))


def _speakers(samples):
    """Associate nearby boxes within a shot. Require visible speech and audible energy."""
    h,w = samples[0][1].shape
    tracks = []
    for i,(t,im,volume,faces) in enumerate(samples):
        if len(faces)>2:
            return []
        for x,y,bw,bh in sorted(faces,key=lambda f:-f[2]):
            point = ((x+bw/2)/w, (y+bh/2)/h, bw/w, bh/h)
            cx,cy,fw,fh = point
            choices = []
            for j,track in enumerate(tracks):
                idx,p,_ = track[-1]
                distance = math.hypot((cx-p[0])/fw,(cy-p[1])/fh)
                if idx<i and t-samples[idx][0]<=.6 and .65<fw/p[2]<1.55 and distance<.8:
                    choices.append((distance,j))
            patch = Image.fromarray(im).resize((40,48),Image.Resampling.BILINEAR,box=(x,y,x+bw,y+bh))
            patch = np.asarray(patch,dtype=np.float32)
            if choices:
                j = min(choices)[1]
            else:
                j = len(tracks)
                tracks.append([])
            tracks[j].append((i,point,patch))
    # Losing one participant for a long stretch can make a silent listener look
    # like the only speaker. Favor a wide shot over a speculative hand-off.
    tracks = [tr for tr in tracks if len(tr)>=max(3,.15*len(samples))]
    if not 1<=len(tracks)<=2 or any(len(tr)<.6*len(samples) for tr in tracks):
        return []
    scores = np.zeros((len(tracks),len(samples)))
    geometry = []
    for j,track in enumerate(tracks):
        indices,points,_ = zip(*track)
        if max(indices[0],len(samples)-1-indices[-1],max(np.diff(indices))-1)>4:
            return []
        geometry.append(np.stack([np.interp(np.arange(len(samples)),indices,col)
                                  for col in zip(*points)],axis=1))
        for (k,_,old),(i,_,new) in zip(track,track[1:]):
            if i-k>2:
                continue
            level = max(samples[k][2],samples[i][2])
            if level:
                scores[j,i] = _mouth(old,new)*math.sqrt(level)
    return _turns(scores,geometry)


def _turns(scores,geometry):
    """Dampen isolated reactions. Switch only on a sustained, clear turn."""
    n = scores.shape[1]
    if np.count_nonzero(scores.max(axis=0)>1.)<max(3,.12*n):
        return []
    energy = np.stack([scores[:,max(0,i-3):i+4].mean(axis=1) for i in range(n)])
    leaders = np.argmax(energy,axis=1)
    peak = energy.max(axis=1)
    strong = (peak>=.9) & (peak>=1.7*(energy.sum(axis=1)-peak))
    turns = []
    for i in range(n-2):
        j = int(leaders[i])
        if not strong[i:i+3].all() or not (leaders[i:i+3]==j).all():
            continue
        if not turns:
            if i>5:
                return []
            turns.append((0,j))
        elif j!=turns[-1][1] and i-turns[-1][0]>=7:
            turns.append((i,j))
    if not turns:
        return []
    path = []
    for k,(i,j) in enumerate(turns):
        end = turns[k+1][0] if k+1<len(turns) else n
        for ix in range(i,end):
            # A centered low-pass filter avoids lag behind a moving head.
            group = geometry[j][max(i,ix-3):min(end,ix+4)]
            path.append((np.mean(group,axis=0),i>0 and ix==i,float(energy[ix,j])))
    return path


def _trajectory(samples, shot, layout, follow, zoom):
    if len(samples)<6:
        return []
    h,w = samples[0][1].shape
    wide_zoom = not follow and shot.get('focus') is None
    ratio = 1. if wide_zoom else _ASPECTS[layout]*h/w
    path = _speakers(samples)
    if not path:
        return []
    # A brief eased push towards the strongest spoken beat. No repetitive pulsing.
    peak = max(range(len(path)),key=lambda i:path[i][2])
    accent = samples[peak][0]
    frames = []
    last = None
    for (t,*_),((cx,cy,fw,fh),switch,_) in zip(samples,path):
        focus = cx if follow else (.5 if wide_zoom else shot.get('focus'))
        if focus is None or fw>.82*ratio or cy-fh/2<.025:
            return []
        if last is not None and not switch:
            # Keep a still subject still and bound the distance moved per sample.
            offset = focus-last
            focus = last if abs(offset)<.006 else last+max(-.025,min(.025,.7*offset))
        last = focus
        edge = min(t-shot['start'],shot['end']-t)
        u = max(0.,min(1.,edge/1.15,1.-max(0.,abs(t-accent)-.55)/1.6))
        scale = 1.+(.065*u*u*(3-2*u) if zoom else 0.)
        bw,bh = ratio/scale,1/scale
        x = min(1-bw,max(0.,focus-bw/2))
        y = (1-bh)*.25
        if cx-.57*fw<x or cx+.57*fw>x+bw or cy+.55*fh>y+bh:
            return []
        # Normalized crop boxes are the shared preview and render contract.
        frames.append([round(float(v),6) for v in (t,x,y,bw,bh)]+[bool(switch and follow)])
    return frames


def apply(path, scan, layout, follow, zoom):
    """Never mutate the shared scan. Keep uncertain shots and any graphics in view."""
    if not (follow or zoom) or layout not in _ASPECTS:
        return scan
    rows = [dict(s) for s in scan['shots']]
    candidates = [s for s in rows if s['end']-s['start']>=1.2 and
                  s.get('reason') in ('subject','wide') and not s.get('split_reason')
                  and 'split' not in s]
    output = dict(scan,shots=rows)
    if not candidates:
        return output
    try:
        samples = _observations(path,candidates)
    except (OSError, ValueError, RuntimeError, av.error.FFmpegError, subprocess.TimeoutExpired):
        output['camera_warning'] = 'Local speaker analysis was unavailable. Review the original framing.'
        return output
    for shot in candidates:
        clip = [s for s in samples if shot['start']<=s[0]<shot['end']]
        path_frames = _trajectory(clip,shot,layout,follow,zoom)
        if path_frames:
            shot['camera'] = path_frames
            if not follow and shot.get('focus') is None:
                shot['wide_zoom'] = True
        elif follow:
            shot.update(framing='fit',focus=None)
    return output


def box_at(frames, t):
    index = bisect_right(frames,t,key=lambda f:f[0])-1
    if index<0:
        return frames[0][1:5]
    a = frames[index]
    if index==len(frames)-1 or frames[index+1][5]:
        return a[1:5]
    b = frames[index+1]
    u = (t-a[0])/(b[0]-a[0])
    return [s+(e-s)*u for s,e in zip(a[1:5],b[1:5])]


def crop(image, frames, t, size):
    x,y,w,h = box_at(frames,t)
    box = (x*image.width,y*image.height,min(1.,x+w)*image.width,min(1.,y+h)*image.height)
    return image.resize(size,Image.Resampling.BILINEAR,box=box)
