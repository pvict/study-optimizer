"""Registro manual de uma lista agrupada, com uma evidência por subtema."""
from .planner_service import today_local
from .study_models import StudyEntry


def extra_registration_groups(view):
    topics={t['topic_id']:t for t in view['states']}
    candidates=[
        (row['topic_id'],row['path'],row['members'])
        for row in view['grouping_candidates']
    ]
    candidates.extend(
        (row['topic_id'],row['path'],row['group_members'])
        for row in view['planning_states'] if row.get('group_members')
    )
    groups={}
    for group_id,path,members in candidates:
        available={member:topics[member]['path'] for member in members if member in topics}
        if len(available)>=2:groups[group_id]={'path':path,'members':available}
    return groups


def grouped_extra_entries(group,results,day,mode):
    members=group['members']
    if not results or not results.keys()<=members.keys():
        raise ValueError('Selecione os subtemas feitos neste agrupamento.')
    entries=[]
    for topic_id,(questions,correct,confident) in results.items():
        entry=StudyEntry(members[topic_id],day,questions,correct=correct,confident_correct=confident,
                         mode=mode,source='Lista extra por agrupamento')
        try:entry.validate()
        except ValueError as exc:raise ValueError(f'{members[topic_id][-1]} · {exc}') from exc
        entries.append((topic_id,entry))
    return entries


def record_grouped_extra(service,group_id,results,day,mode,batch_id,expected_token):
    if day!=today_local().isoformat() or expected_token!=service.agenda.token():
        raise ValueError('O plano mudou. Revise os subtemas e gere uma nova conferência.')
    view=service.overview(day)
    group=extra_registration_groups(view).get(group_id)
    if not group:raise ValueError('O agrupamento deixou de estar disponível no catálogo atual.')
    entries=grouped_extra_entries(group,results,day,mode)
    service.remember_day(view)
    return service.store.save_batch([(f'agrupado-{batch_id}-{i}',entry,0)
                                     for i,(_,entry) in enumerate(entries)],
                                    expected_planning_token=service.agenda.token())
