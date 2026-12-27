"""Caption choices affect only the local display track, never story selection."""
from bisect import bisect_left, bisect_right
import re
import unicodedata

from .captions import prepare_words


LANGUAGES = ('en','roman','hi')
_HINDI = re.compile('[\u0900-\u097f]+')
_DIGITS = str.maketrans('०१२३४५६७८९','0123456789')
_LETTERS = dict(zip('कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहळ',
                    'k kh g gh ng ch chh j jh ny t th d dh n t th d dh n p ph b bh m y r l v sh sh s h l'.split()))
_NUKTA = dict(zip('कखगजडढफय','q kh gh z r rh f y'.split()))
_VOWELS = dict(zip('अआइईउऊऋएऐओऔऑऍािीुूृेैोौॉॅंँः',
                   'a aa i ee u oo ri e ai o au o e a i i u oo ri e ai o au o e n n h'.split()))
# Frequently spoken exceptions to letter-by-letter Hindi, including negatives.
_COMMON = {
    'मैं':'main','हूँ':'hoon','हूं':'hoon','है':'hai','हैं':'hain','नहीं':'nahi','नही':'nahi',
    'बिना':'bina','ना':'na','न':'na','मत':'mat','हाँ':'haan','हां':'haan','यह':'yeh','ये':'ye',
    'वह':'woh','वो':'woh','क्या':'kya','क्यों':'kyun','क्योंकि':'kyunki','कैसे':'kaise',
    'कोई':'koi','कहीं':'kahin','मेरे':'mere','हम':'hum','हमारे':'hamare','और':'aur','कभी':'kabhi',
    'समय':'samay','बहुत':'bahut','मुझे':'mujhe','रहा':'raha','चाहिए':'chahiye','सकता':'sakta',
    'करना':'karna','करते':'karte','करता':'karta','करने':'karne','करती':'karti','रखना':'rakhna',
    'आपको':'aapko','आपका':'aapka','आपकी':'aapki','उसको':'usko','उनको':'unko','इसका':'iska',
    'इसमें':'ismein','उसके':'uske','अपने':'apne','अपना':'apna','मैंने':'maine','कहते':'kehte',
    'आज':'aaj','हुआ':'hua','हुई':'hui','दिया':'diya','लिया':'liya','गया':'gaya','गए':'gaye',
    'होगा':'hoga','रुपये':'rupaye','एक':'ek','दो':'do','तीन':'teen','चार':'chaar','पाँच':'paanch',
    'पांच':'paanch','छह':'chhe','सात':'saat','आठ':'aath','नौ':'nau','दस':'das','हज़ार':'hazaar',
    'पैसे':'paise','फिर':'phir','भी':'bhi','में':'mein','बात':'baat','सही':'sahi','देखिए':'dekhiye',
    'दिए':'diye','लिये':'liye','लिए':'liye','किए':'kiye','किये':'kiye','हुए':'hue','लाया':'laaya',
    'किया':'kiya','आई':'aayi','आए':'aaye','आये':'aaye','गये':'gaye',
    'रहे':'rahe','रही':'rahi','वाले':'waale','सकते':'sakte','सकती':'sakti','कहना':'kehna',
    'आप':'aap','आपने':'aapne','आपसे':'aapse','मेरा':'mera','मेरी':'meri','जब':'jab',
    'साथ':'saath','तो':'toh','जो':'jo','लेकिन':'lekin','ज़्यादा':'zyada','ज्यादा':'zyada',
    'शार्क':'Shark','टैंक':'Tank','पॉडकास्ट':'podcast','गेस्ट':'guest','स्टार्टअप':'startup',
    'रिव्यू':'review','बिजनेस':'business','बिज़नेस':'business','कंपनी':'company','टीम':'team',
    'इमेज':'image','प्लेयर':'player','कॉमेडी':'comedy','टाइम':'time','फोटो':'photo',
    'रिएक्शन':'reaction','गेम':'game','गेमिंग':'gaming','स्कोर':'score','क्लिप':'clip',
    'वीडियो':'video','इंग्लिश':'English','इंडिया':'India','हिंदी':'Hindi','भारत':'Bharat',
}
_NEGATIVE = set("no not never none without cannot neither nor nahi nahin na nahiin bina mat नहीं नही बिना मत न ना".split())
_NUMBER = set(("zero one two three four five six seven eight nine ten hundred thousand million billion lakh crore "
               "ek do teen chaar paanch chhe saat aath nau das sau hazaar "
               "शून्य एक दो तीन चार पाँच पांच छह सात आठ नौ दस सौ हज़ार हजार लाख करोड़").split())
_EDGE = re.compile(r'''^([^\w\u0900-\u0963]*)(.*?)([.,!?;:'"’”)\]।॥]*)$''')


def _latin(match):
    token = match.group().translate(_DIGITS).replace('।','.').replace('॥','.')
    def convert(m):
        s = m.group()
        if s in _COMMON:return _COMMON[s]
        out=[]
        i=0
        while i<len(s):
            ch=s[i]
            i+=1
            if ch in _LETTERS:
                sound=_LETTERS[ch]
                if i<len(s) and s[i]=='़':
                    sound=_NUKTA.get(ch,sound)
                    i+=1
                out.append(sound)
                if i<len(s) and s[i]=='्':
                    i+=1
                elif i==len(s):
                    if len(out)==1:out.append('a')
                elif s[i] in _LETTERS or s[i] in 'ंँः':
                    out.append('a')
            elif ch not in '़्':
                out.append(_VOWELS.get(ch,ch))
        return ''.join(out)
    return _HINDI.sub(convert,token)


