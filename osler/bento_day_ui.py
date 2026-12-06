"""Composição de Hoje; os controles e regras existentes continuam em seus módulos."""
from .ui_help import explain
from html import escape
from math import ceil
from time import monotonic
from datetime import timedelta

import streamlit as st

from .bento import area_slug,AREA_LABELS,chip,bar
from .planner_service import today_local
from .study_dashboard import date_label,hero_state,pause_remaining,week_summary
from .study_feedback import day_activity,study_signal_labels
from .study_activity_ui import render_day_activity
from .study_components import render_planner_supply,render_bank_scope
from .study_navigation_ui import go_view
from .study_swap_ui import render_swap_history
from .study_models import AdaptiveProfile
from .exam_goals import ExamGoals,principal_exam
from .final_review_ui import render_approach
from .weekly_review_ui import render_absence_notice,render_weekly_review
from .home_priorities_ui import render_home_priorities
from .mentor_ui import render_mentor_home


def _import():
    st.session_state['advanced_view']='Dados e classificação'
    go_view('Ferramentas')


def _advance():
    st.session_state['bento_advance_open']=True


def _reschedule_area():
    st.session_state['mock_tab_pending']='Treinos por área'
    st.session_state['area_reschedule_requested']=True
    go_view('Plano de questões','Simulados')


def _open_area(task):
    if task.get('completed') and task.get('exam_key'):
        _open_correction(task['exam_key'])
    else:
        st.session_state['mock_tab_pending']='Treinos por área'
        st.session_state['area_result_pending']=task['id']
        go_view('Plano de questões','Simulados')


def _open_correction(exam_key):
    st.session_state['mock_tab_pending']='Correção'
    st.session_state['mock_selection_pending']=exam_key
    go_view('Plano de questões','Simulados')


def _dismiss_pause():
    st.session_state['bento_pause_dismissed']=True
    st.session_state.pop('bento_pause_until',None)


def _start_pause():
    st.session_state['bento_pause_until']=monotonic()+600


@st.fragment(run_every=1)
def _pause():
    if st.session_state.get('bento_pause_dismissed'):return
    with st.container(key='bento-pause'):
        st.subheader('Pausa')
        remaining=pause_remaining(st.session_state.get('bento_pause_until'),monotonic())
        if remaining is None:
            st.button('Iniciar pausa de 10 min',key='bento_pause_start',on_click=_start_pause)
        elif remaining:
            st.markdown(f'**{remaining//60:02d}:{remaining%60:02d}**')
        else:
            st.write('Pausa concluída. Continue quando quiser.')
        st.button('Dispensar pausa',key='bento_pause_dismiss',on_click=_dismiss_pause)


