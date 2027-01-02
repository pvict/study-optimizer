"""Créditos de alocação por proposta; tentativas reais nunca são reescritas."""
import json
from .models import normalize_path
from .study_models import AdaptiveProfile, allocation_path


def _key(path): return tuple(normalize_path(path))


def published_groups(rows, planning, catalog, candidates):
    """Recupera a composição publicada se um extra mudou o agrupamento automático."""
    from .topic_catalog import fragment_group_topic
    current={t['topic_id']:t for t in planning}
    missing=[r for r in rows if r['topic_id'] not in current or
             r.get('group_members') and r['group_members']!=current[r['topic_id']].get('group_members')]
    if not missing:return []
    topics={t['topic_id']:t for t in catalog}
    groups={g['topic_id']:g for g in candidates}
    restored=[]
    for row in missing:
        tid=row['topic_id']
        # Capturas anteriores guardavam só o caminho das categorias do catálogo.
        group=groups.get(tid,{})
        members=row.get('group_members') or group.get('members')
        if not members or any(mid not in topics for mid in members):continue
        children=[topics[mid] for mid in members]
        if tid in topics:
            restored.append({**topics[tid],'rollup':True,'is_practice_unit':True,
                             'group_members':members,'group_member_paths':[t['path'] for t in children],
                             'group_evidence':group.get('evidence',[])})
        else:
            fragment=fragment_group_topic(row['path'][:-1],children)
            if fragment['topic_id']==tid:restored.append(fragment)
    return restored


def day_policy(settings,override):
    # Adding/removing an explicit extra is not a request to regenerate the
    # ordinary list. An actual change of goal, kind or schedule is.
    q=settings['questions']
    if settings.get('effective_goal'):
        q-=sum(e['questions'] for e in settings.get('extra_topics',[]) if not e.get('over_limit'))
    return {'questions':q,'kind':settings['kind'],'effective_goal':settings.get('effective_goal',False),
            'mode':override.get('mode')}


