"""URL parsing, first-party file imports and time-aligned English transcripts."""
import json
import math
import os
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / '.tools'
FF = TOOLS / 'ffmpeg.exe'
FLAGS = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def youtube_id(value):
    url = urlsplit(str(value).strip())
    if url.scheme != 'https' or url.username is not None or url.port is not None:
        raise ValueError('Paste an HTTPS YouTube video link.')
    path = url.path.strip('/').split('/')
    if url.hostname in ('youtu.be', 'www.youtu.be') and len(path) == 1:
        key = path[0]
    elif url.hostname in ('www.youtube.com', 'm.youtube.com', 'youtube.com', 'music.youtube.com'):
        if path == ['watch']:
            ids = parse_qs(url.query, keep_blank_values=True).get('v', [])
            key = ids[0] if len(ids) == 1 else ''
        elif len(path) == 2 and path[0] in ('shorts','live','embed'):
            key = path[1]
        else:
            key = ''
    else:
        key = ''
    if not re.fullmatch('[a-zA-Z0-9_-]{11}', key):
        raise ValueError('Use a single YouTube video, Shorts or youtu.be link.')
    return key


def media_environment():
    """Keep native process essentials, never inherit API tokens or FFREPORT."""
    keep = {'SYSTEMROOT','WINDIR','COMSPEC','PATH','PATHEXT','TEMP','TMP','TMPDIR',
            'HOME','USERPROFILE','HOMEDRIVE','HOMEPATH','LOCALAPPDATA','APPDATA',
            'USERNAME','USER','PROGRAMFILES','PROGRAMDATA','LANG'}
    return {k:v for k,v in os.environ.items() if k.upper() in keep}


def command(args, timeout=1800, **kwargs):
    if 'input' not in kwargs:
        kwargs.setdefault('stdin',subprocess.DEVNULL)
    return subprocess.run(args, capture_output=True, timeout=timeout,
                          env=media_environment(), creationflags=FLAGS, **kwargs)


def probe(path):
    result = command([TOOLS/'ffprobe.exe','-v','error','-protocol_whitelist','file,pipe',
                      '-show_streams','-show_format','-of','json',path],timeout=30)
    if result.returncode:
        raise ValueError('Cannot read the selected media. Try an MP4 video with its original audio.')
    d = json.loads(result.stdout)
    streams = {}
    for stream in d['streams']:
        if not stream.get('disposition',{}).get('attached_pic'):
            streams.setdefault(stream['codec_type'],stream)
    return streams, float(d['format'].get('duration',0))


def youtube(key, folder):
    url='https://www.youtube.com/watch?v='+key
    # No browser sessions, accounts, playlist expansion, or user-level downloader hooks.
    cmd = [TOOLS/'yt-dlp.exe','--ignore-config','--no-playlist','--no-progress','--no-cache-dir',
           '--no-plugin-dirs','--no-simulate','--encoding','utf-8','--js-runtimes','node','--ffmpeg-location',TOOLS,
           '--socket-timeout','20','--retries','2','--fragment-retries','2',
           '--max-filesize','4G','--match-filter','!is_live & duration <= 7200',
           '--merge-output-format','mp4','-f',
           'bv[ext=mp4][vcodec^=avc][height<=1080]+ba[ext=m4a]/b[ext=mp4][height<=1080]',
           '--print','after_move:%(.{title,channel,uploader})j','-o','input.%(ext)s','--',url]
    result = command(cmd,cwd=folder)
    if result.returncode or not (folder/'input.mp4').exists():
        err=result.stderr.decode('utf8','replace').lower()
        reason=('YouTube requires sign-in.' if 'sign in' in err or 'bot' in err else
                'YouTube did not return a supported video.')
        raise ValueError(reason+' Switch to Local files and import your copy with sound. Live streams and videos over two hours are unsupported.')
    try:
        meta=json.loads(result.stdout.decode('utf-8','replace').strip().splitlines()[-1])
    except (IndexError,json.JSONDecodeError):
        # A completed file is usable even when the provider omitted metadata.
        meta={}
    return folder/'input.mp4',meta.get('title') or key,meta.get('channel') or meta.get('uploader') or ''


