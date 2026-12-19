from osler.exam_coverage import coverage_categories, exam_coverage, forecast_coverage, specialty_forecast


def test_coverage_never_credits_a_group_or_inherits_parent_incidence():
    base = ['Clínica Médica', 'Cardiologia']
    rows = [
        {'topic_id': 'known', 'path': base + ['A'], 'question_exposure': 20, 'total': 30},
        {'topic_id': 'gap', 'path': base + ['B'], 'question_exposure': 0, 'total': 40},
        {'topic_id': 'unknown', 'path': base + ['Mais', 'C'], 'question_exposure': 0, 'total': 40},
        {'topic_id': 'group', 'path': base + ['Lista conjunta'], 'question_exposure': 50,
         'group_members': ['gap', 'unknown']},
    ]
    dataset = {
        'id': 1, 'observed_date': '2026-12-01', 'institutions': ['Banca A', 'Banca B'], 'unit': 'questoes',
        'rows': [
            {'path': base, 'value': 100},
            {'path': base + ['A'], 'value': 30},
            {'path': base + ['B'], 'value': 10},
        ],
    }
    view = {'states': rows, 'date': '2026-12-07', 'agenda': {}, 'profile': {}}
    report = exam_coverage(view, [dataset], [])
    assert report['total'] == 3
    assert report['practiced'] == 1
    assert report['incidence_pct'] == 75
    assert report['incident_remaining'] == 1
    assert report['counts']['start'] == 1
    assert report['sources'][0]['institutions'] == ['Banca A', 'Banca B']
    future = {
        'end': '2027-01-05', 'contacts': {
            'gap': {'date': '2026-12-08', 'group_topic_id': 'group'},
        },
    }
    assert forecast_coverage(view, future, [dataset]) == [{
        'days': 30, 'until': '2027-01-05', 'scope': 1, 'new_direct': 0, 'new_grouped': 1,
        'incident_without_slot': 0, 'potential_pct': 66.7, 'projected_complete_pct': 33.3,
    }]
    assert exam_coverage(view, [dataset], [])['practiced'] == 1
    rows[1]['question_exposure'] = 8
    assert exam_coverage(view, [dataset], [])['incident_remaining'] == 1
    assert exam_coverage(view, [dataset], [])['partial'] == 1
    rows[1]['question_exposure'] = 10
    assert exam_coverage(view, [dataset], [])['incident_remaining'] == 0


def test_repeated_results_leave_an_evidence_gap_and_recovery_changes_next_action():
    topic = {'topic_id': 'weak', 'path': ['Pediatria', 'A'], 'total': 50, 'question_exposure': 40,
             'performance_source': 'repetidas', 'performance': {'observed': 1, 'exact_n': 40, 'exact_correct': 40}}
    exam = {'topic_id': 'weak', 'area_results': 2, 'post_error_questions': 0}
    view = {'states': [topic], 'date': '2026-12-07', 'agenda': {}, 'profile': {}}
    gap = exam_coverage(view, [], [exam])['focus']
    assert gap['action'] == 'reinforce' and gap['sample'] == 0
    exam.update(post_error_questions=20, post_error_correct=19)
    topic.update(performance_source='novas', performance={'observed': .95, 'exact_n': 20, 'exact_correct': 19})
    assert exam_coverage(view, [], [exam])['focus'] is None


def test_specialty_forecast_never_treats_planned_group_as_recorded_exposure():
    base=['Clinica','Psiquiatria']
    states=[{'topic_id':key,'path':base+[key],'question_exposure':exposure}
            for key,exposure in [('a',0),('b',5),('c',12),('d',0)]]
    view={'states':states,'date':'2026-12-09','profile':{'specialty_coverage_start':'2026-12-14'}}
    forecast={'end':'2027-03-08','contacts':{'a':{'date':'2026-12-22','group_topic_id':'x'},
                                            'b':{'date':'2026-12-24'}}}
    row,=specialty_forecast(view,forecast)
    assert row['unpracticed']==2 and row['limited']==1
    assert row['planned_individual']==1 and row['planned_group']==1 and row['unplanned']==1
    assert row['first_gap_date']=='2026-12-22'


def test_broad_categories_keep_atomic_topics_and_show_individual_reasons():
    base = ['Pediatria', 'Neonatologia', 'Infecções Congênitas']
    toxoplasmosis = {'topic_id': 'toxo', 'path': base + ['Toxoplasmose'], 'question_exposure': 10, 'total': 46}
    rubella = {'topic_id': 'rubella', 'path': base + ['Rubéola'], 'question_exposure': 0, 'total': 5}
    group = {'topic_id': 'group', 'path': base + ['Revisão conjunta'], 'question_exposure': 12,
             'group_members': ['rubella']}
    view = {
        'date': '2026-12-07', 'profile': {}, 'states': [toxoplasmosis, rubella, group],
        'planning_states': [toxoplasmosis, group],
        'agenda': {'rows': [{'topic_id': 'toxo', 'date': '2026-12-11', 'remaining': 8}]},
    }
    errors = [{'topic_id': 'toxo', 'last_error': '2026-12-02', 'post_error_questions': 0}]
    report = coverage_categories(view, [], errors)
    assert (report['total'], report['practiced'], report['individual']) == (2, 1, 1)
    category, = report['categories']
    assert category['path'] == base[:2]
    priority, grouped = category['topics']
    assert priority['reasons'] == ['Erro recente em simulado ou treino', 'Reserva ou retorno vinculado']
    assert priority['reserved'] == '2026-12-11'
    assert grouped['exposure'] == 0 and grouped['group'] == group['path']
    assert grouped['reasons'] == []


def test_large_specialties_split_by_subject_without_duplicating_topics():
    rows = [{'topic_id': str(i), 'path': ['Área', 'Especialidade', str(i // 20), str(i)], 'total': 5}
            for i in range(41)]
    view = {'date': '2026-12-07', 'profile': {}, 'states': rows, 'planning_states': rows, 'agenda': {}}
    report = coverage_categories(view, [], [])
    assert len(report['categories']) == 3
    assert {row['topic_id'] for category in report['categories'] for row in category['topics']} == {str(i) for i in range(41)}
