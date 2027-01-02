"""Atraso confirmado e distribuição proposta; agendamento não é evidência de estudo."""
from collections import defaultdict
from dataclasses import replace
from datetime import timedelta
from .models import normalize_path
from .planning import _date
from .planner_snapshot import planner_supply
from .study_allocation import explicit_recovery,first_contact_available,fits_recovery_bank,has_small_bank,recovery_uses_total_capacity
from .study_models import allocation_path

MODES={'balanced':'Distribuir na carga atual','reviews':'Priorizar revisões por alguns dias',
       'extra':'Acrescentar questões temporariamente','custom':'Escolher datas por tema'}


def published_misses(service, states, sessions, agenda, day, start):
    """Só compromissos publicados e não cumpridos. Uma previsão não gera dívida."""
    excluded={'final_review','final_rest','mock_day','mock_reserved','external_day'}
    saved=[r for r in service.agenda.daily_plans() if r.get('independent_blocks')
           and r['plan']['date']<day and agenda['overrides'].get(r['plan']['date'],{}).get('mode') not in excluded]
    if not saved:return {}
    booked={r['topic_id'] for r in agenda['rows']}
    paths={tuple(normalize_path(i['path'])) for r in saved for i in r['plan']['items']}
    relevant=[t for t in states if t['topic_id'] not in booked and tuple(normalize_path(t['path'])) in paths]
    late=collect_backlog(relevant,sessions,saved,day,start,agenda.get('planner_completions',[]))
    return {t['topic_id']:{'topic_id':t['topic_id'],'path':t['path'],'date':max(t['source_days']),
             'original_due':t['original_due'],'remaining':t['questions'],'questions':t['questions']}
            for t in late if t.get('published_balance')}


def collect_backlog(states,sessions,saved,as_of,start_date=None,completions=()):
    if start_date and as_of<=start_date: return []
    latest={}
    latest_ids={}
    published={}
    for r in saved:
        if r['plan']['date']<as_of and (not start_date or r['plan']['date']>=start_date):
            latest[r['plan']['date']]=r['plan'];latest_ids[r['plan']['date']]=r.get('id',0)
            published[r['plan']['date']]=r.get('independent_blocks',False)
    done=defaultdict(int)
    first_contacts={}
    for s in sessions:
        e=s['entry']
        key=tuple(normalize_path(e['path']))
        if e['kind']=='bloco': done[(e['day'],tuple(normalize_path(allocation_path(e))))]+=e['questions']
        if e['kind']!='acumulado':
            first_contacts[key]=min(first_contacts.get(key,e['day']),e['day'])
        if e.get('last_contact'):
            first_contacts[key]=min(first_contacts.get(key,e['last_contact']),e['last_contact'])
    missed=defaultdict(list)
    doses={}
    covered_days=defaultdict(list)
    by_path={tuple(normalize_path(t['path'])):t for t in states}
    for key,state in by_path.items():
        contact=state.get('first_contact') or state.get('last_contact')
        if contact:
            first_contacts[key]=min(first_contacts.get(key,contact),contact)
    for day,plan in latest.items():
        for t in plan['items']:
            key=tuple(normalize_path(t['path']))
            state=by_path.get(key)
            if state is None or has_small_bank(state):
                continue
            # A proposta publicada comprova um bloco devido mesmo antes da
            # primeira questão. Capturas antigas não distinguem sugestões.
            if not published[day] and (key not in first_contacts or first_contacts[key]>day):
                continue
            scheduled=max(0,t['questions']-t.get('manual_pending',0))
            if not scheduled:continue
            captured=t.get('planner_supply')
            supply=captured or planner_supply(state,scheduled,done[(day,key)],day)
            # O complemento externo segue recomendado; indisponibilidade não é atraso do aluno.
            left=max(0,min(scheduled,supply['planner_total'])-done[(day,key)]) if supply else max(0,scheduled-done[(day,key)])
            if captured and captured['external_part'] and not left: covered_days[key].append(day)
            if left:
                missed[key].append((day,left))
                if published[day]:
                    # Mantém a dose publicada, inclusive o complemento sugerido,
                    # só enquanto ainda houver questões disponíveis pendentes.
                    doses[day,key]=scheduled-done[day,key]
    result=[]
    for state in {t['topic_id']:t for t in states}.values():
        if has_small_bank(state): continue
        key=tuple(normalize_path(state['path']))
        failures=missed[key]
        closure=max((r for r in completions if r.get('manual_partial') and tuple(normalize_path(r['path']))==key),key=lambda r:(r['day'],r['id']),default=None)
        closed=closure['day'] if closure else None
        if closed:failures=[(d,n) for d,n in failures if d>closed or d==closed and latest_ids.get(d,0)>closure['id']]
        # Um encontro útil posterior recupera planos anteriores; não acumular dívida de repetições.
        recovered=max(state.get('spacing',{}).get('block_days',[])+covered_days[key],default=None)
        required=max(state['recommended_questions'],max((n for day,n in failures),default=0))
        supply=planner_supply(state,required,0,as_of)
        if supply and supply['external_part']:
            covered=[day for (day,path),n in done.items() if path==key and n>=supply['planner_part']]
            recovered=max(covered+([recovered] if recovered else []),default=None)
        failures=[(day,n) for day,n in failures if not recovered or day>=recovered]
        due=state.get('next_review') if (state.get('review_committed',True) or state.get('pending_reviews')) and not first_contact_available(state) else None
        due=due if due and due<as_of else None
        # A data estatística anterior não recria o bloco que acabou de ser
        # recuperado. Retornos vinculados e novos saldos continuam válidos.
        if (due and recovered and due < recovered and not state.get('pending_reviews')
                and any(d < recovered and (d,key) in doses for d,_ in missed[key])):
            due=None
        if failures: due=min([d for d,n in failures]+([due] if due else []))
        if not due: continue
        if state.get('return_not_before'): due=max(due,state['return_not_before'])
        if closed and due<=closed and not failures:due=(_date(closed)+timedelta(days=1)).isoformat()
        if start_date: due=max(due,start_date)
        if due>=as_of: continue
        late=(_date(as_of)-_date(due)).days
        interval=max(1,state['review_interval_days'])
        risk=(1+late/interval)*(1+state.get('incidence_strength',0))*(2 if state.get('low_accuracy') else 1)
        if state.get('pending_due'): risk*=2
        q=max(state['recommended_questions'],max((n for d,n in failures),default=0),state.get('pending_due',0))
        last_miss=max(failures,default=None)
        balance=doses.get((last_miss[0],key)) if last_miss else None
        result.append({**state,'original_due':due,'days_late':late,'risk':risk,
                       **({'published_balance':balance} if balance else {}),
                       'questions':min(state['total'],balance or q),'missed_questions':sum(n for d,n in failures),
                       'source_days':[d for d,n in failures]})
    return sorted(result,key=lambda r:(-r['risk'],-r['importance'],r['original_due'],r['path']))


