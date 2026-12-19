"""Política por tema: acerto objetivo, amostra e contatos reais; não calibrada."""
from collections import defaultdict
from datetime import timedelta
from math import ceil
from .planning import _date

STRATEGIES={'legacy_v1':'Anterior · convicção como critério central','balanced_v2':'Equilibrada · acerto, amostra e retenção',
            'coverage_v3':'Cobertura e retenção'}
COORDINATION_DAYS=2


def daily_evidence(entries,as_of,minimum=10,low_threshold=None):
    groups=defaultdict(list)
    for e in entries:
        if e['kind']=='bloco' and not e.get('review_of') and (not as_of or e['day']<=as_of): groups[e['day']].append(e)
    result=[]
    for day,blocks in sorted(groups.items()):
        candidates=[]
        for mode in ('novas','mistas','repetidas'):
            selected=[e for e in blocks if e['mode']==mode and (e.get('correct') is not None or e.get('percent') is not None)]
            if not selected:continue
            n=sum(e['questions'] for e in selected)
            correct=sum(e['correct'] if e.get('correct') is not None else e['questions']*e['percent']/100 for e in selected)
            candidates.append({'day':day,'n':n,'rate':correct/n,'correct':correct,
                               'exact':all(e.get('correct') is not None for e in selected),'mode':mode})
        if not candidates:continue
        # Uma modalidade boa não apaga outra modalidade com uma falha objetiva no mesmo dia.
        weak=[e for e in candidates if low_threshold is not None and _weak_contact(e,minimum,low_threshold)]
        result.append(min(weak,key=lambda e:e['rate']) if weak else next((e for e in candidates if e['n']>=minimum),candidates[0]))
    return result


def _targeted_contact(e,minimum):
    return e['exact'] and e['mode'] in {'novas','mistas'} and e['n']>=min(minimum,max(8,ceil(.8*minimum)))


def _weak_contact(e,minimum,threshold):
    # Uma correção curta e exata (por padrão 8–9 questões) pode revelar
    # dificuldade, sem passar a valer como encontro representativo completo.
    enough=e['n']>=minimum or _targeted_contact(e,minimum)
    return enough and e['rate']<threshold


def _good_targeted(e,profile):
    good_rate=max(.85,profile.target_accuracy/100-.10,profile.parameters.raw_low_threshold)
    return _targeted_contact(e,profile.min_block) and e['rate']>=good_rate


def _strong_contact(e,profile,continuing=False):
    minimum=profile.min_block if continuing else max(profile.min_block,20)
    return _good_targeted(e,profile) and e['n']>=minimum


def _moderate_contact(e,profile):
    """Uma amostra representativa intermediária permite rechecagem, não domínio."""
    return (e['exact'] and e['mode'] in {'novas','mistas'} and e['n']>=max(20,profile.min_block)
            and e['rate']>=max(.75,profile.parameters.raw_low_threshold))


def _first_strong_interval(profile,incidence_strength):
    p=profile.parameters
    strength=max(0,min(1,incidence_strength))
    return max(p.first_interval,min(p.second_interval,ceil(p.first_interval*(1.5-.1*strength))))


def confirmed_deficit(stats,target,minimum=10):
    return bool(stats['exact_n']>=minimum and stats['interval'] and stats['interval'][1]<target)


def unresolved_linked_failure(entries,pending,profile=None):
    by_id={e.get('_session_id'):e for e in entries if e.get('_session_id')}
    unresolved=set()
    for lot in pending:
        key=lot['session_id']; seen=set()
        while key in by_id and key not in seen:
            seen.add(key); unresolved.add(key); key=by_id[key].get('review_of')
    failures=[e for key,e in by_id.items() if key in unresolved and e.get('review_of') and e.get('correct') is not None and e['correct']<e['questions']]
    if failures and profile and profile.return_mode=='theme':
        # Nova evidência pode superar o alerta; não encerra nem reatribui o lote.
        last=max(e['day'] for e in failures)
        recovered=any(e['kind']=='bloco' and not e.get('review_of') and e.get('mode') in {'novas','mistas'} and
                      e.get('correct') is not None and e['questions']>=profile.parameters.sufficient_sample and
                      (_date(e['day'])-_date(last)).days>=profile.parameters.spaced_min_days and
                      e['correct']/e['questions']>=profile.target_accuracy/100 for e in entries)
        if recovered:return False
    return bool(failures)


