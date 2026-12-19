from osler.attention_priority import rank_attention
from osler.study_attention import attention_overview
from test_study_attention import DAY, PATH, dataset, state


def theme(name, **fields):
    return state(name, path=PATH[:-1] + [name], recorded_attempts=20, **fields)


def practice(topic, day, questions, correct, *, mode='novas', session_id='study'):
    return {'session_id': session_id, 'entry': {'path': topic['path'], 'day': day,
            'kind': 'bloco', 'mode': mode, 'questions': questions, 'correct': correct}}


def exam(topic, key='prova', version=1):
    return {'exam_key': key, 'version': version,
            'exam': {'day': '2026-10-22', 'questions': 100, 'correct': 50,
                     'topics': [{'path': topic['path'], 'questions': 5, 'correct': 1}]}}


def rank(evidence, sessions=(), results=(), records=()):
    topics = [topic for topic, _ in evidence]
    rows = [{'path': topic['path'], 'value': count} for topic, count in evidence if count is not None]
    view = {'states': topics, 'sessions': sessions, 'profile': {'institution_weights': {'USP': 1}}}
    attention = attention_overview(view, [dataset(rows=rows)], DAY)
    return rank_attention(attention['rows'], view, DAY, results, records)


def test_priority_combines_incidence_and_recurrent_recent_errors():
    high, rare, stable, small = [theme(n) for n in ('Frequente', 'Raro', 'Com bom resultado', 'Amostra de uma')]
    sessions = [practice(t, d, 10, 3) for t in (high, rare) for d in ('2026-10-12', '2026-10-26')]
    sessions.extend([practice(stable, DAY, 20, 20), practice(small, DAY, 1, 0)])
    rows = rank([(high, 30), (rare, 5), (stable, 29), (small, 30)], sessions)
    assert [r['topic_id'] for r in rows[:2]] == ['Frequente', 'Raro']
    assert 'Dificuldade em 2 dias recentes' in rows[0]['priority_reasons']
    assert all(r['study_rank'] is None for r in rows[2:])


def test_exam_annotation_replaces_details_and_converted_results_are_not_counted_twice():
    topic = theme('Cardiologia')
    note = {'kind': 'mock.errors', 'exam_key': 'prova', 'exam_version': 2,
            'errors': [{'path': topic['path'], 'errors': None}]}
    rows = rank([(topic, 12)],
                [practice(topic, DAY, 20, 0, session_id='mock-convertido'),
                 practice(topic, DAY, 20, 0, mode='repetidas')],
                [exam(topic), exam(topic, version=2)], [note])
    assert rows[0]['priority_reasons'] == ['Erro em 1 treino ou simulado']
    assert rows[0]['study_rank'] == 1


def test_documented_coverage_gap_is_ranked_and_new_good_result_reduces_old_error_weight():
    gap = theme('Sem prática', question_exposure=0)
    topic = theme('Em recuperação')
    evidence = [(gap, 20), (topic, 20)]
    results = [exam(topic, 'a'), exam(topic, 'b')]
    before = rank(evidence, results=results)
    assert before[0]['topic_id'] == topic['topic_id']
    after = rank(evidence, [practice(topic, DAY, 30, 29)], results)
    assert after[0]['topic_id'] == gap['topic_id']
    assert after[1]['priority_score'] < before[0]['priority_score']
