from osler.exam_coverage import exam_coverage, forecast_coverage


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
        'incident_without_slot': 0, 'potential_pct': 66.7,
    }]
    assert exam_coverage(view, [dataset], [])['practiced'] == 1
    rows[1]['question_exposure'] = 8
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
