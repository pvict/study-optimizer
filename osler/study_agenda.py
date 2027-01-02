"""Agenda auditável sobre o registro imutável de planos já existente (schema9)."""
import hashlib
import json
from .study_storage import StudyStore,_encoded
from .storage import utc_now
from .models import normalize_path
from .study_models import allocation_path
from . import review_policy


def flexible_reservation(row):
    """Só remanejamentos gerais automáticos podem ceder lugar na distribuição."""
    return bool(row.get('automatic_replan') and not any(row.get(flag) for flag in
        ('manual_date','daily_proposal','swap_return','return_unavailable','final_review','correction','published_recovery')))


def measured_flexible_contact(row,sessions,profile,as_of):
    """Reservas automáticas representam um contato, não uma dívida imutável.

    Um bloco novo/misto com amostra exata suficiente, posterior à criação,
    substitui a quantidade antiga pela decisão atual (boa ou ruim).
    A evidência histórica permanece válida para esse fim mesmo se ficar antiga.
    """
    if profile.review_strategy not in {'balanced_v2','coverage_v3'} or not flexible_reservation(row) or row['remaining']>=row['questions']:
        return False
    key=tuple(normalize_path(row['path']))
    eligible=[s['entry'] for s in sessions if s.get('first_event_id',s.get('id',0))>row['cutoff']
              and row['created_day']<=s['entry']['day']<=as_of
              and tuple(normalize_path(s['entry']['path']))==key
              and s['entry']['kind']=='bloco' and not s['entry'].get('review_of')
              and s['entry']['mode'] in {'novas','mistas'} and s['entry'].get('correct') is not None]
    from .balanced_reviews import daily_evidence
    return any(e['exact'] and e['n']>=profile.min_block for e in daily_evidence(eligible,as_of,profile.min_block))


def effective_applies(records,as_of):
    eligible=[r for r in records if r.get('created_day','0001-01-01')<=as_of]
    canceled={r['plan_id'] for r in eligible if r.get('kind')=='reschedule.cancel'}
    all_applies={r['id']:r for r in eligible if r.get('kind')=='reschedule.apply'}
    candidates=[r for r in all_applies.values() if r['id'] not in canceled]
    replaced=set()
    def suppress(previous):
        if previous in replaced: return
        replaced.add(previous)
        ancestor=all_applies.get(previous,{})
        if ancestor.get('replaces_plan_id'): suppress(ancestor['replaces_plan_id'])
    for row in candidates:
        if row.get('replaces_plan_id'): suppress(row['replaces_plan_id'])
    return [r for r in candidates if r['id'] not in replaced]


def planning_token(db):
    tables=['study_events','study_profiles','study_plan_runs','guide_settings','guide_days','incidence_datasets',
            'observations','observation_events','reduction_actions','audit_events','planner_events','exam_targets',
            'study_errors','mock_exams','mock_exam_areas','mock_exam_topics','algorithm_parameters','algorithm_selections']
    values=[(name,db.execute('SELECT COALESCE(MAX(rowid),0) FROM '+name).fetchone()[0]) for name in tables]
    values.append(('days',[tuple(r) for r in db.execute('SELECT day,revision FROM study_days ORDER BY day')]))
    values.append(('review_policy',review_policy.POLICY_VERSION))
    return hashlib.sha256(_encoded(values).encode()).hexdigest()


def daily_agenda_revision(agenda, day):
    return sorted(r['id'] for r in agenda.get('active', [])
                  if (r.get('scope') != 'home_overdue' or r['start'] <= day)
                  and (r.get('scope') != 'group_split' or r['created_day'] != day)
                  and not (r.get('scope')=='mock_correction' and r.get('preserve_today') and r['created_day']==day))


def booking_completed(item,sessions):
    """Mesmo crédito para saldo da reserva e conclusão parcial."""
    from .mock_exams import _prefix
    from .exam_practice import correction_sources
    sources=tuple(_prefix(k) for k in correction_sources(item))
    key=tuple(normalize_path(item['path']))
    return sum(s['entry']['questions'] for s in sessions if s['entry']['kind']=='bloco' and
        (not sources or not s['session_id'].startswith(sources)) and
        (not sources or s['entry']['day']>=item['date']) and
        s.get('first_event_id',s.get('id',0))>item['cutoff'] and s['entry']['day']>=item['created_day'] and
        key in (tuple(normalize_path(s['entry']['path'])),tuple(normalize_path(allocation_path(s['entry'])))))


