"""Persistent project queue. Editing and publishing are separate state transitions."""
import concurrent.futures
import json
import os
import re
import threading
import time
import traceback
import uuid
from functools import lru_cache
from pathlib import Path
from . import instagram, source, delivery, styles, vertical, camera, languages
from .source import ROOT
from .build import BUILD, RENDERER

DATA=ROOT/'.studio'
JOBS=DATA/'projects'
INBOX=DATA/'inbox'
EXPORTS=ROOT/'Exports'
LOCK=threading.RLock()
PREVIEW=threading.BoundedSemaphore(1)
CAPTION_PREVIEW=threading.BoundedSemaphore(1)
tasks=concurrent.futures.ThreadPoolExecutor(max_workers=1,thread_name_prefix='studio')
posts=concurrent.futures.ThreadPoolExecutor(max_workers=1,thread_name_prefix='publish')
active={}
COLORS=['#C4FD4E','#FFAE60','#78EBFA','#FFE84B','#F7A1E8']
ARCHIVE=[]


def uid():return uuid.uuid4().hex[:16]


def key(k):
    if not isinstance(k,str) or not re.fullmatch('[a-f0-9]{16}',k):
        raise ValueError('Invalid project or clip ID.')
    return k


def read(path):return json.loads(path.read_text('utf8'))


def write(path,obj):
    temp=path.with_suffix('.'+uid()+'.tmp')
    try:
        with temp.open('x',encoding='utf8') as out:
            json.dump(obj,out,ensure_ascii=False,indent=2,allow_nan=False)
            out.flush()
            os.fsync(out.fileno())
        # Windows can briefly deny replacement while a dashboard or worker
        # read is closing. Keep each commit atomic, including across retries.
        for delay in (0,.02,.06,.15,.3):
            if delay:time.sleep(delay)
            try:
                os.replace(temp,path)
                break
            except PermissionError:
                if os.name!='nt' or delay==.3:raise
    finally:
        temp.unlink(missing_ok=True)


def digest(path):return delivery.sha(path)


def save(p):
    with LOCK:
        write(JOBS/p['id']/'project.json',p)


def load(pid):return read(JOBS/key(pid)/'project.json')


def reel(p,rid):
    return next((r for r in p['reels'] if r['id']==key(rid)),None)


def has_busy(p):
    return p['state']=='working' or any(r['state'] in ['rendering','queued','posting'] for r in p['reels'])


def startup():
    for folder in [JOBS,INBOX,EXPORTS,DATA/'archive']:
        folder.mkdir(parents=True,exist_ok=True)
    for path in JOBS.glob('*/project.json'):
        p=read(path)
        changed=False
        if p['state']=='working':
            p.update(state='error',error='Studio stopped mid-job. Resume to continue from the last saved step.')
            changed=True
        for r in p['reels']:
            if r['state'] in ('posting','queued'):
                delivery.recover(p,r)
                changed=True
            elif r['state']=='rendering':
                r.update(state='failed',error='Render interrupted. Render this cut again.')
                changed=True
            elif r['state']=='published' and r.get('digest'):
                delivery.journal(p,r)
        if changed:save(p)
    for stem,*_ in ARCHIVE:
        video=ROOT/'Archived Reels'/(stem+'.mp4')
        poster=DATA/'archive'/(stem+'.jpg')
        if video.is_file() and not poster.exists():
            source.poster(video,poster)


def archive():
    return [dict(id=stem,title=title,duration=duration,state='published',
                 permalink=f'https://www.instagram.com/{instagram.USERNAME}/reel/{url}/',
                 video='/archive/'+stem+'.mp4',poster='/archive/'+stem+'.jpg')
            for stem,title,duration,url in ARCHIVE if (DATA/'archive'/(stem+'.jpg')).is_file()]


def snapshot():
    with LOCK:
        ps=sorted((read(f) for f in JOBS.glob('*/project.json')),key=lambda p:-p['time'])
        for p in ps:
            p['activity']=active.get(p['id'])
        return dict(projects=ps,build=BUILD,renderer=RENDERER,instagram=instagram.status(),archive=archive(),styles=styles.snapshot())


def create(data):
    kind=data.get('kind')
    if kind not in ('local','youtube','practice'):
        raise ValueError('Choose a video source.')
    count=int(data.get('count',3))
    language=data.get('language','auto')
    if language not in ('auto','hi','en'):raise ValueError('Choose a supported speech language.')
    if not 1<=count<=5:raise ValueError('Choose one to five reels.')
    pid=uid()
    meta=dict(id=pid,time=time.time(),kind=kind,language=language,style_request=styles.request(data),workflow_version=1,
              **languages.options(data),
              title=str(data.get('title') or 'New video')[:120],
              focus=str(data.get('focus',''))[:350],count=count,state='working',reels=[],error='',
              credit=str(data.get('credit',''))[:70],url='',duration=0)
    if data.get('pipeline','studio')=='clipstudio':
        from . import clipstudio
        meta.update(clipstudio.options(data))
    elif data.get('pipeline','studio')!='studio':
        raise ValueError('Choose Studio or ClipStudio.')
    elif data.get('action_mode') is True:
        meta.update(action_mode=True)
    elif data.get('share_frames') is True:
        meta['share_frames']=True
    if data.get('preview_first') is True:
        meta['preview_first']=True
    meta.update(camera.options(data))
    if kind=='youtube':
        code=source.youtube_id(data.get('url'))
        if data.get('authorized') is not True:
            raise ValueError('For other videos, import an authorized local copy instead.')
        meta.update(url='https://www.youtube.com/watch?v='+code,title='YouTube • '+code)
    elif kind=='practice':
        meta.update(title='Practice video',credit='')
    else:
        key(data.get('video'))
        if data.get('audio'):key(data['audio'])
    folder=JOBS/pid
    folder.mkdir()
    if kind=='local':
        for field in ('video','audio'):
            if data.get(field):
                (INBOX/key(data[field])).replace(folder/field)
    with LOCK:
        save(meta)
        enqueue(pid,process)
    return pid