def _block(service,view,item,day,go_record,go_review,hero=False):
    from .study_day_ui import _block_controls
    home_priority=any(r.get('home_priority') and r['topic_id']==item['topic_id'] and r['date']<=day
                      for r in view.get('agenda',{}).get('rows',[]))
    slug=area_slug(item['path'])
    with st.container(key='bento-hero-'+slug if hero else 'bento-block-'+item['topic_id']):
        label=AREA_LABELS[slug] or item['path'][0]
        state='sem_registro' if item.get('status')=='sem_registro' else item.get('learning_state')
        n=item['questions'];dose=f"{n} "+('questão' if n==1 else 'questões')
        text=('<div class="o-block-title"><h3>'+escape(item['path'][-1])+'</h3>'
              '<strong>'+dose+'</strong></div><p class="o-today-area">'+escape(label)+'</p>')
        if hero:
            errors=next((s.get('open_error_count',0) for s in view['planning_states'] if s['topic_id']==item['topic_id']),0)
            if len(item['path'])>2:
                text+='<p class="o-path">'+escape(' › '.join(item['path'][1:-1]))+'</p>'
            text+='<div class="o-block-context">'+(chip('',state) if state!='alerta' else '')+chip(item['stage'])
            if errors:text+=chip(str(errors)+(' erro aberto' if errors==1 else ' erros abertos'))
            elif state=='alerta' and not study_signal_labels(item,day):text+=chip('',state)
            text+='</div>'
            if st.session_state.get('show_explanations',False):
                text+='<p class="o-reason">'+escape('Reforço escolhido nas prioridades para as provas' if home_priority else item['reason'])+'</p>'
        st.html(text)
        from .daily_optional_ui import render_optional_balance
        render_optional_balance(item)
        if item.get('is_new_for_day'):
            st.html(chip('Tema novo'))
        elif item.get('theme_continuation'):
            st.html(chip('Continuação de tema'))
        elif item.get('limited_practice'):
            st.html(chip('Pouca prática em questões'))
        if item.get('group_members'):
            st.html(chip(f"Agrupamento · {len(item['group_member_paths'])} temas"))
            with st.popover('Ver temas agrupados'):
                st.markdown('**'+escape(item['path'][-1])+'**')
                for path in item['group_member_paths']:
                    parent=item.get('theme_path') if item.get('fragment_group') else item['path']
                    st.write(' › '.join(path[len(parent or []):] or path[-1:]))
        if hero and view['time_source']=='Mediana de blocos registrados':
            minutes=ceil(n*view['plan']['effective_profile']['minutes_per_question'])
            st.caption(f'≈ {minutes} min')
        render_planner_supply(item)
        render_bank_scope(item,view['profile']['min_block'])
        notices=study_signal_labels(item,day)
        if item.get('review_kind')=='lot_only':notices.append('Retorno de respostas sem convicção · a revisão completa mantém sua própria data.')
        if item.get('preventive_priority'):notices.append('Prioridade do plano preventivo')
        if item.get('swap_return'):notices.append('Tema remanejado após troca · reserva a partir de '+ '/'.join(reversed(item['reschedule_date'].split('-'))))
        elif (item.get('planner_supply') or {}).get('external_only'):notices.append('Complemento no banco completo')
        elif item.get('correction'):notices.append('Reforço dos erros do simulado · data reservada '+date_label(item['reschedule_date']))
        elif home_priority:notices.append('Reforço escolhido para as provas · dentro da meta de hoje')
        elif item.get('rescheduled'):notices.append('Recuperação agendada · atraso original desde '+item['original_due'])
        if item['added_by_user']:notices.append(f"{item['extra_pending']} questões extras para hoje")
        if item.get('manual_pending') and item['questions']>item['total']:
            notices.append(f"Acervo conhecido: {item['total']}. Complete com o banco completo ou questões repetidas.")
        if notices:st.caption(' · '.join(notices))
        _block_controls(service,view,item,day,go_record,go_review,hero)


def _hero_empty(state,plan):
    with st.container(key='bento-state-'+state):
        if state=='empty':
            st.subheader('Sem plano de estudo')
            st.write('Importe seu relatório de questões para montar o plano com o que você já estudou.')
            st.button('Importar relatório',key='bento_import',type='primary',on_click=_import)
        elif state=='rest':
            st.subheader('Hoje é descanso')
            st.write('A meta de questões está dispensada. O plano continua no próximo dia, sem dívida de questões.')
            st.caption('Véspera de prova reservada. Para alterar, abra a revisão final no Calendário.' if plan.get('routine_override',{}).get('mode')=='final_rest' else 'Para estudar hoje, abra Ajustar meu dia abaixo.')
        elif state=='mock':
            st.subheader('Hoje é dia de simulado')
            st.write('Os blocos normais estão dispensados. Registre o resultado ou altere a data em Simulados.')
            if plan['routine_override'].get('mock_questions'):st.caption(f"{plan['routine_override']['mock_questions']} questões no simulado · resultado separado dos blocos.")
            st.button('Adicionar lista extra',key='bento_advance',on_click=_advance)
        elif state=='not_started':
            st.subheader('Cronograma não iniciado')
            st.info('Seu cronograma começa em '+ '/'.join(reversed(plan['start_date'].split('-')))+'. Até lá, não há meta diária nem faltas no aplicativo.')
        elif state=='complete':
            st.subheader('Meta registrada')
            st.button('Adicionar tema ao dia',key='bento_advance',on_click=_advance)
        else:
            st.subheader('Sem blocos previstos')
            st.write('Consulte o Calendário ou use Adicionar tema ao dia.')


