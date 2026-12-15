"""Retomada por quantidades, sem inventar questões, acertos ou vencimentos."""
from datetime import date,timedelta
from collections import defaultdict
from copy import deepcopy
from dataclasses import replace
import json

EXCLUSIVE={'mock_day','mock_reserved','final_rest','final_review','external_day'}


def available(day,settings,overrides):
    return settings.get(day,{}).get('kind')!='descanso' and overrides.get(day,{}).get('mode') not in EXCLUSIVE


def project_questions(remaining,daily,start,end,settings,overrides):
    rows={};current=date.fromisoformat(start)
    while current<=date.fromisoformat(end) and remaining:
        day=current.isoformat()
        if available(day,settings,overrides):
            n=min(remaining,daily);rows[day]=n;remaining-=n
        current+=timedelta(days=1)
    return rows


def project_decks(topics,covered,start,end,settings,overrides,target=50,ceiling=70,done_today=0,today_pinned=None):
    pending=[{**t,'count':max(0,t['count']-covered.get(t['topic_id'],0))} for t in topics]
    pending=[t for t in pending if t['count']];rows=[];current=date.fromisoformat(start)
    while pending and current<=date.fromisoformat(end):
        day=current.isoformat()
        if available(day,settings,overrides) and day==start and today_pinned is not None:
            chosen=[{**t,'count':min(t['count'],today_pinned.get(t['topic_id'],0))}
                    for t in pending if today_pinned.get(t['topic_id'],0)>0]
            order={topic_id:index for index,topic_id in enumerate(today_pinned)}
            chosen.sort(key=lambda t:order[t['topic_id']])
            if chosen:
                rows.append({'date':day,'cards':sum(t['count'] for t in chosen),'decks':chosen})
                used={t['topic_id']:t['count'] for t in chosen}
                pending=[{**t,'count':t['count']-used.get(t['topic_id'],0)} for t in pending
                         if t['count']>used.get(t['topic_id'],0)]
        elif available(day,settings,overrides) and not (day==start and done_today>=target):
            daily_target=max(0,target-done_today) if day==start else target
            daily_ceiling=max(0,ceiling-done_today) if day==start else ceiling
            big=[t for t in pending if t['count']>ceiling]
            small=[t for t in pending if t['count']<=daily_ceiling]
            chosen=[]
            if big and (day!=start or not done_today) and (current.weekday()==5 or not small):chosen=[big[0]]
            elif small:
                chosen=[small[0]];n=chosen[0]['count']
                while n<daily_target:
                    fits=[t for t in small if t not in chosen and n+t['count']<=daily_ceiling]
                    if not fits:break
                    item=min(fits,key=lambda t:abs(daily_target-n-t['count']))
                    if n>=40 and abs(daily_target-n)<abs(daily_target-n-item['count']):break
                    chosen.append(item);n+=item['count']
            if chosen:
                rows.append({'date':day,'cards':sum(t['count'] for t in chosen),'decks':chosen})
                ids={t['topic_id'] for t in chosen};pending=[t for t in pending if t['topic_id'] not in ids]
        current+=timedelta(days=1)
    return rows