def balanced_spacing(entries,profile,as_of,incidence_strength=0):
    from .adaptive_planning import posterior
    p=profile.parameters; interval=p.first_interval; streak=0; strong_streak=0; last=None; spaced_last=None; days=[]
    previous=None; previous_contact=None
    for e in daily_evidence(entries,as_of,profile.min_block,p.raw_low_threshold):
        prior_contact=previous_contact
        previous_contact=e
        if _weak_contact(e,profile.min_block,p.raw_low_threshold):
            if e['n']>=profile.min_block: days.append(e['day'])
            streak=strong_streak=0
            interval=p.failure_interval if e['rate']<p.failure_threshold else min(p.first_interval,ceil((p.failure_interval+p.first_interval)/2))
            interval=min(profile.max_contact_gap,interval)
            last=spaced_last=e['day']; previous=e
            continue
        if e['n']<profile.min_block:
            # Dois blocos curtos, em datas separadas, podem justificar um
            # pequeno passo no espaçamento; não equivalem a dois blocos cheios.
            half=ceil(profile.min_block/2)
            gap=(_date(e['day'])-_date(prior_contact['day'])).days if prior_contact else 0
            if (prior_contact and interval==p.first_interval and
                (previous is None or previous['rate']>=p.raw_low_threshold) and
                max(p.spaced_min_days,ceil(interval/2))<=gap<=profile.recent_days and
                prior_contact['exact'] and e['exact'] and
                min(prior_contact['n'],e['n'])>=half and prior_contact['n']+e['n']>=profile.min_block and
                prior_contact['rate']>=p.raw_low_threshold and e['rate']>=p.intermediate_threshold and
                prior_contact['mode']!='repetidas' and e['mode']!='repetidas'):
                stats=posterior(int(prior_contact['correct']+e['correct']),prior_contact['n']+e['n'])
                quality=max(0,min(.25,(stats['mean']-p.failure_threshold)/max(.01,profile.target_accuracy/100-p.failure_threshold)))
                interval=min(profile.max_contact_gap,p.second_interval,ceil(interval*(1+quality*min(1,gap/interval))))
                last=spaced_last=e['day']
                streak=max(streak,1)
            continue
        days.append(e['day'])
        elapsed=(_date(e['day'])-_date(spaced_last)).days if spaced_last else None
        spaced=elapsed is not None and elapsed>=max(p.spaced_min_days,ceil(interval/2))
        expired=elapsed is not None and elapsed>max(profile.recent_days,2*interval)
        if expired:strong_streak=0
        strong=_strong_contact(e,profile,bool(strong_streak))
        previous_gap=(_date(e['day'])-_date(prior_contact['day'])).days if prior_contact else 0
        paired=bool(not strong_streak and prior_contact and _good_targeted(prior_contact,profile) and
                    _strong_contact(e,profile,True) and prior_contact['n']+e['n']>=max(20,profile.min_block) and
                    max(p.spaced_min_days,ceil(p.first_interval/2))<=previous_gap<=profile.recent_days)
        if e['rate']<p.failure_threshold:
            streak=0; interval=p.failure_interval; spaced_last=e['day']
        elif e['rate']>=p.raw_low_threshold and e['exact']:
            improving=bool(previous and previous['exact'] and
                           p.failure_threshold<=previous['rate']<p.raw_low_threshold and
                           previous['rate']<e['rate'] and
                           previous['n']+e['n']>=p.sufficient_sample and
                           previous['mode']!='repetidas' and e['mode']!='repetidas')
            if not last or (not streak and not improving) or expired:
                streak=1; interval=p.first_interval; spaced_last=e['day']
            elif spaced:
                if improving and not streak: interval=max(interval,p.first_interval)
                stats=posterior(int(e['correct']),e['n'])
                quality=max(0,min(1,(stats['mean']-p.failure_threshold)/max(.01,profile.target_accuracy/100-p.failure_threshold)))
                evidence=min(1,elapsed/interval)
                if e['mode']=='repetidas' or improving and not streak: evidence*=.5
                if e['rate']<p.intermediate_threshold: quality=min(quality,.5)
                streak+=1; interval=ceil(interval*(1+quality*evidence))
                if streak==2: interval=min(interval,p.second_interval)
                spaced_last=e['day']
            elif not streak:
                streak=1; interval=p.first_interval; spaced_last=e['day']
        else:
            streak=0; interval=p.first_interval; spaced_last=e['day']
        if paired:
            strong_streak=2
            interval=max(interval,_first_strong_interval(profile,incidence_strength),min(p.second_interval,ceil(1.7*p.first_interval)))
            spaced_last=e['day']
        elif strong:
            if not strong_streak:
                # A primeira boa amostra não comprova domínio, mas permite
                # uma checagem menos custosa e um pouco mais distante.
                strong_streak=1
                interval=max(interval,_first_strong_interval(profile,incidence_strength))
                spaced_last=e['day']
            elif spaced:
                strong_streak+=1
        else:
            strong_streak=0
            if _moderate_contact(e,profile):
                moderate_interval=max(p.first_interval,min(p.second_interval,ceil(1.25*p.first_interval)))
                interval=min(max(p.first_interval,p.second_interval),max(interval,moderate_interval))
        interval=min(profile.max_contact_gap,interval)
        last=e['day']
        previous=e
    return {'interval':interval,'next_due':(_date(last)+timedelta(days=interval)).isoformat() if last else None,
            'base_interval':interval,'ease':p.default_ease,'streak':streak,'last_evidence_day':last,
            'strong_streak':strong_streak,
            'last_spaced_evidence_day':spaced_last,
            'block_days':days,'incidence_strength':incidence_strength,
            'method':'Acertos objetivos e encontros espaçados; política por tema não calibrada'}


