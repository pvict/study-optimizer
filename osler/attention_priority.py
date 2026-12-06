"""Ordem de estudo por incidência específica e dificuldade documentada."""
from collections import defaultdict
from datetime import timedelta

from .exam_error_evidence import exam_errors
from .models import normalize_path
from .planning import _date


RECENT_DAYS = 56
HALF_LIFE_DAYS = 28
REFERENCE_QUESTIONS = 10
FOCUS_LIMIT = 5


def _specific_incidence(rows, contexts):
    totals = defaultdict(float)
    for row in rows:
        for incidence in row['incidences']:
            if incidence['exact']:
                totals[incidence['dataset_id']] += incidence['value']
    weights = {source['dataset_id']: source.get('weight', 0) for source in contexts}
    incidence_by_topic = {}
    for row in rows:
        specific = [value for value in row['incidences'] if value['exact']]
        if specific:
            incidence_by_topic[row['topic_id']] = sum(
                weights.get(value['dataset_id'], 0 if weights else 1)
                * value['value'] / totals[value['dataset_id']]
                for value in specific if totals[value['dataset_id']]
            )
    peak = max(incidence_by_topic.values(), default=0) or 1
    return {topic: incidence / peak for topic, incidence in incidence_by_topic.items()}


def _recent_practice(sessions, start, day):
    by_topic = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for session in sessions:
        entry = session['entry']
        if (
            not start <= entry['day'] <= day or entry['kind'] != 'bloco'
            or entry.get('mode') not in {'novas', 'mistas'}
            or entry.get('correct') is None or entry.get('review_of')
            or session.get('session_id', '').startswith('mock-')
        ):
            continue
        record = by_topic[tuple(normalize_path(entry['path']))][entry['day']]
        record[0] += entry['questions']
        record[1] += entry['correct']
    return by_topic


def rank_attention(rows, view, day, results=(), records=()):
    """Um índice relativo para ordenar oportunidades de estudo."""
    current = _date(day)
    start = (current - timedelta(days=RECENT_DAYS - 1)).isoformat()
    target = view.get('profile', {}).get('target_accuracy', 90) / 100
    incidence = _specific_incidence(rows, view.get('incidence', {}).get('contexts') or [])
    practice = _recent_practice(view.get('sessions', []), start, day)
    exam_hits = defaultdict(list)
    for exam, errors in exam_errors(results, records, day):
        if exam['day'] >= start:
            for path, count in errors.items():
                if count is None or count > 0:
                    exam_hits[path].append((exam['day'], count))

    def recency(value):
        return 2 ** (-(current - _date(value)).days / HALF_LIFE_DAYS)

    ranked = []
    for row in rows:
        topic = row['topic_id']
        path = tuple(normalize_path(row['path']))
        blocks = practice.get(path, {})
        exams = exam_hits.get(path, [])
        known_incidence = incidence.get(topic)
        attempted = sum(n for n, _ in blocks.values())
        correct = sum(k for _, k in blocks.values())
        weak_days = sum(n >= 5 and n - k >= 2 and k / n < target for n, k in blocks.values())
        weighted_n = sum(n * recency(d) for d, (n, _) in blocks.items())
        weighted_correct = sum(k * recency(d) for d, (_, k) in blocks.items())
        deficit = max(0, (target * weighted_n - weighted_correct) / (weighted_n + REFERENCE_QUESTIONS))
        practice_signal = deficit * (1 + min(weak_days, 4) / 4)
        exam_signal = min(.75, sum(recency(d) * (.09 if n is None else .12 + .025 * min(n, 5)) for d, n in exams))
        if exams:
            last_exam = max(d for d, _ in exams)
            after_n = sum(n for d, (n, _) in blocks.items() if d > last_exam)
            after_correct = sum(k for d, (_, k) in blocks.items() if d > last_exam)
            if after_n and after_correct / after_n >= target:
                exam_signal *= 1 - .85 * after_n / (after_n + REFERENCE_QUESTIONS)
        gap = .25 if row['incident_unpracticed'] else .12 if row['high_incidence_low_practice'] else 0
        difficulty = practice_signal + exam_signal
        # Dados sem incidência individual recebem peso baixo e só aparecem
        # quando existe um sinal de dificuldade observado.
        incidence_weight = .10 if known_incidence is None else .04 + .96 * known_incidence
        score = incidence_weight * max(difficulty, gap)
        reasons = []
        if difficulty and attempted:
            reasons.append(f'{correct}/{attempted} acertos em questões novas ou mistas')
        if weak_days >= 2:
            reasons.append(f'{weak_days} dias abaixo da meta')
        if exams:
            reasons.append('Erro em 1 treino ou simulado' if len(exams) == 1 else f'Erros em {len(exams)} treinos ou simulados')
        if gap:
            reasons.append('Sem questões registradas' if row['never_practiced'] else 'Pouca prática registrada')
        if known_incidence is None and score:
            reasons.append('Incidência individual indisponível')
        ranked.append({
            **row, 'attention': row['attention'] or score > 0,
            'priority_score': score, 'priority_reasons': reasons,
            'study_rank': None,
        })
    ranked.sort(key=lambda row: (-row['priority_score'], row['_order']))
    for position, row in enumerate(ranked, 1):
        if row['priority_score'] > 0:
            row['study_rank'] = position
    return ranked