def enqueue(pid,job,*args,publishing=False):
    activity=active[pid]=dict(stage='Queued',progress=0)
    def run():
        def report(stage,n):
            with LOCK:activity.update(stage=stage,progress=round(100*max(0,min(n,1))))
        try:
            with LOCK:
                if active.get(pid) is not activity:return
            job(pid,report,*args)
        except Exception as exc:
            if not publishing:traceback.print_exc()
            with LOCK:
                p=load(pid)
                if publishing:
                    r=reel(p,args[0])
                    if not r or (job is upload and r.get('delivery',{}).get('id')!=args[2]):
                        return
                    publication_failure(p,r,exc)
                elif args:
                    reel(p,args[0]).update(state='failed',error=str(exc)[:450])
                else:
                    p.update(state='error',error=str(exc)[:450] or 'Studio could not complete this job.')
                    for r in p['reels']:
                        if r['state']=='rendering':r.update(state='failed',error='Render interrupted.')
                save(p)
        finally:
            with LOCK:
                if active.get(pid) is activity:active.pop(pid,None)
    try:
        (posts if publishing else tasks).submit(run)
    except Exception:
        active.pop(pid,None)
        raise


def process(pid,report):
    from . import editor, finishing, shots
    p=load(pid)
    folder=JOBS/pid
    media=folder/'source.mp4'
    transcript=folder/'words.json'
    action_mode=p.get('action_mode',False)
    use_clipstudio=p.get('pipeline')=='clipstudio'
    if not use_clipstudio and not action_mode and not p['reels'] and not editor.chatgpt_ready():
        raise ValueError('ChatGPT sign-in required. Run codex login and choose ChatGPT, then resume.')
    if not media.exists():
        report('Preparing video',.03)
        audio=None
        if p['kind']=='practice':
            video=DATA/'practice.mp4'
            if not video.is_file():
                raise ValueError('Put a video in .studio/practice.mp4 to use Practice.')
            if video.with_suffix('.m4a').is_file():
                audio=video.with_suffix('.m4a')
        elif p['kind']=='youtube':
            report('Importing from YouTube',.06)
            video,p['title'],channel=source.youtube(source.youtube_id(p['url']),folder)
            p['credit']=p['credit'] or channel[:70]
        else:
            video=folder/'video'
            if (folder/'audio').exists():audio=folder/'audio'
        report('Checking picture and sound',.12)
        dest=folder/'normalized.mp4'
        p['duration']=source.normalize(video,audio,dest)
        dest.replace(media)
        if p['kind']=='local':
            p['source_digest']=digest(media)
        save(p)
        if video.parent==folder:video.unlink(missing_ok=True)
        if audio and audio.parent==folder:audio.unlink(missing_ok=True)
    elif not p.get('duration') or (p['kind']=='local' and not p.get('source_digest')):
        _,p['duration']=source.probe(media)
        if p['kind']=='local':p['source_digest']=digest(media)
        save(p)
    if use_clipstudio and p['duration']<p['min_seconds']:
        raise ValueError('This video is shorter than the minimum clip length. Choose a shorter minimum.')
    if action_mode and not transcript.exists():write(transcript,[])
    if not transcript.exists():
        report('Transcribing on this PC',.15)
        original=[]
        try:
            words=source.transcribe(media,p['duration'],lambda x:report('Transcribing on this PC',.15+.25*x),
                                    language=p.get('language','auto'),original=original)
        except source.NoSpeech:
            if not use_clipstudio or p['clip_mode']!='auto':raise
            words=[]
            original=[]
        if original:
            write(folder/'original.json',original)
        from .subtitles import normalize
        words=normalize(words,p['title'])
        write(transcript,words)
    else:words=read(transcript)
    if use_clipstudio and p['clip_mode']=='auto' and not words:
        action_mode=True
        p.update(action_mode=True,share_frames=False,use_chatgpt=False)
    if not p['reels']:
        # Freeze the preference set for the whole batch, even if examples change
        # while the planner is working. Only relevant settings persist on a draft.
        with LOCK:examples=styles.snapshot()['entries'][::-1]
        if action_mode:
            p['style_request']={**p.get('style_request',{}),'kind':'highlights'}
        style=styles.resolve(p,words,entries=examples)
        report('Finding shots and visual highlights',.4)
        analysis=folder/'shots.json'
        try:
            scan=read(analysis) if analysis.is_file() else shots.analyze(
                media,progress=lambda v:report('Finding shots and visual highlights',.4+.095*v),
                **({'action_mode':True} if action_mode else {}))
            if not analysis.exists():write(analysis,scan)
        except ValueError:
            if action_mode:raise
            # A source with no usable frame samples may still decode in the
            # compositor. Retain the audio plan and surface the reduced check.
            scan={'duration':p['duration'],'shots':[]}
        p['shot_count']=len(scan['shots'])
        if use_clipstudio:
            from . import clipstudio
            plans,engine=clipstudio.plan(p,media,words,scan,style,report)
        elif action_mode:
            from .action import plans as highlights
            plans,engine=highlights(scan,p['focus'],p['count']),'Local action highlights'
        else:
            with finishing.evidence(media,scan,p) as visual:
                plans,engine=editor.plan_reels(words,p['title'],p['count'],p['focus'],True,
                        lambda v:report('Choosing and checking stories with ChatGPT',.5+.13*v),
                        style=style,visual=visual)
        if not plans:raise ValueError('No complete stories found. Change your focus and try again.')
        p['engine']=engine
        p['style']={k:v for k,v in style.items() if k not in ('notes','reference')}
        for i,plan in enumerate(plans):
            summary=plan.pop('source_story','')
            if summary:p.setdefault('source_story',summary)
            plan.update(credit=p['credit'],framing='auto',accent=COLORS[i],**languages.options(p))
            # One interview may contain both a joke and a practical explanation.
            # Don't label every excerpt using the dominant topic of the full show.
            selection=styles.resolve(p,words,cuts=plan['segments'],entries=examples)
            styles.apply(plan,selection)
            if action_mode:plan.update(opening='none',framing='fit')
            plan.update(camera.options(p))
            if p['credit']:plan['caption']+='\n\nSource • '+p['credit']
            if p['url']:plan['caption']+='\n'+p['url']
            p['reels'].append(dict(id=uid(),state='rendering',plan=plan,rev=1,auto_edit=True,
                                   workflow=dict(renders=0,rejections=0)))
        save(p)
    for i,r in enumerate(p['reels']):
        if r['state'] not in ('rendering','failed'):continue
        r['state']='rendering'
        save(p)
        def step(fraction):
            action=('Checking dialogue and cut points' if fraction<.25 else
                    'Rendering' if fraction<.95 else 'Verifying sound and picture')
            report(f"{action} · {i+1} of {len(p['reels'])}",.63+.37*(i+fraction)/len(p['reels']))
        try:
            if p.get('preview_first'):
                # Finish speech boundaries before showing a plan. Rendering a
                # reviewed plan must never move its user-inspected cut points.
                aligned,_=_prepare_speech(p,r,words,lambda v:step(.23*v))
                r['story']=editor.story_preview(aligned,r['plan']['segments'])
                r['state']='planned'
            else:
                encode(p,r,words,step)
        except Exception as e:
            traceback.print_exc()
            r.update(state='failed',error=str(e)[:400])
        save(p)
    p['state']='ready'
    save(p)