class RecoveryService:
    def __init__(self,repo):self.repo=repo

    def events(self):
        with self.repo._connection() as db:
            return [dict(id=r['id'],**json.loads(r['payload'])) for r in db.execute(
                "SELECT id,payload FROM study_plan_runs WHERE json_extract(payload,'$.kind') LIKE 'recovery.quantity.%' ORDER BY id")]

    def settings(self):
        return next((e for e in reversed(self.events()) if e['kind']=='recovery.quantity.settings'),None)

    def future_carry(self,observed):
        from .recurring_questions import outstanding_batches
        previous=self.settings()
        return [r for r in outstanding_batches(previous,self.events(),observed,include_seed=False) if r['due']>observed] if previous else []

    def save(self,total,daily,limit,card_target,card_ceiling,start,token,topics=(),snapshot_id=0):
        for n in [total,daily,limit,card_target,card_ceiling]:
            if type(n) is not int:raise ValueError('Informe quantidades inteiras.')
        if not 0<=total<=100000 or not 1<=daily<limit<=1000 or not 1<=card_target<=card_ceiling<=2000:
            raise ValueError('Confira as metas; a cota de revisões deve ser menor que a carga total.')
        from .planner_service import today_local
        if start<today_local().isoformat():raise ValueError('Escolha hoje ou uma data futura.')
        date.fromisoformat(start)
        from .study_agenda import StudyAgenda
        from .study_storage import StudyStore
        agenda=StudyAgenda(self.repo)
        carried=self.future_carry(today_local().isoformat())
        return agenda.append({'kind':'recovery.quantity.settings','total':total,'daily':daily,'limit':limit,
            'card_target':card_target,'card_ceiling':card_ceiling,'start':start,
            'topics':list(topics),'snapshot_id':snapshot_id,'previous_token':token,'carried_returns':carried},token)

    def record(self,day,count,token,*,returning=None):
        from .planner_service import today_local
        config=self.settings()
        if not config or not config['start']<=day<=today_local().isoformat():raise ValueError('Data fora da retomada.')
        if type(count) is not int or count<=0:raise ValueError('Informe uma quantidade inteira positiva de revisões.')
        if returning is not None and (type(returning) is not int or not 0<=returning<=count):
            raise ValueError('As erradas ou sem convicção devem estar entre zero e o total revisado.')
        events=self.events()
        from .recurring_questions import outstanding_batches
        available_now=sum(r['count'] for r in outstanding_batches(config,events,day) if r['due']<=day)
        done=sum(e['count'] for e in events if e['kind']=='recovery.quantity.done' and e['day']==day)
        if type(count) is not int or not 0<count<=min(config['daily']-done,available_now):
            raise ValueError('Quantidade acima da cota diária ou do saldo disponível.')
        from .adaptive_service import AdaptiveService
        service=AdaptiveService(self.repo)
        view=service.overview(day)
        room=max(0,view['plan']['routine_override'].get('recovery_reserved',0)-done)
        if count>room:raise ValueError('Essa quantidade ultrapassa o espaço restante na carga total de hoje.')
        from .study_agenda import StudyAgenda
        from .study_storage import StudyStore
        payload={'kind':'recovery.quantity.done','plan_id':config['id'],'day':day,'count':count,'returning':returning,'sequence':len(events)}
        # Um lançamento retroativo não pode consumir saldo usado posteriormente.
        candidate={'id':max((e['id'] for e in events),default=0)+1,**payload}
        outstanding_batches(config,[*events,candidate],today_local().isoformat())
        if day==today_local().isoformat():
            if token!=view['planning_token']:
                raise ValueError('O plano mudou. Atualize a prévia antes de aplicar.')
            service.remember_day(view)
            token=service.agenda.token()
        return StudyAgenda(self.repo).append(payload,token)

    def add_generated(self,day,count,token):
        from .planner_service import today_local
        config=self.settings()
        if not config or not config['start']<=day<=today_local().isoformat():raise ValueError('Data fora da retomada.')
        if type(count) is not int or not 0<count<=100000:raise ValueError('Informe uma quantidade positiva de revisões geradas.')
        from .study_agenda import StudyAgenda
        return StudyAgenda(self.repo).append({'kind':'recovery.quantity.generated','plan_id':config['id'],
            'day':day,'count':count,'sequence':len(self.events())},token)

    def _rank_decks(self,topics,progress,day,queue_start,sessions,reservations,context=None):
        from .adaptive_service import AdaptiveService
        from .adaptive_planning import incidence_weights,topic_states
        from .error_cards import plan_error_cards
        from .models import normalize_path
        from .study_models import AdaptiveProfile

        if context:
            from .topic_catalog import is_practice_topic
            profile=context['profile']
            catalog=[t for t in context['catalog'] if is_practice_topic(t)]
            contacts=context['contacts']
            datasets=context['datasets']
        else:
            service=AdaptiveService(self.repo)
            profile=AdaptiveProfile(**service.store.profile()['profile'])
            guide=service.guide.settings()['settings']
            if not profile.institution_weights and guide['institutions']:
                profile=replace(profile,institution_weights=dict.fromkeys(guide['institutions'],1))
            catalog=service.catalog(day)[0]
            contacts=[(r['path'],r['day']) for r in service.guide.days() if r['status']!='descanso' and r['path']]
            datasets=service.guide.datasets()
        incidence=incidence_weights(catalog,datasets,profile.institution_weights,day,profile.parameters)
        deck_paths={tuple(normalize_path(t['path'])) for t in topics}
        relevant=[t for t in catalog if tuple(normalize_path(t['path'])) in deck_paths]
        states=topic_states(relevant,sessions,datasets,profile.institution_weights,day,profile,contacts,incidence_context=incidence)
        horizon=(date.fromisoformat(day)+timedelta(days=7)).isoformat()
        related={t['topic_id'] for t in states if t['review_committed'] and t['next_review'] and day<=t['next_review']<=horizon}
        related.update(r['topic_id'] for r in reservations if r.get('remaining',0)>0 and r['date']<=horizon)
        ranked=plan_error_cards(topics,progress,states,day,0,related,queue_start)
        order={t['topic_id']:i for i,t in enumerate(ranked)}
        return sorted(topics,key=lambda t:order.get(t['topic_id'],len(order))),sorted(related)

    def projection(self,as_of,settings,overrides,end,config=None,reservations=(),card_context=None,*,daily_activities=None):
        config=config or self.settings()
        if not config:return None
        from .planner_service import today_local
        anchor=max(config['start'],min(as_of,today_local().isoformat()))
        if card_context and card_context['day']!=anchor:card_context=None
        events=self.events()
        from .recurring_questions import outstanding_batches
        batches=outstanding_batches(config,events,anchor)
        done=sum(e['count'] for e in events if e['kind']=='recovery.quantity.done' and e['day']==anchor)
        remaining=sum(r['count'] for r in batches)
        due_now=sum(r['count'] for r in batches if r['due']<=anchor)
        daily_activities=daily_activities or {}
        external=daily_activities.get('external',{})
        frozen_external=external.get('questions',0) if (
            daily_activities.get('day')==anchor and external.get('settings_id')==config.get('id')) else 0
        from .study_storage import StudyStore
        sessions=card_context['sessions'] if card_context else StudyStore(self.repo).active(anchor)
        covered=defaultdict(int);cards_done=0;large_studied=set()
        progress=defaultdict(lambda:{'covered':0,'last_day':None})
        related=[]
        queue_start=anchor
        # Use o lote vigente e as criações que ainda não foram absorvidas pelo HTML.
        from .error_cards_service import ErrorCardsService
        cards=ErrorCardsService(self.repo)
        card_events,snapshot,queue,_=cards._context(anchor)
        if config['snapshot_id']>=0 and (queue['has_queue'] or snapshot):
            config={**config,'topics':queue['topics'],'snapshot_id':queue['snapshot_id']}
            queue_start=queue['queue_start'] or anchor
        original_counts={t['topic_id']:t['count'] for t in config['topics']}
        for row in cards._history(card_events):
            if row['voided'] or row['day']>anchor:continue
            if row['day']==anchor:cards_done+=row['covered']+row['repeats']
            if row['snapshot_id']!=config['snapshot_id']:continue
            key=row['topic_id']
            covered[key]+=row['covered']
            progress[key]['covered']+=row['covered']
            progress[key]['last_day']=max(progress[key]['last_day'] or '',row['day'])
            if original_counts.get(key,0)>config['card_ceiling']:large_studied.add(row['day'])
        if cards_done>config['card_ceiling']:large_studied.add(anchor)
        topics=config['topics']
        if topics:
            topics,related=self._rank_decks(topics,progress,anchor,queue_start,sessions,reservations,card_context)
        from .daily_cards import daily_cards_plan
        card_settings=next((e for e in reversed(card_events) if e['kind']=='error_cards.settings'),{})
        pinned=daily_cards_plan(card_events,anchor,config['snapshot_id'],card_settings.get('id',0),config.get('id'),progress)
        decks=project_decks(topics,covered,anchor,end,settings,overrides,config['card_target'],config['card_ceiling'],cards_done,pinned)
        # Capacidade externa depende também de treinos e dos dias de deck grande.
        large={r['date'] for r in decks if r['cards']>config['card_ceiling']}|large_studied
        ordinary=sum(r['entry']['questions'] for r in sessions
                     if r['entry']['day']==anchor and r['entry']['kind']=='bloco')
        extra_sessions=sessions
        extra_days={day for day,c in settings.items() if anchor<=day<=end and c.get('extra_topics')}
        if extra_days or settings.get(anchor,{}).get('effective_goal'):
            from .mock_exams import MockExams
            from .exam_practice import practice_context
            area={'area_results':[r for r in MockExams(self.repo).active() if r['exam'].get('practice_id')]}
            extra_sessions=practice_context(area,anchor,sessions)['ordinary_sessions']
        explicit_ordinary=sum(r['entry']['questions'] for r in extra_sessions
                              if r['entry']['day']==anchor and r['entry']['kind']=='bloco')
        extra_states=[];extra_swaps=[]
        if extra_days:
            from .adaptive_service import AdaptiveService
            from .study_agenda import StudyAgenda
            from .study_swaps import active_swaps
            extra_states=AdaptiveService(self.repo).catalog(anchor,include_parents=True)[0]
            extra_swaps=active_swaps(StudyAgenda(self.repo).records(),anchor)
        if settings.get(anchor,{}).get('extra_topics'):
            from .study_allocation import configured_extra_batches,extra_credits
            from .study_swaps import swap_rows
            manual_credits={}
            extra_batches=configured_extra_batches(settings[anchor],extra_states)
            extra_credits(extra_batches,extra_sessions,anchor,swap_rows(extra_swaps,sessions,anchor),manual_credits)
            explicit_ordinary=max(0,explicit_ordinary-sum(manual_credits.values()))
        questions={};left=remaining;current=date.fromisoformat(anchor)
        while left and current<=date.fromisoformat(end):
            day=current.isoformat()
            if available(day,settings,overrides):
                cap=min(config['limit'],30) if day in large else config['limit']
                daily=settings.get(day,{})
                cap=daily['questions'] if daily.get('effective_goal') else min(daily.get('questions',cap),cap)
                used=explicit_ordinary if daily.get('effective_goal') or daily.get('extra_topics') else ordinary
                room=max(0,cap-overrides.get(day,{}).get('area_reserved',0)-(used if day==anchor else 0))
                if daily.get('extra_topics'):
                    from .study_allocation import pending_extra_questions
                    from .study_swaps import swap_rows
                    room=max(0,room-pending_extra_questions(daily,extra_states,extra_sessions,day,swap_rows(extra_swaps,sessions,day),include_over_limit=False))
                eligible=sum(r['count'] for r in batches if r['due']<=day)-(remaining-left)
                if day==anchor:
                    room=max(room,min(frozen_external,max(0,cap-overrides.get(day,{}).get('area_reserved',0))))
                n=min(left,max(0,eligible),max(0,config['daily']-(done if day==anchor else 0)),max(0,room-(done if day==anchor else 0)))
                if n:questions[day]=n;left-=n
            current+=timedelta(days=1)
        # Reservas não mudam de ordem só porque o calendário pediu uma data futura.
        return {'config':config,'remaining':remaining,'done_today':done if as_of==anchor else 0,'questions':questions,'decks':decks,'anchor':anchor,'large_days':sorted(large),
                'due_now':due_now,'future_returns':[r for r in batches if r['due']>anchor],'card_related_topics':related,
                'unassigned_questions':left,'unassigned_cards':sum(max(0,t['count']-covered[t['topic_id']]) for t in config['topics'])-sum(r['cards'] for r in decks)}

    def decorate(self,as_of,settings,overrides,end,reservations=(),card_context=None,*,daily_activities=None):
        projection=self.projection(as_of,settings,overrides,end,reservations=reservations,card_context=card_context,
            daily_activities=daily_activities)
        if not projection:return overrides,None
        result=deepcopy(overrides);c=projection['config'];start=projection['anchor']
        large=set(projection['large_days'])
        current=date.fromisoformat(start)
        while current<=date.fromisoformat(end):
            day=current.isoformat()
            if available(day,settings,overrides):
                reserved=projection['questions'].get(day,0)+(projection['done_today'] if day==as_of else 0)
                limit=min(c['limit'],30) if day in large else c['limit']
                daily=settings.get(day,{})
                if daily.get('effective_goal'):limit=daily['questions']
                # Treinos por área já reservados não podem ultrapassar o total.
                reserved=min(reserved,max(0,limit-result.get(day,{}).get('area_reserved',0)))
                result[day]={**result.get(day,{}),'recovery_limit':limit,'recovery_reserved':reserved}
            current+=timedelta(days=1)
        return result,projection
