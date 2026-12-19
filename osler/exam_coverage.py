"""Cobertura observada e próximos contatos por tema, com incidência documentada."""
from collections import defaultdict
from datetime import timedelta
from math import sqrt

from .incidence import active_incidence_sources
from .mentor_evidence import RECENT_DAYS, practice_status, recent_practice, reference
from .models import normalize_path
from .planning import _date
from .study_allocation import FIRST_CONTACT_QUESTIONS


def coverage_units(states):
    return {row['topic_id']: row for row in states
            if not any(row.get(flag) for flag in ('group_members', 'fragment_group', 'historical_aggregate', 'rollup'))}


def _percent(part, whole):
    return round(100 * part / whole, 1) if whole else None


def _contact_status(row):
    exposure = row.get('question_exposure', 0)
    if exposure >= FIRST_CONTACT_QUESTIONS:
        return 'complete'
    bank = row.get('total', 0)
    if exposure and 0 < bank < FIRST_CONTACT_QUESTIONS and exposure >= bank:
        return 'small_bank'
    return 'partial' if exposure else 'unseen'


def _metrics(rows, weights):
    completed = [row for row in rows if _contact_status(row) == 'complete']
    statuses = [_contact_status(row) for row in rows]
    mass = sum(weights.get(row['topic_id'], 0) for row in rows)
    practiced = len(completed)
    practiced_mass = sum(weights.get(row['topic_id'], 0) for row in completed)
    return {
        'total': len(rows), 'practiced': practiced, 'remaining': len(rows) - practiced,
        'practiced_pct': _percent(practiced, len(rows)), 'incidence_pct': _percent(practiced_mass, mass),
        'unseen': statuses.count('unseen'), 'partial': statuses.count('partial'),
        'small_bank': statuses.count('small_bank'),
        'incident_remaining': sum(status != 'complete' and weights.get(row['topic_id'], 0) > 0
                                  for row, status in zip(rows, statuses)),
        'first_review': sum(row.get('spacing', {}).get('coverage_reviews', 0) >= 1 for row in rows),
        'second_review': sum(row.get('spacing', {}).get('coverage_reviews', 0) >= 2 for row in rows),
    }


def _topic_action(row, exam, weight, incidences, *, day, sample, target, scheduled, transfer):
    exposure = row.get('question_exposure', 0)
    performance = row.get('performance') or {}
    exact = row.get('performance_source') in {'novas', 'mistas'}
    if transfer is None:
        size = performance.get('exact_n', 0) if exact else 0
        correct = performance.get('exact_correct', 0)
    else:
        size, correct = transfer['n'], transfer['correct']
    rate = correct / size if size else None
    errors = exam.get('full_results', 0) + exam.get('area_results', 0)
    followup = exam.get('post_error_questions', 0)
    recovered = exam.get('recovered', followup >= sample and exam.get('post_error_correct', 0) >= target * followup)
    actionable = exam.get('active_error', bool(errors and not recovered))
    due = row.get('theme_review_due')
    age = row.get('days_without_contact')
    weak = transfer['weak'] if transfer is not None else bool(row.get('weak_recent_transfer'))
    marked = any(row.get(flag) for flag in ('manual_adverse','registered_error','reported_difficulty'))
    retest_on = exam.get('retest_on')
    waiting_for_retest = bool(retest_on and retest_on > day and not weak and not marked)
    if weak or marked or actionable:
        action = 'reinforce'
        evidence = ('Dificuldade nas listas recentes' if weak else 'Dificuldade registrada por você' if marked
                    else 'Melhorou no reforço. Falta confirmar em uma revisão espaçada' if exam.get('improved')
                    else 'Erro recente em prova ou treino; falta checar a melhora')
        urgency = 1.5 + min(1.5, sqrt(exam.get('recent_results', errors) if actionable else 0))
        if waiting_for_retest: urgency *= .4
    elif exposure < FIRST_CONTACT_QUESTIONS and weight > 0 and _contact_status(row) != 'small_bank':
        action, evidence, urgency = 'start', ('Cai nas bancas-alvo e ainda está sem prática registrada' if not exposure
                                              else 'Cai nas bancas-alvo e ainda não atingiu 10 questões'), 1.6
    elif recovered:
        return None
    elif weight > 0 and exposure > 0 and size < sample:
        action, evidence, urgency = 'measure', 'Faltam questões novas ou mistas com acerto registrado', 1.1
    elif size and age is not None and due and due <= day:
        action, evidence, urgency = 'review', 'O prazo do próximo contato venceu', 1 + min(1, age / 90)
    else:
        return None
    dose = 0 if waiting_for_retest else min(row.get('total', 0), row.get('recommended_questions') or sample)
    return {
        'topic_id': row['topic_id'], 'path': row['path'], 'action': action, 'reason': evidence,
        'exposure': exposure, 'correct': correct, 'sample': size, 'accuracy_pct': _percent(rate, 1) if rate is not None else None,
        'errors': errors, 'age': age, 'scheduled': scheduled, 'questions': dose,
        'incidences': incidences, 'retest_on': retest_on,
        '_priority': (weight + .002) * urgency * (.6 if scheduled else 1),
    }