def _prepare_speech(p,r,words,progress):
    from . import alignment, finishing
    from .subtitles import normalize
    folder=JOBS/p['id']
    track=folder/(r['id']+'-'+str(r['rev'])+'.words.json')
    if p.get('action_mode'):
        write(track,[])
        r['track']='/media/'+p['id']+'/'+track.name
        return [],dict(warnings=[],added=0,removed=0,retimed=0)
    words=normalize(words,p.get('title',''))
    old=r['plan']['segments']
    metadata={}
    aligned=alignment.align(folder/'source.mp4',words,old,p.get('language','auto'),
                            progress=progress,report=metadata)
    aligned=normalize(aligned,p.get('title',''))
    if r['rev']==1:
        scan=read(folder/'shots.json') if (folder/'shots.json').is_file() else dict(shots=[])
        reserved=[s for item in p['reels'] if item!=r for s in item['plan']['segments']]
        new,warnings=finishing.boundaries(old,words,aligned,p['duration'],scan,reserved=reserved,
                                         limit=p.get('max_seconds',54))
        if p.get('pipeline')=='clipstudio':
            seconds=round(sum(c['end']-c['start'] for c in new),3)
            if not p['min_seconds']<=seconds<=p['max_seconds']:
                # A tighter speech alignment may remove a few frames at the start.
                # Keep the already validated, disjoint source window in that case.
                new=old
                warnings.append('Kept the selected clip length. Check the first and last words.')
        r['plan']['segments']=new
        metadata['adjustments']=sum(c!=d for c,d in zip(old,new))
        metadata['warnings'].extend(warnings)
    return _display_track(p,r,aligned),metadata