def _today_progress(plan):
    target=plan['target_questions']; done=plan['done_questions']
    with st.container(key='today-progress'):
        if not target:
            st.caption(f'{done} questões registradas · sem meta de blocos hoje')
            if plan.get('manual_extra_questions'):
                st.caption(f"Lista extra · {plan['manual_extra_done']} de {plan['manual_extra_questions']} questões feitas")
            return
        label=f'{done} de {target} questões'
        st.markdown(f'**{label}** · Restam {plan["questions"]} no plano')
        st.html(bar(done/target,'clinica',label=label))
        dist=plan['distribution']
        text=f"{dist['planned_new']} em temas novos · {dist['planned_reviews']} em revisões e diagnósticos."
        area_pending=sum(t['questions'] for t in plan.get('area_tasks',[]) if not t['completed'])
        if area_pending:text+=f' {area_pending} em treino por área.'
        manual_pending=sum(t.get('manual_pending',0) for t in plan.get('items',[]))
        if manual_pending:text+=f' {manual_pending} extras livres.'
        st.caption(text)


def _rhythm(summary):
    labels={'done':'Com estudo','partial':'Parcial','rest':'Descanso','future':'Próximo dia','missing':'Sem registro'}
    symbols={'done':'✓','partial':'½','rest':'—','future':'·','missing':'·'}
    points=''.join('<div class="o-week-day" aria-label="'+escape(d['date']+': '+labels[d['status']])+'"><span>'+letter+'</span><b class="o-day-'+d['status']+'">'+symbols[d['status']]+'</b></div>' for d,letter in zip(summary['days'],['S','T','Q','Q','S','S','D']))
    with st.container(key='bento-rhythm'):
        st.html('<h3>Ritmo da semana</h3><div class="o-week">'+points+'</div>')
        st.caption(f"{summary['study_days']} de 7 dias com estudo · {summary['rest_days']} de descanso")
        st.caption('✓ Estudo · ½ Parcial · — Descanso')


def _metrics(summary,exam):
    with st.container(key='bento_week_metrics'):
        a,b,c,d=st.columns(4,gap='medium')
        with a,st.container(key='bento-metric-volume'):
            st.metric('Questões na semana',str(summary['questions']))
            st.caption(f"Semana anterior: {summary['previous_questions']}")
            explain('Blocos registrados; inclui repetições.')
        with b,st.container(key='bento-metric-accuracy'):
            st.metric('Acerto em novas','—' if summary['new_accuracy'] is None else f"{100*summary['new_accuracy']:.1f}%".replace('.',','))
            st.caption(f"n = {summary['new_n']} questões novas")
            explain('Contagens exatas nesta semana. Repetidas, mistas, simulados e PDFs separados.')
            if summary['new_unknown']:st.caption(f"{summary['new_unknown']} novas sem acerto exato informado, fora do percentual.")
        with c,st.container(key='bento-metric-mastery'):
            st.metric('Temas dominados','—' if summary['mastered'] is None else str(summary['mastered']))
            if summary['mastered'] is None:st.caption('Importe um relatório para acompanhar os temas.')
            else:explain('Estado atual dos temas registrados.')
        with d,st.container(key='bento-metric-exam'):
            n=summary['exam_days']
            st.metric('Dias até a prova','—' if n is None or n<0 else str(n))
            st.caption('Cadastre sua prova em Ajustes → Minhas provas.' if exam is None else exam['institution']+' · '+ '/'.join(reversed(exam['exam_date'].split('-'))))