def balanced_dose(state,profile,entries,as_of):
    from .adaptive_planning import posterior,_series
    p=profile.parameters; target=profile.target_accuracy/100
    repeated=_series([e for e in entries if e['kind']=='bloco' and e['mode']=='repetidas' and not e.get('review_of') and
        (not as_of or 0<=(_date(as_of)-_date(e['day'])).days<=profile.recent_days)])
    stats=state['performance'] if state['performance']['reported_n'] else repeated
    daily=[e for e in daily_evidence(entries,as_of,profile.min_block,p.raw_low_threshold) if e['n']>=profile.min_block or _targeted_contact(e,profile.min_block)]
    latest=daily[-1] if daily else None
    if not stats['reported_n'] and latest:
        stats=posterior(int(latest['correct']),latest['n']) if latest['exact'] else {
            'exact_n':0,'mean':latest['rate'],'sd':.25,'interval':None,'reported_n':latest['n']}
    measured=bool(stats.get('reported_n',stats['exact_n']))
    rate=stats['mean']
    if latest:
        last_mean=posterior(int(latest['correct']),latest['n'])['mean'] if latest['exact'] else latest['rate']
        last_stats=posterior(int(latest['correct']),latest['n']) if latest['exact'] else None
        clear_drop=bool(last_stats and stats.get('interval') and last_stats['interval'][1]<stats['interval'][0])
        if latest['mode'] in {'novas','mistas'} or latest['rate']<p.raw_low_threshold or clear_drop:
            rate=min(rate,last_mean)
    gap=max(0,target-rate)/target
    uncertainty=min(1,stats['sd']/.25)
    strength=max(0,min(1,state.get('incidence_strength',0)))
    desired=ceil(profile.min_block+p.gap_dose*gap+p.uncertainty_dose*uncertainty+p.incidence_dose*strength)
    stale=bool(latest and as_of and (_date(as_of)-_date(latest['day'])).days>min(profile.recent_days,2*state['review_interval_days']))
    critical=bool(state.get('manual_adverse') or state.get('registered_error'))
    linked_severe=bool(state.get('linked_adverse') and any(
        e.get('review_of') and e.get('correct') is not None and e['questions']>=max(8,ceil(.8*profile.min_block))
        and e['correct']/e['questions']<p.raw_low_threshold
        for e in entries if e['kind']=='bloco' and (not as_of or e['day']<=as_of)))
    latest_weak=bool(latest and _weak_contact(latest,profile.min_block,p.raw_low_threshold))
    strong_streak=state['spacing'].get('strong_streak',0)
    # O resultado recente, não a convicção nem o posterior acumulado,
    # controla a redução operacional. Uma meta alta ainda é exigida para domínio.
    protected=bool(critical or stale or state.get('linked_adverse') or state.get('reported_difficulty'))
    taper=bool(latest and strong_streak and _strong_contact(latest,profile,True) and not protected)
    alert=state.get('alert_signal')
    moderate=bool(latest and _moderate_contact(latest,profile) and not protected and not taper)
    stale_retention=bool(latest and stale and _moderate_contact(latest,profile) and not
                         (critical or state.get('linked_adverse') or state.get('reported_difficulty')))
    short_good=bool(latest and _good_targeted(latest,profile) and not taper and not protected and
                    not (alert and alert['percent']<p.raw_low_threshold))
    weak=bool(state.get('linked_adverse') or state.get('reported_difficulty') or latest_weak or
              not (taper or short_good) and (state.get('alert_signal') or measured and (stats.get('observed',rate) is not None and
              stats.get('observed',rate)<p.raw_low_threshold or confirmed_deficit(stats,target,profile.min_block))))
    maintenance=bool(state['spacing']['streak']>=2 and measured and stats['exact_n']>=p.sufficient_sample and
                     not(critical or weak or stale or state.get('pending_due')))
    kind='diagnostic' if not measured or stale else 'reinforcement' if critical or weak else 'maintenance' if maintenance else 'practice'
    if critical or linked_severe or kind=='diagnostic' and (stale or not state.get('theme_continuation')):
        desired=max(desired,p.diagnostic_dose)
    if maintenance: desired=profile.min_block+ceil(p.gap_dose*gap+p.maintenance_incidence_dose*strength)
    if taper:
        # Após o primeiro bom bloco representativo: 11–12 questões no padrão;
        # após um segundo contato realmente espaçado: 10–11. Incidência pesa
        # na quantidade sem reclassificar um resultado bom como erro.
        desired=min(desired,profile.min_block+int(strong_streak==1)+ceil(strength))
        kind='maintenance' if strong_streak>=2 else 'practice'
    elif short_good:
        # Boa correção direcionada ainda não autoriza longo espaçamento;
        # tampouco justifica repetir uma lista grande só pela incerteza.
        desired=min(desired,profile.min_block+2+ceil(strength))
        kind='practice'
    elif moderate:
        desired=min(desired,profile.min_block+2+ceil(strength))
    elif stale_retention:
        # Reavaliar a retenção após um intervalo longo, aproveitando a
        # amostra histórica em vez de impor um diagnóstico inteiro.
        desired=min(desired,profile.min_block+4+ceil(strength))
        kind='diagnostic'
    if latest_weak and not stale:
        # Escalar a correção curta com um teto operacional: não multiplicar
        # indefinidamente a dose só porque um bloco recente foi grande.
        ceiling=max(profile.min_block,p.diagnostic_dose+ceil(profile.min_block/2))
        desired=max(desired,min(ceiling,latest['n']+ceil(.4*profile.min_block)))
    from .exam_practice import broad_coverage
    if broad_coverage(profile):
        # Uma rodada curta cobre mais lacunas. Não altera os critérios de
        # domínio, nem o intervalo calculado com a evidência longitudinal.
        new=state.get('is_new_for_day',state.get('status')=='sem_registro')
        if new:ceiling=max(12,profile.min_block+6+ceil(4*strength))
        elif critical or linked_severe or latest_weak or kind=='reinforcement':
            ceiling=max(10,profile.min_block+4+ceil(4*strength))
        elif kind=='diagnostic':ceiling=max(10,profile.min_block+4+ceil(3*strength))
        else:ceiling=profile.min_block+4+ceil(2*strength)
        desired=min(desired,ceiling)
    desired=max(profile.min_block,desired); available=min(state['total'],desired)
    reasons={'diagnostic':'Medir o tema com questões representativas; o histórico disponível não comprova retenção atual.',
             'reinforcement':'Reforçar dificuldades objetivas ou erros registrados; a dose considera amostra e incidência.',
             'maintenance':'Conferir retenção após bons resultados em encontros realmente espaçados.',
             'practice':'Ampliar a amostra do tema; resultado abaixo da meta não equivale a fracasso confirmado.'}
    if taper and strong_streak==1:reasons['practice']='Conferir retenção com dose menor após uma boa amostra objetiva; ainda não é evidência de domínio.'
    elif short_good:reasons['practice']='Conferir retenção após bom resultado em bloco curto; ainda é preciso um encontro espaçado.'
    elif moderate:reasons[kind]='Conferir retenção e corrigir lacunas remanescentes de uma amostra representativa, sem repetir o tamanho do bloco anterior.'
    elif stale_retention:reasons['diagnostic']='Verificar retenção atual após uma amostra histórica adequada; ampliar a prática se houver nova dificuldade.'
    return {'recommended_questions':desired if state['total']<profile.min_block else available,
            'available_per_block':available,'complement_per_block':max(0,desired-state['total']) if state['total']<profile.min_block else 0,
            'small_bank':state['total']<profile.min_block,'dose_kind':kind,'dose_reason':reasons[kind],
            'strong_recent_transfer':taper,
            'weak_recent_transfer':latest_weak and not stale,
            'weak_recent_rate':latest['rate'] if latest_weak and not stale else None}


