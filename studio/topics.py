"""Topic and layout choices for new edits. No engagement counts enter this module."""
import re

TOPICS = {
    'auto': 'Auto · match the footage',
    'relatable': 'Relatable joke or story',
    'fitness': 'Practical fitness question',
    'mindset': 'Self-improvement',
    'source': 'General · follow the source',
}
LAYOUTS = {
    'auto': 'Auto · match the reference or topic',
    'reaction': 'Question above reaction',
    'fitness': 'Fitness demonstration',
    'speaker': 'Centered speaker · fixed headline',
    'podcast': 'Podcast close-up · red emphasis',
    'standard': 'Original Studio layout',
}
# Require more than one cue. A passing mention of a gym or a goal is too little.
# Topic context is local so a separate brain study is not labelled a workout.
_CUES = {
    'fitness': (
        r'workouts?|working out|work out|training|gym|lifting|lift weights?|resistance|exercise[sd]?|running|sprints?',
        r'muscles?|lean mass|strength|endurance|weights?|reps?|repetitions?|push[\s-]?ups?|squats?|sets of|hypertrophy',
        r'creatine|protein|supplements?|hydration|recovery|body fat|water weight',
    ),
    'mindset': (
        r'habits?|self[\s-]?(?:discipline|control|improvement|doubt)|discipline|mindset|motivated|motivation|procrastinat\w*|train your mind',
        r'practice|daily|every day|each day|routine|consistent\w*|focus|confidence|patience|distractions?|fear|failure|comfort zone',
        r'start (?:by|with|small)|stop (?:doing|waiting|trying)|i learned|i realised|i realized|you can|you need|try (?:to|this)|build|change|improve',
    ),
    'relatable': (
        r'jokes?|punchline|laugh\w*|funny|prank|hilarious|memes?|imagine|have you ever|you know when|that moment when|when you reali[sz]e|what do you do',
        r'friends?|family|parents?|dad|mom|mum|teachers?|students?|school|exam(?:iner)?|train|bus|office|interview|neighbor|neighbour|boss|brother|sister',
        r'one day|years ago|i remember|but then|so (?:i|he|she|they)|it turns out|turns out|suddenly|asks?|asked|told me|i said|he said|she said|why did|one and only',
    ),
}
_CUES={k:[re.compile(r'\b(?:'+v+r')\b',re.I) for v in group] for k,group in _CUES.items()}


def supported(lines,requested='auto'):
    """Return the best supported angle or neutral source treatment."""
    if requested=='source':return 'source'
    votes={key:0 for key in _CUES if requested in ('auto',key)}
    # Merge evidence from nearby sentences only, excluding sponsor blocks.
    recent=[]
    for line in lines:
        if line.excluded:
            recent.clear()
            continue
        recent=[r for r in recent[-4:] if line.start-r.end<=35]
        recent.append(line)
        text=' '.join(r.text for r in recent)
        for key in votes:
            matches=[len({m[0].casefold() for m in cue.finditer(text)}) for cue in _CUES[key]]
            eligible=sum(n>0 for n in matches)>=2
            if key=='fitness':eligible=eligible and bool(matches[0] or matches[1]>1)
            if key=='mindset':eligible=eligible and bool(matches[0] or matches[1]>=2)
            if eligible:votes[key]+=1
    return max(votes,key=votes.get) if any(votes.values()) else 'source'


def comic_scene(lines):
    """Look for a setup and reveal or a retold exchange, not just question marks."""
    speech=' '.join(line.text for line in lines if not line.excluded).casefold()
    return bool(re.search(r'\b(?:punchline|joke|prank|hilarious)\b',speech)
                or (re.search(r'when you reali[sz]e',speech) and re.search(r'one and only|turns out|but then',speech))
                or (len(re.findall(r'\b(?:asks|replies|answers|says)\b',speech))>=2
                    and speech.count('?')>=2 and speech.count('!')>=1))


def reference_layout(entry):
    """Interpret named visual treatments without changing any catalog record."""
    layout=entry.get('settings',{}).get('layout')
    if layout in LAYOUTS and layout!='auto':return layout
    if not entry.get('match') or not entry.get('metrics'):return ''
    text=(entry.get('name','')+' '+entry.get('note','')).casefold()
    if re.search(r'\b(?:fixed|persistent|permanent) (?:\w+[- ]?){0,3}headline\b',text) and 'speaker' in text:
        return 'speaker'
    if 'reaction' in text and re.search(r'\b(?:inset|text setup|above the|above reaction)\b',text):
        return 'reaction'
    if re.search(r'\b(?:fitness|exercise|workout)\b',text) and re.search(r'split[\s-]?screen|side[\s-]by[\s-]side',text):
        return 'fitness'
    if re.search(r'close[\s-]?ups?',text) and ('podcast' in text or 'speaker' in text):
        return 'podcast'
    return ''


def choose(kind,topic,layout,reference):
    if layout!='auto':return layout
    if reference:return reference
    if topic=='fitness':return 'fitness'
    if topic=='mindset':return 'speaker'
    if topic=='relatable':
        return 'podcast' if kind=='podcast' else 'reaction'
    return 'standard'
