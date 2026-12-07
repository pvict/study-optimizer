"""Indicadores de evolução a partir dos registros observados."""
from collections import defaultdict
from datetime import timedelta

from .classification import wilson_interval
from .final_review import special_config
from .planning import _date
from .study_replanning import effective_routine


def observed_history(sessions,as_of,profile,settings,overrides,*,weeks=8,area_results=()):
    """Bases descritivas separadas; a meta é referência da rotina atual, não passado inferido."""
    today=_date(as_of);monday=today-timedelta(days=today.weekday())
    entries=[s['entry'] for s in sessions if s['entry']['day']<=as_of and s['entry']['kind']!='acumulado']
    from .exam_practice import area_extra_volume
    extra=area_extra_volume(area_results,sessions,as_of)
    first=monday-timedelta(weeks=weeks-1) if weeks else min([_date(e['day']) for e in entries]+[_date(d) for d in extra]+[today])
    first-=timedelta(days=first.weekday())
    entries=[e for e in entries if e['day']>=first.isoformat()]
    measured=[e for e in entries if e['kind']=='bloco' and e['mode']=='novas' and
              not e.get('review_of') and e.get('correct') is not None]
    by_week={};cursor=first
    while cursor<=today:
        by_week[cursor.isoformat()]={'date':cursor.isoformat(),'new_n':0,'correct':0,'conviction_n':0,
                                    'confident':0,'volume':0,'target':None}
        cursor+=timedelta(days=7)
    def week(e):
        day=_date(e['day']);return by_week[(day-timedelta(days=day.weekday())).isoformat()]
    for e in entries:
        if e['kind']=='bloco':week(e)['volume']+=e['questions']
    for day,n in extra.items():
        if day>=first.isoformat(): week({'day':day})['volume']+=n
    areas=defaultdict(lambda:{'n':0,'correct':0})
    for e in measured:
        row=week(e);row['new_n']+=e['questions'];row['correct']+=e['correct']
        if e.get('confident_correct') is not None:
            row['conviction_n']+=e['questions'];row['confident']+=e['confident_correct']
        area=areas[e['path'][0]];area['n']+=e['questions'];area['correct']+=e['correct']
    cursor=first
    while cursor<=today:
        day=cursor.isoformat()
        if not profile.start_date or day>=profile.start_date:
            config=special_config(settings.get(day,{'questions':profile.max_questions,'kind':'normal','extra_topics':[]}),overrides.get(day,{}))
            _,target=effective_routine(profile,config,overrides.get(day,{}))
            row=by_week[(cursor-timedelta(days=cursor.weekday())).isoformat()]
            row['target']=(row['target'] or 0)+(0 if config['kind']=='descanso' else target+overrides.get(day,{}).get('area_reserved',0))
        cursor+=timedelta(days=1)
    for w in by_week.values():
        w['accuracy']=100*w['correct']/w['new_n'] if w['new_n'] else None
        w['conviction']=100*w['confident']/w['conviction_n'] if w['conviction_n'] else None
    area_rows=[]
    for name,a in sorted(areas.items()):
        rate=100*a['correct']/a['n'];lower,upper=wilson_interval(rate,a['n'])
        area_rows.append({'area':name,**a,'rate':rate,'lower':lower,'upper':upper})
    n=sum(e['questions'] for e in measured);correct=sum(e['correct'] for e in measured)
    return {'weeks':list(by_week.values()),'areas':area_rows,'new_n':n,'correct':correct,
            'accuracy':100*correct/n if n else None,'volume':sum(w['volume'] for w in by_week.values()),
            'study_days':len({e['day'] for e in entries}|{d for d,n in extra.items() if n and d>=first.isoformat()}),'start':first.isoformat(),'end':as_of}
