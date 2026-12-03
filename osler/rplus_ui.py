"""Treino avançado separado dos resultados e das metas de acesso direto."""
from datetime import date

import streamlit as st

from .action_feedback import confirm_button,confirm_submit,notify_success
from .planner_service import today_local
from .rplus import RPlusService,RPlusSettings
from .study_navigation_ui import go_view


_WEEKDAYS=('Segunda','Terça','Quarta','Quinta','Sexta','Sábado','Domingo')


def _date(day):return date.fromisoformat(day).strftime('%d/%m/%Y')


def _open_rplus(register=False):
    st.session_state['mock_tab_pending']='Treino R+'
    if register:st.session_state['rplus_register_open']=True
    go_view('Plano de questões','Simulados')


def _incidence(row):
    values=[]
    for i in row['incidences']:
        label=f"{i['value']:g} questões" if i['unit']=='questoes' else f"{i['value']:g}%"
        values.append(label+' · '+', '.join(i['institutions']))
    return '; '.join(values)


def _label(path):return ' › '.join(path)


def _skip(rplus,token):
    try:notify_success(rplus.skip_today(token),'Treino complementar de hoje dispensado.')
    except ValueError as exc:st.session_state['adaptive_error']=str(exc)


def render_rplus_today(service,view):
    rplus=RPlusService(service)
    settings=rplus.settings()
    if not settings.sessions_per_week:return
    done=[r for r in rplus.results() if r['day']==view['date']]
    planned=next(iter(rplus.plan(view,weeks=1,only_day=view['date'])),None)
    if not done and not planned:return
    with st.container(border=True,key='bento-rplus-today'):
        st.subheader('Treino complementar R+')
        if done:
            n=sum(r['questions'] for r in done);correct=sum(r['correct'] for r in done)
            st.write(f'{n} questões registradas · {correct}/{n} acertos R+')
            if n<settings.questions:
                st.caption(f'{n} de {settings.questions} questões da referência. Se houver tempo, complete o treino no mesmo dia.')
                st.button('Registrar mais R+',key='rplus_today_view',on_click=_open_rplus,args=(True,))
            else:st.button('Ver treino',key='rplus_today_view',on_click=_open_rplus)
        else:
            st.write(f"**{planned['path'][-1]}** · {planned['questions']} questões extras")
            st.caption('Separado da meta de acesso direto. Faça se houver tempo.')
            a,b=st.columns(2,gap='medium')
            with a:st.button('Registrar treino R+',key='rplus_today_record',on_click=_open_rplus,args=(True,))
            with b:confirm_button('Dispensar hoje',action_key='rplus_today_skip',key='rplus_today_skip',
                details='Este treino não será acumulado para outra semana. O plano principal não muda.',
                on_click=_skip,args=(rplus,view['planning_token']))


def render_rplus_calendar(service,view,selected):
    rplus=RPlusService(service)
    results=[r for r in rplus.results() if r['day']==selected]
    if results:
        n=sum(r['questions'] for r in results);correct=sum(r['correct'] for r in results)
        st.caption(f'Treino R+ registrado: {correct}/{n} acertos · separado da meta de acesso direto.')
    if selected<view['date'] or not rplus.settings().sessions_per_week:return
    row=next(iter(rplus.plan(view,only_day=selected)),None)
    if row:st.info(f"Treino complementar R+ · {row['path'][-1]} · {row['questions']} questões extras, fora da meta principal.")


def _settings(rplus,view,settings):
    with st.expander('Configurar frequência e limite',expanded=not settings.sessions_per_week):
        with st.form('rplus_settings_form'):
            frequency=st.selectbox('Treinos por semana',[0,1,2],index=settings.sessions_per_week,
                                   format_func=lambda q:'Pausado' if q==0 else f'{q} '+('treino' if q==1 else 'treinos'),key='rplus_frequency')
            questions=st.number_input('Questões por treino',8,30,settings.questions,key='rplus_questions')
            left,right=st.columns(2,gap='medium')
            with left:first=st.selectbox('Dia preferido',list(range(7)),index=settings.preferred_days[0],format_func=lambda d:_WEEKDAYS[d],key='rplus_first_day')
            with right:second=st.selectbox('Segundo dia (se fizer dois treinos)',list(range(7)),index=settings.preferred_days[1] if len(settings.preferred_days)>1 else 3,format_func=lambda d:_WEEKDAYS[d],key='rplus_second_day')
            ceiling=st.number_input('Limite combinado de questões por dia',30,1000,settings.daily_ceiling,key='rplus_ceiling')
            start=st.date_input('Começar em',date.fromisoformat(settings.start_day) if settings.start_day else today_local(),format='DD/MM/YYYY',key='rplus_start')
            save=confirm_submit('Salvar ajuste R+',action_key='rplus_settings_submit',key='rplus_settings_submit',
                                details=f'{frequency} treino(s) por semana, {questions} questões por treino. O plano de acesso direto permanece intacto.')
        if save:
            try:
                prefs=(first,second) if frequency==2 else (first,)
                notify_success(rplus.configure(RPlusSettings(int(frequency),int(questions),prefs,int(ceiling),start.isoformat()),view['planning_token']),'Rotina R+ atualizada.')
                st.rerun()
            except ValueError as exc:st.error(str(exc))