def operational_contact_due(state,profile,entries,as_of):
    """Retorno suficiente evita dose duplicada; não é evidência de domínio/estabilidade."""
    due=state.get('theme_review_due')
    if not due or state.get('manual_adverse') or state.get('registered_error'): return due
    if profile.review_strategy=='coverage_v3' and profile.return_mode=='theme' and not (
            state.get('reported_difficulty') or state.get('cards_reduced_day')):
        rows=daily_evidence(entries,as_of,profile.min_block,profile.parameters.raw_low_threshold)
        latest_day=rows[-1]['day'] if rows else None
        if latest_day and latest_day>due:
            latest=[row for row in rows if row['day']==latest_day]
            sufficient=any(row['mode']=='repetidas' and row['exact']
                           and row['n']>=max(8,profile.min_block) and row['rate']>=.8 for row in latest)
            recent_failure=any(row['n']>=profile.min_block and row['rate']<profile.parameters.failure_threshold
                               and (_date(latest_day)-_date(row['day'])).days<7 for row in rows)
            if sufficient and not recent_failure:
                # Consumo de carga e evidência independente têm relógios distintos.
                pause=7 if state.get('incidence_strength',0)>=.2 else 14
                return max(due,min(profile.exam_date,(_date(latest_day)+timedelta(days=pause)).isoformat()))
    daily=defaultdict(list)
    for e in entries:
        if e['kind']=='bloco' and e['day']<=as_of and abs((_date(e['day'])-_date(due)).days)<=COORDINATION_DAYS:
            daily[e['day']].append(e)
    measured=[e for rows in daily.values() for e in rows if e.get('correct') is not None or e.get('percent') is not None]
    if not measured or not any(e.get('review_of') for e in measured): return due
    last=max(e['day'] for e in measured)
    from .adaptive_planning import posterior
    # Uma falha recente não é escondida por muitas repetições acertadas em outro grupo.
    latest=defaultdict(list)
    for e in measured:
        if e['day']==last: latest[(e['mode'],bool(e.get('review_of')))].append(e)
    for rows in latest.values():
        n=sum(e['questions'] for e in rows)
        correct=sum(e['correct'] if e.get('correct') is not None else e['questions']*e['percent']/100 for e in rows)
        strong=all(e.get('correct') is not None for e in rows) and posterior(int(correct),n)['interval'][1]<profile.parameters.failure_threshold
        if strong or n>=profile.min_block and correct/n<profile.parameters.failure_threshold: return due
    n=sum(e['questions'] for e in measured)
    correct=sum(e['correct'] if e.get('correct') is not None else e['questions']*e['percent']/100 for e in measured)
    if n>=max(profile.min_block,state['recommended_questions']) and correct/n>=profile.parameters.failure_threshold:
        return min(profile.exam_date,max(due,(_date(last)+timedelta(days=min(profile.parameters.first_interval,profile.max_contact_gap))).isoformat()))
    return due


