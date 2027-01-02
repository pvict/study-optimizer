"""Treinos de transferência e reforço: regras operacionais, sem prognóstico de nota."""
from datetime import timedelta
from math import sqrt

from .models import normalize_path
from .planning import _date, _number

AREAS=('Clínica Médica','Clínica Cirúrgica','Pediatria','Ginecologia e Obstetrícia','Preventiva & Social')
EXCLUSIVE={'final_review','final_rest','mock_day','mock_reserved'}
MAX_DAILY_CORRECTION=30
CORRECTION_POLICY='adaptive-transfer-v2'
COVERAGE_CORRECTION_POLICY='adaptive-transfer-v3-coverage'
MANAGED_CORRECTION_POLICIES=frozenset({'short-transfer-v1',CORRECTION_POLICY,COVERAGE_CORRECTION_POLICY})
CORRECTION_MIN=8
CORRECTION_MAX=14


def broad_coverage(profile):
    """Modo operacional de amplitude escolhido via mínimo e vagas da rotina."""
    return profile.review_strategy in {'balanced_v2','coverage_v3'} and profile.min_block<=8 and profile.max_topics>=6


def correction_sources(row):
    """Proveniência compartilhada, inclusive eventos anteriores à política."""
    return list(dict.fromkeys(row.get('source_exam_keys') or
                              ([row['source_exam_key']] if row.get('source_exam_key') else [])))


def correction_new_reserve(profile, target):
    """Preserva orçamento para novos temas e pelo menos uma vaga quando viável."""
    share=min(profile.new_share,profile.minimum_new_share)
    if not share or not target:return 0,0
    volume=round(target*share)
    slots=min(max(0,profile.max_topics-1),max(1,round(profile.max_topics*share)))
    return volume,slots


def priority_regular_review(state,day,excluded=()):
    """Uma dificuldade relevante já devida, fora da fila de simulados."""
    due=state.get('allocation_due',state.get('next_review'))
    adverse=state.get('weak_recent_transfer') or state.get('low_objective_accuracy') or state.get('reported_difficulty') or state.get('manual_adverse') or state.get('registered_error')
    relevant=state.get('incidence_strength',0)>=.20 or state.get('manual_adverse') or state.get('registered_error')
    return bool(state['topic_id'] not in excluded and state.get('review_committed',True) and due and due<=day
                and adverse and relevant and not state.get('strong_recent_transfer')
                and not state.get('is_new_for_day') and state.get('total',0)>=state.get('minimum_block',10))


def correction_regular_reserve(profile,total,new_volume,new_slots):
    """Uma vaga para outro tema difícil, se ainda couber uma correção útil."""
    if profile.max_topics<=new_slots+1 or total-new_volume<profile.min_block+CORRECTION_MIN:return 0,0
    return profile.min_block,1


def area_institutions(occurrences, records, day):
    changes = {r['occurrence_id']: r['institution'] for r in records
               if r.get('kind') == 'area.institution' and r['created_day'] <= day}
    return [{**row, 'institution': changes.get(row['id'], row['institution'])} for row in occurrences]


