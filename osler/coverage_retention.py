"""Política operacional de cobertura: datas reais, amostras e prioridade, não curva de memória calibrada."""
from dataclasses import replace
from datetime import timedelta
from math import ceil

from .balanced_reviews import balanced_spacing, daily_evidence, _weak_contact
from .planning import _date


COVERAGE_STRATEGY = 'coverage_v3'
INCIDENCE_PRIORITY_FLOOR = .20


def coverage_spacing(entries, profile, as_of, incidence_strength=0, *, low_incidence=False):
    """Uma boa amostra pode espaçar o tema; repetições boas não renovam a evidência independente."""
    p=profile.parameters
    base=balanced_spacing(entries,replace(profile,max_contact_gap=profile.coverage_max_gap),as_of,incidence_strength)
    rows=daily_evidence(entries,as_of,profile.min_block,p.raw_low_threshold)
    floor=max(8,profile.min_block)
    formal=[]
    anchor=None
    good=[]
    short_interval=None
    deficit_days=[]
    routine_review=False
    threshold=max(.85,profile.target_accuracy/100-.05)
    for row in rows:
        eligible=row['exact'] and row['mode'] in {'novas','mistas'} and row['n']>=floor
        weak=_weak_contact(row,profile.min_block,p.raw_low_threshold)
        spaced=eligible and (not formal or (_date(row['day'])-_date(formal[-1]['day'])).days>=max(7,p.spaced_min_days))
        if spaced: formal.append(row)
        if weak or eligible and row['rate']<threshold:
            good=[];anchor=row
            severe=row['rate']<p.failure_threshold
            if low_incidence and not severe:
                day=_date(row['day'])
                recurrent=any(p.spaced_min_days<=(day-previous).days<=profile.recent_days
                              for previous in reversed(deficit_days))
                short_interval=max(p.second_interval,14 if recurrent else 21)
                routine_review=not recurrent
            elif severe:
                short_interval=p.failure_interval
                routine_review=False
            else:
                short_interval=max(p.failure_interval,7) if weak else 7 if row['rate']<.75 else 10
                routine_review=False
            deficit_days.append(_date(row['day']))
            continue
        if not eligible: continue
        if not good or (_date(row['day'])-_date(good[-1]['day'])).days>=max(7,p.spaced_min_days):
            if good and (_date(row['day'])-_date(good[-1]['day'])).days>profile.recent_days:
                good=[]
            good.append(row);anchor=row;short_interval=None
            deficit_days.clear();routine_review=False
    strength=max(0,min(1,incidence_strength))
    if anchor is None:
        interval=max(21,p.second_interval) if low_incidence else min(14,base['interval'])
        evidence=base['last_evidence_day']
    else:
        evidence=anchor['day']
        if short_interval is not None:
            interval=short_interval
        elif len(good)>=2 and sum(r['n'] for r in good[-2:])>=max(30,p.sufficient_sample):
            # Dois contatos espaçados com amostra conjunta: manutenção mais longa.
            interval=ceil(60-25*strength)
        elif good and good[-1]['n']>=max(20,profile.min_block):
            interval=ceil(28-10*strength)
        else:
            # Bloco curto orienta a checagem, nunca demonstra domínio.
            interval=ceil(14-4*strength)
            if low_incidence: interval=max(interval,21)
    interval=min(profile.coverage_max_gap,max(1,interval))
    return {**base,'interval':interval,'base_interval':interval,
            'next_due':(_date(evidence)+timedelta(days=interval)).isoformat() if evidence else None,
            'last_evidence_day':evidence,'last_spaced_evidence_day':evidence,
            'strong_streak':len(good),'streak':len(good),
            'routine_review':routine_review,
            'coverage_days':[r['day'] for r in formal], 'coverage_reviews':max(0,len(formal)-1),
            'coverage_measured_questions':sum(r['n'] for r in formal),
            'method':'Cobertura e retenção: evidência objetiva e contatos espaçados; hipótese operacional'}


