from dataclasses import replace

from osler.study_models import AdaptiveProfile
from osler.study_allocation import new_topic_order, practice_minimum
from osler.specialty_coverage import specialty_intake_order, apply_group_floor, specialty_diagnostic_order, small_bank_specialty_groups
from osler.coverage_retention import coverage_fragment_frontier


def profile(**kwargs):
    return replace(AdaptiveProfile(review_strategy='coverage_v3', workload_mode='adaptive',
                                   min_block=6, specialty_coverage_start='2026-12-14'), **kwargs).validate()


def topic(index, specialty, incidence, exposure=0, last=None, bank=30):
    return {'topic_id':str(index), 'path':['Clinica', specialty, f'Tema {index}'],
            'total':bank, 'theme_incidence':incidence, 'question_exposure':exposure,
            'last_contact':last, 'status':'sem_registro', 'is_new_for_day':True}


def test_rotation_favors_underpracticed_specialties_only_when_both_counts_tie():
    candidates=[topic(i,'Frequente',100-i) for i in range(15)]
    overlooked=topic(30,'Psiquiatria',100)
    lower_institutions=topic(31,'Ortopedia',1,bank=200)
    lower_general=topic(32,'Dermatologia',100,bank=10)
    candidates.extend((overlooked,lower_institutions,lower_general))
    states=candidates+[topic(40,'Frequente',0,40,'2026-12-13')]
    normal=sorted(candidates,key=new_topic_order)
    assert specialty_intake_order(candidates,states,profile(),'2026-12-13')==normal
    active=specialty_intake_order(candidates,states,profile(),'2026-12-14')
    assert active[0]==overlooked
    assert active[1:3]==[candidates[0],lower_general]
    assert active[-1]==lower_institutions
    assert sorted(t['topic_id'] for t in active)==sorted(t['topic_id'] for t in candidates)
    assert specialty_intake_order(candidates,states,profile(specialty_coverage_start=None),'2026-12-14')==normal


def test_new_intake_uses_the_numeric_general_count_from_the_planner():
    first=topic(1,'Ortopedia',15,bank=200)
    first['planner_snapshot']={'available_questions':20}
    second=topic(2,'Frequente',15,bank=50)
    second['planner_snapshot']={'available_questions':50}
    third=topic(3,'Psiquiatria',16,bank=8)
    rows=[first,second,third]
    assert specialty_intake_order(rows,rows,profile(),'2026-12-14')==[third,second,first]


def test_rotation_does_not_falsely_treat_forecast_as_practice():
    a=topic(1,'Ortopedia',1); b=topic(2,'Psiquiatria',1)
    previous={**topic(3,'Ortopedia',5), 'awaiting_result':True, 'last_contact':'2026-12-14'}
    order=specialty_intake_order([a,b],[a,b,previous],profile(),'2026-12-19')
    assert order[0]==b
    assert previous['question_exposure']==0


def test_diagnostic_rotation_preserves_urgent_review_and_explores_small_samples():
    a=topic(1,'Frequente',50,5,'2026-12-13')
    b=topic(2,'Psiquiatria',2,2,'2026-09-01')
    critical={**topic(3,'Frequente',100,5,'2026-12-13'),'registered_error':True}
    recent_contact=topic(4,'Frequente',10,10,'2026-12-12')
    states=[a,b,recent_contact]
    assert specialty_diagnostic_order([a,b],states,profile(),'2026-12-14')[0]==b
    assert specialty_diagnostic_order([critical,a,b],[critical,*states],profile(),'2026-12-14')[0]==critical
    assert specialty_diagnostic_order([a,b],states,profile(),'2026-12-15')==[a,b]


def test_new_fragment_has_at_most_four_members_and_keeps_remaining_topics():
    topics=[{**topic(i,'Ortopedia',0), 'path':['Clinica','Ortopedia','Pediatrica',f'Tema {i}'],
             'is_leaf':True,'report_date':None} for i in range(8)]
    states=[{**t,'incidence_known':True,'incidence_strength':.01} for t in topics]
    frontier=coverage_fragment_frontier(topics,states,6,max_members=4)
    group=next(t for t in frontier if t.get('fragment_group'))
    assert len(group['group_members'])==4
    assert len(frontier)==5


def test_group_dose_has_per_member_floor_and_preserves_availability():
    members=[topic(i,'Ortopedia',0,bank=bank) for i,bank in enumerate([30,20,3,2])]
    group={**topic(10,'Ortopedia',0,bank=55), 'group_members':[t['topic_id'] for t in members],
           'recommended_questions':8,'theme_recommended_questions':8}
    apply_group_floor([group],members,profile(),'2026-12-13')
    assert group['recommended_questions']==8
    apply_group_floor([group],members,profile(),'2026-12-14')
    assert group['recommended_questions']>=13
    assert practice_minimum(group,6)==13
    assert [r['questions'] for r in group['group_screening']]==[4,4,3,2]


def test_small_bank_fallback_preserves_booked_themes():
    tiny=[{**topic(i,'Ortopedia',0,bank=3),'is_leaf':True} for i in range(4)]
    frontier=small_bank_specialty_groups(tiny,6,blocked={'3'})
    group=next(t for t in frontier if t.get('fragment_group'))
    assert set(group['group_members'])=={'0','1','2'}
    assert any(t['topic_id']=='3' for t in frontier)