def recover_area_occurrences(occurrences,results,anchor,end,profile,settings,overrides,sessions=(),exam_dates=(),*,pinned=None,pinned_day=None,preview_slots=False):
    """Projeção de recuperação, sem mudar identidade, resultado ou data original."""
    from copy import deepcopy
    from .study_replanning import effective_routine
    rows=deepcopy(occurrences)
    completed={r['exam'].get('practice_id') for r in results}
    occupied={r['date'] for r in rows if r.get('date') and (r['date']>=anchor or r['id'] in completed)}
    occupied.update(r['exam']['day'] for r in results)
    # Preserve the recovery slot offered today even after other blocks fill the budget.
    if (pinned and pinned_day==anchor and anchor<=end and anchor not in occupied and anchor not in exam_dates
            and settings.get(anchor,{}).get('kind')!='descanso'
            and overrides.get(anchor,{}).get('mode') not in EXCLUSIVE|{'external_day'}):
        for row in rows:
            missed=row.get('date')
            if missed and missed<anchor and row['id'] not in completed and pinned.get(row['id'])==missed:
                row.update(date=anchor,missed_date=missed,days_late=(_date(anchor)-_date(missed)).days,
                           recovery=True,status='recovery',reason='Treino não realizado; recuperação automática.')
                occupied.add(anchor)
                break
    for row in sorted(rows,key=lambda r:(r.get('date') or '9999',r['id'])):
        if not row.get('date') or row['date']>=anchor or row['id'] in completed:continue
        missed=row['date']; chosen=None
        if not preview_slots:
            # Uma meta livre no calendário não demonstra que os blocos de
            # questões deixarão espaço. A reserva exige prévia e confirmação.
            row.update(missed_date=missed,days_late=(_date(anchor)-_date(missed)).days,
                       recovery=True,status='waiting',reason='Treino atrasado. Escolha a nova data no Reagendador.')
            continue
        for offset in range(max(0,(_date(end)-_date(anchor)).days+1)):
            day=(_date(anchor)+timedelta(days=offset)).isoformat()
            cfg=settings.get(day,{'questions':profile.max_questions,'kind':'normal'})
            override=overrides.get(day,{})
            if day in occupied or day in exam_dates or cfg['kind']=='descanso' or override.get('mode') in EXCLUSIVE|{'external_day'}:continue
            _,budget=effective_routine(profile,cfg,{k:v for k,v in override.items() if k!='area_reserved'})
            used=sum(s['entry']['questions'] for s in sessions if s['entry']['day']==day and s['entry']['kind']=='bloco')
            used+=area_extra_volume(results,sessions,day).get(day,0)
            if row['questions']<=max(0,budget-used):chosen=day;break
        row.update(missed_date=missed,days_late=(_date(anchor)-_date(missed)).days,
                   recovery=True,status='recovery' if chosen else 'waiting',
                   reason='Treino não realizado; recuperação automática.' if chosen else 'Treino atrasado sem capacidade: escolha outra data ou ajuste a meta.')
        if chosen:row['date']=chosen;occupied.add(chosen)
    return rows


def next_correction_day(exam_day, weekday=None):
    day=_date(exam_day)+timedelta(days=1)
    if weekday is None:return day.isoformat()
    _number(weekday,'Dia da semana',integer=True,maximum=6)
    return (day+timedelta(days=(weekday-day.weekday())%7)).isoformat()


