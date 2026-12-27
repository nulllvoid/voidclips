"""Loopback-only web interface. Start with python -m studio.server."""
import argparse
import json
import mimetypes
import os
import re
import socket
import webbrowser
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from . import projects as db, editor, styles, outcomes
from .source import ROOT

STATIC=Path(__file__).parent/'static'
PORT=8731


def asset(path):
    if path in ('/shortlist.js','/shortlist.css'):return STATIC/path[1:]
    if path=='/':return STATIC/'index.html'
    if path in ('/app.js','/framing.js','/languages.js','/styles.js','/results.js','/style.css'):return STATIC/path[1:]
    if path=='/instagram.txt':return ROOT/'docs'/'Instagram.md'
    m=re.fullmatch(r'/media/([a-f0-9]{16})/(source\.mp4|words\.json|[a-f0-9]{16}-\d+\.(?:mp4|jpg|frames\.jpg|words\.json))',path)
    if m:return db.JOBS/m[1]/m[2]
    for name,*_ in db.ARCHIVE:
        if path=='/archive/'+name+'.mp4':return ROOT/'Archived Reels'/(name+'.mp4')
        if path=='/archive/'+name+'.jpg':return db.DATA/'archive'/(name+'.jpg')
    raise FileNotFoundError()


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*_):pass

    def allowed(self):
        host=self.headers.get('Host')
        return host in (f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}') and (
               not self.headers.get('Origin') or self.headers['Origin']=='http://'+host)

    def headers_for(self,code,length,mime):
        self.send_response(code)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(length))
        self.send_header('Cache-Control','private, no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")

    def reply(self,obj,code=200):
        body=json.dumps(obj).encode()
        self.headers_for(code,len(body),'application/json; charset=utf-8')
        self.end_headers()
        if self.command!='HEAD':self.wfile.write(body)

    def sendfile(self,path,save):
        with path.open('rb') as f:
            size=path.stat().st_size
            span=self.headers.get('Range','')
            m=re.fullmatch(r'bytes=(\d+)-(\d*)',span)
            start=int(m[1]) if m else 0
            end=min(size-1,int(m[2])) if m and m[2] else size-1
            if start>end or start>=size:return self.reply({},416)
            mime={'.js':'application/javascript','.md':'text/plain; charset=utf-8','.mp4':'video/mp4',
                  '.css':'text/css'}.get(path.suffix,mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
            self.headers_for(206 if m else 200,end-start+1,mime)
            self.send_header('Accept-Ranges','bytes')
            if save:self.send_header('Content-Disposition','attachment; filename="'+path.name+'"')
            if m:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
            self.end_headers()
            if self.command=='HEAD':return
            f.seek(start)
            while f.tell()<=end:
                part=f.read(min(256*1024,end-f.tell()+1))
                if not part:break
                self.wfile.write(part)

    def do_GET(self):
        if not self.allowed():return self.reply({},403)
        url=urlsplit(self.path)
        try:
            if url.path=='/api/state':return self.reply(db.snapshot())
            if url.path=='/api/outcomes':
                try:return self.reply(outcomes.snapshot())
                except ValueError as exc:return self.reply({'error':str(exc)},400)
            match=re.fullmatch(r'/api/transcript/([a-f0-9]{16})',url.path)
            if match:
                from .subtitles import normalize
                p=db.load(match[1])
                words=db.read(db.JOBS/p['id']/'words.json')
                return self.reply(normalize(words,p.get('title','')))
            if url.path=='/api/health':return self.reply(dict(app='VOIDCLIPS',chatgpt=editor.chatgpt_ready()))
            self.sendfile(asset(url.path),url.query=='download')
        except FileNotFoundError:self.reply({},404)
        except (ConnectionError,socket.timeout):pass

    do_HEAD=do_GET

    def do_POST(self):
        if not self.allowed() or self.headers.get('X-Studio')!='1':return self.reply({},403)
        try:
            n=int(self.headers.get('Content-Length',0))
            if self.path=='/api/file':
                if not 0<n<=4*1024**3:raise ValueError('Choose a local file of up to 4 GB.')
                tag=db.uid()
                out=db.INBOX/tag
                try:
                    with out.open('xb') as f:
                        while n:
                            buf=self.rfile.read(min(n,1024**2))
                            if not buf:raise ValueError('Incomplete upload.')
                            f.write(buf)
                            n-=len(buf)
                except Exception:
                    out.unlink(missing_ok=True)
                    raise
                return self.reply({'file':tag})
            if not 0<n<=100000:raise ValueError('Invalid request size.')
            data=json.loads(self.rfile.read(n))
            if self.path=='/api/style':return self.reply(styles.action(data))
            if self.path=='/api/outcomes':return self.reply(outcomes.action(data))
            if self.path=='/api/moments':
                from .action import find
                return self.reply(find(data))
            if self.path=='/api/create':return self.reply({'id':db.create(data)})
            if self.path=='/api/framing':return self.reply(db.preview_framing(data))
            if self.path=='/api/captions':return self.reply(db.preview_captions(data))
            if self.path=='/api/action':
                db.action(data)
                return self.reply({'ok':True})
            self.reply({},404)
        except (ValueError,KeyError,TypeError,AttributeError,FileNotFoundError) as exc:
            self.reply({'error':str(exc)[:350]},400)
        except ConnectionError:pass
        except OSError:self.reply({'error':'Cannot access the project folder. Check disk space and permissions.'},500)


@contextmanager
def studio_instance():
    """Only one process can recover the queue or start workers in this workspace."""
    db.DATA.mkdir(parents=True,exist_ok=True)
    with (db.DATA/'studio.lock').open('a+b') as guard:
        guard.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError('Another Studio server is using this workspace.') from exc
        yield


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--open',action='store_true')
    parser.add_argument('--port',type=int,default=PORT)
    opts=parser.parse_args()
    url='http://127.0.0.1:'+str(opts.port)
    try:
        server=ThreadingHTTPServer(('127.0.0.1',opts.port),Handler)
    except OSError:
        from urllib.request import urlopen
        if opts.open and json.load(urlopen(url+'/api/health',timeout=10))['app']=='VOIDCLIPS':
            webbrowser.open(url)
            return
        raise
    with server,studio_instance():
        db.startup()
        print('VOIDCLIPS Studio  '+url+'\nKeep this window open while working. Ctrl+C stops the server.',flush=True)
        if opts.open:webbrowser.open(url)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
        finally:
            server.server_close()
            db.tasks.shutdown(wait=True)
            db.posts.shutdown(wait=True)


if __name__=='__main__':main()