def _open_mock_section(section):
    st.session_state['mock_tab_pending']=section
    go_view('Plano de questões','Simulados')


def _full_mocks_today(service,plan,day,results=None):
    from .mock_exams import MockExams
    results=[r for r in (MockExams(service.repository).active() if results is None else results)
             if r['exam']['day']==day and not r['exam'].get('practice_id')]
    scheduled=[r for r in (service.mock_schedule(day) or {}).get('occurrences',[])
               if r.get('date')==day and r.get('status')=='reserved']
    rows=[]
    for item in scheduled:
        match=next((r for r in results if item.get('name') and r['exam']['name']==item['name']),None)
        if match is None and len(scheduled)==1 and len(results)==1: match=results[0]
        rows.append({'name':item.get('name') or (match['exam']['name'] if match else None),
                     'recorded':match is not None})
    if not rows:
        rows=[{'name':r['exam']['name'],'recorded':True} for r in results]
    if not rows and plan.get('routine_override',{}).get('mode') in {'mock_day','mock_reserved'}:
        rows=[{'name':None,'recorded':False}]
    return rows


def _render_full_mocks_today(service,expanded):
    from .mock_workflow_ui import render_mock_workflow
    with st.expander('Simulado de hoje',expanded=expanded):
        render_mock_workflow(service,'today_mock_flow')


def _corrections_due_today(sources,day):
    return [r for r in sources if r.get('exam_key') and r['source_day']<=day and r['date']<=day
            and (r.get('needs_details') or r.get('stale'))]


def _render_due_corrections(service,day,results):
    if not any(r['exam']['day']<=day and r['exam']['correct']<r['exam']['questions'] for r in results):return
    corrections=_corrections_due_today(service.exam_learning_agenda(),day)
    if not corrections:return
    with st.container(border=True,key='bento-correction-today'):
        st.subheader('Correções de simulados e treinos')
        for correction in corrections[:3]:
            st.write(correction['name']+' · '+('prevista para hoje' if correction['date']==day else 'prevista em '+date_label(correction['date'])))
            st.caption('Resultado atualizado: confira novamente os temas errados.' if correction.get('stale') else 'Confira os temas errados e organize a correção.')
            st.button('Abrir correção',key=f"correction_today_{correction['exam_key']}",on_click=_open_correction,args=(correction['exam_key'],))
        if len(corrections)>3:
            st.button(f'Ver outras {len(corrections)-3} correções',key='correction_today_more',on_click=_open_mock_section,args=('Correção',))


def _render_original_feedback(service,view,results):
    from .mock_feedback import pending_feedback,FEEDBACK_DAILY_REFERENCE
    from .action_feedback import confirm_button,notify_success
    day=view['date']; plan=view['plan']
    if plan['kind']=='descanso' or plan.get('routine_override',{}).get('mode') in {'mock_reserved','mock_day','final_rest','final_review','external_day'}:
        return
    due=[r for r in pending_feedback(service.agenda.records(),results,day) if r['date']<=day]
    if not due:return
    chosen=[];units=0
    for row in due:
        n=row['errors'] or 1
        if chosen and units+n>FEEDBACK_DAILY_REFERENCE:continue
        chosen.append(row);units+=n
    known=sum(r['errors'] or 0 for r in chosen);unknown=sum(r['errors'] is None for r in chosen)
    label=' · '.join(x for x in (f'{known} erros originais' if known else '',f'{unknown} temas sem contagem' if unknown else '') if x)
    with st.container(border=True,key='bento_original_feedback'):
        st.subheader('Conferir os erros originais')
        st.write(label+' · antes do reforço em questões novas.')
        with st.expander('Ver os temas e provas'):
            st.dataframe([{'Prova ou treino':r['name'],'Tema':' › '.join(r['path']),'Erros':r['errors']} for r in chosen],
                         hide_index=True,width='stretch')
        if confirm_button('Marcar erros conferidos',key='original_feedback_done',action_key='original_feedback_done',
            details='Confirme apenas depois de rever o comentário e entender o motivo do erro. Não serão registrados acertos ou questões novas.'):
            try:
                notify_success(service.complete_mock_feedback([r['feedback_id'] for r in chosen],view['planning_token']),'Conferência dos erros registrada.')
                st.rerun()
            except ValueError as exc:st.error(str(exc))
        if len(due)>len(chosen):st.caption('O restante da fila de conferência permanece pendente.')