class StudyAgenda:
    def __init__(self,repo):
        self.repo=repo
        self.store=StudyStore(repo)

    def token(self):
        with self.repo._connection() as db: return planning_token(db)

    def records(self):
        with self.repo._connection() as db:
            return [{'id':r['id'],**json.loads(r['payload'])} for r in db.execute('SELECT id,payload FROM study_plan_runs ORDER BY id')]

    def append(self,payload,expected_token,*,before=()):
        with self.repo._connection() as db:
            db.execute('BEGIN IMMEDIATE')
            if planning_token(db)!=expected_token: raise ValueError('O plano mudou. Atualize a prévia antes de aplicar.')
            for record in (*before,payload):
                encoded=_encoded(record)
                digest=hashlib.sha256(encoded.encode()).hexdigest()
                db.execute('INSERT OR IGNORE INTO study_plan_runs(payload,digest,created_at) VALUES(?,?,?)',(encoded,digest,utc_now()))
            return db.execute('SELECT id FROM study_plan_runs WHERE digest=?',(digest,)).fetchone()[0]

    def daily_plans(self,*,historical_sessions=None):
        from .planner_service import today_local
        records=self.records()
        unavailable={}
        for r in effective_applies(records,today_local().isoformat()):
            if r.get('scope')=='return_unavailable':
                unavailable.setdefault(r['created_day'],set()).update(r['selected'])
            elif r.get('scope')=='group_split':
                unavailable.setdefault(r['created_day'],set()).add(r['split_group']['topic_id'])
        # Capturas originais ficam intactas. Indisponibilidade declarada não é falta.
        captures=[{**r,'plan':{**r['plan'],'items':[i for i in r['plan']['items']
                if i['topic_id'] not in unavailable.get(r['plan']['date'],set())]}}
                for r in records if r.get('kind')=='daily_schedule']
        if historical_sessions is not None:
            from collections import defaultdict
            from .study_read_model import completed_daily_plans
            done=defaultdict(int)
            for s in historical_sessions:
                e=s['entry']
                if e['kind']=='bloco':done[(e['day'],tuple(normalize_path(allocation_path(e))))]+=e['questions']
            latest_ids={r['plan']['date']:r['id'] for r in captures}
            return [{'id':latest_ids[day],'plan':plan} for day,plan in
                    completed_daily_plans([{'data':r} for r in captures],done).items()]
        return [{k:r[k] for k in ('id','plan','base_questions','event_cutoff','day_policy',
                                  'ordinary_target_questions','manual_extra_questions','independent_blocks') if k in r} for r in captures]

    def remember(self,view,*,rplus=None):
        payload=self.daily_payload(view,rplus=rplus)
        if isinstance(payload,dict):
            return self.store.save_plan(payload,expected_planning_token=view.get('planning_token'))
        return payload

    def daily_payload(self,view,*,rplus=None):
        if view['plan'].get('not_started'): return None
        if 'states' in view and not view['states']: return None
        if view['plan'].get('routine_override',{}).get('mode') in {'final_review','final_rest','mock_day','mock_reserved'}: return None
        actual={}; credited={}
        from .exam_practice import practice_context
        for s in practice_context(view.get('agenda',{}),view['date'],view['sessions'])['ordinary_sessions']:
            e=s['entry']
            if e['day']==view['date'] and e['kind']=='bloco':
                key=tuple(normalize_path(allocation_path(e)))
                actual[key]=actual.get(key,0)+e['questions']
                credited[key]=credited.get(key,0)+view['plan'].get('allocation_credits',{}).get(s['session_id'],e['questions'])
        payload={'kind':'daily_schedule','plan':{'date':view['date'],'items':[
            {'topic_id':i['topic_id'],'path':i['path'],'questions':i['questions']+actual.get(tuple(normalize_path(i['path'])),0),
             **({'group_members':i['group_members']} if i.get('group_members') else {}),
             **({'manual_pending':i['manual_pending']} if i.get('manual_pending') else {}),
             **({'extra_pending':i['extra_pending']} if i.get('extra_pending') else {}),
             **({'planner_supply':i['planner_supply']} if i.get('planner_supply') else {})} for i in view['plan']['items']]}}
        from .daily_excess import day_policy
        agenda=view.get('agenda',{})
        recovery=agenda.get('quantity_recovery') or {}
        if view.get('day',{}).get('settings'):
            payload.update(independent_blocks=True,day_policy=day_policy(view['day']['settings'],view['plan'].get('routine_override',{})),
                base_questions=view['plan']['base_questions'],
                ordinary_target_questions=view['plan'].get('ordinary_target_questions',view['plan']['target_questions']),
                manual_extra_questions=view['plan'].get('manual_extra_questions',0))
        if 'day_policy' in payload:
            payload['daily_activities']={
                'day':view['date'],
                'area':{r['id']:r['missed_date'] for r in agenda.get('area_practice',[])
                        if r['date']==view['date'] and r.get('recovery')},
                'external':{'settings_id':recovery.get('config',{}).get('id'),
                            'questions':view['plan'].get('routine_override',{}).get('recovery_reserved',0)},
                'rplus':rplus,
            }
        if view['plan'].get('daily_anchor_id'):
            payload['daily_anchor_id']=view['plan']['daily_anchor_id']
        payload.update(event_cutoff=max((s['id'] for s in view['sessions']),default=0),
            actual_at_capture={i['topic_id']:actual.get(tuple(normalize_path(i['path'])),0) for i in view['plan']['items']},
            planned_totals={i['topic_id']:i['questions']+credited.get(tuple(normalize_path(i['path'])),0) for i in view['plan']['items']},
            agenda_revision=daily_agenda_revision(agenda,view['date']),
            profile_id=view.get('profile_id',0),day_revision=view.get('day',{}).get('revision',0))
        previous=next((r for r in reversed(self.records()) if r.get('kind')=='daily_schedule' and r['plan']['date']==view['date']),None)
        if previous and all(previous.get(k)==payload.get(k) for k in ['plan','event_cutoff','actual_at_capture','planned_totals','profile_id','day_revision','agenda_revision','day_policy','base_questions','ordinary_target_questions','manual_extra_questions','daily_activities','independent_blocks']) and (
                previous.get('daily_anchor_id',previous['id'])==payload.get('daily_anchor_id',previous['id'])): return previous['id']
        payload['previous_daily_id']=previous['id'] if previous else 0
        return payload

    def active(self,sessions,as_of,excluded_plan_ids=(),*,proposed=None,card_context=None):
        from .planner_service import today_local
        records=self.records()
        if proposed is not None:
            records=[*records,{'id':max((r['id'] for r in records),default=0)+1,**proposed}]
        applies=[r for r in effective_applies(records,as_of) if r['id'] not in excluded_plan_ids]
        anchor=min(as_of,today_local().isoformat())
        daily_activities=next((r.get('daily_activities',{}) for r in reversed(records)
                               if r.get('kind')=='daily_schedule' and r['plan']['date']==anchor),{})
        rows={}
        overrides={}
        policies=[]
        triage_policies=[]
        for r in applies:
            overrides.update(r.get('overrides',{}))
            if r.get('scope')=='preventive': policies.append({**r['policy'],'plan_id':r['id']})
            if r.get('scope')=='triage': triage_policies.append({**r['policy'],'plan_id':r['id']})
            selected=set(r.get('selected',[]))
            rows={key:item for key,item in rows.items() if item['topic_id'] not in selected}
            for item in r['rows']:
                general=r.get('scope') in {None,'home_overdue'} and r.get('mode') in {'balanced','reviews','extra','custom'}
                rows[tuple(normalize_path(item['path']))]={**item,'plan_id':r['id'],'cutoff':r['cutoff'],'created_day':r['created_day'],
                    'automatic_replan':bool(general and r['mode']!='custom'),
                    'manual_date':bool(item.get('manual_date') or general and r['mode']=='custom')}
        from .study_swaps import active_swaps
        swaps=active_swaps(records,as_of)
        for swap in swaps:
            for item in swap.get('returns',[]):
                key=tuple(normalize_path(item['path']))
                booking=item.get('booking_id',swap['id'])
                if key in rows and rows[key]['plan_id']>booking: continue
                rows[key]={**item,'plan_id':booking,'cutoff':item.get('cutoff',swap['cutoff']),
                                                         'created_day':swap['created_day'],'swap_return':swap['slot_id']}
        correction_done_today=0
        from .exam_practice import MANAGED_CORRECTION_POLICIES
        for key,item in rows.items():
            used=booking_completed(item,sessions)
            item['remaining']=max(0,item['questions']-used)
            if used and item.get('reinforcement_policy') in MANAGED_CORRECTION_POLICIES and not item.get('shared_reservation'):
                previous=booking_completed(item,[s for s in sessions if s['entry']['day']<as_of])
                correction_done_today+=max(0,min(used,item['questions'])-min(previous,item['questions']))
        from .planner_completion import active_completions
        completions=active_completions(records,sessions,as_of)
        for item in rows.values():
            closed=next((r for r in completions if r['topic_id']==item['topic_id'] and
                         item['plan_id']<r['id'] and item['date']<=r['day']),None)
            if closed:
                item['planner_completed_day']=closed['day']
                if as_of>closed['day'] or closed.get('manual_partial'):item['remaining']=0
        from .mock_exams import MockExams
        from .exam_practice import area_institutions,practice_context,EXCLUSIVE
        active_exams=MockExams(self.repo).active()
        from .training_recovery import apply_dates
        apply_dates(applies, records, active_exams, anchor, overrides)
        if any(row.get('doubt_only') for row in rows.values()):
            from .exam_practice import correction_sources
            rplus={r['result_id']:r for r in records if r.get('kind')=='rplus.result' and r['created_day']<=as_of}
            sources={r['exam_key'] for r in active_exams}
            sources.update('rplus:'+key for key,r in rplus.items() if r['action']=='save')
            rows={key:row for key,row in rows.items() if not row.get('doubt_only') or
                  sources.intersection(correction_sources(row))}
        practice=next((r for r in reversed(applies) if r.get('scope')=='area_practice'),{})
        area_rows=[r for r in area_institutions(practice.get('occurrences',[]),records,as_of)
                   if r['date'] and r.get('status')!='blocked']
        results=[r for r in active_exams if r['exam'].get('practice_id')]
        practice_agenda={'area_practice':area_rows,'area_results':results}
        day_settings=self.store.days()
        if area_rows:
            from .exam_practice import recover_area_occurrences
            from .study_models import AdaptiveProfile
            from .exam_goals import ExamGoals
            profile=AdaptiveProfile(**self.store.profile()['profile'])
            exams={r['target']['exam_date'] for r in ExamGoals(self.repo).active()}
            area_rows=recover_area_occurrences(area_rows,results,anchor,min(practice['request']['end'],profile.exam_date),profile,day_settings,overrides,sessions,exams,
                pinned=daily_activities.get('area'),pinned_day=daily_activities.get('day'))
            practice_agenda['area_practice']=area_rows
        for day in {r['date'] for r in area_rows}|{r['exam']['day'] for r in results}:
            prior=overrides.get(day,{})
            config=day_settings.get(day,{})
            if prior.get('mode') in EXCLUSIVE or config.get('kind')=='descanso': continue
            context=practice_context(practice_agenda,day)
            if context['tasks']: overrides[day]={**prior,'area_reserved':context['reserved']}
        deferrals=[r for r in applies if r.get('scope')=='return_unavailable']
        return_dates={}
        for r in deferrals:
            for sid,day in r['return_dates'].items():return_dates[sid]=max(day,return_dates.get(sid,day))
        from .recovery import RecoveryService
        recovery_service=RecoveryService(self.repo)
        recovery=None
        if recovery_service.settings():
            end=self.store.profile()['profile']['exam_date']
            overrides,recovery=recovery_service.decorate(as_of,day_settings,overrides,end,rows.values(),card_context,
                daily_activities=daily_activities)
        return {'rows':[r for r in rows.values() if r['remaining']>0],'overrides':overrides,'active':applies,'policies':policies,'triage_policies':triage_policies,'swaps':swaps,
                'correction_done_today':correction_done_today,
                'quantity_recovery':recovery,
                'daily_activities':daily_activities,
                'return_deferrals':deferrals,'return_dates':return_dates,
                **practice_agenda,
                'planner_completions':completions,
                'history':[r for r in records if r.get('kind','').startswith('reschedule.')]}


def unavailable_return_ids(agenda,day):
    return {tid for r in agenda.get('return_deferrals',[]) if r['created_day']<=day<r['available_from'] for tid in r['selected']}