def _display_words(p,english,plan):
    if p.get('action_mode'):return english
    folder=JOBS/p['id']
    path=folder/'original.json'
    if plan.get('caption_language','en')=='en' or p.get('language')=='en':
        track=languages.check_translation(english,read(path)) if path.exists() else english
    else:
        # Older projects only have words.json. Backfill once, never overwrite it.
        if not path.exists():
            decoded=source.transcribe(folder/'source.mp4',p['duration'],lambda _:None,
                                      language=p.get('language','auto'),original_only=True)
            write(path,decoded)
        track=read(path)
    return languages.display(track,plan)


def _display_track(p,r,english):
    folder=JOBS/p['id']
    stem=r['id']+'-'+str(r['rev'])
    displayed=_display_words(p,english,r['plan'])
    if displayed is not english:write(folder/(stem+'.english.json'),english)
    write(folder/(stem+'.words.json'),displayed)
    r['track']='/media/'+p['id']+'/'+stem+'.words.json'
    return displayed


def preview_captions(data):
    """Read a draft's selected track before committing a language or name change."""
    settings=languages.options(data)
    pid,rid=key(data['id']),key(data['rid'])
    def check():
        p=load(pid)
        r=reel(p,rid)
        if not r or type(data['rev']) is not int or data['rev']!=r['rev']:
            raise ValueError('This draft changed. Refresh before continuing.')
        if pid in active or has_busy(p) or r['state'] not in ('planned','review','failed'):
            raise ValueError('Wait for the current edit before changing caption language.')
        return p,r
    with LOCK:p,r=check()
    if not CAPTION_PREVIEW.acquire(blocking=False):
        raise ValueError('A language track is being prepared. Try again shortly.')
    try:
        folder=JOBS/pid
        name=Path(r.get('track') or '').name
        if re.fullmatch(rid+r'-\d+\.words\.json',name):
            raw=folder/name.replace('.words.json','.english.json')
            english=read(raw if raw.exists() else folder/name)
        else:
            from .subtitles import normalize
            english=normalize(read(folder/'words.json'),p.get('title',''))
        displayed=_display_words(p,english,settings)
        with LOCK:check()
        return dict(words=displayed)
    finally:
        CAPTION_PREVIEW.release()


@lru_cache(maxsize=12)
def _scan_windows(media,mtime,size,windows):
    """Reuse measurements across crop-only changes. Never cache decoded media."""
    from . import shots
    return shots.refined(media,[dict(start=a,end=b) for a,b in windows])


@lru_cache(maxsize=12)
def _camera_windows(media,mtime,size,windows,layout,follow,zoom):
    scan=_scan_windows(media,mtime,size,windows)
    return camera.apply(media,scan,layout,follow,zoom)


def _scan(media,cuts,plan=None):
    # Splitting for a crop fix should not change the sampled source windows.
    from . import shots
    stat=media.stat()
    args=(media,stat.st_mtime_ns,stat.st_size,tuple(shots.merged_windows(cuts)))
    if plan and plan.get('style_kind')!='highlights' and any(plan.get(k) for k in camera.OPTIONS):
        return _camera_windows(*args,plan.get('layout','standard'),
                               plan.get('follow_speaker',False),plan.get('smart_zoom',False))
    return _scan_windows(*args)


def preview_framing(data):
    """Read-only source-time suggestions. Never enqueue an edit or hold the project lock while decoding."""
    from . import shots
    pid=key(data['id'])
    def check():
        p=load(pid)
        r=reel(p,data['rid'])
        if not r or type(data['rev']) is not int or r['rev']!=data['rev']:
            raise ValueError('This draft changed. Refresh before continuing.')
        if pid in active or has_busy(p) or r['state'] not in ('planned','review','failed'):
            raise ValueError('Open a draft for editing after the current job finishes.')
        return p
    with LOCK:
        p=check()
        cuts=_clean_cuts(data['segments'],p['duration'])
        plan={**reel(p,data['rid'])['plan'],**camera.options(data)}
        if 'layout' in data:
            if data['layout'] not in styles.OPTIONS['layout']:
                raise ValueError('Choose a supported layout.')
            plan['layout']=data['layout']
    if not PREVIEW.acquire(blocking=False):
        raise ValueError('A framing preview is already being prepared. Try again shortly.')
    try:
        scan=_scan(JOBS/pid/'source.mp4',cuts,plan)
        if not scan['shots']:
            raise ValueError('No source frames found. Check the selected times.')
        rows=[]
        for i,cut in enumerate(cuts):
            # Retain individual suggestions even for a cut with a manual crop.
            auto=dict(start=cut['start'],end=cut['end'])
            rows.extend(dict(shot,cut=i) for shot in shots.schedule(scan,[auto]))
        with LOCK:check()
        response=dict(shots=rows)
        if scan.get('camera_warning'):
            response['camera_warning']=scan['camera_warning']
        return response
    finally:
        PREVIEW.release()


