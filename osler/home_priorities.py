"""Prioridades em Hoje: evidência por tema, sem recalcular o plano para exibi-las."""
from collections import defaultdict
from datetime import timedelta
from math import sqrt

from .models import normalize_path
from .study_attention import attention_overview
from .study_allocation import topic_is_new
from .study_agenda import unavailable_return_ids
from .exam_error_evidence import exam_errors
from .mentor_evidence import RECENT_DAYS, practice_status, recent_practice, reference
from .planning import _date

PROTECTED={'mock_day','mock_reserved','final_review','final_rest','external_day'}


def _key(path):
    return tuple(normalize_path(path))


def _overlap(a,b):
    a,b=_key(a),_key(b)
    return bool(a and b and (a[:len(b)]==b or b[:len(a)]==a))


def priority_analysis(view,datasets,results,records):
    """Destaque até dois temas recorrentes e dois incidentes com pouca prática.

    Contagem por resultado ativo e caminho completo; uma anotação atual pode
    ajustar os erros detalhados, não soma outra ocorrência ao mesmo resultado.
    A taxa de acerto por tema nunca é inferida de erros anotados.
    """
    day=view['date']
    attention=attention_overview(view,datasets,day)
    rows={_key(r['path']):r for r in attention['rows']}
    practice=recent_practice(view.get('sessions',[]),day)
    cutoff=(_date(day)-timedelta(days=RECENT_DAYS-1)).isoformat()
    evidence=defaultdict(lambda:dict(full_results=0,area_results=0,known_errors=0,unknown_error_results=0,last_error=None))
    recent_errors=defaultdict(list)
    full=[]
    for exam,errors in exam_errors(results,records,day):
        if not exam.get('practice_id') and exam.get('areas'):full.append(exam)
        for path,n in errors.items():
            if path not in rows or n==0:continue
            e=evidence[path]
            e['last_error']=max(e['last_error'] or exam['day'],exam['day'])
            e['area_results' if exam.get('practice_id') else 'full_results']+=1
            if n is None:e['unknown_error_results']+=1
            else:e['known_errors']+=n
            if exam['day']>=cutoff:recent_errors[path].append((exam['day'],n))
    ranked=[]
    peak=max((r['importance'] for r in rows.values()),default=0) or 1
    for path,e in evidence.items():
        row=rows[path]
        followup=practice_status(practice.get(path,{}),view['profile'],row['path'],after=e['last_error'])
        rate=row['accuracy']['rate']
        if rate is not None and rate>1:rate/=100
        target=reference(view['profile'],row['path'][0])
        deficit=max(0,target-rate) if rate is not None else .3
        active=bool(recent_errors[path] and not followup['recovered'])
        retest_on=(_date(followup['day'])+timedelta(days=7)).isoformat() if followup['improved'] and not followup['recovered'] else None
        occurrence_weight=sum((n or 1)*2**(-(_date(day)-_date(when)).days/28) for when,n in recent_errors[path])
        weight=(.1+max(0,row['importance'])/peak)*(1+deficit)*sqrt(occurrence_weight) if active else 0
        if retest_on and retest_on>day: weight*=.4
        ranked.append({**row,**e,'incidence_low_practice':row['high_incidence_low_practice'],
                       'post_error_questions':followup['n'],'post_error_correct':followup['correct'],
                       'recent_results':len(recent_errors[path]),'recent_known_errors':sum(n or 0 for _,n in recent_errors[path]),
                       'recent_unknown_results':sum(n is None for _,n in recent_errors[path]),
                       'improved':followup['improved'],'recovered':followup['recovered'],'retest_on':retest_on,
                       'active_error':active,'error_priority':weight})
    ranked.sort(key=lambda r:(-r['error_priority'],-r['full_results']-r['area_results'],-r['known_errors'],r['_order']))
    recurring=[r for r in ranked if r['active_error'] and (r['recent_results']>=2 or r['recent_known_errors']>=2)]
    chosen=recurring[:2]
    if len(chosen)<2:
        chosen.extend(r for r in ranked if r['active_error'] and r not in chosen and r['high_incidence_low_practice'])
        chosen=chosen[:2]
    selected={r['topic_id'] for r in chosen}
    incidence=sorted((r for r in attention['rows'] if r['high_incidence_low_practice'] or r['incident_unpracticed']),
                     key=lambda r:(not r['high_incidence_low_practice'],-r['importance'],r['_order']))
    chosen.extend({**r,'full_results':0,'area_results':0,'known_errors':0,'unknown_error_results':0,
                  'incidence_low_practice':r['high_incidence_low_practice'],'incidence_gap':r['incident_unpracticed']}
                  for r in [r for r in incidence if r['topic_id'] not in selected][:2])
    area_summary=defaultdict(lambda:{'questions':0,'correct':0,'exams':0})
    for exam in sorted(full,key=lambda e:e['day'],reverse=True)[:3]:
        for area in exam['areas']:
            x=area_summary[area['area']]
            x['questions']+=area['questions'];x['correct']+=area['correct'];x['exams']+=1
    areas=sorted(({'area':a,**x} for a,x in area_summary.items() if x['questions']),
                 key=lambda x:(x['correct']/x['questions'],-x['questions'],x['area']))
    coverage={'high_incidence_low_practice':sum(r['high_incidence_low_practice'] for r in rows.values()),
              'incident_unpracticed':attention['incident_unpracticed'],
              'unknown_contact':attention['unknown_contact'],
              'without_exact_incidence':sum(not any(i['exact'] for i in r['incidences']) for r in rows.values()),
              'themes':len(rows)}
    return {'highlights':chosen,'errors':ranked,'areas':areas,'coverage':coverage,'coverage_candidates':incidence[:5]}


