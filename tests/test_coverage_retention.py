from dataclasses import replace

from osler.study_models import AdaptiveProfile
from osler.topic_spacing import spacing_state


def block(day, n, correct, mode='novas', **extra):
    return {'kind':'bloco', 'day':day, 'questions':n, 'correct':correct, 'percent':None, 'mode':mode, **extra}


def profile(**kwargs):
    return replace(AdaptiveProfile(review_strategy='coverage_v3', return_mode='theme', min_block=6), **kwargs)


def test_policy_keeps_weak_contacts_urgent_and_extends_good_retrieval():
    p=profile().validate()
    weak=spacing_state([block('2026-12-01',20,10)],p,'2026-12-01',.8)
    strong=spacing_state([block('2026-12-01',20,18)],p,'2026-12-01',.8)
    assert 3<=weak['interval']<=7
    assert 14<=strong['interval']<=28
    assert strong['coverage_reviews']==0
    assert strong['strong_streak']==1


def test_repeated_and_tiny_blocks_do_not_promote_formal_cycles():
    p=profile()
    history=[block('2026-11-01',20,18),block('2026-11-22',20,18)]
    steady=spacing_state(history,p,'2026-11-22',.5)
    assert 30<=steady['interval']<=60 and steady['coverage_reviews']==1
    with_repeats=spacing_state(history+[block('2026-11-24',15,14,'repetidas'),block('2026-11-25',5,5)],p,'2026-11-25',.5)
    assert with_repeats['next_due']==steady['next_due']
    assert with_repeats['coverage_reviews']==1
    weak=spacing_state(history+[block('2026-11-28',10,4)],p,'2026-11-28',.5)
    assert weak['interval']<=7 and weak['strong_streak']==0


def test_formal_revision_requires_spaced_measured_practice():
    p=profile()
    history=[block('2026-11-01',20,18),block('2026-11-02',20,18),
             block('2026-11-22',20,18,'repetidas'),block('2026-11-23',20,18,review_of='lot')]
    result=spacing_state(history,p,'2026-11-23',.5)
    assert result['coverage_reviews']==0
    assert result['interval']<=28
    assert result['last_evidence_day']=='2026-11-01'


def test_weekly_envelope_keeps_protected_days_and_counts_exams_only_once():
    from osler.weekly_routine import weekly_routine
    p=profile(max_questions=120,weekly_questions=425)
    agenda={'overrides': {'2026-12-13':{'mode':'mock_reserved'},'2026-12-09':{'area_reserved':20},
                          '2026-12-10':{'recovery_limit':80,'recovery_reserved':30}},'rows':[]}
    settings={'2026-12-12':{'kind':'descanso','questions':120,'extra_topics':[]}}
    report=weekly_routine(p,'2026-12-07',settings,agenda,[],[],horizon=7)
    rows={r['day']:r for r in report['current']['days']}
    assert rows['2026-12-13']['planned']==100
    assert rows['2026-12-12']['planned']==0
    assert rows['2026-12-09']['planned']>=20
    assert rows['2026-12-10']['planned']<=50
    assert sum(r['planned'] for r in rows.values())==425
    assert '2026-12-13' not in report['limits'] and '2026-12-12' not in report['limits']


def test_partial_grouping_preserves_incident_weak_and_booked_siblings():
    from osler.coverage_retention import coverage_fragment_frontier
    paths=[['Clínica Médica','Cardiologia','Arritmias',n] for n in ('A','B','Alta incidência','Erros','Reservado')]
    topics=[{'topic_id':str(i),'path':path,'is_leaf':True,'total':20,'report_date':None} for i,path in enumerate(paths)]
    states=[{'topic_id':str(i),'incidence_known':True,'incidence_strength':.05,'importance':.001} for i in range(5)]
    states[2]['incidence_strength']=.8;states[3]['low_objective_accuracy']=True
    result=coverage_fragment_frontier(topics,states,6,blocked={'4'})
    group=next(t for t in result if t.get('fragment_group'))
    assert set(group['group_members'])=={'0','1'}
    assert {t['topic_id'] for t in result if not t.get('fragment_group')}=={'2','3','4'}
