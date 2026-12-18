"""Rodízio de primeira prática: não confundir contato previsto com evidência observada."""
from collections import defaultdict, deque
from .planning import _date
from .models import normalize_path
from .study_allocation import FIRST_CONTACT_QUESTIONS, new_topic_order, new_topic_priority


ROTATION_EVERY = 5
MAX_GROUP_MEMBERS = 4
MEMBER_SCREENING_QUESTIONS = 4


def specialty_coverage_active(profile, day):
    start=profile.specialty_coverage_start
    return bool(profile.review_strategy=='coverage_v3' and start and day>=start)


def specialty_key(topic):
    return tuple(normalize_path(topic['path'][:2]))


def specialty_intake_order(candidates, states, profile, day, *, same_incidence=True):
    """Em uma de cada cinco posições, favorece especialidades empatadas e pouco praticadas."""
    regular=sorted(candidates,key=new_topic_order)
    if not specialty_coverage_active(profile,day) or len(regular)<2:
        return regular
    stats=defaultdict(lambda: {'total':0,'missing':0,'latest':None})
    for t in states:
        bucket=stats[specialty_key(t)]
        members=t.get('group_details') or [t]
        bucket['total']+=len(members)
        bucket['missing']+=sum(m.get('question_exposure',0)<FIRST_CONTACT_QUESTIONS for m in members)
        contacts=[m.get('last_contact') for m in members if m.get('question_exposure',0)>=FIRST_CONTACT_QUESTIONS]
        if t.get('awaiting_result') or t.get('question_exposure',0)>=FIRST_CONTACT_QUESTIONS:
            contacts.append(t.get('last_contact'))
        bucket['latest']=max((v for v in [bucket['latest'],*contacts] if v),default=None)
    by_specialty=defaultdict(deque)
    for t in regular:
        by_specialty[specialty_key(t)].append(t)
    normal=deque(regular)
    seen=set()
    selected=defaultdict(int)
    result=[]
    phase=(_date(day)-_date(profile.specialty_coverage_start)).days%ROTATION_EVERY

    def head(queue):
        while queue and queue[0]['topic_id'] in seen:
            queue.popleft()
        return queue[0] if queue else None

    def diversity_rank(t):
        key=specialty_key(t); s=stats[key]
        gap=min(365,max(0,(_date(day)-_date(s['latest'])).days)) if s['latest'] else 365
        return (selected[key]>0, -int(gap>=21), -gap,
                -s['missing']/max(1,s['total']), -s['missing'], new_topic_order(t))

    while len(result)<len(regular):
        t=head(normal)
        if len(result)%ROTATION_EVERY==phase:
            alternatives=[candidate for queue in by_specialty.values() if (candidate:=head(queue)) is not None]
            if same_incidence:
                alternatives=[candidate for candidate in alternatives if new_topic_priority(candidate)==new_topic_priority(t)]
            if alternatives:
                t=min(alternatives,key=diversity_rank)
        seen.add(t['topic_id'])
        selected[specialty_key(t)]+=1
        result.append(t)
    return result


def specialty_diagnostic_order(candidates, states, profile, day):
    """Uma checagem exploratória em cinco dias, sem disputar uma falha urgente."""
    if not specialty_coverage_active(profile,day) or (_date(day)-_date(profile.specialty_coverage_start)).days%ROTATION_EVERY:
        return candidates
    critical=('registered_error','weak_recent_transfer','manual_adverse','reported_difficulty','linked_adverse','group_member_adverse')
    if any(t.get('priority')=='urgente' or any(t.get(flag) for flag in critical) for t in candidates):
        return candidates
    eligible=[t for t in candidates if t.get('question_exposure',0)<FIRST_CONTACT_QUESTIONS]
    if not eligible: return candidates
    chosen=specialty_intake_order(eligible,states,profile,day,same_incidence=False)[0]
    return [chosen]+[t for t in candidates if t['topic_id']!=chosen['topic_id']]


def apply_group_floor(states, leaf_states, profile, day):
    """A dose é uma triagem, não evidência de quatro acertos por membro."""
    if not specialty_coverage_active(profile,day): return
    by_id={t['topic_id']:t for t in leaf_states}
    for t in states:
        members=t.get('group_members') or []
        if not members or not all(mid in by_id for mid in members) or t.get('review_committed'): continue
        references=[{'path':by_id[mid]['path'],
                     'questions':min(MEMBER_SCREENING_QUESTIONS if by_id[mid].get('question_exposure',0)<FIRST_CONTACT_QUESTIONS else 1,
                                     by_id[mid]['total'])} for mid in members]
        floor=min(t['total'],sum(r['questions'] for r in references))
        t['group_screening']=references
        t['group_minimum_questions']=floor
        t['theme_recommended_questions']=max(t['theme_recommended_questions'],floor)
        if t.get('review_kind')!='lot_only':
            t['recommended_questions']=max(t['recommended_questions'],floor)


def small_bank_specialty_groups(topics, minimum, *, blocked=(), recorded=None, reserved_paths=()):
    """Última oportunidade para bancos minúsculos, dentro da mesma especialidade."""
    from .topic_catalog import fragment_group_topic, FRAGMENT_GROUP_LABEL
    key=lambda path:tuple(normalize_path(path))
    occupied={key(t['path']) for t in topics}|{key(p) for p in reserved_paths}
    recorded=recorded or {}
    blocked=set(blocked)
    pools=defaultdict(list)
    for t in topics:
        if len(t['path'])>=3 and t.get('is_leaf',True) and not t.get('group_members') and t['topic_id'] not in blocked and 0<t['total']<minimum:
            pools[specialty_key(t)].append(t)
    groups=[]
    for members in pools.values():
        members=sorted(members,key=lambda t:(-t['total'],t['path']))[:MAX_GROUP_MEMBERS]
        if len(members)<2 or sum(t['total'] for t in members)<minimum: continue
        path=[*members[0]['path'][:2],FRAGMENT_GROUP_LABEL]
        k=key(path)
        if k in occupied: continue
        group=fragment_group_topic(path[:-1],members)
        if group['topic_id'] in blocked: continue
        old=recorded.get(k)
        if old and {key(p) for p in old['group_member_paths']}!={key(t['path']) for t in members}: continue
        groups.append(group)
    grouped={mid for group in groups for mid in group['group_members']}
    return [t for t in topics if t['topic_id'] not in grouped]+groups