def encode(p,r,words,progress):
    from .render import render
    from .subtitles import apply, normalize
    folder=JOBS/p['id']
    filename=r['id']+'-'+str(r['rev'])
    video=folder/(filename+'.mp4')
    plan=r['plan']
    auto=r.get('auto_edit')
    metadata={}
    if auto:
        from . import finishing
        media=folder/'source.mp4'
        progress(0.)
        aligned,metadata=_prepare_speech(p,r,words,lambda v:progress(.22*v))
        try:
            scan=_scan(media,plan['segments'],plan)
            if scan.get('camera_warning'):
                metadata['warnings'].append(scan['camera_warning'])
        except ValueError:
            scan=read(folder/'shots.json') if (folder/'shots.json').is_file() else dict(shots=[])
            # Keep the cached focus but never promote an unverified thumbnail
            # edge to a stack when the full-resolution check was unavailable.
            for shot in scan['shots']:
                if shot.pop('split',None) is not None:
                    shot.update(framing='fit',focus=None)
            metadata['warnings'].append('Could not check for split screens. Review the framing.')
        decisions=finishing.decisions(plan,scan,aligned if not plan.get('subtitle_edits') else ())
        words=aligned
        plan={**plan,'_shots':decisions['schedule'],'_reveal':True,'_cover':decisions['cover'],
              '_hold_at':decisions['hold']}
        if decisions['hold'] is not None:
            metadata['held_picture']=round(plan['segments'][-1]['end']-decisions['hold'],3)
        metadata['shots']=len(decisions['schedule'])
        metadata['keyframes']=decisions['keys']
        metadata['framing_version']=2
        if plan.get('framing','auto')=='auto' and any(
                s.get('split_reason')=='uncertain' for s in decisions['schedule']):
            metadata['warnings'].append('Possible split screen kept wide. Check the shot preview under Cuts.')
    else:
        words=_display_track(p,r,normalize(words,p.get('title','')))
        # Older projects lack the automatic editing pass. Keep their existing
        # dialogue and title treatment while honoring newly previewed crops.
        from . import finishing
        try:
            scan=_scan(folder/'source.mp4',plan['segments'],plan)
            plan={**plan,'_shots':finishing.decisions(plan,scan)['schedule']}
        except ValueError:
            pass
    result=render(folder/'source.mp4',words,apply(words,plan),video,
                  (lambda v:progress(.25+.70*v)) if auto else progress)
    streams,d=source.probe(video)
    if ('audio' not in streams or 'video' not in streams or not 0<d<60 or
            (streams['video']['width'],streams['video']['height'])!=(1080,1920)):
        raise ValueError('Check the selected length, picture and audio.')
    url='/media/'+p['id']+'/'+filename
    if auto:
        finishing.storyboard(video,metadata['keyframes'])
        metadata.update(result)
        if result['shown']<result['words'] or result['late']:
            if result.get('highlight_issues') and all(x['protected'] for x in result['highlight_issues']):
                metadata['warnings'].append('Some highlights were held back to protect source text.')
            else:
                metadata['warnings'].append('Some highlights were hidden or delayed by source text or short word timings.')
        r.update(checks=metadata,track=url+'.words.json',strip=url+'.frames.jpg')
        progress(1.)
    r.update(state='review',duration=d,video=url+'.mp4',poster=url+'.jpg',digest=digest(video),
             normalized_subtitles=True,error='',build=BUILD,renderer=RENDERER,
             render_info=dict(revision=r['rev'],opening=plan.get('opening','classic'),
                              hook=plan.get('hook') or plan.get('title',''),
                              framing=result.get('layouts',[]) if isinstance(result,dict) else [],
                              language=('none' if isinstance(result,dict) and result.get('shown')==0
                                        else 'manual' if p.get('action_mode')
                                        else plan.get('caption_language','en'))))
    stats=r.setdefault('workflow',{})
    stats['renders']=stats.get('renders',0)+1
    r.pop('story',None)


def render_selected(pid,report):
    """One worker for exactly the marked stories. A failed sibling is never retried here."""
    p=load(pid)
    pending=[r for r in p['reels'] if r['state']=='rendering']
    words=[] if p.get('action_mode') else read(JOBS/pid/'words.json')
    for i,r in enumerate(pending):
        def step(v):
            report(f'Rendering selection {i+1} of {len(pending)}',(i+v)/len(pending))
        try:
            encode(p,r,words,step)
        except Exception as exc:
            traceback.print_exc()
            r.update(state='failed',error=str(exc)[:400] or 'Render failed.')
        save(p)


def _queue_selection(p,selected):
    if not p.get('preview_first') or p['state']!='ready' or not isinstance(selected,list) or not 1<=len(selected)<=5:
        raise ValueError('Choose one to five planned stories from a ready project.')
    for item in selected:
        r=reel(p,item['rid'])
        if (not r or r['state']!='planned' or type(item['rev']) is not int or r['rev']!=item['rev']):
            raise ValueError('Selection changed or repeated. Review the shortlist again.')
        # Move past the initial alignment pass. Never adjust reviewed boundaries.
        r.update(rev=r['rev']+1,state='rendering',error='')
    save(p)
    try:
        enqueue(p['id'],render_selected)
    except Exception:
        for item in selected:
            reel(p,item['rid']).update(rev=item['rev'],state='planned')
        save(p)
        raise ValueError('Could not start the render. Your shortlist is unchanged.')


