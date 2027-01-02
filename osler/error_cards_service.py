"""Lotes e realizações de cards pessoais, separados das sessões de questões."""
from collections import defaultdict
from copy import deepcopy
from datetime import date,timedelta
import hashlib
import json
import re

from .error_cards import parse_error_cards,plan_error_cards
from .files import write_immutable
from .planner_service import today_local
from .storage import utc_now
from .study_storage import StudyStore,_encoded
from .models import stable_topic_id
from .error_card_creations import creation_queue


def _expansion_parent(unresolved,path):
    exact=[r for r in unresolved if r['path']==path]
    matches=exact or [r for r in unresolved if stable_topic_id(r['path'])==stable_topic_id(path)]
    if len(matches)!=1:raise ValueError('Grupo ausente ou ambíguo. Use o caminho original completo do grupo.')
    return matches[0]


def expanded_snapshot(events):
    original=next((r for r in reversed(events) if r['kind']=='error_cards.snapshot'),None)
    if not original:return None
    snapshot=deepcopy(original);tree=snapshot['tree'];snapshot['supplements']=[]
    for event in events:
        if event['kind']!='error_cards.expand' or event['snapshot_id']!=snapshot['id']:continue
        for resolution in event['resolutions']:
            parent=_expansion_parent(tree['unresolved'],resolution['parent_path'])
            if sum(c['count'] for c in resolution['children'])!=parent['count']:raise ValueError('As contagens do complemento não conferem com o grupo original.')
            parent_node=next(n for n in tree['nodes'] if n['path']==parent['path'])
            children=[]
            for child in resolution['children']:
                path=parent['path']+[child['name']]
                children.append({'topic_id':stable_topic_id(path),'path':path,'label':child['name'],'count':child['count'],
                                 'indent':parent_node['indent']+20,'branch':False,'has_children':False,'specific':True,'source_paths':[path]})
            tree['topics'].extend(children)
            pos=tree['nodes'].index(parent_node)+1;tree['nodes'][pos:pos]=deepcopy(children)
            parent_node['has_children']=True
            tree['unresolved'].remove(parent)
        snapshot['supplements'].append({'source':event['source'],'filename':event['filename'],'sha256':event['sha256']})
    tree['schedulable']=sum(t['count'] for t in tree['topics']);tree['unallocated']=sum(r['count'] for r in tree['unresolved'])
    if tree['total']!=tree['schedulable']+tree['unallocated']:raise ValueError('As contagens do lote não conferem após o complemento.')
    return snapshot