def coverage_dose(state, profile, entries, as_of):
    from .balanced_reviews import balanced_dose
    dose=balanced_dose(state,profile,entries,as_of)
    strength=max(0,min(1,state.get('incidence_strength',0)))
    stage=state.get('spacing',{}).get('coverage_reviews',0)
    critical=bool(state.get('manual_adverse') or state.get('registered_error') or state.get('reported_difficulty') or
                  state.get('linked_adverse') or dose.get('weak_recent_transfer'))
    if critical and strength>=INCIDENCE_PRIORITY_FLOOR:
        # Dose total é objetivo de prática, nunca obrigação acima do banco ou orçamento diário.
        desired=max(dose['recommended_questions'],ceil(15+9*strength))
        reason='Reforçar lacuna objetiva de tema incidente; ampliar a amostra se a dificuldade persistir.'
    elif state.get('is_new_for_day') and strength>=INCIDENCE_PRIORITY_FLOOR:
        desired=max(dose['recommended_questions'],ceil(12+8*strength))
        reason='Primeira prática representativa em tema incidente.'
    elif not critical and state.get('spacing',{}).get('strong_streak',0)>=2 and stage>=1:
        desired=max(profile.min_block,min(dose['recommended_questions'],ceil(8+4*strength)))
        reason='Manutenção após boas amostras espaçadas; preservar vagas de primeira e segunda revisão.'
    else:
        return dose
    available=min(state['total'],desired)
    return {**dose,'recommended_questions':available,'available_per_block':available,
            'complement_per_block':0,'dose_reason':reason}


def coverage_fragment_frontier(topics, states, minimum, *, blocked=(), recorded=None, reserved_paths=(), max_members=8):
    """Subtemas irmãos de pouca incidência podem compartilhar um bloco, sem apagar suas evidências."""
    from collections import defaultdict
    from .models import normalize_path
    from .topic_catalog import fragment_group_topic
    key=lambda path:tuple(normalize_path(path))
    by_id={t['topic_id']:t for t in states}
    occupied={key(t['path']) for t in topics}|{key(p) for p in reserved_paths}
    existing_practice={key(t['path']):t for t in topics}
    blocked=set(blocked); recorded=recorded or {}; candidates=defaultdict(list)
    for t in topics:
        s=by_id.get(t['topic_id'],{})
        if len(t['path'])<4 or not t.get('is_leaf',True) or t.get('group_members') or t['topic_id'] in blocked or not s: continue
        if any(s.get(flag) for flag in ('manual_adverse','registered_error','linked_adverse','reported_difficulty','low_objective_accuracy','alert_signal')):continue
        safety=s.get('planner_safety') or {}
        if s.get('planner_snapshot_current') and safety.get('unique_questions',0)>=minimum and safety.get('confident_accuracy_pct') is not None and safety['confident_accuracy_pct']<70:continue
        if s.get('incidence_known'):
            if s.get('incidence_strength',0)>=INCIDENCE_PRIORITY_FLOOR:continue
        elif t['total']>2*minimum:
            # Incidência ausente não equivale a zero; só os bancos pequenos são elegíveis.
            continue
        if t['total']<=0:continue
        path=key(t['path'])
        if any(p in existing_practice and existing_practice[p]['total']>=minimum for p in (path[:i] for i in range(3,len(path)))):continue
        candidates[key(t['path'][:-1])].append(t)
    groups=[]
    for members in candidates.values():
        ordered=sorted(members,key=lambda t:(by_id[t['topic_id']].get('importance',0),t['path']))
        if max_members<8:
            # Não deixar um irmão sem vaga apenas por restringir o tamanho.
            small=[t for t in ordered if t['total']<minimum]
            regular=[t for t in ordered if t['total']>=minimum]
            members=small+regular[:max(0,max_members-len(small))]
            if len(members)<2 and regular: members+=regular[:1]
        else:
            members=ordered[:max_members]
        if len(members)<2 or sum(t['total'] for t in members)<minimum:continue
        group=fragment_group_topic(members[0]['path'][:-1],members); k=key(group['path'])
        if k in occupied:continue
        old=recorded.get(k)
        if old and {key(p) for p in old['group_member_paths']}!={key(p) for p in group['group_member_paths']}:continue
        groups.append(group)
    grouped={i for g in groups for i in g['group_members']}
    return [t for t in topics if t['topic_id'] not in grouped]+groups


def coverage_summary(states):
    """Mede prática registrada e revisões datadas; não atribui cobertura individual a listas de grupo."""
    units=[t for t in states if not t.get('group_members') and not t.get('fragment_group')]
    known=[t for t in units if t.get('incidence_known')]
    mass=sum(t.get('importance',0) for t in known)
    def measure(predicate):
        rows=[t for t in units if predicate(t)]
        return {'count':len(rows),'weighted_pct':round(100*sum(t.get('importance',0) for t in rows if t.get('incidence_known'))/mass,1) if mass else None}
    return {'total':len(units),'known_incidence':len(known),
            'practiced':measure(lambda t:t.get('question_exposure',0)>0),
            'first_review':measure(lambda t:t.get('spacing',{}).get('coverage_reviews',0)>=1),
            'second_review':measure(lambda t:t.get('spacing',{}).get('coverage_reviews',0)>=2),
            'history_unknown_cycles':sum(t.get('question_exposure',0)>0 and not t.get('spacing',{}).get('coverage_days') for t in units)}
