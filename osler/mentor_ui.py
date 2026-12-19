"""Mentor: decisões acionáveis primeiro, números e fontes em segundo plano."""
import streamlit as st

from .action_feedback import confirm_submit, notify_success
from .error_cards_service import ErrorCardsService
from .exam_goals import ExamGoals
from .mentor import checkin_payload, home_mentor_signal, mentor_report
from .mock_exams import MockExams
from .planner_service import today_local
from .study_navigation_ui import go_view


def _open_route(route, action):
    if route=='Tema':
        route='Temas em atenção'
    if route=='Resultados':
        route='Simulados'
    if route in {'Configuração e dados','Minhas provas'}:
        st.session_state['study_settings_section']='Minhas provas' if route=='Minhas provas' else 'Meta e rotina'
        route='Ajustes'
    if route=='Simulados' and action in {'feedback','feedback_details'}:
        st.session_state['mock_tab_pending']='Correção'
    if route=='Temas em atenção' and action=='coverage':
        st.session_state['attention_group']='Nunca praticados'
    go_view('Plano de questões',route)


def _open_goals():
    st.session_state['study_settings_section']='Minhas provas'
    go_view('Plano de questões','Ajustes')


def _open_flashcard_manager():
    st.session_state['ec_mode']='Reduzir outras revisões'
    go_view('Diminuir revisões')


def _flashcard_strategy(service,view,results,records,day):
    from .flashcard_load import load_report
    from .reduction_storage import ReductionStore
    from .reduction_recommendations import pause_followup, recent_exam_risks
    from .models import normalize_path
    load=load_report(records,day)
    latest={}
    for event in ReductionStore(service.repository).events():
        if event['day']<=day:
            for topic in event['topics']:latest[topic['topic_id']]={'kind':event['kind'],'day':event['day'],'topic':topic}
    active=[p for p in latest.values() if p['kind'] in {'aplicado','estender'}]
    attention=0
    if active:
        risk_paths=recent_exam_risks(view,results,records,day)
        states={s['topic_id']:s for s in view['states']}
        for pause in active:
            state=states.get(pause['topic']['topic_id'],{})
            path=tuple(normalize_path(pause['topic']['path']))
            adverse=any(state.get(k) for k in ('reported_difficulty','manual_adverse','registered_error','linked_adverse','open_error_count'))
            adverse=adverse or state.get('dose_kind')=='reinforcement' or any(path[:len(r)]==r or r[:len(path)]==path for r in risk_paths)
            decision=pause_followup(pause,{'classification':'dificuldade'} if adverse else None,view['sessions'],day)
            attention+=decision['decision']!='acompanhar'
    with st.container(border=True,key='mentor_flashcard_strategy'):
        st.subheader('Liberar tempo para questões')
        if load['total_scheduled'] is not None:
            st.write(f"{load['total_scheduled']:.0f} revisões programadas/dia estimadas · referência {load['scheduled_limit']} + {load['return_reserve']} para retornos.")
            if load['excess_daily']:
                st.write(f"Reduza seletivamente cerca de {load['excess_daily']:.0f} revisões programadas/dia na média, sem retirar suas questões.")
            elif load['peak_excess']:
                st.write('A média cabe na referência, mas o pico diário informado exige atenção.')
        else:
            st.write('Meça a previsão e avalie suspensões por desempenho, incidência e erros recentes, sem criar dívida automática.')
        if attention:
            st.write(f"**{attention} pausas** precisam de reavaliação. Confira a orientação de reativação ou extensão.")
        st.button('Gerenciar carga e suspensões',key='mentor_flashcard_manager',on_click=_open_flashcard_manager)


def _pct(value):
    return '—' if value is None else f'{value:.1f}%'.replace('.',',')


def _date(day):
    return '/'.join(day.split('-')[::-1])


def render_mentor_home(view, results):
    with st.container(key='home_mentor_summary'):
        st.markdown('**Orientação do mentor**')
        st.write(home_mentor_signal(view,results))
        st.button('Ver orientação',key='home_mentor',on_click=go_view,args=('Plano de questões','Mentor'))


