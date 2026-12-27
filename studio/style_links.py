"""Resolve a user-supplied Reel to visual measurements only.

Never use Instagram account credentials. Prefer an exact local post. For other
public links request metadata only, then accept a standalone silent video track
from the platform CDN. No playlist, audio, redirects or generic URL downloads.
"""
from contextlib import closing
import http.client
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time
from urllib.parse import urljoin, urlsplit

from . import instagram, source

MAX_BYTES = 256*1024*1024
LINK_ERROR = 'Use an Instagram Reel link, such as https://www.instagram.com/reel/ABC123/.'
BLOCKED = ('Studio could not read a public video-only stream. Add an authorized local copy '
           'for visual analysis or describe the editing in your notes.')


def canonical(value):
    if not isinstance(value,str) or len(value)>2048:
        raise ValueError(LINK_ERROR)
    url = urlsplit(value.strip())
    if (url.scheme!='https' or url.netloc.lower() not in ('www.instagram.com','instagram.com','m.instagram.com')
            or not re.fullmatch(r'/(?:[a-zA-Z0-9._]{1,30}/)?(?:reel|reels|p)/[a-zA-Z0-9_-]{3,64}/?',url.path)):
        raise ValueError(LINK_ERROR)
    parts=url.path.strip('/').split('/')
    if len(parts)==3 and parts[0]=='share':
        # Share tokens are not post shortcodes. Resolve them separately.
        if parts[1]!='reel':raise ValueError(LINK_ERROR)
        return 'https://www.instagram.com/share/reel/'+parts[2]+'/'
    return 'https://www.instagram.com/reel/'+parts[-1]+'/'


def local_post(url):
    from . import projects as db
    if '/share/' in url:return None
    code=url.split('/')[-2]
    for file in db.JOBS.glob('*/project.json'):
        for reel in db.read(file)['reels']:
            if reel['state']!='published' or not reel.get('permalink'):continue
            if canonical(reel['permalink'])!=url:continue
            path=file.parent/Path(reel['video']).name
            if path.is_file() and db.digest(path)==reel['digest']:return path
            raise ValueError('The local post changed. Supply a separate authorized reference file.')
    for stem,_,_,previous in db.ARCHIVE:
        path=db.ROOT/'Archived Reels'/(stem+'.mp4')
        if code==previous and path.is_file():return path
    return None


def _resolve_share(url):
    """Follow one same-platform share redirect. Never follow a login or other host."""
    with closing(instagram._PublicHTTPS('www.instagram.com',timeout=10)) as conn:
        conn.request('HEAD',urlsplit(url).path)
        response=conn.getresponse()
        if response.status not in (301,302,303,307,308):raise ValueError(BLOCKED)
        target=canonical(urljoin(url,response.getheader('Location','')))
        if '/share/' in target:raise ValueError(BLOCKED)
        return target


def _silent_stream(url):
    if '/share/' in url:raise ValueError(BLOCKED)
    result=source.command([
        source.TOOLS/'yt-dlp.exe','--ignore-config','--no-plugin-dirs','--no-playlist',
        '--no-cache-dir','--no-cookies','--no-cookies-from-browser','--no-mark-watched',
        '--use-extractors','Instagram','--socket-timeout','10','--retries','0',
        '--extractor-retries','0','--simulate','--encoding','utf-8',
        '-f','bv[acodec=none][protocol=https][height<=1920][ext=mp4]',
        '--print','%(.{vcodec,acodec,url,duration,protocol})j','--',url],timeout=30)
    if result.returncode or len(result.stdout)>32768:
        raise ValueError(BLOCKED)
    item=json.loads(result.stdout)
    if (not isinstance(item,dict) or item.get('acodec')!='none' or not item.get('vcodec')
            or item['vcodec']=='none' or item.get('protocol')!='https'
            or not isinstance(item.get('url'),str)
            or (item.get('duration') is not None and not .5<=float(item['duration'])<=180)):
        raise ValueError(BLOCKED)
    loc=urlsplit(item['url'])
    if (loc.scheme!='https' or loc.username is not None or loc.port not in (None,443)
            or loc.fragment or not re.fullmatch(r'[a-z0-9.-]+\.(?:cdninstagram|fbcdn)\.(?:com|net)',loc.hostname or '')
            or not loc.hostname.endswith(('.cdninstagram.com','.fbcdn.net'))
            or not item['url'].isascii() or re.search(r'[\s\\\x00-\x1f\x7f]',item['url'])):
        raise ValueError(BLOCKED)
    return loc


def from_link(url):
    from .reference import analyze
    url=canonical(url)
    try:
        if '/share/' in url:url=_resolve_share(url)
        local=local_post(url)
        if local:return analyze(local),'local'
        loc=_silent_stream(url)
        deadline=time.monotonic()+40
        with tempfile.TemporaryDirectory(prefix='voidclips-visual-') as folder:
            path=Path(folder)/'visual.mp4'
            with closing(instagram._PublicHTTPS(loc.hostname,timeout=12)) as conn:
                conn.request('GET',loc.path+('?' + loc.query if loc.query else ''))
                response=conn.getresponse()
                if (response.status!=200 or response.getheader('Content-Type','').split(';')[0].lower()
                        not in ('video/mp4','application/octet-stream') or
                        int(response.getheader('Content-Length','0'))>MAX_BYTES):
                    raise ValueError(BLOCKED)
                with path.open('xb') as out:
                    while block:=response.read(256*1024):
                        if out.tell()+len(block)>MAX_BYTES or time.monotonic()>deadline:
                            raise ValueError(BLOCKED)
                        out.write(block)
            return analyze(path),'public'
    except (ValueError,TypeError,OSError,RuntimeError,subprocess.SubprocessError,
            http.client.HTTPException,OverflowError,RecursionError):
        raise ValueError(BLOCKED) from None
