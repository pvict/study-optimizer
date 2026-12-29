"""Saldo da proposta de hoje fora da meta; nunca reserva carga automaticamente."""


def add_optional_balance(plan,rows,states,swaps=(),unavailable=()):
    """Expose the original, unanswered dose without changing the allocator."""
    by_id={t['topic_id']:t for t in states}
    mandatory={t['topic_id']:t for t in plan['items']}
    excluded=set(unavailable)|{tid for r in swaps for tid in r['excluded_ids']}
    excluded.update(r['topic_id'] for r in plan.get('planner_completions',[]))
    swapped={r['topic_id'] for r in swaps}
    # The user may explicitly replace an original slot. Show its replacement,
    # never resurrect the discarded theme or an additional manual-only slot.
    order={r['topic_id']:r.get('frozen_order',0) for r in rows}
    candidates=[r for r in rows if r['topic_id'] not in swapped]
    candidates.extend({**r,'frozen_order':order.get(r.get('origin_id'),len(order))}
                      for r in swaps if not r.get('extra_only'))
    optional=[]
    for row in sorted(candidates,key=lambda r:r.get('frozen_order',0)):
        tid=row['topic_id']
        if tid in excluded or tid not in by_id:continue
        item=mandatory.get(tid,{})
        covered=max(0,item.get('questions',0)-item.get('extra_pending',0))
        q=max(0,row['remaining']-covered)
        if not q:continue
        state=by_id[tid]
        new=min(q,max(0,state['available_new']-item.get('new_questions',0)))
        source=item or row
        correction={k:source[k] for k in ('correction','source_exam_key','source_exam_keys') if k in source}
        optional.append({**state,'questions':q,'new_questions':new,'repeat_questions':q-new,
                         'original_remaining':row['remaining'],'within_goal':covered,**correction})
        if item:item.update(optional_questions=q,original_remaining=row['remaining'])
    from .study_allocation import sort_new_slots
    sort_new_slots(optional)
    plan.update(optional_items=optional,optional_questions=sum(i['questions'] for i in optional))


def reconcile_past_capacity(captures,sessions,settings,agenda,states,as_of):
    """Do not manufacture missed work when a user closes after a last result.

    The last capture may be older than the final actual entry. Trim its
    historical obligations using the same ordinary-question budget; actual
    dates and due review evidence still belong to the regular scheduler.
    """
    from collections import defaultdict
    from .models import normalize_path
    from .exam_practice import practice_context
    from .study_allocation import configured_extra_batches,extra_credits
    from .study_swaps import swap_rows
    from .study_models import allocation_path
    latest={r['plan']['date']:r for r in captures}
    by_day=defaultdict(list)
    for s in sessions:
        if s['entry']['kind']=='bloco':by_day[s['entry']['day']].append(s)
    catalog=[*states,*[i for r in captures for i in r['plan']['items'] if 'topic_id' in i]]
    for day,capture in list(latest.items()):
        # Só propostas antigas permitiam que o excesso em outro tema
        # dispensasse uma revisão. Preserve o saldo real dos planos novos.
        if capture.get('independent_blocks'):continue
        if day>=as_of or 'day_policy' not in capture or 'base_questions' not in capture:continue
        events=by_day[day]
        if max((s['id'] for s in events),default=0)<=capture.get('event_cutoff',0):continue
        ordinary=practice_context(agenda,day,events)['ordinary_sessions']
        config=settings.get(day,{})
        batches=configured_extra_batches(config,catalog)
        manual={}
        extra_credits(batches,ordinary,day,swap_rows(agenda.get('swaps',[]),ordinary,day),manual)
        capped=sum(e['questions'] for e in config.get('extra_topics',[]) if not e.get('over_limit'))
        goal=capture.get('ordinary_target_questions',capture['base_questions']+capped)-capture.get('manual_extra_questions',0)
        budget=max(0,goal-sum(s['entry']['questions'] for s in ordinary)+sum(manual.values()))
        done=defaultdict(int)
        for s in ordinary:
            done[tuple(normalize_path(allocation_path(s['entry'])))]+=s['entry']['questions']
        kept=[]
        for item in capture['plan']['items']:
            actual=done[tuple(normalize_path(item['path']))]
            manual_pending=item.get('manual_pending',0)
            pending=max(0,item['questions']-manual_pending-actual)
            allocated=min(pending,budget);budget-=allocated
            if allocated<pending:
                q=actual+allocated+manual_pending
                if q:kept.append({**item,'questions':q})
            else:kept.append(item)
        latest[day]={**capture,'plan':{**capture['plan'],'items':kept}}
    return list(latest.values())