def _catalog(view):
    return {r['topic_id']:list(r['path']) for r in view['states'] if len(r['path'])>1 and r.get('is_leaf') is not False
            and not r.get('rollup') and not r.get('historical_aggregate')}


def _record(rplus,view,catalog,settings,planned):
    requested=st.session_state.pop('rplus_register_open',False)
    with st.expander('Registrar treino realizado',expanded=bool(requested)):
        if not catalog:
            st.info('Importe o catálogo de temas antes de registrar um treino R+.');return
        options=sorted(catalog,key=lambda t:catalog[t]);default=planned['topic_id'] if planned and planned['topic_id'] in options else options[0]
        with st.form('rplus_result_form'):
            topic=st.selectbox('Tema do treino R+',options,index=options.index(default),format_func=lambda t:_label(catalog[t]),key='rplus_result_topic')
            day=st.date_input('Data do treino',today_local(),max_value=today_local(),format='DD/MM/YYYY',key='rplus_result_day')
            a,b=st.columns(2,gap='medium')
            with a:n=st.number_input('Questões realizadas',1,1000,planned['questions'] if planned else settings.questions,key='rplus_result_questions')
            with b:correct=st.number_input('Acertos',0,1000,value=None,key='rplus_result_correct')
            source=st.text_input('Origem (prova ou banco R+)',placeholder='Ex.: FMUSP 2026 ou banco R+ filtrado',key='rplus_result_source')
            save=confirm_submit('Registrar resultado R+',action_key='rplus_result_submit',key='rplus_result_submit',details='O resultado ficará apenas no histórico R+, sem alterar a meta ou o desempenho de acesso direto.')
        if save:
            try:
                if correct is None:raise ValueError('Informe quantas questões você acertou.')
                notify_success(rplus.save_result(catalog[topic],day.isoformat(),int(n),int(correct),source,view['planning_token']),'Treino R+ registrado.')
                st.rerun()
            except ValueError as exc:st.error(str(exc))


def _source_settings(rplus,view,catalog):
    if not catalog:return
    with st.expander('Informar questões R+ disponíveis no meu banco'):
        st.caption('Use o filtro R+ do seu banco. Zero retira o tema das sugestões; não apaga histórico. A incidência de acesso direto não será alterada.')
        with st.form('rplus_source_form'):
            choices=sorted(catalog,key=lambda t:catalog[t]);topic=st.selectbox('Tema',choices,format_func=lambda t:_label(catalog[t]),key='rplus_source_topic')
            n=st.number_input('Questões R+ disponíveis',0,100000,15,key='rplus_available')
            source=st.text_input('Origem da contagem',value='Banco R+ filtrado manualmente',key='rplus_source_label')
            save=confirm_submit('Salvar disponibilidade R+',action_key='rplus_source_submit',key='rplus_source_submit',details=f'{n} questões informadas no banco R+; a incidência R1 não muda.')
        if save:
            try:
                notify_success(rplus.set_source(catalog[topic],int(n),source,view['planning_token']),'Disponibilidade R+ atualizada.');st.rerun()
            except ValueError as exc:st.error(str(exc))