def area_rotation(first,end,frequency,questions,institutions,exceptions=None):
    start,stop=_date(first),_date(end)
    if frequency not in (1,2) or type(frequency) is not int: raise ValueError('Escolha um ou dois treinos por semana.')
    _number(questions,'Questões por treino',positive=True,integer=True,maximum=1000)
    if not 0<=(stop-start).days<=547: raise ValueError('Escolha um período de até 18 meses.')
    if not isinstance(institutions,list) or not institutions or len(institutions)>30 or any(not isinstance(i,str) or not i.strip() or len(i)>200 for i in institutions):
        raise ValueError('Informe de uma a 30 instituições.')
    if len({tuple(normalize_path([i])) for i in institutions})!=len(institutions): raise ValueError('Não repita instituições.')
    if exceptions is not None and not isinstance(exceptions,dict): raise ValueError('As mudanças de data devem identificar cada ocorrência.')
    changes=exceptions or {}; rows=[]; index=0
    for offset in range((stop-start).days+1):
        if offset%7 not in ([0] if frequency==1 else [0,3]): continue
        day=(start+timedelta(days=offset)).isoformat(); identity='area-'+day
        moved=changes.get(identity,day)
        if moved is not None and not first<=moved<=end: raise ValueError('Mova o treino dentro do período da série.')
        if moved: _date(moved)
        # A cada ciclo de cinco áreas, deslocar a instituição evita ciclos cegos
        # quando o número de instituições é múltiplo de cinco.
        rows.append({'id':identity,'original_date':day,'date':moved,'questions':questions,
                     'area':AREAS[index%5],'institution':institutions[(index//5+index%5)%len(institutions)]})
        index+=1
    if set(changes)-{r['id'] for r in rows}: raise ValueError('Ocorrência desconhecida.')
    dates=[r['date'] for r in rows if r['date']]
    if len(set(dates))!=len(dates): raise ValueError('Dois treinos não podem ocupar a mesma data.')
    return rows


def validate_errors(rows,catalog,total_errors):
    if not isinstance(rows,list): raise ValueError('Informe uma lista de temas.')
    from .study_errors import CAUSES
    by_path={tuple(normalize_path(t['path'])):t for t in catalog}
    found=[]; keys=[]
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get('path'),list) or not row['path'] or any(not isinstance(p,str) or not p.strip() for p in row['path']):
            raise ValueError('Escolha o caminho completo de um tema específico.')
        key=tuple(normalize_path(row['path'])); topic=by_path.get(key)
        if not topic:
            name=' → '.join(row['path'])
            raise ValueError(f'Não encontrei o tema “{name}” no acervo atual. Os erros anotados continuam salvos. '
                             'Em “Adicionar um tema errado”, escolha o tema atual, retire a linha antiga e salve novamente a lista. '
                             'Se o tema não aparecer, atualize o PDF em Arquivos e ferramentas.')
        if any(key[:len(k)]==k or k[:len(key)]==key for k in keys): raise ValueError('Não repita nem sobreponha temas.')
        n=row.get('errors')
        if n is not None: _number(n,'Erros no tema',positive=True,integer=True,maximum=total_errors)
        cause=row.get('cause')
        if cause is not None and (not isinstance(cause,str) or cause not in CAUSES):
            raise ValueError(f'Escolha um motivo de erro válido em {topic["path"][-1]}.')
        keys.append(key); found.append({'topic_id':topic['topic_id'],'path':topic['path'],'errors':n,
                                       **({'cause':cause} if cause else {})})
    if sum(r['errors'] if r['errors'] is not None else 1 for r in found)>total_errors:
        raise ValueError('A quantidade de erros por tema excede os erros e brancos do simulado.')
    return found


def validate_session_review(review,catalog,total_errors):
    errors=validate_errors(review.get('errors',[]),catalog,total_errors)
    doubts=review.get('doubts',[])
    if not isinstance(doubts,list) or len(doubts)>500:
        raise ValueError('Informe até 500 temas em dúvida.')
    matched=validate_errors([{'path':path} for path in doubts],catalog,len(doubts))
    return {'errors':errors,'doubts':[row['path'] for row in matched]}


def correction_doses(errors,states,minimum,*,compact=False):
    by_id={t['topic_id']:t for t in states}; result=[]
    incidence_scale=max((t.get('importance',0) for t in states),default=0) or 1
    for row in errors:
        state=by_id.get(row['topic_id'])
        if not state:
            name=' → '.join(row['path'])
            raise ValueError(f'Não consegui calcular a prática de “{name}”: faltam os dados individuais do tema. '
                             'Os erros anotados continuam salvos. Atualize a prévia. '
                             'Se continuar, confira esse tema na lista de erros e salve a lista novamente.')
        observed=state.get('performance',{}).get('observed')
        # Prioridade relativa, não probabilidade de erro. Sem denominador,
        # quantidade de erros recebe peso sublinear e não vira taxa de acerto.
        performance=state.get('performance',{})
        estimate=performance.get('mean',observed)
        deficit=max(0,state.get('target_accuracy',90)/100-estimate) if estimate is not None else .3
        weight=(.1+max(0,state.get('importance',0))/incidence_scale)*(1+deficit)*sqrt(row.get('weight_errors',row['errors']) or 1)
        # A falha pede uma amostra variada de transferência. Não transformar
        # uma contagem de erros em domínio ou taxa de erro do tema.
        result.append({**row,'weight':weight,'cap':min(state['total'],CORRECTION_MAX)})
    peak=max(1,max((r['weight'] for r in result),default=1))
    ordered=sorted([{**r,'questions':min(r['cap'],round(CORRECTION_MIN+
                       (CORRECTION_MAX-CORRECTION_MIN)*(r['weight']/peak)**.65))}
                   for r in result],key=lambda r:(-r['weight'],r['path']))
    for row in ordered:
        if row.get('doubt_only'):
            row['questions']=min(row['cap'],max(minimum,4))
    ordered.sort(key=lambda r:bool(r.get('doubt_only')))
    if not compact:return ordered
    # Primeiro contato de transferência, não demonstração de domínio.
    # A severidade recente governa a ordem, não multiplica a dose.
    for r in ordered:
        if not r.get('doubt_only'):
            r['questions']=min(r['cap'],max(minimum,6,min(10,round(r['questions']*.70))))
    ordered.sort(key=lambda r:(bool(r.get('doubt_only')),-r['weight']*r.get('timing_weight',1),r.get('first_error_day','9999'),r['path']))
    recent=[r for r in ordered if r.get('fresh_severe')]
    other=[r for r in ordered if not r.get('fresh_severe') and not r.get('doubt_only')]
    # Duas lacunas novas graves, depois uma da fila anterior. Isso evita
    # que uma prova recente espere semanas e impede que a fila antiga pare.
    combined=[]
    while recent or other:
        combined.extend(recent[:2]);recent=recent[2:]
        if other:combined.append(other.pop(0))
    return combined+[r for r in ordered if r.get('doubt_only')]


def schedule_corrections(doses,profile,start,limit,settings,agenda,usage,*,retained=()):
    """Carga de correção e capacidade total são limites distintos, ambos reais."""
    from .study_replanning import effective_routine
    from .study_agenda import flexible_reservation
    limit=min(limit,MAX_DAILY_CORRECTION)
    capacity={}
    for n in range(90):
        day=(_date(start)+timedelta(days=n)).isoformat()
        if day>profile.exam_date: break
        cfg=settings.get(day,{'questions':profile.max_questions,'kind':'normal'})
        override=agenda['overrides'].get(day,{})
        effective,total=effective_routine(profile,cfg,override)
        used=usage.get(day,{})
        protected,slots=correction_new_reserve(effective,total)
        regular,regular_slots=correction_regular_reserve(effective,total,protected,slots) if agenda.get('priority_review_reserve') else (0,0)
        protected=max(0,protected-used.get('new',0))
        slots=max(0,slots-used.get('new_slots',0))
        extra=sum(e['questions'] for e in cfg.get('extra_topics',[]) if not e.get('over_limit'))
        extra_slots=len({e['topic_id'] for e in cfg.get('extra_topics',[]) if not e.get('over_limit')})
        capacity[day]={'total':0 if cfg['kind']=='descanso' or override.get('mode') in EXCLUSIVE|{'external_day'} else max(0,total-used.get('total',0)-protected-regular-extra),
                       'slots':max(0,profile.max_topics-used.get('slots',0)-slots-regular_slots-extra_slots),
                       'batch':max(0,limit-used.get('correction',0))}
    selected={r['topic_id'] for r in doses}
    for row in sorted(agenda['rows'],key=lambda r:r['date']):
        # Reservas flexíveis continuam ativas no calendário, mas seguem a
        # seleção diária por prioridade; não bloqueiam a fila de transferência.
        if row['topic_id'] in selected or flexible_reservation(row): continue
        left=row['remaining']
        for day,cap in capacity.items():
            if day<row['date'] or cap['slots']<=0 or cap['total']<=0: continue
            available=min(cap['total'],cap['batch']) if row.get('correction') else cap['total']
            q=min(left,available)
            if not q:continue
            cap['total']-=q;cap['slots']-=1;left-=q
            if row.get('correction'):cap['batch']-=q
            if not left: break
    def change_slot(day, questions, direction):
        if day in capacity:
            cap=capacity[day]
            cap['total']+=direction*questions; cap['slots']+=direction; cap['batch']+=direction*questions

    def available_slot(row, before=None):
        return next((day for day,cap in capacity.items() if day>=row.get('not_before',start)
                     and (not before or day<before) and cap['slots']>0 and row['questions']<=min(cap['total'],cap['batch'])),None)

    for row in retained:
        change_slot(row['date'],row['questions'],-1)
    rows=[]; unassigned=[]
    for row in doses:
        q=row['questions']
        chosen=available_slot(row)
        if chosen is None:
            unassigned.append({**row,'reason':'Dose não cabe na carga, nas vagas ou no horizonte de 90 dias. Ajuste o início ou o limite de correção.'})
            continue
        change_slot(chosen,q,-1)
        due=row.get('original_due',start)
        rows.append({**row,'date':chosen,'original_due':due,'days_late':max(0,(_date(chosen)-_date(due)).days),'new_topic':False})
    for row in retained:
        chosen=available_slot(row,before=row['date'])
        if chosen:
            change_slot(row['date'],row['questions'],1)
            change_slot(chosen,row['questions'],-1)
            rows.append({**row,'date':chosen,'days_late':max(0,(_date(chosen)-_date(row['original_due'])).days)})
        else:
            rows.append(row)
    return rows,unassigned


def practice_context(agenda,day,sessions=()):
    """Capacidade e volume externos; os blocos convertidos continuam na evidência."""
    from .mock_exams import _prefix
    occurrences=agenda.get('area_practice',[])
    results=agenda.get('area_results',[])
    tasks=[]; prefixes=[]
    for row in occurrences:
        linked=next((r for r in results if r['exam'].get('practice_id')==row['id']),None)
        actual_day=linked['exam']['day'] if linked else row['date']
        if actual_day!=day: continue
        actual=linked['exam']['questions'] if linked else 0
        tasks.append({**row,'done':actual,'completed':bool(linked),'exam_key':linked['exam_key'] if linked else None})
        if linked: prefixes.append(_prefix(linked['exam_key']))
    # Resultados vinculados continuam contando se a série futura for substituída.
    for linked in results:
        if linked['exam']['day']!=day or any(t['exam_key']==linked['exam_key'] for t in tasks): continue
        exam=linked['exam'];tasks.append({'id':exam['practice_id'],'date':day,'institution':exam['institution'],
            'area':exam['areas'][0]['area'],'questions':exam['questions'],'done':exam['questions'],'completed':True,'exam_key':linked['exam_key']})
        prefixes.append(_prefix(linked['exam_key']))
    ordinary=[s for s in sessions if not any(s['session_id'].startswith(p) for p in prefixes)]
    return {'tasks':tasks,'reserved':sum(min(t['questions'],t['done']) if t['completed'] else t['questions'] for t in tasks),
            'done':sum(t['done'] for t in tasks),'pending':sum(t['questions'] for t in tasks if not t['completed']),
            'ordinary_sessions':ordinary}


def area_extra_volume(results,sessions,as_of):
    """Só volume ainda não representado por blocos convertidos; sem acertos inferidos."""
    from .mock_exams import _prefix
    extra={}
    for row in results:
        e=row['exam']; day=e['day']
        if day>as_of or not e.get('practice_id'): continue
        converted=sum(s['entry']['questions'] for s in sessions if s['session_id'].startswith(_prefix(row['exam_key'])) and s['entry']['kind']=='bloco')
        extra[day]=extra.get(day,0)+max(0,e['questions']-converted)
    return extra


def decorate_practice_plan(plan,agenda,day,sessions=()):
    context=practice_context(agenda,day,sessions)
    if plan.get('historical') and context['tasks']:
        ordinary={s['session_id'] for s in context['ordinary_sessions']}
        converted=sum(s['entry']['questions'] for s in sessions if s['entry']['day']==day and s['entry']['kind']=='bloco' and s['session_id'] not in ordinary)
        plan['done_questions']=max(0,(plan.get('done_questions') or 0)-converted)+context['done']
        plan['area_tasks']=context['tasks']
        return plan
    if not context['tasks'] or plan.get('kind')=='descanso' or plan.get('not_started'): return plan
    if plan.get('area_tasks') is not None: return plan
    plan.update(area_tasks=context['tasks'],ordinary_target_questions=plan['target_questions'],ordinary_questions=plan['questions'])
    plan['target_questions']+=context['reserved']
    plan['done_questions']+=context['done']
    plan['questions']+=context['pending']
    return plan