def _recommendations(report):
    with st.container(border=True,key='mentor_actions'):
        st.subheader('O que melhorar agora')
        for index, action in enumerate(report['recommendations']):
            if index==3:break
            st.markdown('**'+action['title']+'**')
            st.write(action['detail'])
            if action['route']!='Mentor':
                label={'Meu dia':'Abrir plano de hoje','Simulados':'Abrir simulados','Calendário':'Ver reforços no calendário',
                       'Temas em atenção':'Ver lacunas do conteúdo','Tema':'Ver prioridades',
                       'Resultados':'Abrir resultados',
                       'Configuração e dados':'Ajustar rotina','Minhas provas':'Abrir provas-alvo'}.get(action['route'],'Abrir')
                st.button(label,key='mentor_action_'+action['id'],on_click=_open_route,args=(action['route'],action['id']))
        if len(report['recommendations'])>3:
            with st.expander('Outras orientações'):
                for action in report['recommendations'][3:]:
                    st.markdown('**'+action['title']+'**')
                    st.write(action['detail'])
                    if action['route']!='Mentor':
                        st.button('Abrir '+action['route'].lower(),key='mentor_action_'+action['id'],on_click=_open_route,args=(action['route'],action['id']))


def _week(report):
    week,prev=report['week'],report['previous']
    st.subheader('Seu ritmo')
    st.caption(f"{_date(week['start'])} a {_date(week['end'])} · últimos 7 dias completos")
    with st.container(border=True,key='mentor_week'):
        a,b=st.columns(2,gap='medium')
        a.metric('Questões registradas',week['total_questions'],delta=f"{week['total_questions']-prev['total_questions']:+d} vs. semana anterior",delta_color='off')
        b.metric('Acerto em questões novas',_pct(week['new_exact']['accuracy_pct']))
        a.caption(f"{week['study_days']} de 7 dias com questões registradas")
        b.caption(f"Amostra exata: {week['new_exact']['n']} questões temáticas novas")
        st.dataframe([
            {'Modalidade':'Listas por tema','Últimos 7 dias':week['topic_questions'],'7 dias anteriores':prev['topic_questions']},
            {'Modalidade':'Simulados completos','Últimos 7 dias':week['mock_questions'],'7 dias anteriores':prev['mock_questions']},
            {'Modalidade':'Treinos por área','Últimos 7 dias':week['area_questions'],'7 dias anteriores':prev['area_questions']},
            {'Modalidade':'Respostas em cards de erros','Últimos 7 dias':week['card_responses'],'7 dias anteriores':prev['card_responses']}],
            hide_index=True,width='stretch')
        with st.expander('Como interpretar o ritmo'):
            st.write('Somente registros do app, sem repetir questões convertidas de um simulado em blocos. Questões repetidas e mistas entram no volume, não no acerto de inéditas. Cards externos não estão nesta contagem.')
            n=week['new_exact']['n'];p=prev['new_exact']['n']
            st.write(f"Acertos novos: {week['new_exact']['correct']}/{n} nesta semana e {prev['new_exact']['correct']}/{p} na anterior. Listas de dificuldades diferentes não permitem concluir evolução causal.")
            if week['total_questions']:
                st.write(f"Se o ritmo de registros da última semana se repetir por quatro semanas, serão {week['total_questions']*4} questões, incluindo simulados e treinos. É um cenário de volume, não uma previsão de nota.")


def _practice(report):
    st.subheader('Desempenho em prova')
    ready=report['readiness'];full=ready['full']
    with st.container(border=True,key='mentor_readiness'):
        st.metric('Acertos nas últimas três provas completas',_pct(full['accuracy_pct']))
        if full['n']:
            st.caption(f"{full['correct']}/{full['n']} · {ready['full_count']} provas registradas · meta de acerto: {_pct(ready['goal'])}")
        else:
            st.caption('Sem provas completas registradas.')
        st.caption('Não é uma probabilidade de aprovação. As provas podem ter dificuldades e condições distintas.')
        if report['priorities']['areas']:
            st.dataframe([{'Área':r['area'],'Acertos':r['correct'],'Questões':r['questions'],
                           'Acerto (%)':round(100*r['correct']/r['questions'],1)} for r in report['priorities']['areas']],
                         hide_index=True,width='stretch')
        if report['area_training']:
            with st.expander('Treinos por grandes áreas · últimos 28 dias'):
                st.dataframe([{'Área':r['area'],'Treinos':r['trainings'],'Acertos':r['correct'],'Questões':r['n'],
                               'Acerto (%)':round(r['accuracy_pct'],1)} for r in report['area_training']],
                             hide_index=True,width='stretch')
                st.caption('Diagnóstico separado das provas completas; as listas variam em banca e dificuldade.')
        if ready['targets']:
            with st.expander('Referências de corte por instituição'):
                for target in ready['targets']:
                    latest=target['latest']; comp=target['comparable']
                    st.markdown('**'+target['institution']+'**')
                    st.write(f"Corte informado: {_pct(target['cutoff'])} · fonte: {target['source']}"+(f" · edição {target['cutoff_year']}" if target['cutoff_year'] else ''))
                    if latest:
                        st.write(f"Última prova vinculada ou da mesma instituição: {_pct(latest['accuracy_pct'])} ({latest['correct']}/{latest['n']}) · {_date(latest['day'])}.")
                    if comp:
                        st.write(f"Prova comparável em {_date(comp['day'])}: {_pct(comp['accuracy_pct'])} · {target['label']} · diferença {target['gap_pp']:+.1f} p.p.")
                    else:
                        st.caption('Sem prova comparável: confira vínculo, escala, condições e ineditismo.')
                st.caption('Cortes históricos cadastrados não são cortes futuros. A concorrência e as demais fases também importam.')
        else:
            st.button('Cadastrar provas e cortes de referência',key='mentor_goals',on_click=_open_goals)
        if ready['exams']:
            with st.expander('Histórico das provas completas'):
                st.dataframe([{'Prova':r['name'],'Data':_date(r['day']),'Acertos':r['correct'],'Questões':r['n'],
                               'Acerto (%)':round(r['accuracy_pct'],1),'Inédita':bool(r['unseen_questions']),
                               'Condições de prova':r['conditions']=='realista'} for r in ready['exams']],hide_index=True,width='stretch')