def roman(text):
    """Readable Roman Hindi. Retain the English words, digits and original punctuation."""
    return _HINDI.sub(_latin,unicodedata.normalize('NFC',text))


def _key(text):
    return unicodedata.normalize('NFC',_EDGE.fullmatch(text)[2]).casefold()


def _protected(key):
    if key in _NEGATIVE or key.replace('’',"'").endswith("n't"):return 'Check negative'
    if key in _NUMBER or any(c.isdecimal() for c in key):return 'Check number'


def has_negative(text):
    return any(_protected(_key(token)) == 'Check negative' for token in text.split())


def glossary(text):
    """Literal whole-word substitutions. Prefer the longest match and never chain edits."""
    if not isinstance(text,str) or len(text)>2000:
        raise ValueError('Use at most 2,000 characters in the name glossary.')
    entries={}
    for i,line in enumerate(text.splitlines(),1):
        if not line.strip():continue
        pair=line.split('=')
        if len(pair)!=2 or any(not 1<=len(p.split())<=5 or len(p.strip())>70 for p in pair):
            raise ValueError(f'Line {i} needs a heard name = preferred spelling, up to five words each.')
        heard,preferred=(p.split() for p in pair)
        if any(not word or _protected(word) or not all(c.isalpha() or unicodedata.category(c).startswith('M')
                or c in "-'’." for c in word) for word in map(_key,heard+preferred)):
            raise ValueError(f'Use only names on line {i}. Correct numbers and negatives against the audio.')
        if any(_EDGE.fullmatch(w)[1] or _EDGE.fullmatch(w)[3] for w in heard+preferred):
            raise ValueError(f'Leave leading and trailing punctuation out of glossary line {i}.')
        key=tuple(map(_key,heard))
        if key in entries:raise ValueError(f'Repeated name on glossary line {i}.')
        entries[key]=preferred
    return entries


def options(data):
    lang=data.get('caption_language','en')
    if lang not in LANGUAGES:raise ValueError('Choose English, Roman Hinglish or Hindi captions.')
    names=data.get('glossary','')
    glossary(names)
    return dict(caption_language=lang,glossary=names.strip())


def check_translation(english,original):
    """Flag a nearby missing digit sequence or negation. Never rewrite a translation."""
    def marker(word):
        key=_key(word['text']).translate(_DIGITS)
        if _protected(key)=='Check negative':return 'negative'
        return re.sub(r'[^0-9.]','',key) if any(c.isdecimal() for c in key) else None
    times=[w['start'] for w in english]
    markers=[marker(w) for w in english]
    result=list(english)
    for word in original:
        wanted=marker(word)
        if not wanted:continue
        a=bisect_left(times,word['start']-2.5)
        b=bisect_right(times,word['end']+2.5)
        if a<b and wanted not in markers[a:b]:
            nearest=min(range(a,b),key=lambda i:abs(times[i]-word['start']))
            label='negative' if wanted=='negative' else 'number'
            result[nearest]=dict(result[nearest],review_reason='Check translated '+label)
    return result


def display(track,plan):
    """Build a new display track. Timed corrections are applied afterwards."""
    language=plan.get('caption_language','en')
    names=glossary(plan.get('glossary',''))
    if language=='en' and not names:return track
    result=[]
    words=prepare_words([],{'subtitle_words':track})
    source_keys=[_key(w['text']) for w in words]
    previous=None
    for w in words:
        text=w['text']
        script='hi' if _HINDI.search(text) else 'en' if re.search('[a-zA-Z]',text) else None
        if previous and script and previous!=script:w['language_change']=True
        if script:previous=script
        if language=='roman':w['text']=roman(text)
    keys=[_key(w['text']) for w in words]
    limit=max(map(len,names),default=0)
    i=0
    while i<len(words):
        word=words[i]
        for n in range(min(limit,len(words)-i),0,-1):
            preferred=names.get(tuple(keys[i:i+n])) or names.get(tuple(source_keys[i:i+n]))
            if not preferred:continue
            phrase=words[i:i+n]
            if any(b['start']-a['end']>.45 or _EDGE.fullmatch(a['text'])[3]
                   for a,b in zip(phrase,phrase[1:])):continue
            prefix=_EDGE.fullmatch(word['text'])[1]
            suffix=_EDGE.fullmatch(phrase[-1]['text'])[3]
            start,end=word['start'],phrase[-1]['end']
            for j,token in enumerate(preferred):
                spelling=roman(token) if language=='roman' else token
                item=dict(phrase[min(j,n-1)],corrected=True,text=(prefix if j==0 else '')+spelling+
                          (suffix if j==len(preferred)-1 else ''))
                if n!=len(preferred):
                    item.update(start=start+j*(end-start)/len(preferred),end=start+(j+1)*(end-start)/len(preferred),
                                estimated_time=True)
                result.append(item)
            i+=n
            break
        else:
            warning=_protected(keys[i])
            if warning:word['review_reason']=warning
            result.append(word)
            i+=1
    return result