def normalize(video, audio, dest):
    streams,length=probe(video)
    length=float(streams.get('video',{}).get('duration') or length)
    if 'video' not in streams or not 3<=length<=7201:
        raise ValueError('Choose a video between 3 seconds and 2 hours.')
    if audio:
        sounds,seconds=probe(audio)
        if 'audio' not in sounds or abs(seconds-length)>2:
            raise ValueError('The separate audio must match the full video within two seconds.')
    elif 'audio' not in streams:
        raise ValueError('This video has no audio. Add the matching audio file under Local files.')
    # MP4 edit lists can start the picture later than the soundtrack. FFmpeg
    # rebases to the earliest stream, while the editor cuts from picture zero.
    picture_start = float(streams['video'].get('start_time') or 0)
    audio_start = float(streams.get('audio',{}).get('start_time') or 0)
    lead = max(0., picture_start-audio_start) if 'audio' in streams else 0.
    cmd=[FF,'-v','error','-y']
    if lead:
        cmd+=['-itsoffset',str(-lead)]
    cmd+=['-protocol_whitelist','file,pipe','-i',video]
    if audio:
        cmd+=['-protocol_whitelist','file,pipe','-i',audio]
    cmd+=['-map','0:V:0','-map','1:a:0' if audio else '0:a:0','-map_metadata','-1']
    if streams['video']['codec_name']=='h264' and streams['video'].get('pix_fmt')=='yuv420p':
        cmd+=['-c:v','copy']
    else:
        cmd+=['-c:v','libx264','-preset','veryfast','-crf','18','-pix_fmt','yuv420p']
    # Keep aligned stereo AAC intact until the final edit. A copied AAC packet
    # can extend a few milliseconds past the last frame, so use the video clock.
    track = (sounds if audio else streams)['audio']
    aligned = abs(float(track.get('start_time') or 0) - (0. if audio else picture_start)) < .001
    if (track['codec_name']=='aac' and track.get('channels')==2 and aligned
            and float(track.get('duration') or 0) >= length-.001):
        cmd+=['-c:a','copy']
    else:
        # Restore initial silence on tracks with a delayed start. Whisper and
        # the editor must both consume audio starting at picture time zero.
        cmd+=['-af','aresample=async=1:first_pts=0,apad','-c:a','aac','-ac','2','-b:a','192k']
    cmd+=['-t',str(length),'-movflags','+faststart',dest]
    if command(cmd,timeout=7200).returncode:
        raise ValueError('FFmpeg could not prepare the video. Check its encoding and available disk space.')
    prepared,seconds=probe(dest)
    return float(prepared['video'].get('duration') or seconds)


def _collect(segments, duration, progress):
    result=[]
    for seg in segments:
        raw = list(seg.words or ())
        # Keep uncertain decodes for human review, including rough code-switches.
        low_confidence = ((getattr(seg,'avg_logprob',0) or 0)<-1 or
                          (getattr(seg,'compression_ratio',0) or 0)>2.4 or
                          (getattr(seg,'no_speech_prob',0) or 0)>.6)
        tokens = [w.word.strip().casefold() for w in raw]
        repeated = any(tokens[i:i+3]==tokens[i+3:i+6] for i in range(len(tokens)-5))
        for w in raw:
            if w.word.strip() and w.start < duration:
                start = max(result[-1]['start'] if result else 0., round(w.start,3))
                end = min(duration,max(start,round(w.end,3)))
                if start < duration:
                    probability = getattr(w,'probability',None)
                    if probability is None or not math.isfinite(probability):
                        probability = None
                    else:
                        probability = max(0.,min(1.,float(probability)))
                    result.append(dict(text=w.word.strip(),start=float(start),
                                       end=float(end),probability=probability))
                    if low_confidence or repeated:
                        result[-1].update(needs_review=True,review_reason=(
                            'Check repeated words' if repeated else 'Uncertain speech segment'))
        progress(min(.999,seg.end/duration))
    return result


