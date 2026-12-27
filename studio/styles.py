"""Local, reversible editorial preferences. No approval or publication side effects."""
import re
import time
from pathlib import Path
from . import style_links, topics

PRESETS = {
    'meme':       ('Meme / comedy','fast','none','natural','Let the setup breathe. Keep the punchline and the reaction together.'),
    'podcast':    ('Podcast / interview','balanced','classic','natural','Lead with the central question. Include the answer and the speaker’s qualification.'),
    'explainer':  ('Explainer','relaxed','classic','takeaway','Show the evidence and its limits. End with a grounded answer.'),
    'story':      ('Story','balanced','classic','natural','Keep the setup, turning point and resolution in order.'),
    'highlights': ('Highlights','fast','none','natural','Show the decisive moment, a little setup and the immediate reaction.'),
}
OPTIONS={'pace':('fast','balanced','relaxed'),'opening':('classic','none','ticket'),
         'ending':('natural','takeaway'),'caption_words':(3,4,6),'caption_band':('auto','middle','lower'),
         'layout':tuple(k for k in topics.LAYOUTS if k!='auto')}
MAX_ENTRIES=100


def classify(words,title='',focus=''):
    """Prefer transcript evidence. Titles break ties, e.g. a podcast about sport."""
    spoken=' '.join(w['text'] for w in words).casefold()
    labels=(title+' '+focus).casefold()
    patterns={
        'meme':r'\b(?:punchline|jokes?|roast(?:ing)?|memes?|comedy|hilarious|laugh(?:ter|ing)?|funniest|prank)\b',
        'podcast':r'\b(?:podcast|guest|interview|you said|you mentioned|tell me|did you|do you|you think|your experience|talk me through)\b',
        'explainer':r'\b(?:evidence|research|data|studies|study|researchers|results|measure|experiment|science|explained|debunked)\b',
        'story':r'\b(?:one day|years ago|once upon|i remember|it started|that night|what happened|the next day|my story|suddenly|finally)\b',
        'highlights':r'\b(?:trailer|teaser|highlights?|goals?|last minute|the crowd|match point|wickets?|touchdown|knockout|final lap|replay|finishes|scores(?=!))\b',
    }
    scores={}
    for key,pattern in patterns.items():
        matches=re.findall(pattern,spoken)
        scores[key]=min(8,len(matches))+len(set(matches))+min(4,2*len(re.findall(pattern,labels)))
    if spoken.count('?')>=3 and re.search(r"\b(i|we|you)\b",spoken):
        scores['podcast']+=2
    return max(scores,key=scores.get) if any(scores.values()) else 'explainer'


def _load():
    from . import projects as db
    file=db.DATA/'style-library.json'
    return db.read(file) if file.is_file() else []


def _save(entries):
    from . import projects as db
    if len(entries)>MAX_ENTRIES:raise ValueError('The style library is full. Forget an older example first.')
    db.write(db.DATA/'style-library.json',entries)


def _kind(value,auto=False):
    if not isinstance(value,str) or (value not in PRESETS and not (auto and value=='auto')):
        raise ValueError('Choose a supported video type.')
    return value


def request(data):
    """Bind a new project to an explicit reference, never a project or post action."""
    from . import projects as db
    kind=_kind(data.get('style_kind','auto'),True)
    ref=data.get('style_reference') or ''
    if ref:
        with db.LOCK:
            example=_find(_load(),db.key(ref))
            if not example['usable']:raise ValueError('Add an editing note or a readable video for this reference.')
            if kind=='auto':kind=example['kind']
    use=data.get('use_preferences',True)
    if type(use) is not bool:raise ValueError('Check the preference selection.')
    result=dict(kind=kind,reference=ref,use_preferences=use)
    for field,choices in [('topic',topics.TOPICS),('layout',topics.LAYOUTS)]:
        choice=data.get(field,'auto')
        if not isinstance(choice,str) or choice not in choices:raise ValueError('Choose a supported '+field+'.')
        if choice!='auto':result[field]=choice
    return result


def _find(items,key):
    for item in items:
        if item['id']==key:return item
    raise ValueError('Style example unavailable. Choose another or remove the selection.')