def coordinate_due(due,pending,profile,as_of,last,protected=False):
    if not due or not pending or protected: return due,None
    for lot in sorted(pending,key=lambda q:q['due_date']):
        candidate=max(lot['due_date'],as_of)
        if abs((_date(candidate)-_date(due)).days)>COORDINATION_DAYS: continue
        if candidate>profile.exam_date or last and (_date(candidate)-_date(last)).days>profile.max_contact_gap: continue
        return candidate,{'original_due':due,'date':candidate,'lot_due':lot['due_date']}
    return due,None


def review_parts(item,day):
    left=item['questions']; lots=[]
    for lot in item.get('pending_reviews',[]):
        if lot['due_date']>day or not left: continue
        amount=min(left,lot['questions'])
        lots.append({**lot,'questions':amount}); left-=amount
    return {'lots':lots,'lot_questions':item['questions']-left,'complement':left}


def first_block_action(item,day,strategy):
    if strategy in {'balanced_v2','coverage_v3'} and item.get('review_kind') in {'lot_only','combined'}:
        parts=review_parts(item,day)
        if parts['lots']:return {'kind':'lot','entry':parts['lots'][0]}
        return {'kind':'record','topic_id':item['topic_id'],'questions':parts['complement'],'mode':'mistas'}
    if item.get('review_kind')=='lot_only':
        lots=[r for r in item.get('pending_reviews',[]) if r['due_date']<=day]
        if lots:return {'kind':'lot','entry':lots[0]}
        return {'kind':'record','topic_id':item['topic_id'],'questions':item['questions'],'mode':'mistas'}
    mode='mistas' if item['new_questions'] and item['repeat_questions'] else 'repetidas' if item['repeat_questions'] else 'novas'
    return {'kind':'record','topic_id':item['topic_id'],'questions':item['questions'],'mode':mode}
