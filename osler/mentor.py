"""Mentoria descritiva, sem modificar agenda, doses ou probabilidade de aprovação."""
from collections import defaultdict
from datetime import timedelta

from .goal_risk import measure, evidence_label
from .models import normalize_path
from .planning import _date


def _active_mocks(results, as_of):
    latest = {r['exam_key']: r for r in results}
    return [r['exam'] for r in latest.values() if r.get('action', 'save') == 'save'
            and r['exam']['day'] <= as_of]


def weekly_window(as_of, sessions, results, cards=(), offset=0):
    day = _date(as_of)
    end = (day - timedelta(days=1 + offset)).isoformat()
    start = (day - timedelta(days=7 + offset)).isoformat()
    inside = lambda r: start <= r['day'] <= end
    blocks = [s['entry'] for s in sessions if inside(s['entry']) and
              s['entry']['kind'] == 'bloco' and not s['session_id'].startswith('mock-')]
    full, area = [], []
    for exam in _active_mocks(results, end):
        if inside(exam):
            (area if exam.get('practice_id') else full).append(exam)
    new = [s for s in blocks if s['mode'] == 'novas']
    exact = [s for s in new if s.get('correct') is not None]
    topic_n = sum(s['questions'] for s in blocks)
    mock_n, area_n = (sum(e['questions'] for e in group) for group in (full, area))
    return {'start': start, 'end': end, 'topic_questions': topic_n,
            'new_questions': sum(s['questions'] for s in new),
            'new_exact': measure(sum(s['correct'] for s in exact), sum(s['questions'] for s in exact)),
            'mock_questions': mock_n, 'area_questions': area_n, 'total_questions': topic_n + mock_n + area_n,
            'full_count': len(full), 'area_count': len(area), 'blocks': len(blocks),
            'study_days': len({s['day'] for s in blocks + full + area}),
            'timed_blocks': sum(s.get('minutes') is not None for s in blocks),
            'block_minutes': sum(s.get('minutes') or 0 for s in blocks),
            'card_responses': sum(r['covered'] + r['repeats'] for r in cards if inside(r) and not r.get('voided'))}


def _exam_row(exam):
    return {**measure(exam['correct'], exam['questions']), **{k: exam.get(k) for k in
            ('name', 'day', 'institution', 'target_id', 'conditions', 'unseen_questions', 'score', 'max_score')}}


def area_training_summary(as_of, results):
    """Treinos recentes são diagnóstico auxiliar, nunca prova completa."""
    start=(_date(as_of)-timedelta(days=27)).isoformat()
    areas=defaultdict(lambda: [0,0,0])
    for exam in _active_mocks(results,as_of):
        if not exam.get('practice_id') or exam['day']<start:
            continue
        for area in exam.get('areas',[]):
            row=areas[area['area']]
            row[0]+=area['correct']; row[1]+=area['questions']; row[2]+=1
    return sorted([{'area':area,**measure(correct,n),'trainings':count}
                   for area,(correct,n,count) in areas.items() if n],
                  key=lambda r:(r['accuracy_pct'],-r['n'],r['area']))


def _institution(name):
    key=normalize_path([name or ''])[0]
    return 'hmmg' if key in {'hmmg','mario gatti','hospital municipal mario gatti'} else key


