"""Edit one draft on the source clock. The shared transcript is immutable."""
import re
from .captions import prepare_words


def normalize(words, title):
    """Only expand a misheard show name with corroboration from the source."""
    clean = prepare_words(words, {})
    if not re.search(r"\bshark\s+tank\b", title, re.I):
        return clean
    context = " ".join(w["text"] for w in clean)
    if not re.search(r"\bshark\s+tank\b", context, re.I):
        return clean
    result = []
    for w in clean:
        match = re.fullmatch(r"shak(?:tang|tank)([.,!?]?)", w['text'], flags=re.I)
        if match:
            middle = (w['start'] + w['end']) / 2
            result.extend([{**w, 'text':'Shark', 'end':middle, 'corrected':True},
                           {**w, 'text':'Tank'+match[1], 'start':middle, 'corrected':True}])
        else:
            result.append(w)
    return result


def intervals(items, duration, *, with_text=False):
    if not isinstance(items,list) or len(items)>150:
        raise ValueError('Use at most 150 subtitle intervals.')
    result=[]
    for item in items:
        a,b=float(item['start']),float(item['end'])
        if not 0<=a<b<=duration+.05 or b-a<.04:
            raise ValueError('Check subtitle times against the source.')
        entry=dict(start=a,end=b)
        if with_text:
            text=item['text']
            if not isinstance(text,str) or len(text)>300 or not text.strip():
                raise ValueError('Enter a subtitle of up to 300 characters.')
            entry['text']=' '.join(text.split())
        result.append(entry)
    result.sort(key=lambda i:i['start'])
    if any(a['end']>b['start'] for a,b in zip(result,result[1:])):
        raise ValueError('Subtitle intervals must not overlap.')
    return result


def apply(words,plan):
    """Replace by word midpoint just as the compositor selects cut boundaries."""
    edits=plan.get('subtitle_edits')
    if not edits:
        return plan
    updated=[]
    for word in prepare_words(words,plan):
        a,b=word['start'],word['end']
        middle=(a+b)/2
        if any(e['start']<=middle<e['end'] for e in edits):
            continue
        for e in edits:
            if a<e['end']<=middle:a=e['end']
            if middle<e['start']<b:b=e['start']
        updated.append({**word,'start':a,'end':b})
    for edit in edits:
        tokens=edit['text'].split()
        t=edit['start']
        length=sum(map(len,tokens))
        for i,token in enumerate(tokens):
            end=(t+(edit['end']-edit['start'])*len(token)/length
                 if i+1<len(tokens) else edit['end'])
            updated.append(dict(text=token,start=t,end=end,phrase_start=i==0))
            t=end
    return {**plan,'subtitle_words':sorted(updated,key=lambda w:w['start'])}