def effective_routine(profile,config,override):
    from .final_review import special_config
    config=special_config(config,override)
    q=config['questions']
    capped=sum(e['questions'] for e in config.get('extra_topics',[]) if not e.get('over_limit'))
    if config.get('effective_goal'):
        q=max(0,q-capped)
    if override.get('mode')=='external_day': return profile,0
    if override.get('mode')=='extra':
        total=q if config.get('effective_goal') else min(1000,q+override['extra_questions'])
        if not total:return profile,0
        return replace(profile,new_share=q*profile.new_share/total),max(0,total-override.get('area_reserved',0))
    ordinary=max(0,q-override.get('area_reserved',0))
    if profile.review_strategy=='coverage_v3' and 'weekly_ordinary_limit' in override:
        ordinary=min(ordinary,override['weekly_ordinary_limit'])
    return (replace(profile,new_share=0) if override.get('mode') in {'reviews','final_review'} else profile),ordinary


def preview_replan(backlog,profile,start,days,mode,settings,existing,extra_questions=20,dates=None,usage=None,previous_overrides=None,blocked_topics=None):
    if mode not in MODES or type(days) is not int or not 1<=days<=90: raise ValueError('Escolha opção e período de1 a90dias.')
    if type(extra_questions) is not int or not 0<=extra_questions<=300: raise ValueError('Adicional deve estar entre0 e300questões.')
    if start>profile.exam_date: raise ValueError('O início deve ser anterior à prova.')
    output=[]
    unassigned=[]
    overrides={}
    capacity={}
    for n in range(days):
        day=(_date(start)+timedelta(days=n)).isoformat()
        if day>profile.exam_date: break
        config=settings.get(day,{'questions':profile.max_questions,'kind':'normal','extra_topics':[]})
        prior=(previous_overrides or {}).get(day,{})
        protected=prior.get('mode') in {'final_review','final_rest','mock_day','mock_reserved','external_day'}
        change={'mode':mode,'extra_questions':extra_questions}
        over=prior if protected or mode not in {'reviews','extra'} else {**prior,**change}
        # Reservas derivadas afetam a capacidade, mas não devem ser congeladas
        # no evento: o saldo externo/treinos será recalculado a cada consulta.
        if not protected and config['kind']!='descanso' and mode in {'reviews','extra'}: overrides[day]=change
        p,q=effective_routine(profile,config,over)
        done=(usage or {}).get(day,{})
        capacity[day]={'new':max(0,round(q*p.new_share)-done.get('new',0)),
                       'reviews':max(0,q-round(q*p.new_share)-done.get('reviews',0)),
                       'total':max(0,q-done.get('total',0)), 'slots':max(0,p.max_topics-done.get('slots',0)),'rest':config['kind']=='descanso' or protected}
    for row in sorted(existing,key=lambda r:r['date']):
        if not fits_recovery_bank(row,row,profile.min_block): continue
        left=row['remaining']
        group='new' if row.get('new_topic') else 'reviews'
        for day,c in capacity.items():
            if day<row['date'] or c['rest'] or c['slots']<=0 or row['topic_id'] in (blocked_topics or {}).get(day,()): continue
            available=c['total'] if recovery_uses_total_capacity(row,profile,group) else c[group]
            q=min(left,available,c['total'])
            if q and (explicit_recovery(row) or q>=min(profile.min_block,c['total'])):
                c[group]=max(0,c[group]-q); c['total']-=q; c['slots']-=1; left-=q
            if not left: break
    for row in backlog:
        if not fits_recovery_bank(row,row,profile.min_block): continue
        group='new' if row.get('is_new_for_day') else 'reviews'
        q=row['questions']
        candidates=[dates.get(row['topic_id'])] if mode=='custom' and dates else list(capacity)
        floor=1 if row.get('published_balance') or row.get('reserved_balance') else profile.min_block
        chosen=next((d for d in candidates if d in capacity and not capacity[d]['rest'] and row['topic_id'] not in (blocked_topics or {}).get(d,()) and capacity[d]['slots']>0 and capacity[d][group]>=q and capacity[d]['total']>=q>=min(floor,capacity[d]['total']) and q>0),None)
        if not chosen:
            unassigned.append({'topic_id':row['topic_id'],'path':row['path'],'questions':q,'reason':'Sem vaga com a cota, datas, descanso e limites escolhidos.'})
            continue
        capacity[chosen][group]-=q; capacity[chosen]['total']-=q; capacity[chosen]['slots']-=1
        output.append({'topic_id':row['topic_id'],'path':row['path'],'date':chosen,'original_due':row['original_due'],
                       'questions':q,'new_topic':group=='new','days_late':row['days_late'],
                       **({'published_recovery':True} if row.get('published_balance') or row.get('reserved_balance') else {})})
    return {'rows':output,'unassigned':unassigned,'overrides':overrides,'start':start,'days':days,'mode':mode,'extra_questions':extra_questions,'dates':dates or {}}


