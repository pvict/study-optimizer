"""Orçamento semanal de questões: metas, capacidade e eventos reais são coisas distintas."""
from collections import defaultdict
from datetime import timedelta
from math import ceil
from statistics import median

from .planning import _date
from .study_replanning import effective_routine
from .study_agenda import flexible_reservation


def weekly_routine(profile, as_of, settings, agenda, sessions, results, *, frozen_today=None, horizon=548):
    if profile.review_strategy!='coverage_v3' or not profile.weekly_questions:
        return {'limits':{},'current':None}
    anchor=_date(as_of); end=min(_date(profile.exam_date),anchor+timedelta(days=horizon-1))
    actual=defaultdict(int); completed_mocks=[]
    for session in sessions:
        e=session['entry']
        if e['kind']=='bloco' and not session['session_id'].startswith('mock-') and e['day']<=as_of:
            actual[e['day']]+=e['questions']
    for result in results:
        e=result['exam']
        if result.get('action','save')=='save' and e['day']<=as_of:
            actual[e['day']]+=e['questions']
            if not e.get('practice_id'): completed_mocks.append(e['questions'])
    reference=round(median(completed_mocks[-5:])) if completed_mocks else 100
    protected=defaultdict(int)
    for row in agenda.get('rows',[]):
        if row.get('remaining',0)>0 and not flexible_reservation(row): protected[row['date']]+=row['remaining']
    limits={}; current=None
    start=anchor-timedelta(days=anchor.weekday())
    while start<=max(anchor,end):
        rows=[]; open_days=[]
        for i in range(7):
            date=start+timedelta(days=i); day=date.isoformat()
            override={k:v for k,v in agenda.get('overrides',{}).get(day,{}).items() if k!='weekly_ordinary_limit'}
            config=settings.get(day,{'questions':profile.max_questions,'kind':'normal','extra_topics':[]})
            area=override.get('area_reserved',0)
            actual_questions=actual[day]
            row={'day':day,'actual':actual_questions,'planned':actual_questions,'capacity':0,'kind':'realizado','estimated_mock':False}
            rows.append(row)
            if date<anchor or date>end: continue
            if override.get('mode') in {'mock_day','mock_reserved'}:
                row.update(kind='simulado',planned=max(actual_questions,override.get('mock_questions',reference)),estimated_mock=override.get('mode')=='mock_reserved')
                continue
            if config['kind']=='descanso' or override.get('mode') in {'final_rest','external_day'}:
                row['kind']='descanso' if config['kind']=='descanso' or override.get('mode')=='final_rest' else 'externo'
                continue
            _,capacity=effective_routine(profile,config,override)
            capacity=max(0,capacity); row['capacity']=capacity+area
            fixed=day in settings or bool(override.get('mode')) or bool(config.get('extra_topics')) or (day==as_of and frozen_today is not None)
            if fixed:
                nominal=min(capacity+area,frozen_today) if day==as_of and frozen_today is not None else capacity+area
                row.update(kind='protegido',planned=max(actual_questions,nominal)); continue
            # Manter vagas para novos temas mesmo quando há correções/reservas.
            reserved=protected[day]
            reserve_floor=ceil(reserved/max(.2,1-min(profile.new_share,profile.minimum_new_share))) if reserved else 0
            floor=min(capacity,max(profile.min_block,reserve_floor,actual_questions-area))
            row.update(kind='flexivel',planned=max(actual_questions,floor+area),ordinary=floor,area=area,ordinary_capacity=capacity)
            open_days.append(row)
        # Água distribuída por incrementos iguais; não criar carga acima da capacidade.
        remaining=max(0,profile.weekly_questions-sum(r['planned'] for r in rows))
        while remaining and any(r['ordinary']<r['ordinary_capacity'] for r in open_days):
            for row in open_days:
                if not remaining: break
                if row['ordinary']>=row['ordinary_capacity']: continue
                previous=row['planned']; row['ordinary']+=1
                row['planned']=max(row['actual'],row['ordinary']+row['area'])
                remaining-=row['planned']-previous
        for row in open_days: limits[row['day']]=row['ordinary']
        if current is None:
            total=sum(r['planned'] for r in rows)
            current={'start':start.isoformat(),'end':(start+timedelta(days=6)).isoformat(),
                     'goal':profile.weekly_questions,'actual':sum(r['actual'] for r in rows),'planned':total,
                     'shortfall':max(0,profile.weekly_questions-total),'excess_protected':max(0,total-profile.weekly_questions),
                     'mock_reference':reference,'days':rows}
        start+=timedelta(days=7)
    return {'limits':limits,'current':current}