class ErrorCardsService:
    def __init__(self,repo):
        self.repo=repo; StudyStore(repo)

    def _events(self,db=None):
        if db is None:
            with self.repo._connection() as connection:return self._events(connection)
        events=[]
        for r in db.execute("SELECT id,payload,created_at FROM study_plan_runs WHERE json_extract(payload,'$.kind') LIKE 'error_cards.%' ORDER BY id"):
            event={'id':r['id'],**json.loads(r['payload'])}
            if event['kind']=='error_cards.snapshot':event['_source_recorded_at']=r['created_at']
            events.append(event)
        return events

    def _token(self,db):
        own=db.execute("SELECT COALESCE(MAX(id),0) FROM study_plan_runs WHERE json_extract(payload,'$.kind') LIKE 'error_cards.%'").fetchone()[0]
        questions=db.execute('SELECT COALESCE(MAX(id),0) FROM study_events').fetchone()[0]
        return hashlib.sha256(_encoded([own,questions]).encode()).hexdigest()

    def token(self):
        with self.repo._connection() as db:
            db.execute('BEGIN')
            return self._token(db)

    def _read_context(self):
        with self.repo._connection() as db:
            db.execute('BEGIN')
            events=self._events(db)
            study=list(db.execute('SELECT * FROM study_events ORDER BY id'))
            token=self._token(db)
        return events,study,token

    def _context(self,day):
        events,study,token=self._read_context()
        snapshot=expanded_snapshot([r for r in events if r['kind']!='error_cards.snapshot' or r['observed_day']<=day])
        return events,snapshot,creation_queue(snapshot,study,day),token

    def _append(self,payload,token,validate=None,*,expected_planning_token=None):
        encoded=_encoded(payload); digest=hashlib.sha256(encoded.encode()).hexdigest()
        with self.repo._connection() as db:
            db.execute('BEGIN IMMEDIATE')
            duplicate=db.execute('SELECT id FROM study_plan_runs WHERE digest=?',(digest,)).fetchone()
            if duplicate:return duplicate['id']
            events=self._events(db)
            if self._token(db)!=token:raise ValueError('Os cards ou os blocos de questões foram atualizados em outra tela. Atualize a página antes de salvar.')
            if expected_planning_token is not None:
                from .study_agenda import planning_token
                if planning_token(db)!=expected_planning_token:raise ValueError('O plano mudou. Atualize a página antes de guardar os cards do dia.')
            if validate:validate(events)
            return db.execute('INSERT INTO study_plan_runs(payload,digest,created_at) VALUES(?,?,?)',(encoded,digest,utc_now())).lastrowid

    def latest_snapshot(self):
        return expanded_snapshot(self._events())

    def expand_groups(self,resolutions,evidence,filename,token):
        if not isinstance(resolutions,list) or not resolutions or len(resolutions)>100:raise ValueError('Informe os grupos e seus subtemas específicos.')
        if not isinstance(evidence,bytes) or not evidence.startswith(b'\x89PNG\r\n\x1a\n') or len(evidence)>20*1024*1024:raise ValueError('Preserve o print original em PNG, de até20 MB.')
        for r in resolutions:
            if not isinstance(r,dict) or not isinstance(r.get('parent_path'),list) or not r['parent_path'] or any(not isinstance(p,str) or not p.strip() for p in r['parent_path']):raise ValueError('Caminho do grupo inválido.')
            if not isinstance(r.get('children'),list) or not r['children']:raise ValueError('Informe os filhos do grupo.')
            for child in r['children']:
                if not isinstance(child,dict) or not isinstance(child.get('name'),str) or not child['name'].strip() or len(child['name'])>300 or type(child.get('count')) is not int or child['count']<0:raise ValueError('Subtema ou contagem inválidos.')
        snapshot=self.latest_snapshot()
        if not snapshot:raise ValueError('Importe a árvore original antes de completar os grupos.')
        digest=hashlib.sha256(evidence).hexdigest()
        payload={'kind':'error_cards.expand','snapshot_id':snapshot['id'],'resolutions':resolutions,'sha256':digest,
                 'filename':str(filename)[:200],'source':'exports/error-cards/'+digest+'.png'}
        def validate(events):
            current=expanded_snapshot(events)
            if current['id']!=snapshot['id']:raise ValueError('O retrato mudou. Confira novamente os grupos antes de completar.')
            seen=set()
            existing={t['topic_id'] for t in current['tree']['topics']}
            for r in resolutions:
                parent=_expansion_parent(current['tree']['unresolved'],r['parent_path']);key=tuple(parent['path'])
                if key in seen:raise ValueError('Esse grupo já foi completado ou não consta entre os grupos sem subtema.')
                seen.add(key)
                if sum(c['count'] for c in r['children'])!=parent['count']:raise ValueError('A soma dos subtemas deve ser igual à contagem que faltava no grupo.')
                for child in r['children']:
                    child_id=stable_topic_id(parent['path']+[child['name']])
                    if child_id in existing:raise ValueError('Subtema repetido. Nenhuma contagem foi acrescentada.')
                    existing.add(child_id)
        for event in self._events():
            if {k:v for k,v in event.items() if k!='id'}==payload:return event['id']
        validate(self._events())
        folder=self.repo.exports/'error-cards';folder.mkdir(exist_ok=True);write_immutable(folder/(digest+'.png'),evidence)
        return self._append(payload,token,validate)

    def _read_html(self,data,day,scope):
        if scope not in {'inventory','pending','pass'}:raise ValueError('Informe se o arquivo é inventário ou lote a estudar.')
        self._day(day)
        if not isinstance(data,bytes) or not data or len(data)>20*1024*1024:raise ValueError('O arquivo deve ter até20 MB.')
        try:tree=parse_error_cards(data.decode('utf-8-sig'))
        except UnicodeDecodeError as exc:raise ValueError('Salve o HTML em UTF-8 antes de importar.') from exc
        return tree

    def preview_html(self,data,filename,day,scope,*,carry_schedule=False):
        tree=self._read_html(data,day,scope)
        reference=today_local().isoformat()
        events,study,token=self._read_context()
        snapshot=expanded_snapshot([r for r in events if r['kind']!='error_cards.snapshot' or r['observed_day']<=reference])
        queue=creation_queue(snapshot,study,reference)
        after=creation_queue({'id':-1,'tree':tree,'observed_day':day,'scope':scope,
                              'study_event_cutoff':max((r['id'] for r in study),default=0)},study,reference)
        digest=hashlib.sha256(data).hexdigest()
        duplicate=next((r['id'] for r in reversed(events) if r['kind']=='error_cards.snapshot' and
                        r['sha256']==digest and r['scope']==scope),None)
        latest=next((r for r in reversed(events) if r['kind']=='error_cards.snapshot'),None)
        if latest and day<latest['observed_day'] and duplicate is None:
            raise ValueError('Esta captura é anterior à última atualização dos cards. Envie a captura mais recente.')
        covered=defaultdict(int)
        for row in self._history(events):
            if not row['voided'] and row['day']<=reference and row['snapshot_id']==queue['snapshot_id']:
                covered[row['topic_id']]+=row['covered']
        old={t['topic_id']:{**t,'remaining':max(0,t['count']-covered[t['topic_id']])} for t in queue['topics']}
        new={t['topic_id']:t for t in tree['topics']}
        pending={t['topic_id']:t for t in after['topics']}
        comparison=[]
        for key in dict.fromkeys([*new,*pending,*old]):
            previous=old.get(key,{}).get('remaining',0);current=pending.get(key,{}).get('count',0)
            comparison.append({'Tema':' → '.join((new.get(key) or pending.get(key) or old[key])['path']),
                               'Saldo atual':previous,'Cards no arquivo':new.get(key,{}).get('count',0),'No arquivo':key in new,
                               'Saldo após atualização':current if scope!='inventory' else None,
                               'Diferença':current-previous if scope!='inventory' else None})
        roots={n['path'][0] for n in tree['nodes'] if len(n['path'])==1}
        previous_roots={n['path'][0] for n in snapshot['tree']['nodes'] if len(n['path'])==1} if snapshot else set()
        carried_schedule=None; schedule_summary=None
        if carry_schedule and scope=='pending' and snapshot and snapshot['scope']=='pending':
            from .card_rescheduling import carry_import_schedule
            from .recovery import RecoveryService
            settings_id=next((r['id'] for r in reversed(events) if r['kind']=='error_cards.settings'),0)
            progress={tid:{'covered':quantity} for tid,quantity in covered.items()}
            legacy=[]
            settings=RecoveryService(self.repo).settings()
            if settings and settings.get('snapshot_id')==queue['snapshot_id']:
                from .adaptive_service import AdaptiveService
                recovery=AdaptiveService(self.repo).overview(reference)['agenda'].get('quantity_recovery') or {}
                legacy=recovery.get('decks',[])
            carried_schedule,schedule_summary=carry_import_schedule(events,queue,after,progress,reference,settings_id,legacy=legacy)
        return {'token':token,'tree':tree,'comparison':comparison,'duplicate_id':duplicate,
                'current_remaining':sum(t['remaining'] for t in old.values())+queue['unallocated'],
                'pending_after':after['total_cards']+after['unallocated'] if scope!='inventory' else None,
                'retained_creations':after['created_cards'],
                'missing_roots':sorted(previous_roots-roots),'filename':str(filename)[:200],
                'observed_day':day,'scope':scope,'schedule_summary':schedule_summary,'carried_schedule':carried_schedule}

    def import_html(self,data,filename,day,scope,token,*,new_pass=False,carry_schedule=False):
        report=self.preview_html(data,filename,day,scope,carry_schedule=carry_schedule and not new_pass)
        tree=report['tree']
        digest=hashlib.sha256(data).hexdigest()
        for previous in self._events():
            if not new_pass and previous['kind']=='error_cards.snapshot' and previous['sha256']==digest and previous['scope']==scope:return previous['id']
        folder=self.repo.exports/'error-cards';folder.mkdir(exist_ok=True)
        write_immutable(folder/(digest+'.html'),data)
        with self.repo._connection() as db:
            cutoff=db.execute('SELECT COALESCE(MAX(id),0) FROM study_events').fetchone()[0]
        return self._append({'kind':'error_cards.snapshot','sha256':digest,'filename':str(filename)[:200],
                             'observed_day':day,'scope':scope,'tree':tree,'source':'exports/error-cards/'+digest+'.html',
                             'study_event_cutoff':cutoff,**({'pass_token':token} if new_pass and scope=='pass' else {}),
                             **({'carried_schedule':report['carried_schedule']} if report['carried_schedule'] else {})},token)

    def settings(self):
        return next((r for r in reversed(self._events()) if r['kind']=='error_cards.settings'),{'daily':200,'days':{}})

    def configure(self,daily,days,token):
        if type(daily) is not int or not 0<=daily<=2000:raise ValueError('Escolha de0 a2000 cards por dia.')
        if not isinstance(days,dict):raise ValueError('Ajustes de dias inválidos.')
        for day,n in days.items():
            date.fromisoformat(day)
            if type(n) is not int or not 0<=n<=2000:raise ValueError('Escolha de0 a2000 cards por dia.')
        return self._append({'kind':'error_cards.settings','daily':daily,'days':days,'previous_token':token},token)

    @staticmethod
    def _day(day):
        if not isinstance(day,str) or date.fromisoformat(day).isoformat()!=day or day>today_local().isoformat():raise ValueError('Use uma data de estudo de hoje ou anterior.')

    @staticmethod
    def _history(events):
        voided={r['event_id'] for r in events if r['kind']=='error_cards.void'}
        return [{**r,'voided':r['id'] in voided} for r in events if r['kind']=='error_cards.session']

    def history(self):return self._history(self._events())

    def record(self,topic_id,day,covered,repeats,recalled,session_key,token):
        self._day(day)
        if any(type(n) is not int or not 0<=n<=5000 for n in (covered,repeats)) or covered+repeats==0:raise ValueError('Informe os cards estudados, sem duplicar repetições.')
        if recalled is not None and (type(recalled) is not int or not 0<=recalled<=covered+repeats):raise ValueError('Lembrados deve estar entre0 e o total de respostas.')
        if not isinstance(session_key,str) or not re.fullmatch(r'[\w.-]{1,128}',session_key):raise ValueError('Identificação do registro inválida.')
        _,snapshot,queue,_=self._context(day)
        if not queue['has_queue']:raise ValueError('Importe os pendentes ou registre os cards criados em um bloco de questões.')
        topics={t['topic_id']:t for t in queue['topics']}
        if topic_id not in topics:raise ValueError('Escolha um tema específico com cards disponíveis nesse dia.')
        def validate(events):
            if any(r.get('session_key')==session_key for r in events):raise ValueError('Este identificador já foi usado. Inicie outro registro.')
            done=sum(r['covered'] for r in self._history(events) if not r['voided'] and r['snapshot_id']==queue['snapshot_id'] and r['topic_id']==topic_id)
            if done+covered>topics[topic_id]['count']:raise ValueError('Há mais cards diferentes que o saldo do tema. Informe repetições no campo separado ou importe um novo retrato.')
        return self._append({'kind':'error_cards.session','snapshot_id':queue['snapshot_id'],'session_key':session_key,
                             'topic_id':topic_id,'path':topics[topic_id]['path'],'day':day,'covered':covered,'repeats':repeats,'recalled':recalled},token,validate)

    def undo(self,event_id,token):
        if not any(r['id']==event_id and not r['voided'] for r in self.history()):raise ValueError('Este registro já foi desfeito ou não existe.')
        return self._append({'kind':'error_cards.void','event_id':event_id},token)

    def routine(self):
        from .adaptive_service import AdaptiveService
        q=AdaptiveService(self.repo);day=today_local().isoformat()
        return {'profile':q.store.profile()['profile'],'days':q.store.days(),'overrides':q.agenda.active(q.store.active(day),day)['overrides']}

    def capacity(self,day,routine,settings=None):
        settings=settings or self.settings(); profile=routine['profile']
        if day in settings['days']:return settings['days'][day],'Carga escolhida para este dia'
        if profile.get('start_date') and day<profile['start_date'] or day>profile['exam_date']:return 0,'Fora do período de preparação'
        config=routine['days'].get(day,{})
        if config.get('kind')=='descanso':return 0,'Descanso'
        mode=routine['overrides'].get(day,{}).get('mode')
        if mode in {'mock_day','mock_reserved','final_rest'}:return 0,'Simulado ou descanso reservado'
        return settings['daily'],'Carga habitual de cards de erros'

    def reschedule_capacity(self,day,routine,settings,recovery,snapshot_id):
        if (day>=routine['profile']['exam_date'] or day in routine['exam_days']
                or routine['days'].get(day,{}).get('kind')=='descanso'
                or routine['overrides'].get(day,{}).get('mode') in {'mock_day','mock_reserved','final_rest','final_review','external_day'}):
            return 0
        config=(recovery or {}).get('config',{})
        if config.get('snapshot_id')==snapshot_id and config.get('id',0)>settings.get('id',0):
            settings={**settings,'daily':config['card_target']}
        return self.capacity(day,routine,settings)[0]

    @staticmethod
    def _planned_cards(plan, day, progress, ranked, capacity):
        from .card_rescheduling import outstanding
        items=next((row['items'] for row in plan['rows'] if row['date']==day),[])
        counts={row['topic_id']:row['count'] for row in ranked}
        result={}
        for item in items:
            remaining=outstanding(item,progress,counts)
            if remaining and remaining<=capacity:
                result[item['topic_id']]=remaining
                capacity-=remaining
        return result

    def overview(self,day=None,question_view=None,routine=None):
        day=day or today_local().isoformat();events,snapshot,queue,token=self._context(day)
        settings=next((r for r in reversed(events) if r['kind']=='error_cards.settings'),{'daily':200,'days':{}})
        if question_view is None:
            from .adaptive_service import AdaptiveService
            question_view=AdaptiveService(self.repo).overview(day)
        if routine is None and question_view.get('date')==day==today_local().isoformat() and 'profile' in question_view and 'agenda' in question_view:
            routine={'profile':question_view['profile'],'days':StudyStore(self.repo).days(),'overrides':question_view['agenda']['overrides']}
        routine=routine or self.routine(); budget,reason=self.capacity(day,routine,settings)
        qp=question_view.get('plan',{})
        if day not in settings['days'] and (qp.get('kind')=='descanso' or qp.get('not_started')):budget=0;reason='Descanso, simulado ou antes do início'
        history=[r for r in self._history(events) if not r['voided'] and r['day']<=day]
        done=sum(r['covered']+r['repeats'] for r in history if r['day']==day)
        progress=defaultdict(lambda:{'covered':0,'last_day':None}); covered=0
        for r in history:
            if r['snapshot_id']!=queue['snapshot_id']:continue
            p=progress[r['topic_id']];p['covered']+=r['covered'];p['last_day']=max(p['last_day'] or '',r['day'])
        counts={t['topic_id']:t['count'] for t in queue['topics']}
        covered=sum(min(counts.get(key,0),p['covered']) for key,p in progress.items())
        unreconciled=sum(max(0,p['covered']-counts.get(key,0)) for key,p in progress.items())
        active=queue['has_queue']
        recovery=question_view.get('agenda',{}).get('quantity_recovery')
        from .card_rescheduling import current_plan,overdue_decks
        card_plan=current_plan(events,queue['snapshot_id'],day)
        scheduled=bool(card_plan and day<=card_plan['end'])
        if active:
            from .exam_goals import active_exams
            routine={**routine,'exam_days':{event['target']['exam_date'] for event in active_exams(self.repo)}}
        reserved=None
        recovery_deck_dates=None
        if scheduled:
            budget=self.reschedule_capacity(day,routine,settings,recovery,queue['snapshot_id'])
            if budget and day==card_plan['day'] and card_plan['settings_id']==settings.get('id',0):
                budget=max(budget,card_plan['today_budget'])
            reason='Programação de flashcards confirmada'
        elif recovery and recovery['config']['snapshot_id']==queue['snapshot_id']:
            reserved=next((r for r in recovery['decks'] if r['date']==day),{'cards':0,'decks':[]})
            recovery_deck_dates={deck['topic_id']:row['date'] for row in recovery['decks'] for deck in row['decks']}
            budget=reserved['cards']+done;reason='Decks inteiros reservados na retomada'
        related=recovery.get('card_related_topics',[]) if reserved is not None else [i['topic_id'] for i in qp.get('items',[])]
        late_ids={i['topic_id'] for i in overdue_decks(events,card_plan,queue['snapshot_id'],day,queue['topics'],progress)} if active and not scheduled and reserved is None else set()
        ranked=plan_error_cards(queue['topics'],progress,question_view.get('states',[]),day,max(0,budget-done),
            related,queue['queue_start'],reference_budget=budget,completed_today=done,
            max_total=max(0,budget-done) if day in settings['days'] else None,late_ids=late_ids) if active else []
        from .daily_cards import daily_cards_plan
        recovery_id=recovery['config'].get('id') if reserved is not None else None
        pinned=daily_cards_plan(events,day,queue['snapshot_id'],settings.get('id',0),recovery_id,progress)
        if scheduled or reserved is not None or pinned is not None:
            if scheduled:
                chosen=self._planned_cards(card_plan,day,progress,ranked,budget)
            else:
                chosen={t['topic_id']:t['count'] for t in reserved['decks']} if reserved is not None else (pinned if budget else {})
            for item in ranked:
                item['planned']=min(item['remaining'],chosen.get(item['topic_id'],0))
                item['blocks']=[item['planned']] if item['planned'] else []
        remaining=sum(max(0,n-progress[key]['covered']) for key,n in counts.items())
        items=[t for t in ranked if t['planned']]
        if scheduled or pinned is not None:
            original_order={topic_id:index for index,topic_id in enumerate(chosen if scheduled else pinned)}
            items.sort(key=lambda t:original_order.get(t['topic_id'],len(original_order)))
        overdue=overdue_decks(events,card_plan,queue['snapshot_id'],day,ranked,progress)
        if overdue:
            from .card_rescheduling import ordered_decks
            overdue=ordered_decks(overdue,overdue,history,day)
        return {**queue,'snapshot':snapshot,'settings':settings,'budget':budget,'budget_reason':reason,'done_today':done,'covered':covered,
                'remaining':remaining,'unreconciled_covered':unreconciled,
                'items':items,'ranked':ranked,'progress':dict(progress),'history':history,
                'active':active,'token':token,'routine':routine,'question_view':question_view,'recovery_deck_dates':recovery_deck_dates,
                'day':day,'daily_pinned':scheduled or pinned is not None,'daily_recovery_id':recovery_id,
                'overdue':overdue,'card_plan':card_plan}

    def preview_reschedule(self):
        from .card_rescheduling import propose
        view=self.overview()
        if not view['active'] or not view['remaining']:
            raise ValueError('Não há cards de erros pendentes para programar.')
        question_view=view['question_view']
        recovery=question_view['agenda'].get('quantity_recovery')
        plan=propose(view,lambda day:self.reschedule_capacity(day,view['routine'],view['settings'],recovery,view['snapshot_id']))
        if not any(row['date']>view['day'] for row in plan['rows']):
            raise ValueError('Nenhum deck inteiro cabe nos próximos 28 dias. Confira a carga em Importar e ajustar.')
        return {**plan,'token':view['token'],'planning_token':question_view['planning_token']}

    def apply_reschedule(self,preview):
        if self.preview_reschedule()!=preview:
            raise ValueError('A rotina ou a fila mudou. Gere uma nova prévia.')
        fields=('day','end','snapshot_id','settings_id','today_budget','rows','carry')
        return self._append({'kind':'error_cards.reschedule',**{key:preview[key] for key in fields}},
                            preview['token'],expected_planning_token=preview['planning_token'])

    def remember_question_day(self,question_view,expected_planning_token):
        """Fast path: don't rank all decks again on every question rerun."""
        day=question_view['date']
        events=self._events()
        snapshot=next((e for e in reversed(events) if e['kind']=='error_cards.snapshot' and e['observed_day']<=day),{})
        settings=next((e for e in reversed(events) if e['kind']=='error_cards.settings'),{})
        recovery=question_view.get('agenda',{}).get('quantity_recovery') or {}
        config=recovery.get('config',{})
        recovery_id=config.get('id') if config.get('snapshot_id')==snapshot.get('id',0) else None
        from .card_rescheduling import current_plan
        from .daily_cards import daily_cards_plan
        plan=current_plan(events,snapshot.get('id',0),day)
        if plan and day<=plan['end']:
            return None
        if daily_cards_plan(events,day,snapshot.get('id',0),settings.get('id',0),recovery_id,{}) is not None:
            return None
        return self.remember_day(self.overview(day,question_view=question_view),expected_planning_token=expected_planning_token)

    def remember_day(self,view,*,expected_planning_token=None):
        if view['day']!=today_local().isoformat() or view['daily_pinned']:
            return None
        if not view['active'] and not view.get('question_view',{}).get('states'):return None
        qp=view.get('question_view',{}).get('plan',{})
        if qp.get('not_started') or qp.get('kind')=='descanso' and not view['budget']:return None
        payload={'kind':'error_cards.daily_plan','day':view['day'],'snapshot_id':view['snapshot_id'],
                 'settings_id':view['settings'].get('id',0),'recovery_id':view['daily_recovery_id'],
                 'items':[{'topic_id':i['topic_id'],'planned':i['planned'],
                           'covered':view['progress'].get(i['topic_id'],{}).get('covered',0)} for i in view['items']]}
        if expected_planning_token is None:
            expected_planning_token=view.get('question_view',{}).get('planning_token')
        return self._append(payload,view['token'],expected_planning_token=expected_planning_token)

    def forecast(self,view,horizon=120):
        if not view['active']:return {'days':[],'completion':None,'remaining':view['remaining']}
        recovery=view.get('question_view',{}).get('agenda',{}).get('quantity_recovery')
        card_plan=view.get('card_plan')
        if not card_plan and recovery and recovery['config']['snapshot_id']==view['snapshot_id']:
            end=min(today_local()+timedelta(days=horizon-1),date.fromisoformat(view['routine']['profile']['exam_date'])).isoformat()
            remaining=view['remaining'];rows=[]
            for reservation in recovery['decks']:
                if reservation['date']>end:break
                remaining-=reservation['cards']
                rows.append({'date':reservation['date'],'cards':reservation['cards'],
                    'items':[{**d,'planned':d['count']} for d in reservation['decks']],
                    'remaining':remaining,'reason':'Decks completos · previsão condicionada à execução'})
            return {'days':rows,'completion':rows[-1]['date'] if rows and not remaining else None,'remaining':remaining}
        progress={k:dict(v) for k,v in view['progress'].items()}; rows=[]
        current=today_local(); end=min(current+timedelta(days=horizon-1),date.fromisoformat(view['routine']['profile']['exam_date']))
        while current<=end:
            day=current.isoformat();capacity,reason=self.capacity(day,view['routine'],view['settings']);reference=capacity
            if current==today_local():capacity=max(0,capacity-view['done_today'])
            question_ids=[i['topic_id'] for i in view['question_view'].get('plan',{}).get('items',[])] if current==today_local() else []
            ranked=plan_error_cards(view['topics'],progress,view['question_view'].get('states',[]),day,capacity,question_ids=question_ids,snapshot_day=view['queue_start'],reference_budget=reference,completed_today=view['done_today'] if current==today_local() else 0,max_total=capacity if day in view['settings']['days'] else None,late_ids={i['topic_id'] for i in view.get('overdue',[])})
            if day==view['day'] and (view.get('daily_pinned') or card_plan):
                items=view['items']
            elif card_plan and day<=card_plan['end']:
                limit=self.reschedule_capacity(day,view['routine'],view['settings'],recovery,view['snapshot_id'])
                chosen=self._planned_cards(card_plan,day,progress,ranked,limit)
                by_id={t['topic_id']:t for t in ranked}
                items=[{**by_id[tid],'planned':n,'blocks':[n]} for tid,n in chosen.items()]
                reason='Programação de flashcards confirmada'
            else:
                items=[t for t in ranked if t['planned']]
            for t in items:
                p=progress.setdefault(t['topic_id'],{'covered':0,'last_day':None});p['covered']+=t['planned'];p['last_day']=day
            remaining=sum(max(0,t['count']-progress.get(t['topic_id'],{}).get('covered',0)) for t in view['topics'])
            rows.append({'date':day,'cards':sum(t['planned'] for t in items),'items':items,'remaining':remaining,'reason':reason})
            if not remaining:return {'days':rows,'completion':day,'remaining':0}
            current+=timedelta(days=1)
        return {'days':rows,'completion':None,'remaining':rows[-1]['remaining'] if rows else view['remaining']}
