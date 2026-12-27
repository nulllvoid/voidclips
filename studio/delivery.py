"""Approval records and duplicate checks shared by Studio and the legacy verifier.

Project JSON is the durable queue. Only the Studio worker can submit to Meta.
The local journal keeps finished records independently of project revisions.
"""
import hashlib
import re
import shutil
import tempfile
import time
from functools import lru_cache
from pathlib import Path
from . import instagram, projects as db

LOCKED = ("queued", "posting", "uncertain", "published")


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def caption_sha(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def shortcode(url):
    match = re.fullmatch(
        r"https://(?:www\.)?instagram\.com/(?:" + re.escape(instagram.USERNAME) +
        r"/)?(?:reel|p)/([A-Za-z0-9_-]{1,64})/?", url or "")
    if not match:
        raise ValueError(f"Enter the Instagram Reel link for @{instagram.USERNAME} without tracking parameters.")
    return match[1]


def name(p,r):
    return f"{p['id']}-{r['id']}-v{r['rev']}"


def _media(p,r):
    path = db.JOBS / p['id'] / Path(r['video']).name
    if not path.is_file() or not path.stat().st_size or sha(path)!=r['digest']:
        raise ValueError('The reviewed MP4 changed. Render and review again.')
    return path


def export(p,r):
    """Stage the complete set before exposing a versioned folder."""
    source = _media(p,r)
    target = db.EXPORTS/name(p,r)
    if not target.exists():
        with tempfile.TemporaryDirectory(prefix='.staging-',dir=db.EXPORTS) as temp:
            batch=Path(temp)/'files'
            batch.mkdir()
            shutil.copyfile(source,batch/'Reel.mp4')
            shutil.copyfile(source.with_suffix('.jpg'),batch/'Cover.jpg')
            (batch/'Caption.txt').write_bytes(r['plan']['caption'].encode('utf8'))
            if sha(batch/'Reel.mp4')!=r['digest']:
                raise ValueError('The reviewed video changed during export.')
            batch.rename(target)
    if (sha(target/'Reel.mp4')!=r['digest'] or
            (target/'Caption.txt').read_bytes()!=r['plan']['caption'].encode('utf8') or
            sha(target/'Cover.jpg')!=sha(source.with_suffix('.jpg'))):
        raise ValueError('Export folder differs from this review. Save a fresh revision.')
    r.update(approved=time.time(),export=target.name,state='approved',error='',
             approval=dict(account=instagram.USERNAME,rev=r['rev'],digest=r['digest'],
                           caption_sha=caption_sha(r['plan']['caption'])))


def verify(p,r, *, legacy=False):
    if p['kind']=='practice' or r.get('export')!=name(p,r) or not r.get('approved'):
        raise ValueError('No current approval for this export.')
    expected=dict(account=instagram.USERNAME,rev=r['rev'],digest=r['digest'],
                  caption_sha=caption_sha(r['plan']['caption']))
    if (not legacy or 'approval' in r) and r.get('approval')!=expected:
        raise ValueError('Approval and revision do not match. Review this Reel again.')
    folder=db.EXPORTS/name(p,r)
    _media(p,r)
    caption=(folder/'Caption.txt').read_bytes()
    if legacy and 'approval' not in r:
        caption=caption.replace(b'\r\n',b'\n')
    if (sha(folder/'Reel.mp4')!=r['digest'] or caption!=r['plan']['caption'].encode('utf8')):
        raise ValueError('The exported file or caption differs from the approved version.')
    return folder


@lru_cache(maxsize=16)
def _archive_hash(path,mtime,size):
    return sha(path)


def _spans(cuts):
    merged=[]
    for start,end in sorted((c['start'],c['end']) for c in cuts):
        if merged and start<=merged[-1][1]+.05:
            merged[-1][1]=max(end,merged[-1][1])
        else:
            merged.append([start,end])
    return merged


def _same_cut(a,b):
    if not a or not b:
        return False
    both=sum(max(0,min(j,y)-max(i,x)) for i,j in a for x,y in b)
    return both>=.9*max(sum(j-i for i,j in clips) for clips in (a,b))


def identity(p,r):
    return dict(project=p['id'],reel=r['id'],revision=r['rev'],digest=r['digest'],
                caption_key=caption_sha(' '.join(r['plan']['caption'].split()).casefold()),
                source=p.get('url') or p.get('source_digest') or p['id'],
                spans=_spans(r['plan'].get('segments',[])),account=instagram.USERNAME,
                permalink=r.get('permalink',''),state=r['state'])


def _history():
    for path in db.JOBS.glob('*/project.json'):
        p=db.read(path)
        for r in p['reels']:
            if r['state'] in LOCKED and r.get('digest'):
                yield identity(p,r)
    for path in (db.DATA/'published').glob('*.json'):
        yield db.read(path)


def ensure_unique(p,r, *, link=None):
    current=identity(p,r)
    code=shortcode(link) if link is not None else None
    if not link and (db.DATA/'publish-receipts'/(r['digest']+'.json')).exists():
        raise ValueError('An Instagram receipt exists for this file. Check the profile before continuing.')
    for prev in _history():
        if (prev['project'],prev['reel'],prev['revision'])==(p['id'],r['id'],r['rev']):
            if not link and prev['state']=='published':
                raise ValueError('This revision was already published.')
            continue
        if code and prev.get('permalink') and shortcode(prev['permalink'])==code:
            raise ValueError('That Reel link is already recorded for another post.')
        if (current['digest']==prev['digest'] or
                (not link and (current['caption_key']==prev['caption_key'] or
                (current['source']==prev['source'] and _same_cut(current['spans'],prev['spans']))))):
            raise ValueError("This Reel has a prior attempt or post with matching video, caption or source cuts. Check Instagram.")
    for stem,_,_,previous in db.ARCHIVE:
        if code==previous:
            raise ValueError('That post is already in the archive.')
        file=db.ROOT/'Archived Reels'/(stem+'.mp4')
        if file.is_file():
            st=file.stat()
            if _archive_hash(file,st.st_mtime_ns,st.st_size)==current['digest']:
                raise ValueError('This file is already in the published archive.')


def journal(p,r):
    record=identity(p,r)
    record.update(media_id=r.get('media_id',''),published_at=r.get('published_at'),
                  export=r.get('export'),method=r.get('method','manual'))
    folder=db.DATA/'published'
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/(r['digest']+'.json')
    if path.exists():
        previous=db.read(path)
        if any(previous.get(k)!=record[k] for k in ('project','reel','revision')):
            raise ValueError('This file is already linked to another publication.')
        if previous==record:return
    db.write(path,record)


def complete(p,r,link, *, media_id='',method='meta'):
    if link:
        shortcode(link)
    if not link and not media_id:
        raise instagram.PublishError('Missing publication confirmation.')
    r.update(state='published',published_at=r.get('published_at') or time.time(),
             permalink=link,media_id=media_id,method=method,error='')
    if r.get('delivery'):
        r['delivery']['phase']='complete' if link else 'link_pending'
    db.save(p)
    journal(p,r)


def confirmed(r,receipt):
    return bool(receipt and receipt.get('state')=='published' and receipt.get('id')
                and r.get('container') and r['container']==receipt.get('container'))


def recover(p,r):
    """No network traffic on restart. An interrupted submission is never replayed."""
    receipt=instagram.receipt_for(r['digest']) if r.get('digest') else None
    if confirmed(r,receipt):
        complete(p,r,receipt.get('permalink',''),media_id=receipt['id'])
    elif not receipt and (r['state']=='queued' or r.get('delivery',{}).get('phase') in ('uploading','processing')):
        r.update(state='approved',error='Queue interrupted before sharing. Confirm publishing again.')
        r.get('delivery',{})['phase']='held'
    else:
        r.update(state='uncertain',error='Interrupted publication. Check Instagram before linking the post.')
        r.get('delivery',{})['phase']='uncertain'