def daily_completion_context(repo,day,sessions,profile_id,day_revision,agenda_revision=(),policy=None,extra_credits=None):
    with repo._connection() as db:
        rows=db.execute("SELECT id,payload,created_at FROM study_plan_runs WHERE json_extract(payload,'$.kind')='daily_schedule' AND json_extract(payload,'$.plan.date')=? ORDER BY id",(day,)).fetchall()
        events=[{**dict(r),'entry':json.loads(r['payload'])} for r in db.execute('SELECT * FROM study_events ORDER BY id')]
        profiles=[{**dict(r),'profile':json.loads(r['payload'])} for r in db.execute('SELECT id,payload,created_at FROM study_profiles ORDER BY id')]
        d=db.execute('SELECT updated_at FROM study_days WHERE day=?',(day,)).fetchone()
        config_times={r['id']:r['created_at'] for r in db.execute('SELECT id,created_at FROM study_plan_runs')}
    proposals=[{'id':r['id'],'at':r['created_at'],**json.loads(r['payload'])} for r in rows]
    if not proposals: return {'credits':{},'excess':0,'anchor':None}
    event_by_id={e['id']:e for e in events}
    current=sorted([s for s in sessions if s['entry']['day']==day and s['entry']['kind']=='bloco'],key=lambda s:s.get('first_event_id',s['id']))
    actual_cache={}
    def before(proposal,entry):
        cutoff=proposal.get('event_cutoff')
        return entry['first_event_id']>cutoff if cutoff is not None else event_by_id[entry['first_event_id']]['created_at']>proposal['at']
    def actual_at(proposal):
        if proposal['id'] not in actual_cache:
            latest={}
            for e in events:
                after=e['id']>proposal['event_cutoff'] if 'event_cutoff' in proposal else e['created_at']>proposal['at']
                if after: continue
                latest[e['session_id']]=e
            totals={}
            for e in latest.values():
                v=e['entry']
                if e['action']=='save' and v['day']==day and v['kind']=='bloco':
                    key=_key(allocation_path(v)); totals[key]=totals.get(key,0)+v['questions']
            actual_cache[proposal['id']]=totals
        return actual_cache[proposal['id']]
    planned_cache={}
    def planned_total(proposal,item):
        key=(proposal['id'],item['topic_id'])
        if key not in planned_cache:
            value=proposal.get('planned_totals',{}).get(item['topic_id'])
            if value is None:
                inherited=0
                for previous in reversed(proposals):
                    if previous['id']>=proposal['id']: continue
                    old=next((i for i in previous['plan']['items'] if _key(i['path'])==_key(item['path'])),None)
                    if old:
                        inherited=max(0,actual_at(proposal).get(_key(item['path']),0)-planned_total(previous,old)); break
                value=max(0,item['questions']-inherited)
            planned_cache[key]=value
        return planned_cache[key]
    credits={}; credited_by_path={}
    for s in current:
        s={**s,'first_event_id':s.get('first_event_id',s['id'])}; key=_key(allocation_path(s['entry']))
        match=None
        for proposal in reversed(proposals):
            if not before(proposal,s): continue
            item=next((i for i in proposal['plan']['items'] if _key(i['path'])==key),None)
            if item: match=(proposal,item); break
        if not match:
            credited_by_path[key]=credited_by_path.get(key,0)+s['entry']['questions']; continue
        proposal,item=match
        limit=planned_total(proposal,item)
        # A dose migrada para os opcionais continua sendo parte da proposta
        # original. Não rotular como excesso apenas porque a meta reservada
        # para aquele tema foi reduzida durante o dia.
        reference=next((p for p in proposals if p['id']==proposal.get('daily_anchor_id')),None)
        if reference:
            original=next((i for i in reference['plan']['items'] if _key(i['path'])==key),None)
            if original:limit=max(limit,planned_total(reference,original))
        allowance=max(0,limit-credited_by_path.get(key,0))
        credits[s['session_id']]=min(s['entry']['questions'],allowance)
        credited_by_path[key]=credited_by_path.get(key,0)+credits[s['session_id']]
    excess=sum(s['entry']['questions']-credits.get(s['session_id'],s['entry']['questions']) for s in current)
    def settings(profile):
        return {k:v for k,v in AdaptiveProfile(**profile).to_dict().items()
                if k not in {'review_strategy','weekly_questions','coverage_max_gap'}}
    current_profile=next((p['profile'] for p in profiles if p['id']==profile_id),AdaptiveProfile().to_dict())
    legacy_cutoff=d['updated_at'] if d else ''
    legacy_cutoff=max(legacy_cutoff,max((config_times.get(i,'') for i in agenda_revision),default=''))
    def compatible(proposal):
        old_profile=next((p['profile'] for p in reversed(profiles) if p['id']==proposal['profile_id']),None) if 'profile_id' in proposal else next((p['profile'] for p in reversed(profiles) if p['created_at']<=proposal['at']),AdaptiveProfile().to_dict())
        compatible=old_profile is not None and settings(old_profile)==settings(current_profile)
        stored_policy={k:v for k,v in proposal.get('day_policy',{}).items() if k!='recovery_id'}
        compatible=compatible and (stored_policy==policy if policy is not None and 'day_policy' in proposal else
            proposal.get('day_revision')==day_revision if 'day_revision' in proposal else proposal['at']>=legacy_cutoff)
        compatible=compatible and (proposal.get('agenda_revision')==list(agenda_revision) if 'agenda_revision' in proposal else proposal['at']>=legacy_cutoff)
        return compatible
    anchor=None
    if policy is not None:
        # Only the current uninterrupted configuration era. New captures
        # keep a pointer to its first proposal, including after manual extras.
        for p in reversed(proposals):
            if not compatible(p):break
            anchor=next((a for a in proposals if a['id']==p.get('daily_anchor_id')),p)
            if p.get('replaces_daily_anchor'):break
        if anchor and anchor.get('base_questions')==0 and anchor.get('day_policy',{}).get('recovery_id'):
            # Um teto antigo pode ter congelado um dia sem vagas para temas.
            anchor=None
        if anchor:
            at=actual_at(anchor)
            now={}
            for s in current:
                key=_key(allocation_path(s['entry']))
                extra=(extra_credits or {}).get(s['session_id'],0) if before(anchor,{**s,'first_event_id':s.get('first_event_id',s['id'])}) else 0
                now[key]=now.get(key,0)+s['entry']['questions']-extra
            rows=[]
            for order,item in enumerate(anchor['plan']['items']):
                key=_key(item['path'])
                captured=anchor.get('actual_at_capture',{}).get(item['topic_id'],at.get(key,0))
                pending=max(0,item['questions']-captured-item.get('extra_pending',item.get('manual_pending',0)))
                remaining=max(0,pending+captured-now.get(key,0))
                if remaining:
                    row={**item,'questions':pending+captured,'remaining':remaining,'frozen_order':order}
                    supply=item.get('planner_supply')
                    if supply:
                        row.update(frozen_supply_required=supply['recommended'],
                                   frozen_supply_completed=max(0,supply['completed']+now.get(key,0)-captured))
                    rows.append(row)
            base=anchor.get('base_questions',sum(at.values())+sum(
                max(0,i['questions']-at.get(_key(i['path']),0)-i.get('extra_pending',i.get('manual_pending',0)))
                for i in anchor['plan']['items']))
            anchor={'id':anchor['id'],'base_questions':base,'rows':rows}
    return {'credits':credits,'excess':excess,'anchor':anchor}
