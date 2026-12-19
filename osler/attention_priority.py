"""Ordem de estudo por incidência específica e dificuldade documentada."""
from collections import defaultdict
from datetime import timedelta

from .exam_error_evidence import exam_errors
from .mentor_evidence import RECENT_DAYS, practice_status, recent_practice, reference
from .models import normalize_path
from .planning import _date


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


def rank_attention(rows, view, day, results=(), records=()):
    """Um índice relativo para ordenar oportunidades de estudo."""
    current = _date(day)
    start = (current - timedelta(days=RECENT_DAYS - 1)).isoformat()
    profile = view.get('profile', {})
    incidence = _specific_incidence(rows, view.get('incidence', {}).get('contexts') or [])
    practice = recent_practice(view.get('sessions', []), day)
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
        followup = practice_status(blocks, profile, row['path'], after=max(d for d, _ in exams)) if exams else None
        recovered = bool(followup and followup['recovered'])
        known_incidence = incidence.get(topic)
        attempted = sum(n for n, _ in blocks.values())
        correct = sum(k for _, k in blocks.values())
        transfer = row['transfer']
        weak_days = transfer['weak_days']
        target = reference(profile, row['path'][0])
        deficit = max(0, (target * transfer['n'] - transfer['correct']) / (transfer['n'] + REFERENCE_QUESTIONS))
        practice_signal = (.15 + deficit) * (1 + min(weak_days, 3) / 4) if transfer['weak'] else 0
        if recovered:
            exams = []
        exam_signal = min(.75, sum(recency(d) * (.09 if n is None else .12 + .025 * min(n, 5)) for d, n in exams))
        improved=bool(followup and followup['improved'])
        if improved and not recovered and (current-_date(followup['day'])).days<7:
            exam_signal *= .4
        gap = .25 if row['incident_unpracticed'] else .12 if row['high_incidence_low_practice'] else 0
        difficulty = practice_signal + exam_signal + (.18 if row['marked_difficulty'] else 0)
        # Dados sem incidência individual recebem peso baixo e só aparecem
        # quando existe um sinal de dificuldade observado.
        incidence_weight = .10 if known_incidence is None else .04 + .96 * known_incidence
        score = incidence_weight * max(difficulty, gap)
        reasons = []
        if transfer['weak']:
            reasons.append('Dificuldade em questões recentes' if weak_days < 2 else f'Dificuldade em {weak_days} dias recentes')
        if exams:
            reasons.append('Erro em 1 treino ou simulado' if len(exams) == 1 else f'Erros em {len(exams)} treinos ou simulados')
        if improved and not recovered:
            reasons.append('Melhorou no reforço; falta revisão espaçada')
        if gap:
            reasons.append('Pouca prática registrada' if not row['never_practiced'] else 'Tema incidente ainda sem prática')
        if row['marked_difficulty']:
            reasons.append('Dificuldade indicada por você')
        if known_incidence is None and score:
            reasons.append('Incidência individual indisponível')
        ranked.append({
            **row, 'attention': row['attention'] or score > 0,
            'priority_score': score, 'priority_reasons': reasons,
            'recent_attempts': attempted, 'recent_correct': correct,
            'followup': followup if recovered else None,
            'study_rank': None,
        })
    ranked.sort(key=lambda row: (-row['priority_score'], row['_order']))
    for position, row in enumerate(ranked, 1):
        if row['priority_score'] > 0:
            row['study_rank'] = position
    return ranked