def priorities(view,datasets,results,records):
    return priority_analysis(view,datasets,results,records)['highlights']


def block_offer(view,row):
    """Quantidade que cabe sem consumir vagas, cotas ou outros blocos já previstos."""
    day=view['date'];plan=view['plan'];agenda=view.get('agenda',{});path=row['path'];topic_id=row['topic_id']
    states={t['topic_id']:t for t in view['planning_states']}
    state=states.get(topic_id)
    def stop(status,**context):return {'status':status,'questions':0,**context}
    for item in plan['items']:
        if _overlap(path,item['path']):return stop('planejado',existing=item['path'])
    for item in plan.get('optional_items',[]):
        if _overlap(path,item['path']):return stop('opcional',existing=item['path'])
    for s in view.get('sessions',[]):
        e=s['entry']
        if e['day']==day and e['kind']=='bloco' and _overlap(path,e['path']):return stop('feito')
    for booking in agenda.get('rows',[]):
        if booking.get('remaining',0)>0 and _overlap(path,booking['path']):
            return stop('reservado',date=booking['date'])
    if any(_overlap(path,completion['path']) for completion in plan.get('planner_completions',[])):
        return stop('feito')
    if not state:return stop('grupo')
    if plan['kind']=='descanso' or plan.get('not_started') or plan.get('routine_override',{}).get('mode') in PROTECTED:
        return stop('protegido')
    if (state.get('return_not_before') or day)>day:return stop('indisponivel')
    if topic_id in unavailable_return_ids(agenda,day):return stop('indisponivel')
    if any(topic_id in r.get('excluded_ids',[]) or topic_id==r.get('to_topic_id',r.get('topic_id')) for r in agenda.get('swaps',[])):
        return stop('indisponivel')
    extras=view.get('day',{}).get('settings',{}).get('extra_topics',[])
    by_id={t['topic_id']:t for t in view.get('states',[])+view['planning_states']}
    if any(topic_id==e['topic_id'] or _overlap(path,e.get('path') or by_id.get(e['topic_id'],{}).get('path',[])) for e in extras):return stop('reservado',date=day)
    profile=view['profile']; effective=plan.get('effective_profile',profile)
    if len(plan['items'])>=effective.get('max_topics',profile['max_topics']): return stop('capacidade')
    # O plano decorado inclui questões feitas e reservadas nos treinos por área.
    room=max(0,plan['target_questions']-plan['done_questions']-plan['questions'])
    if not room:return stop('capacidade')
    dist=plan['distribution'];group='new' if topic_is_new(state) else 'reviews'
    # Questões sem classificação podem ter pertencido a qualquer cota.
    quota=max(0,dist['target_'+group]-dist['done_'+group]-dist['planned_'+group]-dist.get('done_unclassified',0))
    minimum=profile['min_block']
    dose=min(room,quota,state['total'],row.get('questions',state['recommended_questions']))
    if dose<minimum:return stop('capacidade')
    return {'status':'disponivel','questions':dose}


def reserve_block(service,view,row,questions):
    """Reserva única com prévia no mesmo alocador e proteção do token original."""
    from .planner_service import today_local
    day=view['date']; token=view['planning_token']
    if day!=today_local().isoformat() or token!=service.agenda.token():raise ValueError('O plano mudou. Revise a prioridade antes de confirmar.')
    offer=block_offer(view,row)
    if type(questions) is not int or offer['status']!='disponivel' or questions!=offer['questions']:
        raise ValueError('O bloco não cabe sem alterar os limites atuais.')
    state=next(t for t in view['planning_states'] if t['topic_id']==row['topic_id'])
    item={'path':state['path'],'topic_id':state['topic_id'],'questions':questions,'date':day,
          'original_due':day,'new_topic':topic_is_new(state),'manual_date':True,'home_priority':True}
    record={'kind':'reschedule.apply','scope':'home_priority','rows':[item],'created_day':day,
            'cutoff':max((e['id'] for e in service.store.events()),default=0)}
    proposed=service.agenda.active(view['sessions'],day,proposed=record)
    after=service.overview(day,_agenda_override=proposed)['plan'];before=view['plan']
    old={i['topic_id']:i['questions'] for i in before['items']}
    new={i['topic_id']:i['questions'] for i in after['items']}
    if (new.get(row['topic_id'])!=questions or any(new.get(k,0)<q for k,q in old.items()) or
            after['target_questions']!=before['target_questions'] or
            after['questions']+after['done_questions']>before['target_questions']):
        raise ValueError('Não encontrei uma vaga que preserve os outros blocos e a meta. Nenhuma alteração foi salva.')
    return service.agenda.append(record,token)
