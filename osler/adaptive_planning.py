"""Alocação explícita de prática; incerteza estatística não é previsão de aprovação."""
from collections import defaultdict
from dataclasses import replace
import math
from datetime import timedelta

from .classification import wilson_interval
from .guide import daily_blocks
from .incidence import active_incidence_sources
from .models import normalize_path
from .planning import _date, _number
from .topic_spacing import spacing_state, learning_state
from .review_queue import review_queue
from .study_models import allocation_path
from .topic_trajectory import question_dose, next_stage
from .study_allocation import FIRST_CONTACT_QUESTIONS,category_allocation,first_contact_available,practice_minimum,practice_capacity
from .review_policy import initial_interval,domain_evidence,review_order
from .balanced_reviews import confirmed_deficit,coordinate_due,unresolved_linked_failure,daily_evidence,operational_contact_due
from .coverage_retention import INCIDENCE_PRIORITY_FLOOR


def posterior(correct, n):
    _number(n,'Amostra',integer=True)
    _number(correct,'Acertos',integer=True,maximum=n)
    a,b=1+correct,1+n-correct
    return {'exact_n':n,'exact_correct':correct,'observed':correct/n if n else None,
            'mean':a/(a+b),'sd':math.sqrt(a*b/((a+b)**2*(a+b+1))),
            'interval':[x/100 for x in wilson_interval(100*correct/n,n)] if n else None}


def incidence_weights(topics,datasets,institution_weights,as_of,parameters=None):
    from .algorithm_parameters import V1
    parameters=parameters or V1
    if not topics: return {'weights':{},'theme_weights':{},'new_topic_weights':{},'warnings':[],'coverage':0,'contexts':[]}
    contexts,warnings,uniform_mass=active_incidence_sources(datasets,institution_weights,as_of)
    members={t['topic_id']: t.get('group_member_topics') or [t] for t in topics}
    units=[member for group in members.values() for member in group]
    keys={t['topic_id']:tuple(normalize_path(t['path'])) for t in units}
    banks={t['topic_id']:max(0,t.get('total') or 0) for t in units}
    weights={key:uniform_mass/len(keys) for key in keys}
    theme_keys={t['topic_id']:tuple(normalize_path(t.get('theme_path') or t['path'])) for t in topics}
    theme_weights=dict.fromkeys(theme_keys,0.)
    new_topic_weights=dict.fromkeys(theme_keys,0.)
    covered=set()
    exact_incidence=defaultdict(list)
    for dataset,context_weight in contexts:
        index=dataset['_index']
        chosen={key:next((path[:i] for i in range(len(path),0,-1) if path[:i] in index),None) for key,path in keys.items()}
        children=defaultdict(list)
        for path in index:
            parent=next((path[:i] for i in range(len(path)-1,0,-1) if path[:i] in index),None)
            if parent: children[parent].append(path)
        counts,bank_totals=defaultdict(int),defaultdict(int)
        for key,path in chosen.items():
            if path:
                counts[path]+=1
                bank_totals[path]+=banks[key]
        residual={p:max(0,index[p]['value']-sum(index[c]['value'] for c in children[p])) for p in index}
        raw={key:0. for key in keys}
        for key,path in chosen.items():
            if path:
                fraction=banks[key]/bank_totals[path] if bank_totals[path] else 1/counts[path]
                raw[key]=residual[path]*fraction
        rolled=set()
        for t in units:
            if not t.get('rollup'): continue
            key=t['topic_id']
            path=keys[key]
            if path in index:
                raw[key]=index[path]['value']
                rolled.add(key)
            else:
                descendants=[p for p in index if len(p)>len(path) and p[:len(path)]==path]
                roots=[p for p in descendants if not any(p[:n] in index for n in range(len(path),len(p)))]
                if roots:
                    raw[key]+=sum(index[p]['value'] for p in roots)
                    rolled.add(key)
        missing=[key for key,path in chosen.items() if path is None and key not in rolled]
        covered.update(key for key,path in chosen.items() if path is not None or key in rolled)
        # O ranking usa a incidência de cada nó antes de qualquer exploração.
        # Somar resíduos evita contar as linhas pai e filho duas vezes.
        documented_total=sum(residual.values())
        if documented_total:
            for key,theme in theme_keys.items():
                node=theme if theme in index else chosen.get(key)
                value=index[node]['value'] if node else sum(raw[t['topic_id']] for t in members[key])
                theme_weights[key]+=context_weight*value/documented_total
                # Pontue o conteúdo do bloco. Uma folha sem dado próprio
                # não deve herdar a contagem inteira da especialidade.
                documented=[index[keys[mid]]['value'] if keys[mid] in index else raw[mid] if mid in rolled else None
                            for mid in (t['topic_id'] for t in members[key])]
                specific=sum(v for v in documented if v is not None)
                if any(v is not None for v in documented):
                    exact_incidence[key].append({'value':specific,'unit':dataset['unit'],'institutions':dataset['institutions'],
                                                 'observed_date':dataset['observed_date']})
                new_topic_weights[key]+=context_weight*specific/documented_total
        if missing:
            exploration=sum(raw.values())*parameters.exploration_reserve/len(missing)
            for key in missing: raw[key]=exploration
            warnings.append('Incidência parcial: temas sem linha receberam uma pequena reserva exploratória; contagens de pais foram repartidas pelo tamanho dos bancos das folhas.')
        total=sum(raw.values())
        if not total: warnings.append('Consulta sem peso positivo utilizável: usei exploração uniforme, sem interpretar isso como ausência de cobrança futura.')
        for key in weights:
            weights[key]+=context_weight*(raw[key]/total if total else 1/len(keys))
    combined_weights={key:sum(weights[t['topic_id']] for t in group) for key,group in members.items()}
    known={key for key,group in members.items() if any(t['topic_id'] in covered for t in group)}
    return {'weights':combined_weights,'theme_weights':theme_weights,'new_topic_weights':new_topic_weights,'exact_incidence':exact_incidence,
            'warnings':list(dict.fromkeys(warnings)),
            'coverage':len(known)/len(topics),'known_topic_ids':sorted(known),
            'fully_covered_topic_ids':sorted(key for key,group in members.items() if all(t['topic_id'] in covered for t in group)),
            'contexts':[{'dataset_id':d['id'],'institutions':d['institutions'],'observed_date':d['observed_date'],'weight':w,'unit':d['unit']} for d,w in contexts]}


def _series(entries):
    exact=[e for e in entries if e.get('correct') is not None]
    n=sum(e['questions'] for e in exact)
    stats=posterior(sum(e['correct'] for e in exact),n)
    total=sum(e['questions'] for e in entries)
    stats['reported_n']=total
    stats['approximate']=any(e.get('percent') is not None for e in entries)
    stats['reported_percent']=(sum(e['correct'] if e.get('correct') is not None else e['questions']*e['percent']/100 for e in entries)/total) if total else None
    confident=[e for e in entries if e.get('confident_correct') is not None]
    stats['confidence']=posterior(sum(e['confident_correct'] for e in confident),sum(e['questions'] for e in confident))
    if not n and total:
        stats['mean']=stats['reported_percent']
        stats['sd']=.25
    return stats