def _coverage(report):
    st.subheader('Erros e cobertura')
    correction=report['correction']; coverage=report['priorities']['coverage']
    with st.container(border=True,key='mentor_coverage'):
        a,b=st.columns(2,gap='medium')
        a.metric('Provas e treinos com reforço a planejar',correction['unplanned_corrections'])
        b.metric('Questões de reforço reservadas',correction['reinforcement_questions'])
        st.write(f"**{coverage['high_incidence_low_practice']}** temas de alta incidência e pouca prática · **{coverage['incident_unpracticed']}** temas incidentes sem prática registrada.")
        if coverage['without_exact_incidence']:
            st.caption(f"{coverage['without_exact_incidence']} temas não têm incidência específica informada. Isso não significa incidência zero.")
        if coverage['unknown_contact']:
            with st.expander('Limites dos dados de cobertura'):
                st.write(f"{coverage['unknown_contact']} dos {coverage['themes']} temas não têm data de último contato conhecida no histórico usado. Isso não prova que nunca foram vistos; novas importações e registros podem preencher as lacunas.")
        candidates=report['priorities']['coverage_candidates']
        if candidates:
            st.markdown('**Lacunas prioritárias conhecidas**')
            for row in candidates:
                exact=[f"{i['value']:g}"+('%' if i['unit']=='percentual' else ' questões')
                       for i in row['incidences'] if i['exact'] and i['value']>0]
                st.write(' · '.join([' › '.join(row['path']),*exact[:2],
                                    'Sem prática registrada' if row['never_practiced'] else 'Pouca prática']))
        if report['priorities']['errors']:
            with st.expander('Principais temas com erros em provas e treinos'):
                for row in report['priorities']['errors'][:5]:
                    st.write('**'+' › '.join(row['path'])+'** · '+str(row['full_results']+row['area_results'])+' resultado(s) com erro anotado')
        st.button('Analisar todos os temas',key='mentor_attention',on_click=go_view,args=('Plano de questões','Temas em atenção'))