def exam_readiness(as_of, results, targets, goal):
    full = sorted((e for e in _active_mocks(results, as_of) if not e.get('practice_id')),
                  key=lambda e: e['day'], reverse=True)
    # Keep the same three full exams as the priority panel; no pooling for a cutoff.
    recent = full[:3]
    full_measure = measure(sum(e['correct'] for e in recent), sum(e['questions'] for e in recent))
    output = []
    for row in targets:
        t = row['target']
        cutoff = 100 * t['cutoff_score'] / t['max_score']
        bank = _institution(t['institution'])
        matched = [e for e in full if e.get('target_id') == row['target_id'] or
                   _institution(e.get('institution')) == bank]
        comparable = [e for e in matched if t.get('score_basis') == 'percentual_objetivo'
                      and _institution(e.get('institution')) == bank
                      and e.get('target_id') == row['target_id'] and e.get('conditions') == 'realista'
                      and e.get('unseen_questions') and (e.get('score') is None or
                      (e.get('max_score') and abs(e['score']/e['max_score'] - e['correct']/e['questions']) < 1e-9))]
        latest, best_evidence = (matched[0] if matched else None), (comparable[0] if comparable else None)
        output.append({'institution': t['institution'], 'exam_date': t['exam_date'], 'cutoff': cutoff,
                       'source': t['cutoff_source'], 'cutoff_confidence': t.get('cutoff_confidence'),
                       'cutoff_year': t.get('exam_year'), 'score_basis': t.get('score_basis'),
                       'latest': _exam_row(latest) if latest else None,
                       'comparable': _exam_row(best_evidence) if best_evidence else None,
                       'gap_pp': 100*best_evidence['correct']/best_evidence['questions']-cutoff if best_evidence else None,
                       'label': evidence_label(best_evidence['correct'], best_evidence['questions'], cutoff)
                       if best_evidence else 'Sem prova comparável'})
    return {'full': full_measure, 'full_count': len(recent), 'exams': [_exam_row(e) for e in full],
            'goal': goal, 'targets': output, 'admission_probability': None}


def checkin_payload(as_of, questions, cards, theory, *, previous_id=None):
    values = (questions, cards, theory)
    if any(type(v) is not int or v < 0 for v in values) or sum(values) > 7*24*60:
        raise ValueError('Informe minutos inteiros, não negativos, dentro de uma semana.')
    end = (_date(as_of)-timedelta(days=1)).isoformat()
    return {'kind': 'mentor.checkin', 'created_day': as_of, 'end': end, 'previous_id':previous_id,
            'questions_minutes': questions, 'cards_minutes': cards, 'theory_minutes': theory}


def checkin_history(records, as_of):
    periods={r['end']:r for r in records if r.get('kind')=='mentor.checkin' and r['created_day']<=as_of}
    output=[]
    for end,record in sorted(periods.items(),reverse=True):
        total=sum(record[k] for k in ('questions_minutes','cards_minutes','theory_minutes'))
        output.append({**record,'total_minutes':total,
                       'question_share':record['questions_minutes']/total if total else None,
                       'stale':(_date(as_of)-_date(end)).days>7})
    return output


def latest_checkin(records, as_of):
    return next(iter(checkin_history(records,as_of)),None)