def _prefer_continuous(primary, alternative):
    """Require local agreement with the first pass before using recovered speech."""
    def token(w):
        return re.sub(r"[^\w]", "", w["text"].casefold())
    if len(alternative)<max(8,.85*len(primary)) or len(alternative)>max(36,2*len(primary)):
        return False
    # Reject decoder loops and dubious transcripts of long music beds.
    keys=[token(w) for w in alternative]
    if any(keys[i:i+3]*4==keys[i:i+12] for i in range(len(keys)-11)):
        return False
    if sum((w.get("probability") or 0)>.55 for w in alternative)<.7*len(alternative):
        return False
    matches=sum(any(token(w)==k and abs(w['start']-a['start'])<1.25
                    for a,k in zip(alternative,keys)) for w in primary)
    return matches>=max(5,.58*len(primary))


class NoSpeech(ValueError):
    """The decoder completed, but there is no speech track to plan against."""


def transcribe(source,duration,progress,language='auto',*,original=None,original_only=False):
    """Keep the English planning track separate from source-language speech."""
    import numpy as np
    from faster_whisper import WhisperModel
    # Decode using FFmpeg directly so Whisper is independent of its PyAV wrapper version.
    with tempfile.TemporaryDirectory(dir=source.parent) as d:
        samples=Path(d)/'audio.raw'
        if command([FF,'-v','error','-i',source,'-vn','-ac','1','-ar','16000','-f','f32le',samples]).returncode:
            raise ValueError('Audio decoding failed.')
        model=WhisperModel('small',device='cpu',compute_type='int8',local_files_only=True)
        audio=np.fromfile(samples,dtype='float32')
        language = None if language in (None,'auto') else language
        task = 'transcribe' if language=='en' or original_only else 'translate'
        segments,info=model.transcribe(audio,language=language,task=task,beam_size=2,word_timestamps=True,
                                   condition_on_previous_text=False, vad_filter=True)
        # Speech detection can splice a word from the far side of a visual
        # montage onto the previous line, or omit quiet dialogue altogether.
        english=language=='en' or (not language and getattr(info,'language',None)=='en'
                                   and info.language_probability>.8)
        native=(not original_only and original is not None and
                (language or getattr(info,'language',None))=='hi')
        check=english and not original_only and 10<=duration<=300
        result=_collect(segments,duration,lambda v:progress(v*(.62 if check else .5 if native else 1)))
        if check and len(result)<duration*1.65 and any(
                b['start']-a['end']>2 for a,b in zip(result,result[1:])):
            continuous,_=model.transcribe(audio,language='en',task='transcribe',beam_size=3,
                    temperature=0,word_timestamps=True,condition_on_previous_text=False,vad_filter=False)
            other=_collect(continuous,duration,lambda v:progress(.62+v*.38))
            if _prefer_continuous(result,other):
                result=other
        if native:
            segments,_=model.transcribe(audio,language='hi',task='transcribe',beam_size=3,
                       word_timestamps=True,condition_on_previous_text=False,vad_filter=True)
            original.extend(_collect(segments,duration,lambda v:progress(.5+v*.5)))
        progress(1.)
    if not result:
        raise NoSpeech('Not enough speech was detected. Check the audio and source language.')
    if len(result)<(1 if original_only else 8):
        raise ValueError('Not enough speech was detected. Check the audio and source language.')
    return result


def poster(source,out):
    if command([FF,'-v','error','-y','-ss','0.85','-i',source,'-frames:v','1',
                '-vf','scale=450:-2','-q:v','2',out]).returncode:
        raise ValueError('Unable to extract a poster.')
