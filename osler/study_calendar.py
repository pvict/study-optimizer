"""Próximos contatos e cenários condicionais, sem criar resultados futuros."""
from copy import deepcopy
from datetime import timedelta

from .planning import _date
from .adaptive_planning import allocate_day
from .study_replanning import effective_routine
from .study_prevention import preventive_state,projected_backlog
from .review_policy import review_order
from .study_capacity import practice_state,capacity_limits
from .study_swaps import swap_rows
from .final_review import special_config,final_reservations
from .study_triage_policy import apply_triage
from .exam_practice import practice_context,decorate_practice_plan
from .study_agenda import unavailable_return_ids
from .study_allocation import fits_recovery_bank,has_small_bank,topic_is_new
from .topic_trajectory import MAX_BANK_CYCLES


def forecast_calendar(states,profile,start,days,sessions,settings,today_plan=None,agenda=None,*,spacing_scenario='unchanged',next_contact_only=False,progress=None):
    return list(iter_forecast_calendar(states,profile,start,days,sessions,settings,today_plan,agenda,
                spacing_scenario=spacing_scenario,next_contact_only=next_contact_only,progress=progress))


def iter_forecast_calendar(states,profile,start,days,sessions,settings,today_plan=None,agenda=None,*,spacing_scenario='unchanged',next_contact_only=False,progress=None):
    """Mesma previsão por dia, permitindo encerrar uma consulta já satisfeita."""
    from .evolution_spacing import SCENARIOS,advance_projected_spacing
    if spacing_scenario not in SCENARIOS: raise ValueError('Escolha um cenário de espaçamento válido.')
    if next_contact_only and spacing_scenario!='unchanged': raise ValueError('Próximos contatos não presumem sucesso futuro.')
    if type(days) is not int or not 1<=days<=548: raise ValueError('O calendário prevê até18meses.')
    working=deepcopy(states)
    bank_remaining={} if next_contact_only else {t['topic_id']:MAX_BANK_CYCLES*t['total'] for t in working
                   if profile.min_block<=t['total']<2*profile.min_block}
    contact_counts={t['topic_id']:len([d for d in t.get('spacing',{}).get('coverage_days' if profile.review_strategy=='coverage_v3' else 'block_days',[]) if d<=start]) for t in working}
    pending={q['session_id']:{**q,'remaining':q['questions']} for t in working for q in t.get('pending_reviews',[])}
    automatic_ids={t['topic_id'] for t in working if not has_small_bank(t,profile.min_block)}
    automatic_pending={q['session_id'] for t in working if t['topic_id'] in automatic_ids for q in t.get('pending_reviews',[])}
    agenda=deepcopy(agenda or {'rows':[],'overrides':{}})
    for offset in range(days):
        if progress and (offset%7==0 or offset==days-1):progress(offset,days)
        day=(_date(start)+timedelta(days=offset)).isoformat()
        if offset==1:
            for state in working:
                if state.get('needs_first_contact') is False:
                    state['is_new_for_day']=False
        if agenda.get('triage_policies'):
            for state in working:
                state['pending_reviews']=[{**q,'questions':pending[q['session_id']]['remaining']}
                    for q in state.get('pending_reviews',[]) if pending[q['session_id']]['remaining']>0]
        working=apply_triage(working,agenda.get('triage_policies',[]),day)
        config=settings.get(day,{'questions':profile.max_questions,'kind':'normal','extra_topics':[]})
        override=agenda['overrides'].get(day,{})
        config=special_config(config,override)
        daily_profile,daily_target=effective_routine(profile,config,agenda['overrides'].get(day,{}))
        if (profile.start_date and day<profile.start_date) or (spacing_scenario=='progressive' and day>profile.exam_date):
            plan=allocate_day([],daily_profile,None,config['kind'],sessions if offset==0 else [],day,question_target=daily_target)
            yield {**plan,'projection':True,'pending_planned':0,'pending_backlog':0,'topic_backlog':0,'backlog_items':[]}
            continue
        active=[]
        for state in working:
            if state['topic_id'] not in automatic_ids: continue
            returns=[q['due_date'] for q in state.get('pending_reviews',[]) if pending[q['session_id']]['remaining']>0]
            if next_contact_only and state.get('awaiting_result') and not any(d<=day for d in returns): continue
            decorated=preventive_state(state,day,agenda.get('policies',[]),returns)
            decorated['pending_reviews']=[{**q,'questions':pending[q['session_id']]['remaining']} for q in state.get('pending_reviews',[]) if pending[q['session_id']]['remaining']>0]
            due=decorated['allocation_due']
            eligible=(not state.get('reschedule_date') or state['reschedule_date']<=day) and (not offset or day==profile.start_date or due is None or due<=day)
            if not eligible: continue
            decorated.update(practice_state(decorated,day,daily_profile))
            original=min(returns+([state['next_review']] if state.get('next_review') else []),default=None)
            contact_age=max(0,(_date(day)-_date(state['last_contact'])).days) if state.get('last_contact') else 0
            reduced=state.get('cards_reduced_day')
            reduced_due=bool(reduced and (_date(day)-_date(reduced)).days>=14 and
                             (not state.get('last_contact') or state['last_contact']<reduced or contact_age>=14))
            temporal='urgente' if state.get('review_committed',True) and contact_age>=2*state.get('review_interval_days',profile.max_contact_gap) else 'alta' if reduced_due or original and original<=day else 'normal'
            ranks={'urgente':0,'alta':1,'normal':2}
            decorated['priority']=min((state.get('evidence_priority',state['priority']),temporal),key=ranks.get)
            active.append(decorated)
        active.sort(key=lambda t:review_order(t,day))
        by_id={t['topic_id']:t for t in working}
        daily_swaps=swap_rows(agenda.get('swaps',[]),sessions,day)
        present={t['topic_id'] for t in active}
        active.extend(by_id[r['topic_id']] for r in daily_swaps if r['remaining'] and r['topic_id'] in by_id and r['topic_id'] not in present)
        extras=[{**by_id[e['topic_id']],'extra_id':e['extra_id'],'requested':e['questions'],'after_event_id':e['after_event_id'],'over_limit':e.get('over_limit',False)} for e in config.get('extra_topics',[]) if e['topic_id'] in by_id]
        due_reservations=[r for r in agenda['rows'] if r['date']<=day and r['remaining']>0 and
                          r['topic_id'] in by_id and fits_recovery_bank(by_id[r['topic_id']],r,profile.min_block) and
                          (not r.get('planner_completed_day') or day<=r['planner_completed_day'])]
        if override.get('mode')=='final_review':
            due_reservations=final_reservations(override,day,sessions)
            allowed={r['topic_id'] for r in due_reservations}
            active=[t for t in working if t['topic_id'] in allowed]
            daily_swaps=[]; extras=[]
        # Reservas também podem antecipar a fila normal; jamais duplicar o tema.
        active_ids={t['topic_id'] for t in active}
        active.extend(by_id[r['topic_id']] for r in due_reservations if r['topic_id'] in by_id and r['topic_id'] not in active_ids)
        # Sem lotes, a capacidade só lê o estado já existente; não copiar o
        # catálogo inteiro em cada dia de uma previsão de centenas de dias.
        capacity_states=[{**t,'pending_reviews':[{**q,'questions':pending[q['session_id']]['remaining']} for q in t['pending_reviews'] if pending[q['session_id']]['remaining']>0]}
                         if t.get('pending_reviews') else t for t in working]
        ordinary_limits={}
        if bank_remaining:
            committed={r['topic_id'] for r in due_reservations}|{r['topic_id'] for r in daily_swaps}
            committed.update(t['topic_id'] for t in active if any(q['due_date']<=day for q in t.get('pending_reviews',[])))
            ordinary_limits={key:left for key,left in bank_remaining.items() if key not in committed}
            def cap_repetitions(rows):
                return [{**t,'forecast_bank_remaining':ordinary_limits[t['topic_id']]} if t['topic_id'] in ordinary_limits else t
                        for t in rows if ordinary_limits.get(t['topic_id'],daily_profile.min_block)>=daily_profile.min_block]
            active=cap_repetitions(active)
            capacity_states=cap_repetitions(capacity_states)
        allocation_sessions=practice_context(agenda,day,sessions)['ordinary_sessions'] if override.get('area_reserved') else sessions
        plan=deepcopy(today_plan) if offset==0 and today_plan else allocate_day(active,daily_profile,None,config['kind'],allocation_sessions if offset==0 else [],day,question_target=daily_target,extra_topics=extras,reservations=due_reservations,capacity_states=capacity_states,capacity_limits=capacity_limits(profile,day,settings,agenda),swaps=daily_swaps,unavailable_ids=unavailable_return_ids(agenda,day),missed_blocks=agenda.get('missed_blocks'))
        plan['routine_override']=agenda['overrides'].get(day,{})
        scheduled_pending=0
        for item in plan['items']:
            if item['topic_id'] not in by_id: continue
            agenda.get('missed_blocks',{}).pop(item['topic_id'],None)
            t=by_id[item['topic_id']]
            if item['topic_id'] in bank_remaining:
                bank_remaining[item['topic_id']]=max(0,bank_remaining[item['topic_id']]-item['questions']+item.get('extra_pending',0))
            if item.get('rescheduled'):
                for row in due_reservations:
                    if row['topic_id']==item['topic_id']: row['remaining']=max(0,row['remaining']-item['questions'])
                if not any(r['topic_id']==item['topic_id'] and r['remaining'] for r in agenda['rows']): t.pop('reschedule_date',None)
            already_recorded=day in t.get('spacing',{}).get('coverage_days' if profile.review_strategy=='coverage_v3' else 'block_days',[])
            number=contact_counts[t['topic_id']]-(1 if already_recorded else 0)
            item['review_number']=number
            item['stage']=('Primeiro contato' if topic_is_new(item) else
                           'Manutenção' if profile.review_strategy=='coverage_v3' and number>=3 else
                           'Revisão '+str(number) if number else 'Diagnóstico')
            if next_contact_only:
                item['forecast_basis']='known_return' if item.get('review_kind')=='lot_only' else 'next_contact'
                item['conditional']=offset>0
                if item.get('review_kind')=='lot_only': item['stage']='Retorno de questões'
            if item['questions']>=profile.min_block and not already_recorded and item.get('review_kind')!='lot_only': contact_counts[t['topic_id']]+=1
            free=item['questions']
            for q in t.get('pending_reviews',[]):
                record=pending[q['session_id']]
                if record['due_date']<=day:
                    assigned=min(free,record['remaining'])
                    record['remaining']-=assigned
                    free-=assigned
                    scheduled_pending+=assigned
            if profile.review_strategy in {'balanced_v2','coverage_v3'} and item.get('review_kind')=='lot_only':
                t.setdefault('coordinated_credits',[]).append({'date':day,'questions':item['questions']})
            if spacing_scenario=='progressive':
                advance_projected_spacing(t,profile,day,item['questions'],lot_only=item.get('review_kind')=='lot_only')
                item['assumed_interval_after']=t.get('review_interval_days',7)
            covers_budget=bool(profile.review_strategy in {'balanced_v2','coverage_v3'} and t.get('theme_review_due') and
                abs((_date(day)-_date(t['theme_review_due'])).days)<=2 and
                item['questions']>=t.get('theme_recommended_questions',profile.min_block))
            if item.get('review_kind')!='lot_only' or covers_budget:
                t['theme_review_due']=None if next_contact_only else (_date(day)+timedelta(days=t.get('review_interval_days',7))).isoformat()
                if next_contact_only: t['awaiting_result']=True
            future_returns=[q['due_date'] for q in t.get('pending_reviews',[]) if pending[q['session_id']]['remaining']>0]
            t['next_review']=min(future_returns+([t.get('theme_review_due')] if t.get('theme_review_due') else []),default=None)
            t['last_contact']=day
            t['available_new']=max(0,t['available_new']-item['new_questions'])
            t['status']='revisao'
            t['is_new_for_day']=False
            t['needs_first_contact']=False
            t['priority']=t.get('evidence_priority',t['priority'])
            t['review_committed']=True
            # Só projeção: evidência observada, posteriors e sessões não são alterados.
        decorate_practice_plan(plan,agenda,day,sessions)
        automatic_states=[t for t in working if t['topic_id'] in automatic_ids
                          and ordinary_limits.get(t['topic_id'],daily_profile.min_block)>=daily_profile.min_block]
        backlog=projected_backlog(automatic_states,pending,day,start_date=profile.start_date)
        yield {**plan,'projection':offset>0,'forecast_mode':'next_contact' if next_contact_only else spacing_scenario,
                       'awaiting_results':sum(bool(t.get('awaiting_result')) for t in working),
                       'pending_planned':scheduled_pending,
                       'pending_backlog':sum(pending[sid]['remaining'] for sid in automatic_pending if pending[sid]['due_date']<=day),
                       'topic_backlog':len(backlog),'backlog_items':backlog,
                       'initial_topics_waiting':sum(not t.get('review_committed',True) and t['status']!='sem_registro' for t in automatic_states)}
    if progress:progress(days,days)