def study_recommendations(correction, areas, coverage, checkin, week, today, *, previous=None):
    actions = []
    def add(id, title, detail, route):
        actions.append({'id':id,'title':title,'detail':detail,'route':route})
    if correction.get('unplanned_corrections'):
        add('feedback_details','Organizar os erros ainda sem revisão',
            f"{correction['unplanned_corrections']} simulados ou treinos precisam de temas errados ou de nova conferência. Abra a correção para planejar o reforço.", 'Simulados')
    if correction.get('reinforcement_questions'):
        add('reinforce','Treinar novamente os conceitos que errou',
            f"{correction['reinforcement_questions']} questões de reforço ainda reservadas. Faça perguntas diferentes, registre acertos e convicção; o app ajusta os próximos contatos pela resposta.", 'Calendário')
    if areas:
        area = areas[0]
        add('weak_area', f"Priorizar {area['area']}",
            f"{area['correct']}/{area['questions']} acertos nas provas completas recentes; mantenha as outras áreas. A amostra não elimina a incerteza.", 'Simulados')
    gap = coverage.get('high_incidence_low_practice',0)
    never = coverage.get('incident_unpracticed',0)
    if gap or never:
        detail = (f"{gap} {'tema muito cobrado ainda tem' if gap==1 else 'temas muito cobrados ainda têm'} pouca prática."
                  if gap else f"{never} {'tema que cai nas suas bancas ainda está' if never==1 else 'temas que caem nas suas bancas ainda estão'} sem prática.")
        add('coverage','Abra espaço para temas pouco praticados',detail,'Temas em atenção')
    else:
        add('coverage','Manter espaço para temas novos',
            'Não confunda ausência de lacunas com domínio: temas sem incidência específica ou histórico completo continuam desconhecidos. Preserve a cota de novos e consulte o catálogo.', 'Temas em atenção')
    share = checkin.get('question_share') if checkin and not checkin.get('stale') else None
    if share is None:
        add('measure_time','Medir a divisão do tempo',
            'Registre os minutos de questões e correção, cards e teoria. Contagens de cards e questões não medem tempo nem eficácia equivalente.', 'Mentor')
    elif share < .6:
        add('balance','Dar mais tempo às questões',
            f'{share:.0%} do tempo informado foi em questões e correção. Experimente reservar 60–70% para essa prática por duas semanas, sem aumentar sua carga total; mantenha cards e teoria focados nas dificuldades.', 'Mentor')
    else:
        add('balance','Manter a prática e observar o resultado',
            f'{share:.0%} do tempo informado foi em questões e correção. Verifique se acerto em questões inéditas e correção dos erros melhoram; não aumente volume apenas para bater números.', 'Mentor')
    if previous and previous['topic_questions']>=30 and week.get('topic_questions',0)<.75*previous['topic_questions']:
        add('volume_drop','Recuperar o ritmo de listas temáticas',
            f"As listas passaram de {previous['topic_questions']} para {week['topic_questions']} questões em semanas completas consecutivas. Veja se houve simulados, descanso ou falta de tempo; se a dificuldade persistir, ajuste o ritmo em vez de acumular dívida.", 'Meu dia')
    if not week.get('topic_questions'):
        add('routine','Retomar com uma meta viável',
            'Não há listas temáticas registradas na última semana completa. Faça o plano possível e registre; revise a meta se tiver repetidas dificuldades de execução.', 'Meu dia')
    else:
        add('routine','Proteger o ritmo sustentável',
            f"{week['topic_questions']} questões temáticas registradas nos últimos 7 dias completos. Meta efetiva de hoje: {today.get('target_questions',0)}; siga o dia real, sem compensar atrasos com maratonas.", 'Meu dia')
    add('mock','Medir em simulado realista',
        'Faça provas inéditas, cronometradas, sem consulta; corrija antes do próximo simulado e separe esses resultados dos treinos por área.', 'Simulados')
    return actions