def backlog_schedule(backlog,bookings,as_of):
    """Datas reais por tema; atraso de estudo e reserva são estados distintos."""
    dates=defaultdict(set)
    for row in bookings:
        if row.get('remaining',0)>0 and row.get('date'):
            dates[row['topic_id']].add(row['date'])
    output=[]
    for row in backlog:
        known=dates[row['topic_id']]
        current=sorted(d for d in known if d>=as_of)
        chosen=current[0] if current else max(known,default=None)
        status=('Hoje' if chosen==as_of else 'Agendado') if current else ('Data vencida' if chosen else 'Sem nova data')
        output.append({**row,'recovery_date':chosen,'recovery_current':bool(current),'recovery_status':status})
    return output


def past_calendar(states,sessions,saved,start,as_of,backlog):
    latest={r['plan']['date']:r['plan'] for r in saved if r['plan']['date']<as_of}
    actual=defaultdict(int)
    for s in sessions:
        e=s['entry']
        if e['kind']=='bloco': actual[e['day']]+=e['questions']
    delayed=defaultdict(list)
    for row in backlog: delayed[row['original_due']].append(row)
    output={}
    day=_date(start)
    while day<_date(as_of):
        key=day.isoformat()
        plan=latest.get(key)
        output[key]={'date':key,'historical':True,'items':[],'questions':sum(r['questions'] for r in plan['items']) if plan else None,
                     'done_questions':actual[key],'delayed_topics':delayed[key],'has_plan':plan is not None,'kind':'normal'}
        day+=timedelta(days=1)
    return output
