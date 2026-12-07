"""Pequeno painel acionável da Home; análise completa continua no menu Atenção."""
from html import escape

import streamlit as st

from .action_feedback import confirm_button,notify_success
from .home_priorities import priority_analysis,block_offer,reserve_block
from .study_navigation_ui import go_view
from .study_attention_ui import _open_topic
from .models import normalize_path


def _add(service,view,row,questions):
    try:
        notify_success(reserve_block(service,view,row,questions),'Reforço incluído nos blocos de hoje, sem aumentar a meta.')
        st.session_state['show_pending_today_blocks']=True
        st.session_state['adaptive_notice']='Reforço incluído nos blocos de hoje. A meta não aumentou.'
    except ValueError as exc:st.session_state['adaptive_error']=str(exc)


def _evidence(row):
    labels=[]
    if row['full_results']:
        n=row['full_results'];labels.append(f"{n} "+('simulado completo' if n==1 else 'simulados completos'))
    if row['area_results']:
        n=row['area_results'];labels.append(f"{n} "+('treino por área' if n==1 else 'treinos por área'))
    if labels:
        counts=[]
        if row['known_errors']:
            n=row['known_errors'];counts.append(f"{n} "+('erro com contagem informada' if n==1 else 'erros com contagem informada'))
        if row['unknown_error_results']:
            n=row['unknown_error_results'];counts.append(f"{n} "+('resultado sem número de erros do tema' if n==1 else 'resultados sem número de erros do tema'))
        yield 'Erros registrados em '+' e '.join(labels)+' · '+'; '.join(counts)+'.'
    if row['incidence_low_practice'] or row.get('incidence_gap'):
        sources=[f"{i['value']:g}"+('%' if i['unit']=='percentual' else ' questões')+' em '+', '.join(i['institutions'])
                 for i in row['incidences'] if i['exact'] and i['value']>0]
        text=('Alta incidência' if row['incidence_low_practice'] else 'Incidência específica registrada')+' e '+('sem questões registradas' if row['never_practiced'] else 'pouca prática')
        if sources:text+=' · '+'; '.join(sources[:2])+(' (outras fontes em Temas em atenção)' if len(sources)>2 else '')
        yield text+'.'


def _planned_action(view,row,go_record):
    item=next((i for i in view['plan']['items'] if i['topic_id']==row['topic_id']),None)
    if item and item.get('review_kind') not in {'lot_only','combined'} and item.get('questions'):
        mode='mistas' if item.get('manual_pending') or item.get('new_questions') and item.get('repeat_questions') else 'repetidas' if item.get('repeat_questions') else 'novas'
        st.button('Registrar bloco previsto',key='home_priority_record_'+row['topic_id'],on_click=go_record,
                  args=(item['topic_id'],item['questions'],mode))


def _set_details(expanded):
    st.session_state['home_priority_expanded']=expanded


def render_home_priorities(service,view,results,go_record):
    stamp=(view['date'],view['planning_token'])
    cached=st.session_state.get('home_priority_cache',{})
    if cached.get('stamp')!=stamp or 'analysis' not in cached:
        cached={'stamp':stamp,'analysis':priority_analysis(view,service.guide.datasets(),results,service.agenda.records())}
        st.session_state['home_priority_cache']=cached
    analysis=cached['analysis'];rows=analysis['highlights']
    if not rows and not analysis['areas'] and not analysis['errors']:return
    with st.container(border=True,key='bento_home_priorities'):
        expanded=st.session_state.get('home_priority_expanded',False)
        with st.container(key='bento_home_priorities_summary'):
            summary,control=st.columns([5,2],gap='small',vertical_alignment='center')
            with summary:
                st.subheader('Prioridades para as provas')
                if expanded and analysis['areas']:
                    area=analysis['areas'][0]
                    st.caption(f"Foco: {area['area']} · {area['correct']}/{area['questions']} acertos ({area['correct']/area['questions']:.0%})")
                elif expanded and rows:
                    st.caption(f"{len(rows)} {'tema em destaque' if len(rows)==1 else 'temas em destaque'} para reforçar.")
                elif expanded:
                    st.caption('Veja os erros registrados nas provas e nos treinos.')
            with control:
                st.button('Mostrar menos' if expanded else 'Mostrar mais',key='home_priority_toggle',
                          icon=':material/expand_less:' if expanded else ':material/expand_more:',width='content',
                          on_click=_set_details,args=(not expanded,))
        if not expanded:return
        st.divider()
        if analysis['areas']:
            exams=analysis['areas'][0]['exams']
            st.caption(f"Foco calculado a partir de {exams} {'prova completa' if exams==1 else 'provas completas'} com dados.")
        st.caption('Erros recorrentes e temas incidentes com pouca prática. Use os resultados para escolher o próximo treino.')
        for row in rows:
            path=row['path'];key=row['topic_id'];offer=block_offer(view,row)
            st.html('<div><strong>'+escape(' › '.join(path))+'</strong></div>')
            for label in _evidence(row):st.caption(label)
            if row.get('post_error_questions'):
                st.caption(f"Prática após o último erro: {row['post_error_correct']}/{row['post_error_questions']} acertos em questões novas ou mistas.")
            status=offer['status'];dose=offer['questions']
            if status=='disponivel':
                confirm_button(f'Adicionar {dose} questões hoje',key='home_priority_add_'+key,
                    action_key='home_priority_add_'+key,on_click=_add,args=(service,view,row,dose),
                    details=f"{' › '.join(path)} · {dose} questões. Só serão reservadas se houver espaço na meta, sem retirar outros blocos.")
            elif status=='planejado':
                st.caption('Já nos blocos de hoje'+(' (tema agrupado).' if normalize_path(path)!=normalize_path(offer['existing']) else '.'))
                _planned_action(view,row,go_record)
            elif status=='opcional':
                st.caption('Já nos blocos opcionais do plano de hoje.')
            elif status=='reservado':
                st.caption('Já tem reserva para '+ '/'.join(reversed(offer['date'].split('-')))+'.')
                st.button('Ver agenda',key='home_priority_calendar_'+key,on_click=go_view,args=('Plano de questões','Calendário'))
            elif status=='feito':st.caption('Já houve registro ou conclusão deste tema hoje.')
            else:
                st.caption({'protegido':'A programação de hoje é protegida.','grupo':'Tema está agrupado no plano.','indisponivel':'Há um retorno adiado ou uma troca ativa para este tema.'}.get(status,'Sem vaga livre nos limites de hoje.'))
                st.button('Abrir tema',key='home_priority_open_'+key,on_click=_open_topic,args=(path,))
        with st.expander('Análise completa dos erros e das áreas'):
            if analysis['areas']:
                st.dataframe([{'Área':a['area'],'Acertos':a['correct'],'Questões válidas':a['questions'],
                               'Acerto (%)':round(100*a['correct']/a['questions'],1),'Provas':a['exams']} for a in analysis['areas']],
                             hide_index=True,width='stretch')
            if analysis['errors']:
                st.dataframe([{'Tema':' › '.join(r['path']),'Erros informados':r['known_errors'] or None,
                    'Resultados sem contagem':r['unknown_error_results'],'Provas':r['full_results'],'Treinos':r['area_results'],
                    'Último erro':r['last_error'],'Prática após o erro':r['post_error_questions']} for r in analysis['errors']],
                    hide_index=True,width='stretch')
            st.caption('Erros informados não são uma taxa de erro por tema. Os acertos por área consideram até três provas completas recentes com dados.')
        st.button('Ver todos os temas em atenção',key='home_priority_attention',on_click=go_view,args=('Plano de questões','Temas em atenção'))
