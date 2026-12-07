"""Etapas do registro por subtema no modal de lista extra."""
from uuid import uuid4

import streamlit as st

from .action_feedback import notify_success
from .grouped_extra import extra_registration_groups,grouped_extra_entries,record_grouped_extra
from .models import normalize_path


def _label(path):
    return ' › '.join(path)


def render_grouped_extra(service,view,day):
    pending=st.session_state.get('ritmo_grouped_extra_review')
    if pending:
        _review(service,pending)
        return
    groups=extra_registration_groups(view)
    if not groups:
        st.info('Nenhum agrupamento com pelo menos dois subtemas disponível.')
        return
    st.session_state.update(st.session_state.pop('ritmo_grouped_extra_fields',{}))
    search=st.text_input('Buscar agrupamento',key='ritmo_grouped_extra_search')
    term=normalize_path([search])[0] if search.strip() else ''
    choices=[group_id for group_id in sorted(groups,key=lambda k: groups[k]['path'])
             if term in normalize_path([_label(groups[group_id]['path'])])[0]]
    if not choices:
        st.info('Nenhum agrupamento corresponde à busca.')
        return
    if len(choices)>8:st.caption('Mostrando os primeiros 8. Digite parte do nome para encontrar outro agrupamento.')
    selected=st.radio('Agrupamento',choices[:8],index=None,key='ritmo_grouped_extra_group',
                      format_func=lambda key:_label(groups[key]['path']))
    if not selected:return
    group=groups[selected]
    members=group['members']
    prefix=f'ritmo_grouped_extra_{selected}_'
    done=st.pills('Subtemas feitos',list(members),selection_mode='multi',key=prefix+'members',
                  format_func=lambda member:_label(members[member][len(group['path']):] or members[member][-1:]))
    if not done:return
    fields=['ritmo_grouped_extra_search','ritmo_grouped_extra_group',prefix+'members',prefix+'mode']
    values={}
    with st.form('ritmo_grouped_extra_form',border=False):
        for member in done:
            st.markdown('**'+members[member][-1]+'**')
            left,middle,right=st.columns(3)
            k_q,k_a,k_c=(prefix+member+suffix for suffix in ('_n','_a','_c'))
            fields.extend((k_q,k_a,k_c))
            n=left.number_input('Questões',min_value=1,max_value=1000000,value=None,key=k_q)
            a=middle.number_input('Acertos',min_value=0,max_value=1000000,value=None,key=k_a)
            c=right.number_input('Com convicção (opcional)',min_value=0,max_value=1000000,value=None,key=k_c)
            values[member]=(n,a,c)
        with st.expander('Modalidade das questões'):
            mode=st.selectbox('Tipo',['mistas','novas','repetidas'],format_func=str.capitalize,key=prefix+'mode')
        submit=st.form_submit_button('Revisar registro',type='primary')
    if not submit:return
    if any(n is None or a is None for n,a,_ in values.values()):
        st.error('Informe questões e acertos para cada subtema selecionado.')
        return
    try:entries=grouped_extra_entries(group,values,day,mode)
    except ValueError as exc:
        st.error(str(exc))
        return
    st.session_state['ritmo_grouped_extra_fields']={key:st.session_state[key] for key in fields}
    st.session_state['ritmo_grouped_extra_review']={
        'group_id':selected,'name':_label(group['path']),'values':values,'day':day,'mode':mode,
        'token':view['planning_token'],'batch_id':uuid4().hex,'entries':entries,
    }
    st.rerun()


def _review(service,pending):
    st.subheader('Conferir registro')
    st.caption(pending['name'])
    entries=[entry for _,entry in pending['entries']]
    q,a=st.columns(2)
    q.metric('Questões',sum(e.questions for e in entries))
    a.metric('Acertos',sum(e.correct for e in entries))
    for entry in entries:
        st.write(f'{entry.path[-1]} · {entry.correct}/{entry.questions} acertos')
    with st.container(key='ritmo_record_actions',horizontal=True,horizontal_alignment='right'):
        if st.button('Voltar',key='ritmo_grouped_extra_back'):
            st.session_state.pop('ritmo_grouped_extra_review',None)
            st.session_state['ritmo_extra_mode']='Registrar agrupamento'
            st.rerun()
        if st.button('Salvar resultados',key='ritmo_grouped_extra_confirm',type='primary'):
            try:
                notify_success(record_grouped_extra(service,pending['group_id'],pending['values'],pending['day'],
                              pending['mode'],pending['batch_id'],pending['token']),'Resultados dos subtemas registrados.')
            except (ValueError,OSError) as exc:
                st.error(str(exc))
                return
            st.session_state.pop('ritmo_grouped_extra_review',None)
            st.session_state.pop('ritmo_grouped_extra_fields',None)
            st.session_state.pop('ritmo_day_panel',None)
            st.session_state['ritmo_show_done']=True
            st.rerun()