def topic_states(topics,sessions,datasets,institution_weights,as_of,profile,contacts=None,error_paths=(),return_dates=None,*,incidence_context=None):
    day=_date(as_of)
    params=profile.parameters
    balanced=profile.review_strategy in {'balanced_v2','coverage_v3'}
    incidence=incidence_context if incidence_context is not None else incidence_weights(topics,datasets,institution_weights,as_of,params)
    strongest_incidence=max(incidence['weights'].values(),default=0) if incidence['contexts'] else 0
    fully_covered=set(incidence.get('fully_covered_topic_ids',()))
    by_path=defaultdict(list)
    for event in sessions:
        e=event['entry']
        if balanced: e={**e,'_session_id':event.get('session_id')}
        if e['day']<=as_of: by_path[tuple(normalize_path(e['path']))].append(e)
    contact_paths={}
    for path,contact in contacts or []:
        key=tuple(normalize_path(path))
        if contact<=as_of:
            first,last=contact_paths.get(key,(contact,contact))
            contact_paths[key]=min(first,contact),max(last,contact)
    states=[]
    queued=review_queue(sessions,return_dates) if all('session_id' in s for s in sessions) else []
    base_profile=profile
    error_keys={tuple(normalize_path(p)) for p in error_paths}
    for topic in topics:
        profile=replace(base_profile,target_accuracy=base_profile.target_for_area(topic['path'][0]))
        key=tuple(normalize_path(topic['path']))
        registered_error=key in error_keys or bool(topic.get('rollup') and any(p[:len(key)]==key for p in error_keys))
        snapshot=topic.get('planner_snapshot')
        if snapshot and snapshot['observed_date']>as_of: snapshot=None
        safety_rate=snapshot['confident_accuracy_pct']/100 if snapshot and snapshot['confident_accuracy_pct'] is not None else None
        entries=[e for p,values in by_path.items() if p[:len(key)]==key for e in values] if topic.get('rollup') and not topic.get('group_members') else by_path[key]
        evidence_pending=[q for q in queued if tuple(normalize_path(q['path']))==key or topic.get('rollup') and not topic.get('group_members') and tuple(normalize_path(q['path']))[:len(key)]==key]
        pending=evidence_pending if profile.return_mode=='linked' else []
        linked_adverse=balanced and unresolved_linked_failure(entries,evidence_pending,profile)
        committed=bool(pending or topic.get('cards_reduced_day') or any(e['kind']=='bloco' and (not profile.start_date or e['day']>=profile.start_date) for e in entries))
        recent=[e for e in entries if e['kind']=='bloco' and (day-_date(e['day'])).days<=profile.recent_days]
        fresh=[e for e in recent if e['mode']=='novas']
        mixed=[e for e in recent if e['mode']=='mistas']
        repeated=_series([e for e in recent if e['mode']=='repetidas'])
        baselines=[e for e in entries if e['kind']=='acumulado']
        baseline=max(baselines,key=lambda e:e['day']) if baselines else None
        manual=topic.get('manual_context') or {}
        manual_adverse=manual.get('erros_criticos') is True or manual.get('erros_recorrentes') is True
        difficulty_day=manual.get('data_observacao')
        reported_difficulty=bool(manual.get('dificuldade')=='alta' and difficulty_day and
            0<=(day-_date(difficulty_day)).days<=min(profile.recent_days,profile.max_contact_gap) and
            not any(e['kind']=='bloco' and e['day']>difficulty_day and e['questions']>=profile.min_block and
                    e.get('correct') is not None and not e.get('review_of') for e in entries))
        manual_percent=manual.get('acerto_recente') if manual.get('acerto_recente') is not None else manual.get('acerto_primeira_tentativa')
        manual_baseline={'questions':manual.get('questoes_distintas') or 0,'correct':None,'percent':manual_percent} if manual_percent is not None and manual.get('questoes_distintas') else None
        primary=fresh or mixed or ([baseline] if baseline and baseline['mode']!='repetidas' else [])
        if not primary and manual_baseline: primary=[manual_baseline]
        performance=_series(primary)
        source='novas' if fresh else 'mistas' if mixed else 'acumulado' if baseline and primary else 'observacao' if primary else 'pdf' if topic['answered_pdf'] else 'sem_medicao'
        minimum=profile.min_block
        measured=performance['reported_n']>=minimum
        mean=performance['mean']
        if not primary and topic['pdf_accuracy']['operator']=='=' and topic['pdf_accuracy']['value'] is not None:
            mean=topic['pdf_accuracy']['value']/100
        contact_dates=[e['day'] for e in entries if e['kind']!='acumulado']+[e['last_contact'] for e in entries if e.get('last_contact')]
        guide_contacts=contact_paths.get(key,())
        known=guide_contacts[-1] if guide_contacts else None
        contact_dates.extend(guide_contacts)
        if snapshot and snapshot['last_contact']: contact_dates.append(snapshot['last_contact'])
        last=max(contact_dates) if contact_dates else None
        age=(day-_date(last)).days if last else None
        seen=bool(topic['answered_pdf'] or topic.get('studied_cards') or entries or last or snapshot and snapshot['unique_questions'])
        # Retratos acumulados podem se sobrepor aos registros do app.
        prior_report=max(topic['answered_pdf'] or 0, snapshot['unique_questions'] if snapshot else 0,
                         max((e['questions'] for e in baselines),default=0), manual.get('questoes_distintas') or 0)
        blocks=[e for e in entries if e['kind']=='bloco']
        exposure=max(prior_report,sum(e['questions'] for e in blocks))
        opening_exposure=max(prior_report,sum(e['questions'] for e in blocks if e['day']<as_of))
        starts_leaf=opening_exposure<FIRST_CONTACT_QUESTIONS
        observed=performance['reported_percent']
        small_sample=observed is not None and not measured
        # Sinais adversos alteram urgência, mantendo cada modalidade fora do posterior das outras.
        signals=[]
        for mode in ('novas','mistas','repetidas'):
            series=_series([e for e in recent if e['mode']==mode and not e.get('review_of')])
            below=series['reported_percent'] is not None and (series['reported_percent']<params.raw_low_threshold or confirmed_deficit(series,profile.target_accuracy/100,profile.min_block)) if balanced else series['reported_percent'] is not None and series['reported_percent']<profile.target_accuracy/100
            if series['reported_n']>=(profile.min_block if balanced else 5) and below:
                signals.append({'mode':mode,'n':series['reported_n'],'percent':series['reported_percent']})
        alert=min(signals,key=lambda s:s['percent']) if signals else None
        # Segurança recuperada é sinal descritivo separado, nunca amostra binomial de tentativas novas.
        snapshot_current=bool(snapshot and (day-_date(snapshot['observed_date'])).days<=profile.recent_days and
                              not any(e['day']>snapshot['observed_date'] for e in fresh+mixed))
        safety_alert=bool(snapshot_current and safety_rate is not None and snapshot['unique_questions']>=5 and safety_rate<profile.target_accuracy/100)
        scheduling_observed=min(x for x in (observed,alert['percent'] if alert else None) if x is not None) if observed is not None or alert else None
        interval=params.failure_interval if measured and observed<params.raw_low_threshold else params.second_interval if measured and observed<profile.target_accuracy/100 else params.max_contact_gap if performance['exact_n']>=params.sufficient_sample else params.first_interval
        importance=incidence['weights'][topic['topic_id']]
        incidence_strength=importance/strongest_incidence if strongest_incidence else 0
        protected_review=manual_adverse or registered_error or reported_difficulty or linked_adverse or topic.get('cards_reduced_day')
        low_incidence=(profile.review_strategy=='coverage_v3' and not protected_review and incidence_strength<INCIDENCE_PRIORITY_FLOOR
                       and topic['topic_id'] in fully_covered)
        spacing=spacing_state(entries,profile,as_of,incidence_strength,low_incidence=low_incidence)
        routine_review=spacing.get('routine_review',False)
        if entries:
            if spacing['last_evidence_day']: interval=spacing['interval']
            elif not small_sample: interval=min(interval,spacing['interval'])
        else: interval=max(1,math.ceil(interval/(1+.5*incidence_strength)))
        if not committed: interval=initial_interval(snapshot if snapshot_current else None,profile,incidence_strength)
        if alert and not balanced and alert['n']>=minimum: interval=min(interval,params.failure_interval if alert['percent']<params.raw_low_threshold else params.second_interval)
        repeat_recheck=None
        if balanced:
            evidence_days=daily_evidence(entries,as_of,minimum,params.raw_low_threshold)
            latest_primary=next((e for e in reversed(evidence_days) if e['mode']==source and e['n']>=minimum),None)
            if latest_primary and latest_primary['rate']<params.failure_threshold:
                recent_check=evidence_days[-1]
                qualifies=(recent_check['exact'] and recent_check['n']>=max(8,minimum)
                    and recent_check['rate']>=max(.85,params.intermediate_threshold,profile.target_accuracy/100-.05)
                    and (_date(recent_check['day'])-_date(latest_primary['day'])).days>=params.spaced_min_days)
                if recent_check['mode']=='repetidas':
                    # Repetição não substitui falha em uma amostra representativa.
                    qualifies=qualifies and latest_primary['n']<max(minimum,params.minimum_block)
                if not qualifies:
                    interval=min(interval,params.failure_interval)
                elif recent_check['mode']=='repetidas' and profile.review_strategy!='coverage_v3' and not (manual_adverse or registered_error or linked_adverse):
                    # O bom resultado posterior permite espaçar a checagem de
                    # um sinal curto, mantendo o baixo acerto em novas visível.
                    interval=max(interval,params.first_interval)
                    repeat_recheck=recent_check['day']
        if balanced and (manual_adverse or registered_error): interval=min(interval,params.failure_interval)
        if reported_difficulty: interval=min(interval,params.first_interval)
        # Em modo por tema, os lotes históricos continuam sinalizando risco,
        # mas não anulam progressão já sustentada por novos blocos objetivos.
        if linked_adverse and (profile.return_mode=='linked' or spacing['interval']<=params.first_interval):
            interval=min(interval,params.first_interval)
        days_left=max(1,(_date(profile.exam_date)-day).days)
        interval=min(interval,max(1,days_left//4))
        interval=min(interval,profile.max_contact_gap)
        reduced_due=bool(topic.get('cards_reduced_day') and (day-_date(topic['cards_reduced_day'])).days>=14
                         and (last is None or last<topic['cards_reduced_day'] or age>=14))
        if topic.get('cards_reduced_day'): interval=min(interval,14)
        evidence_age=(day-_date(spacing['last_evidence_day'])).days if spacing['last_evidence_day'] else age
        overdue=evidence_age is not None and evidence_age>=interval
        pending_due=sum(q['questions'] for q in pending if q['due_date']<=as_of)
        confidence=performance['confidence']
        confidence_source=source
        if not confidence['exact_n'] and repeated['confidence']['exact_n']:
            confidence=repeated['confidence']
            confidence_source='repetidas'
        confidence_rate=confidence['observed']
        supported_low_confidence=bool(not balanced and confidence['exact_n']>=minimum and confidence_rate is not None and confidence_rate<.6)
        adverse_urgent=(measured and observed<.6 or
                        alert and alert['n']>=minimum and alert['percent']<.6 or
                        manual.get('erros_criticos') is True or manual.get('erros_recorrentes') is True or
                        supported_low_confidence or
                        safety_alert and snapshot['unique_questions']>=10 and safety_rate<.6 and (incidence_strength>=.1 or not incidence['contexts']))
        below_goal=confirmed_deficit(performance,profile.target_accuracy/100,profile.min_block) if balanced else observed is not None and performance['reported_n']>=10 and observed<profile.target_accuracy/100
        evidence_priority='urgente' if adverse_urgent else 'alta' if (alert or safety_alert or below_goal or linked_adverse) else 'normal'
        if routine_review and not adverse_urgent: evidence_priority='normal'
        if reported_difficulty and evidence_priority=='normal':evidence_priority='alta'
        temporal_priority='urgente' if committed and age is not None and age>=2*interval else 'alta' if reduced_due or overdue or pending_due else 'normal'
        priority=min((evidence_priority,temporal_priority),key={'urgente':0,'alta':1,'normal':2}.get)
        status='sem_registro' if not seen else 'diagnostico' if not primary or last is None else 'revisao'
        uncertainty=performance['sd'] if primary else .25
        gap=max(0,profile.target_accuracy/100-min(mean,scheduling_observed if scheduling_observed is not None else mean))
        if snapshot_current and safety_rate is not None and not primary: gap=max(0,profile.target_accuracy/100-safety_rate)
        if safety_alert: gap=max(gap,profile.target_accuracy/100-safety_rate)
        urgency=1+min(age/max(1,interval),2) if age is not None else 1
        importance=incidence['weights'][topic['topic_id']]
        imported_pending=bool(snapshot_current and snapshot.get('pending_reviews'))
        score=max(importance,.000001)*(gap+profile.uncertainty_weight*uncertainty+.1*imported_pending+.01)*urgency
        reason='Começar um tema sem estudo registrado' if not seen else 'Medir rendimento e confirmar o último contato' if status=='diagnostico' else 'Reforçar desempenho abaixo da meta' if observed is not None and observed<profile.target_accuracy/100 else 'Revisitar pelo tempo sem contato' if overdue else 'Manter prática espaçada e conferir retenção'
        if balanced and primary and not below_goal: reason='Ampliar a amostra e conferir retenção em um contato espaçado'
        if reduced_due: reason='Revisitar por questões após redução seletiva de cartões'
        if alert: reason=f"Reforçar erros recentes em questões {alert['mode']} ({100*alert['percent']:.0f}% em {alert['n']} questões)"
        if supported_low_confidence: reason='Recuperar acerto com convicção abaixo de 60%'
        if pending_due: reason=f'Revisar {pending_due} respostas ainda sem convicção, com retorno marcado'
        if safety_alert and not pending_due: reason=f"Reforçar segurança acumulada da Osler ({100*safety_rate:.1f}% em {snapshot['unique_questions']} questões distintas; retrato de {snapshot['observed_date']})"
        if manual_adverse: reason='Reforçar erros críticos ou recorrentes informados por você'
        elif reported_difficulty: reason='Dificuldade alta relatada em '+difficulty_day+'; retomar e medir o rendimento'
        if linked_adverse: reason='Há erros em retornos vinculados ainda não recuperados; eles não entram na taxa de questões novas'
        if small_sample: reason+=f" · Amostra pequena ({performance['reported_n']} de {minimum} questões de referência)"
        theme_contacts=[e['day'] for e in entries if e['kind']!='acumulado' and not e.get('review_of')]+[e['last_contact'] for e in entries if e.get('last_contact') and not e.get('review_of')]
        if known: theme_contacts.append(known)
        if snapshot and snapshot['last_contact']: theme_contacts.append(snapshot['last_contact'])
        theme_last=max(theme_contacts,default=None)
        evidence_day=repeat_recheck or spacing['last_evidence_day'] or theme_last
        due=(_date(evidence_day)+timedelta(days=interval)).isoformat() if evidence_day else None
        coordination=None
        if balanced:
            due,coordination=coordinate_due(due,pending,profile,as_of,spacing['last_evidence_day'] or theme_last,
                protected=bool(manual_adverse or registered_error or linked_adverse or topic.get('cards_reduced_day') or measured and observed<params.raw_low_threshold or alert and alert['n']>=minimum and alert['percent']<params.raw_low_threshold))
        theme_due=due
        if pending: due=min([q['due_date'] for q in pending]+([due] if due else []))
        if reduced_due:
            reduction_return=(_date(topic['cards_reduced_day'])+timedelta(days=14)).isoformat()
            due=min(due,reduction_return) if due else reduction_return
        retention_due=due
        if due and profile.start_date: due=max(due,profile.start_date)
        raw_signal=observed if measured else None
        if observed is None and topic['answered_pdf'] and topic['pdf_accuracy']['operator']=='=' and topic['pdf_accuracy']['value'] is not None:
            raw_signal=topic['pdf_accuracy']['value']/100
        if alert and alert['n']>=minimum: raw_signal=min(raw_signal,alert['percent']) if raw_signal is not None else alert['percent']
        low_objective_accuracy=raw_signal is not None and raw_signal<params.raw_low_threshold
        low_conviction=supported_low_confidence or safety_alert and snapshot['unique_questions']>=minimum and safety_rate<.6
        low_accuracy=low_conviction or raw_signal is not None and raw_signal<.6
        evidence=performance if balanced else confidence
        phase=learning_state({'seen':seen,'n':evidence['exact_n'],'rate':evidence['observed'],'lower':evidence['interval'][0] if evidence['interval'] else None,
                              'source':source if balanced else confidence_source,'overdue':overdue,'pending_due':pending_due,'raw_rate':raw_signal},profile)
        if balanced and phase=='dominado' and spacing['streak']<2: phase='aprendendo'
        if repeat_recheck and phase=='dominado': phase='aprendendo'
        if linked_adverse: phase='alerta'
        if safety_alert and snapshot['unique_questions']>=minimum and safety_rate<.6: phase='alerta'
        if not committed and seen and not low_accuracy and not reduced_due: phase='aprendendo'
        if manual_adverse or registered_error: phase='alerta'
        if reported_difficulty: phase='alerta'
        new_since_pdf=sum(e['questions'] for e in entries if e['kind']=='bloco' and e['mode']=='novas' and (not topic['report_date'] or e['day']>topic['report_date']))
        available=max(0,topic['total']-topic['answered_pdf']-new_since_pdf)
        balance_uncertain=not bool(topic['report_date'])
        if snapshot and snapshot['observed_date']>=(topic['report_date'] or ''):
            after_snapshot=sum(e['questions'] for e in entries if e['kind']=='bloco' and e['mode']=='novas' and e['day']>snapshot['observed_date'])
            available=max(0,snapshot['available_questions']-snapshot['unique_questions']-after_snapshot)
            balance_uncertain=bool(snapshot['unique_questions']<topic['answered_pdf'] or
                                   any(e['kind']=='bloco' and e['mode']=='novas' and e['day']==snapshot['observed_date'] for e in entries))
        states.append({**topic,'performance':performance,'repeated':repeated,'baseline':baseline,'performance_source':source,'alert_signal':alert,
                       'confidence':confidence,'confidence_source':confidence_source,'learning_state':phase,'low_accuracy':bool(low_accuracy),
                       'low_objective_accuracy':low_objective_accuracy,'low_conviction':bool(low_conviction),'next_review':due,'pending_due':pending_due,'pending_reviews':pending,'spacing':spacing,
                       'first_contact':min(contact_dates,default=None),'last_contact':last,
                       'days_without_contact':age,'review_interval_days':interval,'priority':priority,'evidence_priority':evidence_priority,'status':status,'target_accuracy':profile.target_accuracy,'minimum_block':profile.min_block,
                       'retention_due':retention_due,'theme_review_due':theme_due,
                       'review_committed':committed,'review_origin':'retorno de respostas' if pending else 'acompanhamento de cartões' if topic.get('cards_reduced_day') else 'blocos registrados' if committed else 'fila inicial',
                       'initial_contact_deadline':(_date(last)+timedelta(days=min(30,profile.max_contact_gap) if profile.review_strategy=='coverage_v3' else profile.max_contact_gap)).isoformat() if not committed and seen and last else None,
                       'domain_evidence':domain_evidence(seen,snapshot if snapshot_current else None,phase=='dominado',bool(low_accuracy or manual_adverse or registered_error),profile.target_accuracy),
                       'importance':importance,'incidence_strength':incidence_strength,'incidence_known':topic['topic_id'] in incidence.get('known_topic_ids',[]),'score':score,'reason':reason,'available_new':available,'bank_balance_uncertain':balance_uncertain,
                       'theme_incidence':incidence.get('theme_weights',{}).get(topic['topic_id'],0),
                       'new_topic_incidence':incidence.get('new_topic_weights',incidence.get('theme_weights',{})).get(topic['topic_id'],0),
                       'new_topic_sources':incidence.get('exact_incidence',{}).get(topic['topic_id'],[]),
                       'is_new_for_day':starts_leaf,'needs_first_contact':exposure<FIRST_CONTACT_QUESTIONS,
                       'question_exposure':exposure,'limited_practice':0<exposure<profile.parameters.sufficient_sample,
                       'planner_safety':snapshot,'planner_snapshot_current':snapshot_current,'manual_adverse':manual_adverse,'registered_error':registered_error,
                       'reported_difficulty':reported_difficulty,
                       'recorded_attempts':sum(e['questions'] for e in entries if e['kind']=='bloco'),
                       'incidence_warnings':incidence['warnings'],'incidence_coverage':incidence['coverage']})
        if balanced:
            states[-1].update(review_coordination=coordination,activity_day=as_of,
                linked_adverse=linked_adverse,
                coordinated_credits=[{'date':e['day'],'questions':e['questions']} for e in entries if e['kind']=='bloco' and e.get('review_of') and theme_due and abs((_date(e['day'])-_date(theme_due)).days)<=2],
                completed_today=sum(e['questions'] for e in entries if e['kind']=='bloco' and e['day']==as_of),
                representative_today=sum(e['questions'] for e in entries if e['kind']=='bloco' and e['day']==as_of and not e.get('review_of')))
        states[-1].update(question_dose(states[-1],profile,entries,as_of))
        if profile.review_strategy=='coverage_v3':
            states[-1]['coverage_stage']=min(3,len(spacing.get('coverage_days',[])))
        if repeat_recheck and not states[-1].get('weak_recent_transfer'):
            states[-1].update(spaced_repeat_recheck=repeat_recheck,
                dose_reason='Confirme com questões novas ou mistas após o bom acerto em repetidas.')
        if balanced and states[-1].get('weak_recent_transfer') and not routine_review:
            # O último contato curto pode ser insuficiente para estimar
            # domínio, mas uma falha objetiva relevante não deve ficar
            # escondida pela média acumulada de blocos anteriores.
            weak_rate=states[-1]['weak_recent_rate']
            severity='urgente' if weak_rate<params.failure_threshold else 'alta'
            order={'urgente':0,'alta':1,'normal':2}
            states[-1].update(evidence_priority=min((states[-1]['evidence_priority'],severity),key=order.get),
                priority=min((states[-1]['priority'],severity),key=order.get),
                learning_state='alerta' if severity=='urgente' or states[-1]['learning_state']=='alerta' else 'aprendendo',
                domain_evidence='Reforçar segurança',
                reason=f'Reforçar dificuldade objetiva no contato recente ({100*weak_rate:.0f}% de acerto)',
                score=max(score,max(importance,.000001)*(max(0,profile.target_accuracy/100-weak_rate)+
                          profile.uncertainty_weight*uncertainty+.1*imported_pending+.01)*urgency))
        states[-1]['theme_recommended_questions']=states[-1]['recommended_questions']
        if balanced:
            operational_due=operational_contact_due(states[-1],profile,entries,as_of)
            if operational_due!=states[-1]['theme_review_due']:
                states[-1]['operational_delay']={'evidence_due':states[-1]['theme_review_due'],'date':operational_due}
                states[-1]['theme_review_due']=operational_due
                states[-1]['next_review']=min([q['due_date'] for q in pending]+([operational_due] if operational_due else []),default=None)
        from .study_capacity import practice_state
        states[-1].update(practice_state(states[-1],as_of,profile))
        if first_contact_available(states[-1]):
            states[-1]['allocation_due']=None
        if balanced and profile.workload_mode=='adaptive' and not committed and states[-1]['incidence_known']:
            states[-1]['coverage_gap_priority']=importance*max(0,1-exposure/params.sufficient_sample)
        number,stage=next_stage(states[-1],as_of)
        states[-1].update({'review_number':number,'stage':stage})
    # Destaque operacional da fila inicial limitado à capacidade aproximada de uma semana.
    # O foco ajuda a navegar; não pode apagar uma evidência adversa já calculada.
    initial=sorted([t for t in states if not t['review_committed'] and t['status']!='sem_registro'],key=lambda t:review_order(t,as_of))
    weekly_slots=max(0,round(base_profile.max_topics*(1-base_profile.new_share)*7))
    for rank,t in enumerate(initial,1):
        focus='alta' if rank<=weekly_slots else 'normal'
        t.update(initial_rank=rank,initial_focus=rank<=weekly_slots,
                 priority=min((t['evidence_priority'],focus),key={'urgente':0,'alta':1,'normal':2}.get))
    for t in states:
        if t['registered_error']:
            t['priority']=min((t['priority'],'alta'),key={'urgente':0,'alta':1,'normal':2}.get)
            t['evidence_priority']=min((t['evidence_priority'],'alta'),key={'urgente':0,'alta':1,'normal':2}.get)
            t['reason']='Erros recorrentes registrados neste tema'
            t['learning_state']='alerta'
    return sorted(states,key=lambda t:review_order(t,as_of))


def allocate_day(states,profile,minutes,kind,sessions,as_of,question_target=None,extra_topics=None,reservations=None,capacity_limits=None,capacity_states=None,swaps=(),allocation_credits=None,unavailable_ids=(),diagnose_new_floor=False,new_floor_control_share=None,finalize_plan=None,correction_completed=0,freeze_daily=False,allow_manual_on_rest=False,missed_blocks=None):
    profile.validate()
    not_started=bool(profile.start_date and as_of<profile.start_date)
    if not_started: kind='descanso'; extra_topics=None; reservations=None
    swaps=[] if not_started else swaps
    unavailable_ids=set(unavailable_ids)
    manual_allowed=kind!='descanso' or allow_manual_on_rest
    credit_batches=[e for e in extra_topics or [] if
                    (manual_allowed if e.get('over_limit') else e['topic_id'] not in unavailable_ids)]
    manual_batches=[e for e in credit_batches if e.get('over_limit')]
    extra_topics=[e for e in credit_batches if not e.get('over_limit')]
    excluded={topic_id for row in swaps for topic_id in row['excluded_ids']}|unavailable_ids
    swapped_ids={row['topic_id'] for row in swaps}
    from .study_agenda import flexible_reservation
    from .study_allocation import explicit_recovery,fits_recovery_bank,has_small_bank,recovery_uses_total_capacity
    state_by_id={t['topic_id']:t for t in states}
    reservations=[r for r in reservations or [] if r['topic_id'] in state_by_id and
                  (freeze_daily or fits_recovery_bank(state_by_id[r['topic_id']],r,profile.min_block))]
    late={}
    if missed_blocks is not None and not freeze_daily and kind!='descanso':
        # Não contar a mesma pendência duas vezes (captura e reserva).
        late={**missed_blocks, **{r['topic_id']:r for r in reservations if r['date']<as_of}}
        for r in reservations:
            if r['date']>=as_of:late.pop(r['topic_id'],None)
        # As reservas que vencem hoje têm precedência sobre a fila flexível.
        reservations=[{**r,'automatic_replan':False,'dated_block':True}
                      if r['date']==as_of else r for r in reservations if r['date']>=as_of]
    automatic={r['topic_id']:r for r in reservations or [] if flexible_reservation(r) and r['date']<=as_of and r['remaining']>0}
    def recovery_context(t):
        row=automatic.get(t['topic_id'])
        # Um bloco parcialmente feito continua elegível pelo seu saldo. A data
        # clínica da próxima revisão permanece intacta, separada desta reserva.
        return {**t,'automatic_due':row['original_due'],'automatic_remaining':row['remaining'],
                'allocation_due':min(t.get('allocation_due',t.get('next_review')) or as_of,as_of)} if row else t
    states=[recovery_context(t) for t in states]
    if question_target is None: _number(minutes,'Tempo disponível',integer=True,positive=True,maximum=720)
    else: _number(question_target,'Meta de questões',integer=True,maximum=1000)
    if kind not in {'normal','plantao','descanso'}: raise ValueError('Tipo de dia inválido.')
    today=[s['entry'] for s in sessions if s['entry']['day']==as_of and s['entry']['kind']!='acumulado']
    from .study_swaps import quota_entries
    from .study_allocation import extra_credits
    manual_by_session={}
    credits=extra_credits(credit_batches,sessions,as_of,swaps,manual_by_session)
    manual_done=sum(manual_by_session.values())
    allocation_sessions=[{**s,'entry':{**s['entry'],'questions':max(0,
        (allocation_credits or {}).get(s.get('session_id'),s['entry']['questions'])-manual_by_session.get(s.get('session_id'),0))}}
        for s in sessions] if allocation_credits or manual_by_session else sessions
    allocation_today,quota_adjustments=quota_entries(allocation_sessions,swaps,as_of)
    done=sum(e['questions'] for e in today)
    credited_done=sum(e['questions'] for e in allocation_today)
    spent=sum(e['minutes'] if e.get('minutes') else e['questions']*profile.minutes_per_question for e in today)
    extras=[]
    extra_target=0
    if question_target is None:
        blocks=daily_blocks(minutes,kind)
        question_minutes=sum(b['minutes'] for b in blocks if b['kind'] in {'questoes','erros'})
        reserves=sum(b['minutes'] for b in blocks if b['kind'] not in {'questoes','erros'})
        original_budget=min(profile.max_questions,math.floor(question_minutes/profile.minutes_per_question))
        budget=min(max(0,original_budget-done),max(0,math.floor((question_minutes-spent)/profile.minutes_per_question)))
        target=original_budget
    else:
        reserves=0
        batches=extra_topics or []
        grouped={}
        for t in batches:
            if t['topic_id'] not in grouped: grouped[t['topic_id']]={**t,'remaining':0}
            grouped[t['topic_id']]['remaining']+=t['requested']-credits[t['extra_id']]
        extra_target=sum(t['requested'] for t in batches)
        target=question_target+extra_target
        if batches and not freeze_daily:
            target=max(target,credited_done+sum(t['remaining'] for t in grouped.values()))
        budget=max(0,target-credited_done)
        if freeze_daily:
            # A meta mede volume. Cada bloco publicado tem saldo próprio,
            # inclusive depois de atingir a meta ou de trocar um tema.
            budget=sum(r['remaining'] for r in reservations if r['date']<=as_of
                       and r['topic_id'] not in excluded|swapped_ids)
            budget+=sum(r['remaining'] for r in swaps if r['topic_id'] not in unavailable_ids)
            budget+=sum(t['remaining'] for t in grouped.values() if t['topic_id'] not in excluded|swapped_ids)
        for t in grouped.values():
            if t['topic_id'] in excluded|swapped_ids: continue
            q=min(t['remaining'],t['total'],budget-sum(e['questions'] for e in extras))
            if q: extras.append({**t,'questions':q,'new_questions':min(q,t['available_new']),
                                  'repeat_questions':max(0,q-t['available_new']),'added_by_user':True,'reason':'Revisão que você adicionou para adiantar o estudo'})
        budget-=sum(e['questions'] for e in extras)
    if kind=='descanso': budget=0; extras=[]
    recovered=[]
    by_id={t['topic_id']:t for t in states}
    pinned=[]
    for row in swaps:
        t=by_id.get(row['topic_id'])
        if not t or t['topic_id'] in unavailable_ids: continue
        if not freeze_daily and not row.get('extra_only') and sum(not p.get('is_extra_swap') for p in pinned)>=profile.max_topics: continue
        available_budget=max(0,budget-sum(p['questions'] for p in pinned))
        q=min(row['remaining'],available_budget)
        if not freeze_daily:q=min(q,practice_capacity(t,profile))
        if q:
            pinned.append({**t,'questions':q,'new_questions':min(q,t['available_new']),
                           'repeat_questions':max(0,q-t['available_new']),'added_by_user':False,
                           'day_swap_id':row['slot_id'],'swap_from_path':row['from_path'],
                           'day_swap_origin_id':row.get('origin_id',row['topic_id']),
                           'swap_quota_path':row.get('quota_path',row['from_path']),'is_extra_swap':row.get('extra_only',False),
                           'swap_extra_ids':row.get('extra_ids',[]),
                           'reason':'Tema escolhido para substituir '+row['from_path'][-1]+' apenas neste dia'})
    budget-=sum(p['questions'] for p in pinned)
    base_pins=[p for p in pinned if not p.get('is_extra_swap')]
    recovery_floor=min(profile.min_block,budget)
    short_recoveries={r['topic_id'] for r in reservations if r['date']<=as_of and
                      0<r['remaining']<recovery_floor and not explicit_recovery(r)}
    linked_returns={tid for tid in short_recoveries if
                    any(lot['due_date']<=as_of for lot in state_by_id[tid].get('pending_reviews',[]))}
    if linked_returns:
        short_recoveries-=linked_returns
        for tid in linked_returns: automatic.pop(tid,None)
        states=[state_by_id[t['topic_id']] if t['topic_id'] in linked_returns else t for t in states]
        by_id={t['topic_id']:t for t in states}
    from .study_allocation import topic_is_new
    group_targets={'new':round((question_target if question_target is not None else target)*profile.new_share)}
    group_targets['reviews']=(question_target if question_target is not None else target)-group_targets['new']
    for e in allocation_today+[{'path':p['swap_quota_path'],'questions':p['questions']} for p in base_pins]:
        t=next((t for t in states if normalize_path(t['path'])==normalize_path(e['path'])),None)
        if t:
            group='new' if topic_is_new(t) else 'reviews'
            group_targets[group]=max(0,group_targets[group]-e['questions'])
    from .exam_practice import (MANAGED_CORRECTION_POLICIES,MAX_DAILY_CORRECTION,CORRECTION_MIN,correction_new_reserve,
                                correction_regular_reserve,priority_regular_review)
    def short_correction(r):
        return r.get('reinforcement_policy') in MANAGED_CORRECTION_POLICIES and not r.get('shared_reservation')
    correction_volume=correction_completed
    day_reference=question_target if question_target is not None else target
    correction_ids={r['topic_id'] for r in reservations if short_correction(r)}
    new_candidates=any(topic_is_new(t) and not has_small_bank(t,profile.min_block)
        and t['topic_id'] not in excluded|swapped_ids|correction_ids for t in states)
    protected_new,protected_slots=correction_new_reserve(profile,day_reference) if new_candidates else (0,0)
    urgent_regular_ids={t['topic_id'] for t in states if priority_regular_review(t,as_of,correction_ids|excluded|swapped_ids)}
    due_corrections=any(short_correction(r) and r['date']<=as_of for r in reservations)
    regular_reserve,regular_slots=correction_regular_reserve(profile,day_reference,protected_new,protected_slots) if urgent_regular_ids and due_corrections else (0,0)
    for row in sorted(reservations or [],key=lambda r:(bool(r.get('group_split')),r.get('frozen_order',0),short_correction(r),r['date'],-r.get('weight',0))):
        if flexible_reservation(row):continue
        t=by_id.get(row['topic_id'])
        if not t or t['topic_id'] in excluded|swapped_ids or row['date']>as_of: continue
        if not freeze_daily and len(recovered)+len(base_pins)>=profile.max_topics: continue
        short=short_correction(row)
        group='new' if topic_is_new(t) and not short else 'reviews'
        remaining_budget=max(0,budget-sum(r['questions'] for r in recovered))
        group_budget=remaining_budget if row.get('dated_block') or recovery_uses_total_capacity(row,profile,group) else group_targets[group]
        if short and not freeze_daily:
            done_new=round(day_reference*profile.new_share)-group_targets['new']
            keep=0 if row.get('dated_block') else max(0,protected_new-done_new)
            regular_done=any(r['topic_id'] in urgent_regular_ids for r in recovered+base_pins)
            keep_regular=0 if regular_done or row.get('dated_block') else regular_reserve
            keep_slots=(protected_slots if keep else 0)+(regular_slots if keep_regular else 0)
            if len(recovered)+len(base_pins)>=profile.max_topics-keep_slots:continue
            group_budget=min(group_budget,max(0,remaining_budget-keep-keep_regular),
                             max(0,min(MAX_DAILY_CORRECTION,row.get('correction_daily_limit',MAX_DAILY_CORRECTION))-correction_volume))
        q=min(row['remaining'],remaining_budget)
        if not freeze_daily:
            q=min(q,t['total'] if row.get('correction') else practice_capacity(t,profile),group_budget)
        # A amostra inicial planejada deve caber inteira. Um saldo de bloco
        # que o usuário iniciou pode ser menor e continua legítimo.
        if short and 0<q<(row['remaining'] if row.get('questions')==row['remaining'] else min(row['remaining'],CORRECTION_MIN)):continue
        if q and (q>=recovery_floor or explicit_recovery(row)):
            if short:correction_volume+=q
            group_targets[group]=max(0,group_targets[group]-q)
            recovered.append({**t,**({'is_new_for_day':False} if short else {}),'questions':q,'new_questions':min(q,t['available_new']),'repeat_questions':max(0,q-t['available_new']),
                              'added_by_user':False,'rescheduled':not row.get('daily_proposal',False) or bool(row.get('plan_id')),'daily_proposal_preserved':bool(row.get('daily_proposal')),'reschedule_date':row['date'],'original_due':row['original_due'],
                              'swap_return':row.get('swap_return'),
                              'return_unavailable':bool(row.get('return_unavailable')),
                              'group_split':row.get('group_split'),
                              'correction':bool(row.get('correction')),'source_exam_key':row.get('source_exam_key'),
                              'source_exam_keys':row.get('source_exam_keys',[]),'reinforcement_policy':row.get('reinforcement_policy'),
                              'source_counts':row.get('source_counts',{}),
                              'doubt_only':bool(row.get('doubt_only')),
                              'shared_reservation':bool(row.get('shared_reservation')),
                              'reason':'Subtema de agrupamento dividido' if row.get('group_split') else 'Retorno adiado por indisponibilidade na Osler' if row.get('return_unavailable') else 'Prática de tema marcado como dúvida' if row.get('doubt_only') else 'Prática dos temas errados na prova ou treino' if row.get('correction') else 'Reforço escolhido nas prioridades para as provas' if row.get('home_priority') else 'Data escolhida na prévia do rodízio' if row.get('manual_date') else 'Bloco já previsto para hoje' if row.get('daily_proposal') else 'Recuperação reagendada; atraso original preservado'})
    budget-=sum(r['questions'] for r in recovered)
    recovery_ids={r['topic_id'] for r in recovered}
    # Bloquear também a entrada indireta na seleção de novos ou de revisões.
    excluded=excluded|set(late)
    extra_counts={t['topic_id']:t['questions'] for t in extras}
    minimum=min(profile.min_block,budget)
    from .study_capacity import capacity_policy
    allocated_questions={}
    for item in recovered+base_pins+extras:
        allocated_questions[item['topic_id']]=allocated_questions.get(item['topic_id'],0)+item['questions']
    automatic_capacity_states=[recovery_context(t) for t in (capacity_states if capacity_states is not None else states)
                     if not has_small_bank(t,profile.min_block) and t['topic_id'] not in short_recoveries]
    candidates,allocation_profile,capacity=capacity_policy(automatic_capacity_states,profile,as_of,0 if freeze_daily else budget,question_target if question_target is not None else target,capacity_limits,
        eligible_ids={t['topic_id'] for t in states if t['topic_id'] not in recovery_ids|excluded|swapped_ids|short_recoveries and
                      not has_small_bank(t,profile.min_block) and
                      (not t.get('reschedule_date') or t['reschedule_date']<=as_of)},
        allocated_questions=allocated_questions,available_slots=max(0,profile.max_topics-len(recovered)-len(base_pins)),
        new_done_questions=max(0,round((question_target if question_target is not None else target)*profile.new_share)-group_targets['new']))
    if swaps and not swapped_ids & unavailable_ids:
        latest=max(swaps,key=lambda r:r.get('id',0))
        if 'allowed_peers' in latest:
            active_targets={r['origin_id']:r['topic_id'] for r in swaps if 'origin_id' in r}
            peers={active_targets.get(origin,origin) for origin in latest['peer_origins']} if 'peer_origins' in latest else set(latest['allowed_peers'])
            candidates=[t for t in states if t['topic_id'] in peers]
            share=latest.get('allocation_share',profile.new_share) if profile.new_share==latest.get('reference_share') else profile.new_share
            allocation_profile=replace(profile,new_share=share)
            capacity.update(effective_share=share,user_swaps=True,deferred_admissions=0)
    candidate_ids={t['topic_id'] for t in candidates}
    candidates=[{**t,'intake_protected':t['topic_id']==capacity.get('protected_intake_topic') or t['topic_id'] in capacity.get('protected_new_topic_ids',[])} for t in states if t['topic_id'] in candidate_ids]
    available=[{**t,'allocation_capacity':practice_capacity(t,profile)-extra_counts.get(t['topic_id'],0)} for t in candidates
               if t['topic_id'] not in recovery_ids|excluded|swapped_ids|short_recoveries and not has_small_bank(t,profile.min_block) and
               (not t.get('reschedule_date') or t['reschedule_date']<=as_of) and
               (not t.get('allocation_due',t.get('next_review')) or t.get('allocation_due',t.get('next_review'))<=as_of) and
               t['total']>0 and t['total']-extra_counts.get(t['topic_id'],0)>=max(1,min(practice_minimum(t,minimum),t['recommended_questions']) if t.get('allow_small_lot') else practice_minimum(t,minimum))]
    if freeze_daily:available=[]
    available.sort(key=lambda t:(not (regular_reserve and t['topic_id'] in urgent_regular_ids),*review_order(t,as_of)))
    virtual=[{'path':r.get('swap_quota_path',r['path']),'questions':r['questions'],
              'force_review':short_correction(r)} for r in recovered+base_pins]
    selected,counts,distribution=category_allocation(available,states,replace(allocation_profile,max_topics=max(0,profile.max_topics-len(recovered)-len(base_pins))),budget,question_target if question_target is not None else target,allocation_today+virtual,new_order=capacity.pop('_new_order',None))
    for adjustment in quota_adjustments:
        source=next((t for t in states if t['path']==adjustment['source_path']),None)
        actual=next((t for t in states if t['path']==adjustment['path']),None)
        if source is None or actual is None: continue
        old='new' if topic_is_new(source) else 'reviews'; new='new' if topic_is_new(actual) else 'reviews'
        if old!=new:
            distribution['done_'+old]-=adjustment['questions']; distribution['done_'+new]+=adjustment['questions']
            distribution['adjusted']=True
    for row in recovered+base_pins:
        group='new' if topic_is_new(row) else 'reviews'
        source=next((s for s in states if s['path']==row.get('swap_quota_path',row['path'])),row)
        source_group='new' if topic_is_new(source) and not short_correction(row) else 'reviews'
        distribution['done_'+source_group]-=row['questions']
        distribution['planned_'+group]+=row['questions']
        if group!=source_group: distribution['adjusted']=True
    items=[{**t,'questions':counts[t['topic_id']], 'added_by_user':False,'new_questions':min(counts[t['topic_id']],t['available_new']),
            'repeat_questions':max(0,counts[t['topic_id']]-t['available_new'])} for t in selected if counts[t['topic_id']]]
    for item in items:
        if item['topic_id'] in automatic:
            row=automatic[item['topic_id']]
            item.update(rescheduled=True,automatic_replan=True,reschedule_date=row['date'],
                        original_due=row['original_due'],reason='Recuperação redistribuída por prioridade; atraso original preservado')
        if item.get('preventive_priority'):
            item['reason']=f"Revisão antecipada em {item['anticipated_days']}dia(s) para evitar acúmulo previsto" if item.get('anticipated_days') else 'Revisão priorizada pelo plano preventivo'
    items+=recovered+pinned
    if late and not swaps and not extra_topics and not manual_batches:
        free=budget-sum(counts.values())
        for tid in sorted(late,key=lambda k: (not late[k].get('correction'),late[k]['date'],
                                             -state_by_id.get(k,{}).get('importance',0),k)):
            if free<=0 or len(items)>=profile.max_topics:break
            row=late[tid]
            t=state_by_id.get(tid)
            q=row['remaining']
            if (not t or tid in unavailable_ids or not 0<q<=free or
                    q>practice_capacity(t,profile) or has_small_bank(t,profile.min_block)
                    or any(normalize_path(allocation_path(e))==normalize_path(t['path']) for e in today)
                    or (row.get('correction') and correction_volume+q>min(MAX_DAILY_CORRECTION,row.get('correction_daily_limit',MAX_DAILY_CORRECTION)))):
                continue
            items.append({**t,**row,'questions':q,'new_questions':min(q,t['available_new']),
                          'repeat_questions':max(0,q-t['available_new']),'added_by_user':False,
                          'rescheduled':True,'reschedule_date':row['date'],'spare_recovery':True,
                          'reason':'Atraso que coube em uma vaga livre'})
            distribution['planned_new' if topic_is_new(t) and not row.get('correction') else 'planned_reviews']+=q
            free-=q
            if row.get('correction'):correction_volume+=q
    combined={i['topic_id']:i for i in items}
    for extra in extras:
        if extra['topic_id'] in combined:
            current=combined[extra['topic_id']]
            current.update({'questions':current['questions']+extra['questions'],'added_by_user':True,'extra_pending':extra['questions']})
            current['new_questions']=min(current['questions'],current['available_new'])
            current['repeat_questions']=current['questions']-current['new_questions']
        else:
            extra['extra_pending']=extra['questions']
            items.append(extra)
            combined[extra['topic_id']]=extra
    # A quantidade livre é somada depois da alocação automática: não ocupa
    # vagas de outros temas, nem a recuperação ou o acervo conhecido.
    manual_target=sum(b['requested'] for b in manual_batches)
    for batch in manual_batches:
        q=batch['requested']-credits[batch['extra_id']]
        if not q:continue
        item=combined.get(batch['topic_id'])
        if item is None:
            item={**batch,'questions':0,'review_kind':'theme',
                  'reason':'Questões extras adicionadas manualmente'}
            combined[batch['topic_id']]=item
            items.append(item)
        item['questions']+=q
        item['manual_pending']=item.get('manual_pending',0)+q
        item['extra_pending']=item.get('extra_pending',0)+q
        item['added_by_user']=True
        item['new_questions']=min(item['questions'],item['available_new'])
        item['repeat_questions']=item['questions']-item['new_questions']
    target+=manual_target
    extra_target+=manual_target
    credited_done+=manual_done
    total=sum(i['questions'] for i in items)
    from .planner_snapshot import planner_supply
    bookings={r['topic_id']:r for r in reservations or []}
    for item in items:
        if topic_is_new(item) and item['questions']>item['total'] and not item.get('manual_pending'):
            item['external_bank_questions']=item['questions']-item['new_questions']
            item['repeat_questions']=0
        row=bookings.get(item['topic_id']) if item.get('rescheduled') or item.get('daily_proposal_preserved') else None
        completed=sum(e['questions'] for e in today if e['kind']=='bloco' and normalize_path(allocation_path(e))==normalize_path(item['path']))
        required=item['questions']+completed
        if row and 'questions' in row and not item.get('manual_pending'):
            required=row['questions'];completed=max(0,required-row['remaining'])
            if 'frozen_supply_required' in row:
                required=row['frozen_supply_required'];completed=row['frozen_supply_completed']
        item['planner_supply']=planner_supply(item,required,completed,as_of)
    if freeze_daily:
        original_order={r['topic_id']:r.get('frozen_order',len(reservations)) for r in reservations}
        items.sort(key=lambda t:original_order.get(t.get('day_swap_origin_id',t['topic_id']),len(original_order)))
    else:
        items.sort(key=lambda t:(not t.get('rescheduled',False),*review_order(t,as_of)))
    from .study_allocation import sort_new_slots
    sort_new_slots(items)
    capacity['unused_questions']=max(0,target-done-total)
    plan={'items':items,'questions':total,'capacity':capacity,'done_questions':done,'spent_minutes':spent,'reserves_minutes':reserves,
            'planned_minutes':spent+reserves+total*profile.minutes_per_question,'budget':budget,'minutes_per_question':profile.minutes_per_question,
            'kind':kind,'date':as_of,'target_accuracy':profile.target_accuracy,'available_minutes':minutes,
            'not_started':not_started,'start_date':profile.start_date,
            'target_questions':0 if kind=='descanso' else target,'base_questions':question_target if question_target is not None else target,
            'extra_questions':extra_target,
            'manual_extra_questions':manual_target,'manual_extra_done':manual_done,
            'overrun_questions':max(0,target-(question_target or target)-extra_target),
            'excess_done_questions':max(0,done-credited_done),'credited_done_questions':credited_done,
            'allocation_credits':dict(allocation_credits or {}),
            'mode':'questions' if question_target is not None else 'time','distribution':distribution}
    if finalize_plan:finalize_plan(plan)
    by_path={tuple(normalize_path(t['path'])):t for t in states}
    plan['new_questions_done_actual']=sum(e['questions'] for e in today if e['kind']=='bloco' and
        tuple(normalize_path(e['path'])) in by_path and topic_is_new(by_path[tuple(normalize_path(e['path']))]))
    from .new_floor import floor_status,floor_adjustments
    capacity['new_floor']=floor_status(profile,plan)
    capacity['new_floor_shortfall']=bool(capacity['new_floor']['missing'])
    if diagnose_new_floor and capacity['new_floor_shortfall']:
        def evaluate(trial):
            limits=[(q,trial.max_topics if slots else 0) for q,slots in capacity_limits] if capacity_limits else None
            return allocate_day(states,trial,minutes,kind,sessions,as_of,question_target,credit_batches,reservations,
                                limits,capacity_states,swaps,allocation_credits,unavailable_ids,finalize_plan=finalize_plan,correction_completed=correction_completed)
        eligible_new=[t for t in states if
            topic_is_new(t) and not has_small_bank(t,profile.min_block) and t['topic_id'] not in excluded|swapped_ids|short_recoveries and
            (not t.get('reschedule_date') or t['reschedule_date']<=as_of) and
            (not t.get('allocation_due',t.get('next_review')) or t.get('allocation_due',t.get('next_review'))<=as_of)]
        capacity['new_floor']=floor_adjustments(profile,plan,evaluate,has_candidates=bool(eligible_new),
            control_share=new_floor_control_share,new_capacity=sum(practice_capacity(t,profile) for t in eligible_new))
        dispensed={r['topic_id'] for r in plan.get('planner_completions',[])}
        if not capacity['new_floor']['options'] and eligible_new and {t['topic_id'] for t in eligible_new}<=dispensed:
            capacity['new_floor']['reason']='dispensed_candidates'
    return plan