def _documented_incidence(units, datasets, institution_weights, day):
    weights = defaultdict(float)
    evidence = defaultdict(list)
    sources = []
    active, _, _ = active_incidence_sources(datasets, institution_weights, day)
    keys = {topic_id: tuple(normalize_path(row['path'])) for topic_id, row in units.items()}
    for dataset, source_weight in active:
        index = dataset['_index']
        # Só linhas individualizadas. Uma contagem do pai não é distribuída
        # entre filhos como se a incidência de cada um fosse observada.
        exact = {topic_id: index[key]['value'] for topic_id, key in keys.items() if key in index}
        # Se a fonte também tem linhas filhas, o total do pai se sobrepõe a elas.
        parents = {key[:n] for key in index for n in range(1, len(key))}
        exact = {topic_id: value for topic_id, value in exact.items() if keys[topic_id] not in parents}
        total = sum(exact.values())
        if total:
            for topic_id, value in exact.items():
                weights[topic_id] += source_weight * value / total
                if value > 0:
                    evidence[topic_id].append({
                        'value': value, 'unit': dataset['unit'], 'institutions': dataset['institutions'],
                    })
        sources.append({
            'institutions': dataset['institutions'], 'observed_date': dataset['observed_date'],
            'matched': len(exact), **_metrics([units[topic_id] for topic_id in exact], exact),
        })
    return weights, sources, evidence


def exam_coverage(view, datasets, errors):
    day = view['date']
    profile = view['profile']
    units = coverage_units(view['states'])
    rows = list(units.values())
    grouped = defaultdict(list)
    for row in rows:
        grouped[row['path'][0]].append(row)
    weights, sources, evidence = _documented_incidence(units, datasets, profile.get('institution_weights', {}), day)
    sample = profile.get('parameter_values', {}).get('sufficient_sample', 20)
    target = profile.get('target_accuracy', 90) / 100
    practice = recent_practice(view.get('sessions', []), day)
    errors_by_id = {row['topic_id']: row for row in errors}
    bookings = {}
    for booking in view['agenda'].get('rows', []):
        if booking.get('remaining', 0) and booking['date'] >= day:
            topic_id = booking['topic_id']
            bookings[topic_id] = min(booking['date'], bookings.get(topic_id, booking['date']))
    for item in view.get('plan', {}).get('items', []):
        for topic_id in [item['topic_id'], *item.get('group_members', [])]:
            bookings[topic_id] = day
    actions = defaultdict(list)
    for row in rows:
        topic_id = row['topic_id']
        path = row['path']
        action = _topic_action(row, errors_by_id.get(topic_id, {}), weights[topic_id], evidence[topic_id],
                               day=day, sample=sample, target=reference(profile,path[0]), scheduled=bookings.get(topic_id),
                               transfer=practice_status(practice.get(tuple(normalize_path(path)),{}),profile,path)
                               if 'sessions' in view else None)
        if action:
            actions[action['action']].append(action)
    for group in actions.values():
        group.sort(key=lambda row: (-row['_priority'], row['path']))
    shortlist = sorted((row for group in actions.values() for row in group),
                       key=lambda row: (-row['_priority'], row['path']))

    def public(row):
        return {key: value for key, value in row.items() if key != '_priority'}

    reinforce_ids = {row['topic_id'] for row in actions.get('reinforce', [])}
    maintenance = sum(
        row.get('spacing', {}).get('coverage_reviews', 0) >= 1
        and row.get('spacing', {}).get('strong_streak', 0) >= 2
        and (row.get('theme_review_due') or day) > day
        and row['topic_id'] not in reinforce_ids
        for row in rows
    )
    return {
        **_metrics(rows, weights), 'known_incidence': sum(value > 0 for value in weights.values()),
        'areas': [{'area': area, **_metrics(group, weights)} for area, group in sorted(grouped.items())],
        'sources': sources, 'sample_reference': sample, 'target_accuracy': target * 100,
        'triage_accuracy': reference(profile) * 100,
        'counts': {kind: len(group) for kind, group in actions.items()},
        'actions': {kind: [public(row) for row in group[:18]] for kind, group in actions.items()},
        'focus': public(shortlist[0]) if shortlist else None,
        'maintenance': maintenance, 'first_contact_questions': FIRST_CONTACT_QUESTIONS,
        'history_without_cycle': sum(row.get('question_exposure', 0) > 0 and not row.get('spacing', {}).get('coverage_days') for row in rows),
    }


