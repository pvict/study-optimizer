"""Atividades do plano original que não são exigidas para cumprir a meta."""
import streamlit as st


def render_optional_balance(item):
    optional=item.get('optional_questions',0)
    if optional:
        st.caption(f"Do bloco original: {item['original_remaining']} restantes · {optional} opcionais além das questões acima.")


def render_optional_blocks(view,go_record,go_review,prefix='today'):
    plan=view['plan']
    mandatory={i['topic_id'] for i in plan['items']}
    rows=[i for i in plan.get('optional_items',[]) if i['topic_id'] not in mandatory]
    if not rows:return
    from .study_registration_ui import first_block_action
    st.subheader('Opcionais do plano original')
    st.caption('Não precisa aumentar sua meta. Se não fizer hoje, os temas continuam no planejamento dos próximos dias.')
    for item in rows:
        with st.container(border=True,key=prefix+'_optional_block_'+item['topic_id']):
            st.markdown('**'+item['path'][-1]+'**')
            n=item['questions']
            st.caption(f"{n} "+('questão opcional' if n==1 else 'questões opcionais'))
            action=first_block_action(item,view['date'],view['profile']['review_strategy'])
            key=prefix+'_optional_'+item['topic_id']
            if action['kind']=='lot' and go_review is not None:
                lot=action['entry']
                st.button('Registrar opcional',key=key,on_click=go_review,
                          args=({**lot,'questions':min(n,lot['questions'])},))
            else:
                mode=action.get('mode','mistas')
                st.button('Registrar opcional',key=key,on_click=go_record,
                          args=(item['topic_id'],action.get('questions',n),mode))