def mentor_report(service, view, results, targets, records, cards):
    from .exam_coverage import exam_coverage
    from .home_priorities import priority_analysis
    day = view['date']
    history = cards['history']
    week = weekly_window(day,view['sessions'],results,history)
    previous = weekly_window(day,view['sessions'],results,history,offset=7)
    datasets = service.guide.datasets()
    priorities = priority_analysis(view,datasets,results,records)
    coverage = exam_coverage(view, datasets, priorities['errors'])
    rows = [r for r in view.get('agenda',{}).get('rows',[]) if r.get('correction') and r.get('remaining',0)>0]
    unplanned=[r for r in service.exam_learning_agenda() if r.get('exam_key') and r['source_day']<=day
               and (r.get('needs_details') or r.get('stale'))]
    correction = {'unplanned_corrections':len(unplanned),
                  'reinforcement_questions':sum(r['remaining'] for r in rows),
                  'reinforcement_rows':len(rows)}
    checkins=checkin_history(records,day)
    checkin=checkins[0] if checkins else None
    time_history=[{**r,'window':weekly_window(day,view['sessions'],results,history,
                    offset=(_date(day)-_date(r['end'])).days-1)} for r in checkins[:8]]
    readiness = exam_readiness(day,results,targets,view['profile']['target_accuracy'])
    recommendations = study_recommendations(correction,priorities['areas'],priorities['coverage'],checkin,week,view['plan'],previous=previous)
    focus = coverage.get('focus')
    pending_targets=[r['target'] for r in targets if 0<=(_date(day)-_date(r['target']['exam_date'])).days<=45
                     and not any(e['day']==r['target']['exam_date'] and
                                 _institution(e['institution'])==_institution(r['target']['institution'])
                                 for e in readiness['exams'])]
    if pending_targets:
        pending=max(pending_targets,key=lambda target:target['exam_date'])
        recommendations.insert(0,{'id':'official_result','title':'Conferir o resultado de '+pending['institution'],
            'detail':f"Se você fez a prova de {pending['exam_date'][8:10]}/{pending['exam_date'][5:7]}, registre o resultado para começar a correção.",
            'route':'Resultados'})
    if focus:
        titles = {'reinforce':'Reforce','start':'Comece por','measure':'Confira seu acerto em','review':'Revise'}
        recommendations.insert(0, {'id':'topic_focus','title':titles[focus['action']]+' '+focus['path'][-1],
                                   'detail':focus['reason']+'.','route':'Tema','topic':focus})
    recoveries = sorted((r for r in priorities['errors'] if r['recovered']),
                        key=lambda r:(-r['post_error_questions'],r['path']))
    weekly=view['agenda'].get('weekly_routine')
    cycles=None
    if view['profile']['review_strategy']=='coverage_v3':
        from .coverage_retention import coverage_summary
        cycles=coverage_summary(view['states'])
        if weekly and weekly['shortfall']:
            recommendations.insert(0,{'id':'weekly_capacity','title':'Ajustar a meta semanal à capacidade',
                'detail':f"A rotina permite cerca de {weekly['planned']} questões nesta semana para uma referência de {weekly['goal']}. Não compense com maratonas; ajuste dias ou reduza a meta se essa diferença persistir.", 'route':'Configuração e dados'})
        if len(readiness['exams'])<20:
            recommendations.append({'id':'full_exam_goal','title':'Acumular experiência em provas completas',
                'detail':f"{len(readiness['exams'])} provas completas registradas. Referência anual de 20 ou mais, adaptada ao prazo e à rotina; corrija os erros antes de repetir.", 'route':'Simulados'})
        for target in targets:
            t=target['target']; gap=(_date(t['exam_date'])-_date(day)).days
            if 0<=gap<=14:
                recommendations.append({'id':'final_'+target['target_id'],'title':'Preparar revisão final · '+t['institution'],
                    'detail':f"Faltam {gap} dias. Priorize erros persistentes e temas de maior incidência nessa banca; confira a prévia da revisão final.", 'route':'Minhas provas'})
    return {'week':week,'previous':previous,'readiness':readiness,'correction':correction,
            'priorities':priorities,'checkin':checkin,'recommendations':recommendations,'time_history':time_history,
            'weekly_routine':weekly,'coverage_cycles':cycles,'exam_coverage':coverage,
            'recoveries':[{'path':r['path'],'n':r['post_error_questions'],'correct':r['post_error_correct']}
                          for r in recoveries[:12]],
            'area_training':area_training_summary(day,results),
            'card_remaining':cards['remaining'] if cards['active'] else None,
            'today_target':view['plan']['target_questions']}


def home_mentor_signal(view, results):
    """Só lê o plano e resultados já carregados na tela inicial."""
    day=view['date']
    if view['plan'].get('routine_override',{}).get('mode') in {'mock_day','mock_reserved'}:
        return 'Faça o simulado nas condições de prova e registre o resultado.'
    if view['plan'].get('kind') == 'descanso':
        return 'Preserve o descanso previsto. A mentoria continua disponível.'
    today=[r for r in view.get('agenda',{}).get('rows',[]) if r.get('correction') and r.get('remaining',0)>0 and r['date']<=day]
    if today:
        return 'Faça os reforços previstos dos erros de prova, sem abandonar temas novos.'
    exams=[e for e in _active_mocks(results,day) if not e.get('practice_id')]
    if exams:
        return 'Proteja tempo para questões inéditas e análise dos erros de prova.'
    return 'Registre questões e simulados para orientar suas próximas decisões.'