def _individual_reasons(row, error, incidences, *, reserved, cutoff, profile, transfer):
    sample = profile.get('parameter_values', {}).get('sufficient_sample', 20)
    target = reference(profile, row['path'][0])
    minimum = profile.get('min_block', 10)
    followup = error.get('post_error_questions', 0)
    recovered = error.get('recovered', followup >= sample and error.get('post_error_correct', 0) >= target * followup)
    reasons = []
    if error.get('active_error', (error.get('last_error') or '') >= cutoff and not recovered):
        reasons.append('Erro recente em simulado ou treino')
    if transfer['weak'] or any(row.get(flag) for flag in ('manual_adverse','registered_error','reported_difficulty')):
        reasons.append('Dificuldade individual registrada')
    if (any(item['unit'] == 'questoes' and item['value'] >= minimum for item in incidences)
            or (row.get('incidence_known') and row.get('incidence_strength', 0) >= .20)):
        reasons.append('Prioridade pela incidência')
    if reserved or row.get('pending_reviews'):
        reasons.append('Reserva ou retorno vinculado')
    return reasons


def coverage_categories(view, datasets, errors):
    """Visão de leitura. Agrupar para exibição não modifica o catálogo nem a agenda."""
    profile = view['profile']
    day = view['date']
    cutoff = (_date(day) - timedelta(days=RECENT_DAYS-1)).isoformat()
    practice = recent_practice(view.get('sessions',[]), day)
    units = coverage_units(view['states'])
    weights, _, incidences = _documented_incidence(units, datasets, profile.get('institution_weights', {}), day)
    errors_by_id = {row['topic_id']: row for row in errors}
    reservations = {}
    for row in view['agenda'].get('rows', []):
        if row.get('remaining', 0) <= 0:
            continue
        topic_id, scheduled = row['topic_id'], row['date']
        reservations[topic_id] = min(reservations.get(topic_id, scheduled), scheduled)
    current_groups = {topic_id: row['path'] for row in view['planning_states']
                      for topic_id in row.get('group_members') or []}

    specialties = defaultdict(list)
    for row in units.values():
        specialties[tuple(row['path'][:2])].append(row)
    buckets = defaultdict(list)
    for specialty, members in specialties.items():
        for row in members:
            path = tuple(row['path'][:3]) if len(members) > 40 else specialty
            buckets[path].append(row)

    categories = []
    for path, members in buckets.items():
        topics = []
        for row in members:
            topic_id = row['topic_id']
            evidence = incidences.get(topic_id, [])
            reserved = reservations.get(topic_id)
            transfer = practice_status(practice.get(tuple(normalize_path(row['path'])),{}), profile, row['path'])
            reasons = _individual_reasons(row, errors_by_id.get(topic_id, {}), evidence,
                                          reserved=reserved, cutoff=cutoff, profile=profile, transfer=transfer)
            performance = row.get('performance') or {}
            measured = row.get('performance_source') in {'novas', 'mistas'} and performance.get('exact_n', 0) > 0
            topics.append({
                'topic_id': topic_id, 'path': row['path'], 'exposure': row.get('question_exposure', 0),
                'bank': row.get('total', 0), 'contact_status': _contact_status(row),
                'reasons': reasons, 'group': current_groups.get(topic_id),
                'reserved': reserved, 'last_contact': row.get('last_contact'), 'incidences': evidence,
                'sample': [performance['exact_correct'], performance['exact_n']] if measured else None,
            })
        topics.sort(key=lambda row: (not row['reasons'], row['contact_status'] == 'complete',
                                     -weights.get(row['topic_id'], 0), row['path']))
        focus_weight = sum(weights.get(row['topic_id'], 0) *
                           (int(row['contact_status'] in {'unseen', 'partial'}) + .2 * bool(row['reasons']))
                           for row in topics)
        categories.append({
            'path': list(path), **_metrics(members, weights),
            'individual': sum(bool(row['reasons']) for row in topics),
            'topics': topics, '_focus_weight': focus_weight,
        })
    categories.sort(key=lambda row: (-row['_focus_weight'], -row['incident_remaining'], -row['individual'], row['path']))
    for row in categories:
        del row['_focus_weight']
    return {
        'categories': categories, 'total': len(units),
        'practiced': sum(row['practiced'] for row in categories),
        'individual': sum(row['individual'] for row in categories),
    }