def _story_track(p,r,plan):
    # Reuse the exact preview track, including its clock. Never backfill a source
    # transcription here because save and edit run under the project lock.
    folder=JOBS/p['id']
    name=Path(r.get('track') or '').name
    if not re.fullmatch(r['id']+r'-\d+\.words\.json',name):
        name='words.json'
    raw=folder/name.replace('.words.json','.english.json')
    english=read(raw if raw.exists() else folder/name)
    if (plan.get('caption_language','en')!='en' and p.get('language')!='en'
            and not (folder/'original.json').exists()):
        raise ValueError('Preview the selected caption language first.')
    return english, _display_words(p,english,plan)


def _check_story(p,r,plan,displayed=None):
    from . import editor
    folder=JOBS/p['id']
    track=r.get('track','').rsplit('/',1)[-1]
    if not re.fullmatch(r['id']+r'-\d+\.words\.json',track):
        track='words.json'
    words=[] if p.get('action_mode') else (displayed if displayed is not None else read(folder/track))
    reserved=[s for item in p['reels'] if item!=r for s in item['plan']['segments']]
    editor.check_story_edit(words,plan['segments'],r['plan']['segments'],reserved,
                            chronological=r['plan'].get('style_kind')=='meme',action_mode=p.get('action_mode'))
    return editor.story_preview(words,plan['segments'])


def redo(pid,report,rid):
    p=load(pid)
    encode(p,reel(p,rid),read(JOBS/pid/'words.json'),lambda v:report('Rendering changes',v))
    save(p)


def clean_plan(data,p):
    from .subtitles import intervals
    plan=camera.options(data)
    if 'caption_language' in data or 'glossary' in data:
        plan.update(languages.options(data))
    if 'layout' in data:
        if data['layout'] not in styles.OPTIONS['layout']:raise ValueError('Choose a supported layout.')
        plan['layout']=data['layout']
    if 'cover_subtitles' in data:
        if type(data['cover_subtitles']) is not bool:raise ValueError('Choose a subtitle mode.')
        plan['cover_subtitles']=data['cover_subtitles']
    if 'caption_positions' in data:
        from .review import positions
        plan['caption_positions']=positions(data['caption_positions'],p['duration'])
    if 'subtitle_edits' in data:
        plan['subtitle_edits']=intervals(data['subtitle_edits'],p['duration'],with_text=True)
    if 'subtitle_versions' in data:
        versions=data['subtitle_versions']
        if not isinstance(versions,dict) or any(k not in languages.LANGUAGES or
                k==plan.get('caption_language','en') for k in versions):
            raise ValueError('Choose valid alternate caption languages.')
        plan['subtitle_versions']={k:intervals(v,p['duration'],with_text=True) for k,v in versions.items()}
    if 'embedded_ranges' in data:
        spans=data['embedded_ranges']
        plan['embedded_ranges']=None if spans is None else intervals(spans,p['duration'])
    for k,n in dict(title=120,hook=100,takeaway=150,credit=80,caption=2200).items():
        v=str(data.get(k,'')).strip()
        if len(v)>n or (not v and k not in ('credit','takeaway')):raise ValueError(f'Check {k} (maximum {n} characters).')
        plan[k]=v
    if 'opening' in data:
        if data['opening'] not in ('classic','ticket','none'):
            raise ValueError('Choose a supported opening style.')
        plan['opening']=data['opening']
    if data.get('framing') not in ('auto','left','center','right','fit') or not re.fullmatch('#[0-9a-fA-F]{6}',data.get('accent','')):
        raise ValueError('Invalid framing or color.')
    plan.update(framing=data['framing'],accent=data['accent'])
    return dict(plan,segments=_clean_cuts(data.get('segments',[]),p['duration']))


def _clean_cuts(segments,duration):
    if not isinstance(segments,list) or not 1<=len(segments)<=60:
        raise ValueError('Choose between 1 and 60 cuts.')
    cuts=[]
    for c in segments:
        a,b=float(c['start']),float(c['end'])
        if not 0<=a<b<=duration+.05 or b-a<.2-1e-8: raise ValueError('Check the start and end of each cut.')
        cuts.append(dict(start=a,end=b))
        if c.get('framing'):
            if c['framing'] not in ('auto','left','center','right','fit','panel','portrait',*vertical.STACK_MODES):
                raise ValueError('Invalid cut framing.')
            cuts[-1]['framing']=c['framing']
        if 'split_fraction' in c:
            split = c['split_fraction']
            if (c.get('framing') not in vertical.STACK_MODES or
                    type(split) not in (int,float) or not .25 <= split <= .75):
                raise ValueError('Choose a left panel width between 25% and 75% for a stacked cut.')
            cuts[-1]['split_fraction'] = split
    if sum(c['end']-c['start'] for c in cuts)>54.001:
        raise ValueError('Select up to 54 seconds of speech. Studio reserves the last seconds for your closing line.')
    return cuts