def _history(rplus,view,results,catalog):
    if not results:return
    n=sum(r['questions'] for r in results);correct=sum(r['correct'] for r in results)
    st.subheader('Histórico R+')
    st.write(f'**{correct}/{n} acertos ({100*correct/n:.1f}%)** · exclusivo de questões R+')
    st.dataframe([{'Data':_date(r['day']),'Tema':_label(r['path']),'Questões':r['questions'],'Acertos':r['correct'],'Origem':r['source']} for r in results],hide_index=True,width='stretch')
    with st.expander('Corrigir ou desconsiderar um registro R+'):
        byid={r['result_id']:r for r in results};key=st.selectbox('Registro',list(byid),format_func=lambda k:_date(byid[k]['day'])+' · '+byid[k]['path'][-1],key='rplus_edit_select');r=byid[key]
        topics={**catalog};current=next((tid for tid,path in topics.items() if path==r['path']),None)
        if current is None:current='historical';topics[current]=r['path']
        choices=sorted(topics,key=lambda tid:topics[tid])
        with st.form('rplus_edit_form_'+key):
            topic=st.selectbox('Tema',choices,index=choices.index(current),format_func=lambda tid:_label(topics[tid]),key='rplus_edit_topic_'+key)
            recorded=st.date_input('Data',date.fromisoformat(r['day']),max_value=today_local(),format='DD/MM/YYYY')
            a,b=st.columns(2,gap='medium')
            with a:n=st.number_input('Questões',1,1000,r['questions'])
            with b:correct=st.number_input('Acertos',0,1000,r['correct'])
            source=st.text_input('Origem',value=r['source'])
            save=confirm_submit('Salvar correção R+',action_key='rplus_edit_submit',details='O registro anterior ficará no histórico de versões.')
        if save:
            try:
                notify_success(rplus.save_result(topics[topic],recorded.isoformat(),int(n),int(correct),source,view['planning_token'],result_id=key,expected_version=r['version']),'Registro R+ corrigido.');st.rerun()
            except ValueError as exc:st.error(str(exc))
        if confirm_button('Desconsiderar registro R+',action_key='rplus_void',details='Não apaga o histórico: retira apenas este resultado dos totais R+.'):
            try:notify_success(rplus.void_result(key,r['version'],view['planning_token']),'Registro R+ desconsiderado.');st.rerun()
            except ValueError as exc:st.error(str(exc))


def render_rplus(service):
    day=today_local().isoformat();view=service.overview(day);rplus=RPlusService(service);settings=rplus.settings();results=rplus.results();catalog=_catalog(view)
    schedule=rplus.plan(view);planned=schedule[0] if schedule else None
    with st.container(border=True,key='bento-rplus-overview'):
        st.subheader('Treino complementar R+')
        st.write(f"{settings.sessions_per_week} {'treino' if settings.sessions_per_week==1 else 'treinos'} por semana · {settings.questions} questões por treino" if settings.sessions_per_week else 'Treino complementar pausado.')
        st.caption('Resultados e carga separados do acesso direto.')
        if planned:
            st.write(f"**{_date(planned['date'])} · {planned['path'][-1]} · {planned['questions']} questões**")
            if planned['related']:st.caption('Conteúdo relacionado: '+', '.join(p[-1] for p in planned['related'])+'.')
            with st.expander('Por que este tema?'):
                st.write('Incidência de acesso direto: '+_incidence(planned))
                if planned['r1_rate'] is not None:st.write(f"Acerto objetivo R1: {planned['r1_rate']:.0%} em {planned['r1_n']} questões.")
                if planned['rplus_n']:st.write(f"Histórico R+: {planned['rplus_rate']:.0%} em {planned['rplus_n']} questões (base separada).")
                if planned['available'] is None:st.caption('Disponibilidade no seu banco R+ ainda não informada. Use as referências ou filtre o banco pelo tema.')
                else:st.caption(f"Disponibilidade informada: {planned['available']} questões R+.")
                for ref in planned['references']:
                    st.markdown(f"[{ref['label']}]({ref['url']}) · questão(ões) "+', '.join(map(str,ref['questions'])))
        elif settings.sessions_per_week:
            st.info('Nenhum treino adicional indicado nesta janela. Confira incidência, disponibilidade e capacidade; o plano principal continua normalmente.')
    if schedule:
        with st.expander('Próximas quatro semanas'):
            st.dataframe([{'Data':_date(r['date']),'Tema':_label(r['path']),'Questões R+':r['questions']} for r in schedule],hide_index=True,width='stretch')
            st.caption('Previsão recalculada com a rotina e os resultados; treinos não feitos não acumulam para outras semanas.')
    _record(rplus,view,catalog,settings,planned)
    _history(rplus,view,results,catalog)
    _settings(rplus,view,settings)
    _source_settings(rplus,view,catalog)
    with st.expander('Fontes e critério da seleção'):
        st.caption('A amostra pública confirma presença de conteúdos em R+, mas não representa todo o banco. A incidência de acesso direto vem das suas instituições selecionadas, e erros R+ não viram erros R1.')
        st.markdown('[Provas FMUSP 2026](https://www.fuvest.br/residencia-medica-provas-e-gabarito/) · [Acervo FMUSP 2025](https://www.fuvest.br/acervo-residencia-coreme-sp-2025/)')
        st.markdown('[Pesquisa sobre transferência de aprendizagem](https://pubmed.ncbi.nlm.nih.gov/20804289/)')
        mapped=rplus.sources(view['states'])
        if mapped:
            st.dataframe([{'Tema':_label(r['path']),'Edições públicas':', '.join(str(n) for n in sorted({x['year'] for x in r['references']})),
                'Disponibilidade R+':r['available'],'Fonte':r['source']} for r in mapped],hide_index=True,width='stretch')