def profile(kind,entries,selected='',use=True,*,topic=None,layout='auto'):
    _,pace,opening,ending,_=PRESETS[_kind(kind)]
    values=dict(kind=kind,pace=pace,opening=opening,ending=ending,caption_band='auto')
    active=[e for e in entries if use and e['kind']==kind and e['remember'] and e['id']!=selected and e['usable']]
    if selected:
        choice=_find(entries,selected)
        if not choice['usable']:raise ValueError('The reference has no measurements or editing notes.')
        active.append(choice)
    notes=[]
    metrics=None
    reference_layout=''
    specified=set()
    for entry in active:
        overrides=entry['settings']
        specified.update(overrides)
        reference_layout=topics.reference_layout(entry) or reference_layout
        values.update(overrides)
        if entry.get('metrics') and entry['match']:
            metrics=entry['metrics']
        if entry['note']:notes.append(entry['note'])
    values.setdefault('caption_words',{'fast':3,'balanced':4,'relaxed':6}[values['pace']])
    values['hook_seconds']={'fast':1.9,'balanced':2.65,'relaxed':3.3}[values['pace']]
    values.update(notes=notes[-4:],reference=metrics,example_count=len(active))
    if topic is not None:
        resolved=topics.choose(kind,topic,layout,reference_layout)
        values.update(topic=topic,layout=resolved)
        if resolved!='standard' or topic!='source':
            if 'opening' not in specified:values['opening']='classic'
            if 'caption_words' not in specified:
                values['caption_words']=3 if resolved in ('speaker','reaction') else 4
            if 'ending' not in specified and topic=='fitness':values['ending']='takeaway'
            if 'ending' not in specified and resolved in ('speaker','reaction'):values['ending']='natural'
    return values


def resolve(p,words,*,cuts=None,entries=None):
    from . import projects as db,editor
    req=p.get('style_request') or dict(kind='auto',reference='',use_preferences=True)
    if entries is None:
        with db.LOCK:entries=_load()
    lines=editor._lines(words)
    if cuts is not None:
        lines=[line for line in lines if any(line.start<cut['end'] and line.end>cut['start'] for cut in cuts)]
    requested=req.get('topic','auto')
    topic=topics.supported(lines,requested)
    kind=req['kind']
    if kind=='auto':
        usable=[dict(text=line.text) for line in lines if not line.excluded]
        kind=classify(usable,p.get('title',''),p.get('focus',''))
        if topic=='fitness':kind='explainer'
        elif topic=='mindset':kind='podcast'
        elif topic=='relatable' and topics.comic_scene(lines):kind='meme'
        elif topic=='relatable' and kind not in ('meme','story','podcast'):kind='story'
        elif cuts and topic=='source' and (p.get('style') or {}).get('kind')=='podcast':
            kind='podcast'
    settings=profile(kind,entries,req['reference'],req['use_preferences'],
                     topic=topic if lines else None,layout=req.get('layout','auto'))
    if kind=='highlights' and not settings['example_count'] and lines:
        settings['opening']='classic'
    if requested!='auto':settings['topic_requested']=requested
    return settings


def apply(plan,style):
    for field in ('caption_words','caption_band','opening','hook_seconds'):
        plan[field]=style[field]
    for field in ('topic','topic_requested','layout'):
        if field in style:plan[field]=style[field]
    plan['style_kind']=style['kind']
    if (style['kind']=='highlights' or plan.get('layout') in ('reaction','podcast','fitness')) and plan['opening']=='classic':
        # A fast cut can still need a longer read on a multiword opening.
        read_time=min(3.5,.35*len(plan.get('hook','').split()))
        plan['hook_seconds']=round(max(plan['hook_seconds'],read_time),2)
    if style['ending']=='natural':plan['takeaway']=''
    if style['kind'] in ('meme','highlights') or style.get('layout','standard')!='standard':
        plan['credit']=''


def snapshot():
    entries=_load()
    return dict(entries=[dict(e,suggested_layout=topics.reference_layout(e)) for e in reversed(entries)],
                topics=topics.TOPICS,layouts=topics.LAYOUTS,profiles={
        kind:dict(profile(kind,entries),label=spec[0],advice=spec[-1]) for kind,spec in PRESETS.items()})


def _draft(d):
    from . import projects as db
    p=db.load(d.get('id'))
    r=db.reel(p,d.get('rid'))
    if (not r or not r.get('video') or type(d.get('rev')) is not int or r['rev']!=d['rev']
            or r['state'] not in ('review','approved','published')):
        raise ValueError('This edit changed or is still being prepared. Refresh before giving feedback.')
    return p,r