def publication_failure(p,r,exc):
    """Only definite pre-submission failures can return to the approval screen."""
    attempt=r.setdefault('delivery',{})
    if r['state']=='published':
        r['error']='The post was confirmed. Check the saved link before doing anything else.'
        return
    receipt=instagram.receipt_for(r['digest'])
    if delivery.confirmed(r,receipt):
        delivery.complete(p,r,receipt.get('permalink',''),media_id=receipt['id'])
        return
    unsure=bool(receipt or isinstance(exc,instagram.UncertainPublishError)
                or attempt.get('phase')=='submitting')
    attempt['phase']='uncertain' if unsure else 'held'
    message=str(exc) if isinstance(exc,(instagram.PublishError,ValueError)) else (
        'Could not verify the result. Check Instagram.' if unsure else
        'Upload stopped before sharing. Check the approved export and connection.')
    r.update(state='uncertain' if unsure else 'approved',error=message[:450])


def queue_publication(p,r,url):
    """Called under LOCK. The event is committed before the worker runs."""
    if not instagram.status()['configured']:
        raise ValueError('Meta publishing is disconnected. Leave this export on hold.')
    delivery.verify(p,r)
    delivery.ensure_unique(p,r)
    attempt=dict(id=uid(),account=instagram.USERNAME,phase='queued',
                 approved=r['approved'],revision=r['rev'],queued_at=time.time())
    r.pop('container',None)
    r.update(state='queued',delivery=attempt,error='')
    save(p)
    try:
        enqueue(p['id'],upload,r['id'],url,attempt['id'],publishing=True)
    except Exception as exc:
        publication_failure(p,r,exc)
        save(p)
        raise ValueError('Could not start delivery. Check this export before trying again.') from exc


def upload(pid,report,rid,url,attempt_id=None):
    """Only a new, distinct, approved event can submit. No implicit network retries."""
    def checked(state):
        p=load(pid)
        r=reel(p,rid)
        event=r.get('delivery',{})
        if (not attempt_id or event.get('id')!=attempt_id or r['state']!=state or
                event.get('account')!=instagram.USERNAME or event.get('revision')!=r['rev']
                or event.get('approved')!=r.get('approved')):
            raise instagram.PublishError('The publication request is stale. Check this approval.')
        try:
            folder=delivery.verify(p,r)
            delivery.ensure_unique(p,r)
        except (ValueError,OSError) as exc:
            raise instagram.PublishError('The approved files or publication history changed. Check the export.') from exc
        return p,r,folder
    def container(value):
        with LOCK:
            p=load(pid)
            r=reel(p,rid)
            if r['state']!='posting' or r['delivery']['id']!=attempt_id:
                raise instagram.PublishError('The publication request changed.')
            r['container']=value
            r['delivery']['phase']='processing'
            save(p)
    def before_publish():
        with LOCK:
            p,r,_=checked('posting')
            if r['delivery']['phase']!='processing':
                raise instagram.PublishError('Unexpected publication stage.')
            r['delivery']['phase']='submitting'
            save(p)
    with LOCK:
        p,r,folder=checked('queued')
        if not instagram.status()['configured']:
            raise instagram.PublishError('Meta publishing disconnected before upload.')
        r.update(state='posting')
        r['delivery']['phase']='uploading'
        save(p)
    report('Checking account and recent Reels',.02)
    result=instagram.publish(folder/'Reel.mp4',r['plan']['caption'],
                lambda v:report('Publishing to @'+instagram.USERNAME,v),container,url,
                expected_digest=r['digest'],before_publish=before_publish)
    with LOCK:
        p=load(pid)
        r=reel(p,rid)
        if r['state']!='posting' or r['delivery']['id']!=attempt_id:
            raise instagram.UncertainPublishError('Publication changed. Check Instagram.')
        link=result.get('permalink','')
        if link:
            try:delivery.ensure_unique(p,r,link=link)
            except ValueError:link=''
        delivery.complete(p,r,link,media_id=result['id'])


def refresh_link(pid,report,rid):
    p=load(pid)
    r=reel(p,rid)
    report('Looking up the published Reel',.4)
    try:
        link=instagram.resolve_permalink(r['media_id'])
        if not link:raise ValueError('Link is not available yet. Check the profile.')
        with LOCK:
            delivery.ensure_unique(p,r,link=link)
            delivery.complete(p,r,link,media_id=r['media_id'])
    except Exception:
        r['error']='The post is confirmed but its link is unavailable. Check Instagram or refresh the link later.'
        save(p)


def require_target(d,r):
    if not instagram.USERNAME or d.get('target')!=instagram.USERNAME or d.get('digest')!=r.get('digest'):
        raise ValueError('Check the destination and exact reviewed video before publishing.')
    config=instagram.status()
    if not config['configured']:
        raise ValueError('Meta publishing is disconnected. No upload was started.')
    url=str(d.get('url') or '').strip()
    if config.get('requires_video_url'):
        if not url.startswith('https://'):
            raise ValueError('Instagram Login requires the HTTPS URL of this exact MP4.')
    elif url:raise ValueError('Local delivery does not use a video URL.')
    return url


def _edit_data(d,p,r):
    plan=clean_plan(d['plan'],p)
    previous={'caption_positions':[],'follow_speaker':False,'smart_zoom':False,
              'opening':'classic','layout':'standard','subtitle_edits':[],'cover_subtitles':False,
              'caption_language':'en','glossary':'',**r['plan']}
    if plan.get('caption_language',previous['caption_language'])!=previous['caption_language']:
        saved=dict(previous.get('subtitle_versions',{}))
        saved[previous['caption_language']]=previous['subtitle_edits']
        plan.setdefault('subtitle_edits',saved.pop(plan['caption_language'],[]))
        plan.setdefault('subtitle_versions',saved)
        r['plan'].pop('subtitle_words',None)
    return plan,previous