def render_today(service,go_record,go_review,go_edit=None):
    from .error_cards_ui import render_cards_summary
    from .study_day_ui import _extra_controls
    study_today=today_local();day=study_today.isoformat()
    with st.container(key='bento_header'):
        heading,stamp=st.columns([2,1],gap='medium',vertical_alignment='center')
        with heading:
            name=st.session_state.get('interface_name','')
            if name:
                import re
                name=re.sub(r'([\\`*_{}\[\]()#+\-.!|>])',r'\\\1',name)
            st.title('Olá'+(', '+name if name else ''))
        with stamp:st.html('<span class="o-date">'+escape(date_label(day))+'</span>')
    with st.spinner('Preparando seu plano…'):
        view=service.overview(day)
        service.remember_day(view)
        if service.agenda.token()!=view['planning_token']:
            view=service.overview(day)
    plan=view['plan'];state=hero_state(view);activity=day_activity(view)
    exam=principal_exam(AdaptiveProfile(**view['profile']),ExamGoals(service.repository).active(),day)
    exam=exam['target'] if exam else None
    summary=week_summary(view,service.store.days(),service.guide.days(),exam,service.recorded_mock_days())
    from .today_replanning_ui import render_today_replanning
    from .mock_exams import MockExams
    mock_results=MockExams(service.repository).active()
    render_home_priorities(service,view,mock_results,go_record)
    scheduled=_full_mocks_today(service,plan,day,mock_results)
    mock_open=bool(scheduled or st.session_state.get('today_mock_flow_pending') or st.session_state.get('today_mock_flow_selected'))
    if plan.get('routine_override',{}).get('mode')=='external_day':
        from .action_feedback import confirm_button,notify_success
        external=plan['routine_override']
        with st.container(border=True):
            st.subheader('Hoje: revisões na Osler')
            st.write(f"Você informou {external['external_done']} questões feitas. Restam {external['external_target']-external['external_done']} para o limite de {external['external_target']} de hoje.")
            st.info('Complete somente as questões restantes na Osler. Não há blocos extras do app para hoje.')
            with st.expander('Sobre esta contagem'):
                st.write('Volume informado manualmente, sem atribuição de temas, acertos ou convicção. Ao registrar os resultados por tema, confira as quantidades para evitar duplicação.')
            if confirm_button('Voltar ao plano do app hoje',action_key='resume_external_day'):
                record=next(r for r in view['agenda']['active'] if r.get('scope')=='external_day' and r['created_day']==day)
                notify_success(service.cancel_replan(record['id'],view['planning_token']),'Plano de hoje retomado.')
                st.rerun()
        render_mentor_home(view,mock_results)
        _render_due_corrections(service,day,mock_results)
        render_cards_summary(service.repository,view)
        render_today_replanning(service,view)
        render_approach(service)
        _render_full_mocks_today(service,expanded=mock_open)
        return
    with st.container(key='bento_top'):
        if state=='study':_block(service,view,plan['items'][0],day,go_record,go_review,True)
        else:_hero_empty(state,plan)
        _today_progress(plan)
    render_mentor_home(view,mock_results)
    _render_original_feedback(service,view,mock_results)
    render_cards_summary(service.repository,view)
    from .rplus_ui import render_rplus_today
    render_rplus_today(service,view)
    if scheduled:
        _render_full_mocks_today(service,expanded=mock_open)
    from .new_floor_ui import render_new_floor_notice
    render_new_floor_notice(service,view)
    for task in plan.get('area_tasks',[]):
        with st.container(border=True,key='bento-area-today-'+task['id']):
            st.subheader(task['institution']+' · '+task['area'])
            if task.get('recovery'):st.warning('Treino atrasado desde '+date_label(task['missed_date'])+' · recuperado no plano de hoje.')
            st.write(f"Treino por área · {task['done']} questões registradas" if task['completed'] else f"Treino por área · {task['questions']} questões dentro da meta de hoje")
            explain('Misture os temas dessa área no banco da instituição. O resultado da área fica separado dos percentuais por tema.')
            st.button('Ver resultado e corrigir' if task['completed'] else 'Registrar treino por área',key='area_today_'+task['id'],on_click=_open_area,args=(task,))
            if not task['completed']:
                st.button('Reagendar treino',key='move_area_today_'+task['id'],on_click=_reschedule_area)
    _render_due_corrections(service,day,mock_results)
    with st.container(key='bento_body'):
        with st.container(key='bento_work'):
            st.subheader('Blocos de questões')
            done_label=f"Feito hoje ({activity['questions']})"
            if st.session_state.pop('show_pending_today_blocks',False):
                st.session_state['today_blocks_tab']='Para fazer'
            elif st.session_state.get('today_blocks_tab','').startswith('Feito hoje'):
                st.session_state['today_blocks_tab']=done_label
            remaining,completed=st.tabs(['Para fazer',done_label],key='today_blocks_tab',on_change='rerun')
            if completed.open:
                with completed:render_day_activity(view,go_edit)
            if remaining.open:
              with remaining:
                if plan.get('excess_done_questions'):st.write(f"{plan['excess_done_questions']} questões além dos blocos previstos. Elas contam na meta e no desempenho.")
                items=plan['items'][1:] if state=='study' else plan['items']
                for item in items:_block(service,view,item,day,go_record,go_review)
                if not items:st.caption('O próximo bloco está destacado acima.' if state=='study' else
                    'Nenhum bloco obrigatório restante.' if plan.get('optional_items') else 'Nenhum outro bloco para hoje.')
                from .daily_optional_ui import render_optional_blocks
                render_optional_blocks(view,go_record,go_review)
                freed=sum(r['skipped_questions'] for r in plan.get('planner_completions',[]))
                if plan['kind']!='descanso' and view['states'] and plan['questions']<max(0,plan['target_questions']-plan['done_questions']-freed):
                    if plan.get('daily_anchor_id'):
                        st.caption('O plano do dia não recebe novos blocos automaticamente. Se quiser usar a carga livre, adicione um tema.')
                    else:
                        st.info('Parte da meta não pôde ser distribuída com os temas e limites atuais. Adicione outro tema ao dia ou ajuste o número de temas em Ajustes.')
            from .planner_completion_ui import render_completions
            render_completions(service,view)
        with st.container(key='bento-tools'):
            st.subheader('Ajustes rápidos')
            advance=st.session_state.pop('bento_advance_open',False)
            _extra_controls(service,view,day,advance)
            render_today_replanning(service,view)
            if not scheduled:
                _render_full_mocks_today(service,expanded=mock_open)
            render_approach(service)
            if st.session_state.get('bento_pause_day')!=day:
                st.session_state['bento_pause_day']=day
                st.session_state.pop('bento_pause_dismissed',None)
                st.session_state.pop('bento_pause_until',None)
            if activity['blocks'] and not st.session_state.get('bento_pause_dismissed'):_pause()
    with st.expander('Resumo da semana'):
        _metrics(summary,exam)
        _rhythm(summary)
    with st.expander('Detalhes do dia e do plano'):
        render_absence_notice(service,day)
        st.caption(f"Dia de estudo até {study_today+timedelta(days=1):%d/%m} às 04h · Brasília.")
        render_swap_history(service,view)
        from .return_deferral_ui import render_return_deferral_history
        render_return_deferral_history(service,view)
        if view['profile'].get('return_mode')=='theme' and view.get('reference_review_queue'):
            with st.expander('Histórico dos retornos de sete dias'):
                st.write('Referência dos lotes registrados. Neste modo, a prática é organizada por tema; estes lotes não acrescentam tarefas à agenda.')
                st.dataframe([{'Tema':q['path'][-1],'Respostas':q['questions'],'Data de referência':q['due_date']}
                              for q in view['reference_review_queue']],hide_index=True,width='stretch')
        due=[q for q in view['review_queue'] if q['due_date']<=day]
        if due and plan['kind']!='descanso':
            st.subheader('Respostas sem convicção')
            st.caption('Lotes com retorno para hoje. Fazem parte da meta do dia.')
            for item in due[:4]:
                st.markdown('**'+item['path'][-1]+f" · {item['questions']} pendentes**")
                st.button('Revisar este lote',key='queue_'+item['session_id'],on_click=go_review,args=(item,),width='stretch')
        for key,label in [('extra_questions','Questões extras adicionadas'),('overrun_questions','Questões acima da meta anterior preservadas'),('excess_done_questions','Questões além dos blocos previstos')]:
            if plan.get(key):st.caption(f'{label}: {plan[key]}')
        capacity=plan.get('capacity',{})
        if capacity.get('mode')=='adaptive' and capacity['effective_share']<capacity['reference_share']:st.caption('Hoje, mais espaço para revisões. Sua divisão de referência continua salva; o ajuste é recalculado a cada dia.')
        if capacity.get('intake_future_pressure'):st.caption('Retomadas antigas ganharam espaço na carga de hoje. A previsão de capacidade futura está apertada; os próximos blocos serão recalculados com seus resultados.')
        if capacity.get('initial_capacity_shortfall'):st.caption(f"A carga atual não comporta retomar todo o histórico em {view['profile']['max_contact_gap']} dias. O app prioriza os contatos por evidência, incidência e tempo sem contato; esse prazo não está garantido para todos os temas.")
        if capacity.get('unused_questions'):st.caption(f"{capacity['unused_questions']} questões da meta ficaram livres. Você pode usar Adicionar tema ao dia.")
        override=plan.get('routine_override',{})
        if override.get('mode')=='reviews':st.info('Novos temas pausados hoje pelo plano temporário. Gerencie em Calendário → Reorganizar atrasos.')
        elif override.get('mode')=='extra':st.info(f"Plano temporário: até {override['extra_questions']} questões adicionais de revisão hoje. Seu padrão está preservado.")
        elif override.get('mode')=='final_review':st.info('Revisão final · priorize os conceitos dos erros abertos. A programação temporária pode ser desfeita no Calendário.')
        st.write('O plano combina incidência, desempenho, tamanho da amostra e tempo sem contato. O tempo não limita a quantidade de questões.')
        if plan['distribution']['adjusted']:st.caption('A proporção precisou ser aproximada por disponibilidade, blocos mínimos ou limite de temas. Revisões extras ficam fora da divisão automática.')
        for warning in view['warnings']:st.caption(warning)
        st.caption('A meta de 90% orienta a preparação. Não é previsão de aprovação. Flashcards seguem uma meta separada das questões.')
        render_weekly_review(service,day)
        _plan_download(service,view)
    from .recovery_ui import render_recovery
    render_recovery(service,view)


def _plan_download(service,view):
    from pathlib import Path
    stamp=(view['date'],view['planning_token'])
    if view['plan']['items'] and st.button('Preparar plano para download'):
        st.session_state['study_download_path']=str(service.export(view))
        st.session_state['study_download_stamp']=stamp
    path=Path(st.session_state.get('study_download_path',''))
    if path.is_file():
        current=st.session_state.get('study_download_stamp')==stamp
        if not current:st.caption('A exportação anterior foi preservada. O plano mudou; prepare um novo arquivo para baixar o plano atual.')
        st.download_button('Baixar plano de questões' if current else 'Baixar exportação anterior',path.read_bytes(),'plano.csv','text/csv')
