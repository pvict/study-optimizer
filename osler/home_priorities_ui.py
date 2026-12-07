"""Pequeno painel acionável da Home; análise completa continua no menu Atenção."""
from html import escape

import streamlit as st

from .action_feedback import confirm_button,notify_success
from .home_priorities import priority_analysis,block_offer,reserve_block
from .study_navigation_ui import go_view
from .study_attention_ui import _open_topic,priority_topic_actions
from .models import normalize_path


def _add(service,view,row,questions):
    try:
        notify_success(reserve_block(service,view,row,questions),'Reforço incluído nos blocos de hoje, sem aumentar a meta.')
        st.session_state['show_pending_today_blocks']=True
        st.session_state['adaptive_notice']='Reforço incluído nos blocos de hoje. A meta não aumentou.'
    except ValueError as exc:st.session_state['adaptive_error']=str(exc)


def _evidence(row):
    proofs=[]
    if n:=row['full_results']:
        proofs.append(f"{n} "+('simulado completo' if n==1 else 'simulados completos'))
    if n:=row['area_results']:
        proofs.append(f"{n} "+('treino por área' if n==1 else 'treinos por área'))
    if proofs:
        yield 'Onde errou',' e '.join(proofs)
        if n:=row['known_errors']:
            yield 'Erros contados',f'{n} '+('erro' if n==1 else 'erros')
        if n:=row['unknown_error_results']:
            yield 'Sem contagem por tema',f'{n} '+('resultado' if n==1 else 'resultados')
    if row['incidence_low_practice'] or row.get('incidence_gap'):
        for incidence in (i for i in row['incidences'] if i['exact'] and i['value']>0):
            qty=f"{incidence['value']:g}"+('%' if incidence['unit']=='percentual'
                                         else ' questão' if incidence['value']==1 else ' questões')
            yield 'Incidência nas bancas',qty
        yield 'Prática','Sem questões registradas' if row['never_practiced'] else 'Pouca prática registrada'


def _planned_action(view,row,go_record):
    item=next((i for i in view['plan']['items'] if i['topic_id']==row['topic_id']),None)
    if item and item.get('review_kind') not in {'lot_only','combined'} and item.get('questions'):
        mode='mistas' if item.get('manual_pending') or item.get('new_questions') and item.get('repeat_questions') else 'repetidas' if item.get('repeat_questions') else 'novas'
        st.button('Registrar',key='home_priority_record_'+row['topic_id'],on_click=go_record,
                  type='tertiary',args=(item['topic_id'],item['questions'],mode))
        return True
    return False


def _offer_status(row,offer):
    status=offer['status']
    if status=='reservado':
        return 'Já tem reserva para '+ '/'.join(reversed(offer['date'].split('-')))+'.'
    if status=='planejado':
        grouped=normalize_path(row['path'])!=normalize_path(offer['existing'])
        return 'Já nos blocos de hoje'+(' (tema agrupado).' if grouped else '.')
    return {
        'disponivel':'Cabe na carga de hoje.',
        'opcional':'Já nos blocos opcionais do plano de hoje.',
        'feito':'Já houve registro ou conclusão deste tema hoje.',
        'protegido':'A programação de hoje é protegida.',
        'grupo':'Tema está agrupado no plano.',
        'indisponivel':'Há um retorno adiado ou uma troca ativa para este tema.',
    }.get(status,'Sem vaga livre nos limites de hoje.')


def _priority_row(service,view,row,go_record):
    path=row['path'];topic=row['topic_id'];offer=block_offer(view,row)
    status=offer['status'];dose=offer['questions']
    with st.container(key='ritmo_attention_row_home_'+topic):
        with priority_topic_actions(topic,path,'home_priority') as visible:
            if status=='disponivel':
                confirm_button(f'Adicionar {dose}',key='home_priority_add_'+topic,
                    action_key='home_priority_add_'+topic,on_click=_add,args=(service,view,row,dose),
                    type='tertiary',
                    details=f"{' › '.join(path)} · {dose} questões. Só serão reservadas se houver espaço na meta, sem retirar outros blocos.")
            elif status=='reservado':
                st.button('Ver agenda',key='home_priority_calendar_'+topic,on_click=go_view,
                          type='tertiary',args=('Plano de questões','Calendário'))
            elif status!='planejado' or not _planned_action(view,row,go_record):
                st.button('Abrir tema',key='home_priority_open_'+topic,on_click=_open_topic,
                          type='tertiary',args=(path,))
        if not visible:return
        details=list(_evidence(row))
        if row.get('post_error_questions'):
            result=f"{row['post_error_correct']}/{row['post_error_questions']} acertos em questões novas ou mistas"
            details.append(('Prática após o último erro',result))
        details.append(('No plano',_offer_status(row,offer)))
        st.html('<dl class="o-ritmo-attention-stats">'+''.join(
            f'<div><dt>{escape(label)}</dt><dd>{escape(text)}</dd></div>' for label,text in details
        )+'</dl>')


def _set_details(expanded):
    st.session_state['home_priority_expanded']=expanded
    if not expanded:
        for key in list(st.session_state):
            if key.startswith('home_priority_stats_') and key.endswith('_visible'):
                st.session_state.pop(key,None)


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
            with control:
                st.button('Mostrar menos' if expanded else 'Mostrar mais',key='home_priority_toggle',
                          icon=':material/expand_less:' if expanded else ':material/expand_more:',width='content',
                          on_click=_set_details,args=(not expanded,))
        if not expanded:return
        with st.container(key='home_priority_body'):
            for row in rows:_priority_row(service,view,row,go_record)
            analysis_panel=st.expander('Análise dos erros e das áreas',key='home_priority_analysis',on_change='rerun')
            if analysis_panel.open:
                with analysis_panel:_render_analysis(analysis)
            st.button('Ver todos os temas em atenção',key='home_priority_attention',type='tertiary',
                      on_click=go_view,args=('Plano de questões','Temas em atenção'))


def _render_analysis(analysis):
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