def _checkin(service, report, view):
    st.subheader('Ajuste da estratégia de estudo')
    with st.container(border=True,key='mentor_checkin'):
        checkin=report['checkin']
        if checkin and checkin['question_share'] is not None:
            st.metric('Tempo em questões e correção (informado)',_pct(checkin['question_share']*100))
            st.caption(f"Semana encerrada em {_date(checkin['end'])}"+(' · registro desatualizado' if checkin['stale'] else ''))
        else:
            st.write('Ainda não há divisão de tempo medida. Não dá para inferi-la pelo número de cards.')
        if report['card_remaining'] is not None:
            st.caption(f"{report['card_remaining']} cards de erros ainda nesta passagem; não é o total de revisões da plataforma.")
        st.markdown('**Experimento por duas semanas**')
        recommendation=next((r for r in report['recommendations'] if r['id'] in {'measure_time','balance'}),None)
        if recommendation:
            st.write(recommendation['detail'])
        st.write('Como ponto de partida, reserve 60–70% do tempo de estudo para questões e correção. Isso é uma hipótese prática, não uma proporção comprovada nem uma nova meta automática.')
        week=report['week']
        st.caption(f"Registre o tempo total real de {_date(week['start'])} a {_date(week['end'])}, incluindo o que fez fora do app. Não conte os mesmos minutos duas vezes.")
        same=checkin if checkin and checkin['end']==week['end'] else {}
        if st.session_state.get('mentor_form_period')!=week['end']:
            for key in ('mentor_q_minutes','mentor_card_minutes','mentor_theory_minutes'):
                st.session_state.pop(key,None)
            st.session_state['mentor_form_period']=week['end']
        with st.form('mentor_time_form'):
            q=st.number_input('Questões e correção (minutos)',min_value=0,max_value=10080,value=same.get('questions_minutes'),step=10,key='mentor_q_minutes')
            c=st.number_input('Flashcards (minutos)',min_value=0,max_value=10080,value=same.get('cards_minutes'),step=10,key='mentor_card_minutes')
            t=st.number_input('Teoria e outras atividades de estudo (minutos)',min_value=0,max_value=10080,value=same.get('theory_minutes'),step=10,key='mentor_theory_minutes')
            def validate():
                if any(v is None for v in (q,c,t)):
                    raise ValueError('Informe os três tempos (use zero quando não fez essa atividade).')
                checkin_payload(view['date'],q,c,t)
            if confirm_submit('Salvar divisão do tempo',key='mentor_save_checkin',action_key='mentor_save_checkin',
                              details='Salva apenas sua divisão de tempo. Não altera metas, flashcards nem calendário.',
                              validate=validate):
                record=checkin_payload(view['date'],q,c,t,previous_id=checkin.get('id') if checkin else None)
                notify_success(service.agenda.append(record,view['planning_token']),'Divisão do tempo registrada.')
                st.rerun()
        with st.expander('O que avaliar na próxima semana'):
            st.write('Compare volume de questões inéditas, acertos, correção de erros e se o plano foi sustentável. Se o desempenho não evoluir, investigue o tipo de erro e a qualidade da correção antes de subir a carga.')
            st.write('Registre o tempo novamente após sete dias. Questões inéditas e simulados realistas são a medida de transferência; acertos por reconhecimento não comprovam domínio.')
        if report['time_history']:
            with st.expander('Histórico da divisão de tempo e desempenho'):
                st.dataframe([{'Semana até':r['end'],'Tempo em questões (%)':round(100*r['question_share'],1) if r['question_share'] is not None else None,
                    'Questões (min)':r['questions_minutes'],'Cards (min)':r['cards_minutes'],'Teoria (min)':r['theory_minutes'],
                    'Questões registradas':r['window']['total_questions'],'Novas temáticas':r['window']['new_exact']['n'],
                    'Acertos em novas (%)':round(r['window']['new_exact']['accuracy_pct'],1) if r['window']['new_exact']['n'] else None}
                    for r in report['time_history']],hide_index=True,width='stretch')
                st.caption('Cada linha contém os sete dias completos até a data indicada. Períodos próximos podem se sobrepor; comparar semanas não prova causalidade.')
        st.button('Ajustar rotina manualmente',key='mentor_routine',on_click=go_view,args=('Plano de questões','Ajustes'))


def render_mentor(service):
    day=today_local().isoformat()
    view=service.overview(day)
    records=service.agenda.records()
    results=MockExams(service.repository).active()
    cards=ErrorCardsService(service.repository).overview(day,question_view=view)
    report=mentor_report(service,view,results,ExamGoals(service.repository).active(),records,cards)
    _recommendations(report)
    _flashcard_strategy(service,view,results,records,day)
    _week(report)
    _practice(report)
    _coverage(report)
    _checkin(service,report,view)
    with st.expander('Base científica e limites'):
        st.markdown('- [Larsen et al. (2009) — testes repetidos na educação médica](https://pubmed.ncbi.nlm.nih.gov/19930508/)\n'
                    '- [Butler (2010) — transferência após prática de recuperação](https://pubmed.ncbi.nlm.nih.gov/20804289/)\n'
                    '- [Butler e Roediger (2008) — feedback após questões](https://pubmed.ncbi.nlm.nih.gov/18491500/)\n'
                    '- [Deng et al. (2015) — prática autônoma e desempenho em prova de medicina](https://pubmed.ncbi.nlm.nih.gov/26498443/)')
        st.write('Esses estudos apoiam recuperação ativa, feedback e espaçamento. O último é observacional; não determina causalidade nem a divisão ideal de tempo. As sugestões de ritmo usam heurísticas transparentes. Nenhum cálculo estima chance pessoal de aprovação.')