def _inspect(d):
    from . import projects as db, reference
    with db.LOCK:p,r=_draft(d)
    path=db.JOBS/p['id']/Path(r['video']).name
    if db.digest(path)!=r['digest']:raise ValueError('The reviewed MP4 changed. Refresh the draft first.')
    plan=r['plan']
    kind=plan.get('style_kind') or (p.get('style') or {}).get('kind')
    if kind not in PRESETS:
        track=db.JOBS/p['id']/'words.json'
        words=[w for w in db.read(track) if any(s['start']<=w['start']<s['end'] for s in plan['segments'])] if track.exists() else []
        kind=classify(words,plan['title'],p.get('focus',''))
    metrics=reference.analyze(path)
    settings=dict(opening=plan.get('opening','classic'),ending='takeaway' if plan.get('takeaway') else 'natural',
                  caption_words=plan.get('caption_words',6),caption_band=plan.get('caption_band','auto'))
    if plan.get('layout'):settings['layout']=plan['layout']
    return dict(kind=kind,metrics=metrics,settings=settings,name=plan['title'],digest=r['digest'])


def _text(d,k,limit):
    value=d.get(k,'')
    if not isinstance(value,str) or len(value)>limit:raise ValueError(f'Check {k} (up to {limit} characters).')
    return ' '.join(value.split())


def _settings(d):
    opts=d.get('settings',{})
    if not isinstance(opts,dict):raise ValueError('Invalid editing preferences.')
    for k,v in opts.items():
        if k not in OPTIONS or v not in OPTIONS[k] or type(v)!=type(OPTIONS[k][0]):
            raise ValueError('Choose supported editing preferences.')
    return opts


def _measure(d):
    from . import projects as db, reference
    if d.get('file'):
        path=db.INBOX/db.key(d['file'])
        if d.get('authorized') is not True:
            raise ValueError('Use a reference video you are authorized to analyze.')
        try:
            url=style_links.canonical(d['url']) if d.get('url') else ''
            return url,reference.analyze(path),'upload',''
        finally:
            path.unlink(missing_ok=True)
    if not d.get('url'):raise ValueError('Paste a Reel link or choose a local example.')
    url=style_links.canonical(d['url'])
    try:
        metrics,origin=style_links.from_link(url)
        return url,metrics,origin,''
    except ValueError:
        return url,None,'link',style_links.BLOCKED


def action(d):
    """Inspect and save preferences outside project files, even for published edits."""
    from . import projects as db
    op=d.get('op')
    if op=='inspect':return _inspect(d)
    if op in ('forget','remember'):
        with db.LOCK:
            entries=_load()
            entry=_find(entries,db.key(d['entry']))
            if op=='forget':
                entries.remove(entry)
            else:
                if not entry['usable'] or type(d.get('remember')) is not bool:
                    raise ValueError('Add notes or a readable video before using this example.')
                entry['remember']=d['remember']
                if entry['remember']:
                    entries.remove(entry)
                    entries.append(entry)
            _save(entries)
            return snapshot()
    if op not in ('feedback','reference'):raise ValueError('Unknown style action.')
    kind=_kind(d.get('kind'))
    note=_text(d,'note',420)
    settings=_settings(d)
    remember=d.get('remember',op=='feedback')
    match=d.get('match',True)
    if type(remember) is not bool or type(match) is not bool:
        raise ValueError('Check the learning preferences.')
    url=error=''
    base={}
    if op=='feedback':
        report=_inspect(d)
        name,metrics,origin=report['name'],report['metrics'],'edit'
        if match:base.update(report['settings'])
    else:
        name=_text(d,'name',120)
        url,metrics,origin,error=_measure(d)
        if not name:name='Reel '+url.split('/')[-2] if url else PRESETS[kind][0]+' reference'
    if match and metrics:
        base['pace']=metrics['pace']
        if origin!='edit' and metrics['caption_band'] in ('middle','lower'):
            base['caption_band']=metrics['caption_band']
    base.update(settings)
    usable=bool(base or note)
    if not usable and not error:raise ValueError('Choose a preference or describe what to change.')
    item=dict(id=db.uid(),time=time.time(),kind=kind,origin=origin,name=name,settings=base,overrides=settings,note=note,
              match=match,url=url,metrics=metrics,warning=error,usable=usable,remember=remember and usable)
    with db.LOCK:
        entries=_load()
        if op=='feedback':
            _,r=_draft(d)
            if report['digest']!=r['digest']:raise ValueError('The edit changed during analysis.')
            item.update(reel=r['id'],revision=r['rev'])
        # Replacing the same lesson never gives it extra weight. New examples
        # get a new ID so a queued request cannot silently change references.
        def same(e):
            return e['kind']==kind and (bool(url and e['url']==url) or
                  (op=='feedback' and e.get('reel')==item['reel'] and e.get('revision')==item['revision']))
        previous=next((e for e in entries if same(e)),None)
        if previous and not metrics and previous['metrics']:
            raise ValueError('Could not refresh this Reel. The previous analysis is still saved.')
        _save([e for e in entries if not same(e)]+[item])
        return snapshot()