def specialty_forecast(view, forecast):
    """Exposição individual registrada e vagas previstas são evidências distintas."""
    buckets=defaultdict(list)
    for row in coverage_units(view['states']).values():
        buckets[tuple(row['path'][:2])].append(row)
    result=[]
    for path, rows in buckets.items():
        gaps=[row for row in rows if row.get('question_exposure',0)<FIRST_CONTACT_QUESTIONS]
        if not gaps: continue
        contacts=[forecast['contacts'][row['topic_id']] for row in gaps
                  if row['topic_id'] in forecast['contacts'] and forecast['contacts'][row['topic_id']]['date']<=forecast['end']]
        grouped=sum(bool(contact.get('group_topic_id')) for contact in contacts)
        result.append({'path':list(path),'total':len(rows),
                       'unpracticed':sum(not row.get('question_exposure',0) for row in gaps),
                       'limited':sum(bool(row.get('question_exposure',0)) for row in gaps),
                       'planned_individual':len(contacts)-grouped,'planned_group':grouped,
                       'unplanned':len(gaps)-len(contacts),
                       'first_gap_date':min((contact['date'] for contact in contacts),default=None)})
    return sorted(result,key=lambda row:(-row['unplanned'], row['first_gap_date'] or '9999',
                                         -row['unpracticed'], row['path']))


def forecast_coverage(view, forecast, datasets):
    units = coverage_units(view['states'])
    missing = {topic_id for topic_id, row in units.items() if _contact_status(row) != 'complete'}
    contacts = forecast['contacts']
    start, end = _date(view['date']), _date(forecast['end'])
    days = (end - start).days + 1
    if forecast.get('finished') or days < 1:
        return []
    weights, _, _ = _documented_incidence(units, datasets, view['profile'].get('institution_weights', {}), view['date'])
    incident_gaps = {topic_id for topic_id in missing if weights.get(topic_id, 0) > 0}
    rows = []
    for duration in sorted({min(n, days) for n in (30, 60, 90)}):
        until = (start + timedelta(days=duration - 1)).isoformat()
        planned = {topic_id for topic_id in units.keys() & contacts.keys() if contacts[topic_id]['date'] <= until}
        new = planned & missing
        together = sum(bool(contacts[topic_id].get('group_topic_id')) for topic_id in new)
        projected_complete = sum(
            (contacts[tid].get('questions') or 0) + units[tid].get('question_exposure', 0) >= FIRST_CONTACT_QUESTIONS
            for tid in new)
        rows.append({
            'days': duration, 'until': until, 'scope': len(planned), 'new_direct': len(new) - together,
            'new_grouped': together,
            'incident_without_slot': len(incident_gaps - new),
            'potential_pct': _percent(len(units) - len(missing - new), len(units)),
            'projected_complete_pct': _percent(len(units) - len(missing) + projected_complete, len(units)),
        })
    return rows