def action(d):
    pid=key(d.get('id'))
    with LOCK:
        p=load(pid)
        if pid in active or has_busy(p):raise ValueError('Wait for the current job to finish.')
        op=d.get('op')
        if op=='render_selected':
            return _queue_selection(p,d.get('selected'))
        if op=='resume' and p['state']=='error':
            if not p['reels'] and 'style_reference' in d:
                previous=p.get('style_request',{})
                p['style_request']=styles.request(dict(style_kind=previous.get('kind','auto'),
                    topic=previous.get('topic','auto'),layout=previous.get('layout','auto'),
                    style_reference=d['style_reference'],use_preferences=previous.get('use_preferences',True)))
            p.update(state='working',error='',focus=str(d.get('focus',p['focus']))[:350])
            save(p)
            enqueue(pid,process)
            return
        r=reel(p,d.get('rid'))
        if not r or type(d.get('rev')) is not int or d['rev']!=r['rev']:
            raise ValueError('This draft changed. Refresh before continuing.')
        state=r['state']
        if op=='skip' and state in ('planned','review'):
            reason=d.get('reason')
            if reason not in ('opening','payoff','context','framing','captions','other'):
                raise ValueError('Choose a reason to skip this story.')
            stats=r.setdefault('workflow',{})
            stats.update(skipped_from=state,rejection_reason=reason,rejections=stats.get('rejections',0)+1)
            r.update(state='skipped',rev=r['rev']+1)
        elif op=='restore' and state=='skipped' and r.get('workflow',{}).get('skipped_from') in ('planned','review'):
            r.update(state=r['workflow'].pop('skipped_from'),rev=r['rev']+1)
        elif op=='save_story' and state=='planned' and p.get('preview_first'):
            plan,previous=_edit_data(d,p,r)
            alternate=any(plan.get(k,previous[k])!=previous[k] for k in ('caption_language','glossary'))
            english,displayed=_story_track(p,r,{**previous,**plan}) if alternate else (None,None)
            r['story']=_check_story(p,r,plan,displayed)
            r['plan'].update(plan)
            r['rev']+=1
            if alternate:_display_track(p,r,english)
        elif op=='edit' and state in ('planned','review','failed','approved'):
            plan,previous=_edit_data(d,p,r)
            if p.get('preview_first') and r['plan']['segments']!=plan['segments']:
                alternate=any(plan.get(k,previous[k])!=previous[k] for k in ('caption_language','glossary'))
                displayed=_story_track(p,r,{**previous,**plan})[1] if alternate else None
                _check_story(p,r,plan,displayed)
            rerender=state in ('failed','planned') or d.get('rerender') is True or any(
                previous.get(k)!=v for k,v in plan.items() if k not in ['caption','title'])
            r['plan'].update(plan)
            r.update(state='rendering' if rerender else 'review',error='',rev=r['rev']+1)
            for k in ('approved','export','approval','delivery','container'):
                r.pop(k,None)
            if rerender:
                for k in ('video','poster','digest','duration','track','strip','checks','build','renderer','render_info'):
                    r.pop(k,None)
                save(p)
                enqueue(pid,redo,r['id'])
                return
        elif op=='approve' and state=='review':
            if p['kind']=='practice':raise ValueError('Practice edits cannot be queued.')
            if d.get('rights') is not True:raise ValueError('Confirm that you reviewed the edit and can share it.')
            publish_now=d.get('publish') is True
            if publish_now:
                url=require_target(d,r)
            delivery.ensure_unique(p,r)
            delivery.export(p,r)
            r.setdefault('workflow',{}).setdefault('first_approved',r['approved'])
            if publish_now:
                queue_publication(p,r,url)
                return
            r['delivery']=dict(phase='held',account=instagram.USERNAME)
        elif op=='revoke' and state=='approved':
            r.update(state='review',rev=r['rev']+1,error='')
            for k in ('approved','export','approval','delivery','container'):
                r.pop(k,None)
        elif op=='publish' and state=='approved' and p['kind']!='practice':
            url=require_target(d,r)
            if not r.get('approval'):
                raise ValueError('This older export needs a fresh review and approval before publishing.')
            queue_publication(p,r,url)
            return
        elif (op=='refresh_link' and state=='published' and r.get('media_id')
              and not r.get('permalink') and instagram.status()['configured']):
            enqueue(pid,refresh_link,r['id'],publishing=True)
            return
        elif op=='link' and (state in ('approved','uncertain') or
                             (state=='published' and not r.get('permalink'))):
            if p['kind']=='practice':raise ValueError('Practice edits cannot be published.')
            url=d.get('url','').strip()
            delivery.ensure_unique(p,r,link=url)
            r['manual']=True
            delivery.complete(p,r,url,media_id=r.get('media_id',''),method=r.get('method','manual'))
            return
        else:raise ValueError('That action is unavailable for this draft.')
        save(p)
