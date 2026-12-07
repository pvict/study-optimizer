"""Formulário e confirmação de estudo; persistência e validação pertencem ao serviço/modelo."""
from .ui_help import explain
from .action_feedback import confirm_button,confirm_submit,notify_success

import time
import uuid
import streamlit as st
from .planner_service import today_local
from .study_models import StudyEntry
from .topic_picker_ui import pick_topic
from .study_activity_ui import render_result_feedback
from .study_errors_ui import render_quick_error
from .balanced_reviews import review_parts
from .topic_catalog import is_practice_topic
from .study_components import render_bank_scope


def entry_validation(entry):
    """Apresenta o erro do modelo no campo correspondente, sem outra regra de validade."""
    try:entry.validate()
    except ValueError as exc:
        if entry.correct is not None and entry.correct>entry.questions:
            return {'correct':f'Acertos não podem passar de {entry.questions}.'}
        if entry.confident_correct is not None and entry.correct is not None and entry.confident_correct>entry.correct:
            return {'confident':f'Convicção não pode passar dos {entry.correct} acertos.'}
        return {'general':str(exc)}
    return {}


def first_block_action(item,day,strategy):
    if strategy=='balanced_v2' and item.get('review_kind') in {'lot_only','combined'}:
        parts=review_parts(item,day)
        if parts['lots']:return {'kind':'lot','entry':parts['lots'][0]}
        return {'kind':'record','topic_id':item['topic_id'],'questions':parts['complement'],'mode':'mistas'}
    if item.get('review_kind')=='lot_only':
        lots=[r for r in item.get('pending_reviews',[]) if r['due_date']<=day]
        if lots:return {'kind':'lot','entry':lots[0]}
        return {'kind':'record','topic_id':item['topic_id'],'questions':item['questions'],'mode':'mistas'}
    mode='mistas' if item['new_questions'] and item['repeat_questions'] else 'repetidas' if item['repeat_questions'] else 'novas'
    return {'kind':'record','topic_id':item['topic_id'],'questions':item['questions'],'mode':mode}


def _next(action,go_record,go_review):
    if action['kind']=='lot':go_review(action['entry'])
    else:go_record(action['topic_id'],action['questions'],action['mode'])


def _detach_review():
    """Muda apenas o rascunho; as contagens enviadas pelo formulário permanecem."""
    st.session_state.pop('study_review_of',None)
    st.session_state['study_mode']='mistas'


def _updated_day_capture(service,view=None):
    """Atualize só uma proposta já mostrada, sem criar um plano novo na tela de registro."""
    view=view or service.overview(today_local().isoformat())
    if view['plan'].get('daily_anchor_id'):
        # O resultado foi guardado antes da captura. Uma corrida de outra
        # tela não pode transformar um salvamento bem-sucedido em erro.
        try:service.agenda.remember(view)
        except ValueError:pass
    return view


QUICK_FIELDS=('study_n','study_correct','study_confident','study_mode','study_date','study_duration','study_cards_created')


def _keep_quick_fields():
    st.session_state['study_quick_fields']={key:st.session_state[key] for key in QUICK_FIELDS if key in st.session_state}


def _discard_quick():
    st.session_state.pop('study_confirm_entry',None)
    st.session_state.pop('study_quick_fields',None)
    st.session_state.pop('study_saved',None)
    st.session_state['study_quick']=False
    st.session_state['adaptive_view']=st.session_state.pop('study_origin','Meu dia')


def _advanced_from_quick():
    _keep_quick_fields()
    st.session_state.pop('study_confirm_entry',None)
    st.session_state['study_quick']=False


def _save_result(service,entry,selected,editing=None):
    sid=editing['session_id'] if editing else st.session_state.setdefault('study_entry_id',uuid.uuid4().hex)
    notify_success(service.save_entry(entry,sid,editing['version'] if editing else 0),'Resultado registrado.')
    st.session_state['last_study_mode']=entry.mode
    st.session_state['study_saved']={'topic':entry.path[-1],'topic_id':selected,'session_id':sid}
    for key in ('study_edit','study_entry_id','study_correct','study_percent','study_confident','study_review_of',
                'study_cards_created','study_quick_fields','study_confirm_entry'):
        st.session_state.pop(key,None)
    st.session_state['study_saved_toast']=True
    st.rerun()


def _confirm_quick(service,pending):
    entry=pending['entry']
    st.subheader('Conferir registro')
    st.write(entry.path[-1])
    quantity,accuracy,conviction=st.columns(3)
    quantity.metric('Questões',entry.questions)
    accuracy.metric('Acertos',entry.correct)
    conviction.metric('Com convicção','—' if entry.confident_correct is None else entry.confident_correct)
    st.caption('/'.join(reversed(entry.day.split('-')))+' · '+{'novas':'Novas','repetidas':'Repetidas','mistas':'Mistas'}[entry.mode])
    if entry.cards_created:st.caption(f'{entry.cards_created} flashcards criados.')
    if entry.review_of:st.caption('Revisão vinculada ao lote selecionado.')
    with st.container(key='ritmo_record_actions',horizontal=True,horizontal_alignment='right'):
        if st.button('Voltar',key='study_quick_back'):
            st.session_state.pop('study_confirm_entry',None)
            st.rerun()
        if st.button('Salvar resultado',key='action_confirm',type='primary'):
            if (pending['token']!=service.agenda.token() or pending['day']!=today_local().isoformat()
                    or time.monotonic()-pending['created']>600):
                st.error('Os dados foram atualizados. Volte e revise o registro antes de salvar.')
                return
            try:_save_result(service,entry,pending['selected'],pending.get('editing'))
            except (ValueError,OSError) as exc:st.error(str(exc))


def render_registration(service,go_record,go_review,back_to_plan,edit_entry,*,compact=False):
    pending=st.session_state.get('study_confirm_entry') if compact else None
    if pending:
        _confirm_quick(service,pending)
        return
    st.session_state.update(st.session_state.pop('study_quick_fields',{}))
    if 'study_mode' not in st.session_state:
        previous=[r for r in service.store.active(today_local().isoformat()) if r['entry']['kind']=='bloco']
        st.session_state['study_mode']=max(previous,key=lambda r:r['id'])['entry']['mode'] if previous else 'novas'
        st.session_state['last_study_mode']=st.session_state['study_mode']
    saved=st.session_state.get('study_saved')
    if saved:
        st.subheader('Registro concluído')
        st.write(saved['topic'])
        question_view=_updated_day_capture(service)
        plan=question_view['plan']
        summary=f"Salvo. Hoje: {plan['done_questions']} de {plan['target_questions']}." if plan['target_questions'] else f"Salvo. Hoje: {plan['done_questions']} questões · sem meta de blocos."
        st.html('<div class="o-record-saved"><strong>'+summary+'</strong></div>')
        st.session_state.pop('study_saved_toast',False)  # toast central de gravação
        if plan['items']:
            action=first_block_action(plan['items'][0],question_view['date'],question_view['profile']['review_strategy'])
            if st.button('Próximo bloco',key='study_next_block',type='primary',width='stretch'):
                _next(action,go_record,go_review)
                st.rerun()
        elif plan.get('optional_items'):
            st.caption('Não há outros blocos obrigatórios. Os temas opcionais continuam disponíveis no plano de hoje.')
        else:st.caption('Sem outros blocos hoje.')
        if st.button('Voltar ao plano',key='study_back_to_plan',type='secondary' if plan['items'] else 'primary',width='stretch'):
            if compact:_discard_quick()
            else:back_to_plan()
            st.rerun()
        render_result_feedback(question_view,saved.get('session_id'))
        from .error_cards_service import ErrorCardsService
        queue=ErrorCardsService(service.repository).overview(question_view=question_view)
        event=next((r for r in service.store.active(today_local().isoformat()) if r['session_id']==saved.get('session_id')),None)
        if event and event['entry'].get('cards_created',0):
            count=event['entry']['cards_created']
            if saved['session_id'] in queue['created_session_ids']:
                st.success(f'{count} flashcards criados neste bloco foram incluídos na sua fila de cards de erros. A carga diária foi mantida.')
            else:st.caption(f'{count} flashcards criados neste bloco já estão abrangidos pelo retrato de cards importado; não foram somados outra vez.')
        if compact:
            if st.button('Ver resultado completo e anotar erro',key='study_quick_result_details',type='tertiary'):
                _advanced_from_quick()
                st.rerun()
            return
        render_quick_error(service,saved.get('session_id'))
        st.button('Registrar outro estudo',key='study_another_entry',on_click=go_record,args=(saved['topic_id'],20))
        return
    topics=service.registration_catalog(today_local().isoformat())
    if not topics:
        st.info('Importe um relatório Qbank em Configuração e dados para reconhecer os temas.')
        return
    lookup={t['topic_id']:t for t in topics}
    manual=st.session_state.get('adaptive_topic') not in lookup
    if st.session_state.get('adaptive_topic') not in lookup:
        st.session_state['adaptive_topic']=next((t['topic_id'] for t in topics if t.get('is_leaf',True)),next(iter(lookup)))
    editing=st.session_state.get('study_edit')
    old=lookup.get(st.session_state.get('adaptive_topic')) if editing else None
    subject=st.container(key='record-subject')
    if st.session_state.get('study_review_of') and st.session_state.get('adaptive_topic') in lookup:
        chosen=lookup[st.session_state['adaptive_topic']]
    elif old and not is_practice_topic(old):
        chosen=old
        st.caption('Corrigindo registro agregado antigo: '+ ' › '.join(old['path'])+'. O caminho será preservado; novos blocos usam temas específicos.')
    elif compact and not manual:
        chosen=lookup[st.session_state['adaptive_topic']]
    elif not compact and is_practice_topic(lookup.get(st.session_state.get('adaptive_topic'),{})):
        with st.expander('Trocar tema'):
            chosen=pick_topic(topics,'record',st.session_state.get('adaptive_topic'))
    else: chosen=pick_topic(topics,'record',st.session_state.get('adaptive_topic'))
    if not chosen: return
    selected=chosen['topic_id']
    with subject:
        if compact:st.caption('Resultados do estudo')
        st.subheader(chosen['path'][-1])
        if len(chosen['path'])>1 and not compact:st.caption(' › '.join(chosen['path'][:-1]))
    if chosen.get('group_members'):
        st.info('Bloco conjunto. O resultado será guardado nesta categoria, sem atribuir acertos ou domínio a cada filho.')
        with st.expander('Subtemas deste bloco'):
            depth=len(chosen['theme_path']) if chosen.get('fragment_group') else len(chosen['path'])
            for path in chosen['group_member_paths']: st.write(' › '.join(path[depth:]))
    render_bank_scope(chosen,service.store.profile()['profile']['min_block'])
    review_parent=st.session_state.get('study_review_of');review_available=None
    if review_parent:
        from .review_queue import review_queue
        active=service.store.active(today_local().isoformat())
        review_available=next((r['questions'] for r in review_queue(active) if r['session_id']==review_parent),0)
        if editing and editing['entry'].get('review_of')==review_parent:review_available+=editing['entry']['questions']
        st.info(f'Este retorno tem {review_available} questões disponíveis. Registre apenas respostas deste lote.')
        explain('Se fez outra lista do tema, use “Esta foi uma lista do tema” para manter as contagens sem esse vínculo.')
    form_section=st.container()
    if compact:
        kind,method='bloco','acertos'
    else:
        alternate=st.session_state.get('study_kind') not in (None,'bloco') or st.session_state.get('study_method')=='percentual'
        with st.expander('Outras formas de registrar',expanded=alternate):
            kinds={'bloco':'Bloco de questões','acumulado':'Total acumulado','contato':'Estudo sem questões'}
            kind=st.segmented_control('Tipo de registro',list(kinds),format_func=kinds.get,key='study_kind',default='bloco',required=True,width='stretch')
            method=st.radio('Como informar o rendimento?',['acertos','percentual'],format_func={'acertos':'Quantidade de acertos','percentual':'Só tenho o percentual aproximado'}.get,horizontal=True,key='study_method') if kind!='contato' else 'acertos'
            if kind=='acumulado': st.caption('Este total ficará separado dos blocos e PDFs para evitar contar o mesmo estudo duas vezes.')
    editing=st.session_state.get('study_edit')
    with form_section:
        if kind!='bloco':st.markdown('**'+kinds[kind]+'**')
        if editing:st.caption('Correção de um lançamento. A versão anterior será preservada.')
    with form_section,st.form('study_entry',border=not compact,enter_to_submit=not compact):
        if kind!='contato':
            fields=st.columns(3 if method=='acertos' else 2)
            left,right=fields[:2]
            n=left.number_input('Questões feitas',min_value=1,max_value=1000000,value=20,key='study_n')
            correct=right.number_input('Acertos',min_value=0,max_value=1000000,value=None,key='study_correct') if method=='acertos' else None
            correct_hint=right.empty()
            percent=right.number_input('Percentual aproximado de acerto',min_value=0.,max_value=100.,value=None,key='study_percent') if method=='percentual' else None
            confident=fields[2].number_input('Com convicção (opcional)' if compact else 'Acertos com convicção',min_value=0,max_value=1000000,value=None,key='study_confident') if method=='acertos' else None
            confident_hint=fields[2].empty() if method=='acertos' else None
            if service.store.profile()['profile'].get('return_mode')=='theme':
                explain('Acerto por acaso fica fora da convicção. Os resultados orientam a próxima revisão do tema; os lotes de sete dias ficam apenas como referência. Deixe vazio se não souber.')
            else:
                explain('Acerto por acaso fica fora da convicção. Erros e chutes retornam para revisão em 7 dias. Deixe vazio se não souber.')
        else: n,correct,percent,confident=0,None,None,None
        cards_created=0
        card_eligible=kind=='bloco' and is_practice_topic(chosen) and not chosen.get('fragment_group')
        if card_eligible and not compact:
            with st.expander('Flashcards criados (opcional)'):
                cards_created=st.number_input('Quantos cards você criou?',0,5000,0,key='study_cards_created')
                st.caption('Somente cards novos deste bloco.')
        with st.expander('Data, tipo e anotações' if compact else 'Data, modalidade e detalhes'):
            day=st.date_input('Data do estudo ou corte do acumulado',value=today_local(),max_value=today_local(),key='study_date',format='DD/MM/YYYY',help='O dia de estudo vai das 04h até antes das 04h do dia seguinte, no horário de Brasília. Registros anteriores mantêm a data informada.')
            mode=st.selectbox('Essas questões eram',['novas','repetidas','mistas'],format_func={'novas':'Novas para mim','repetidas':'Questões que já fiz antes','mistas':'Mistura ou não sei separar'}.get,key='study_mode') if kind!='contato' else 'mistas'
            duration=st.number_input('Minutos gastos neste estudo',min_value=0.1,max_value=1440.,value=None,key='study_duration')
            last=st.text_input('Último contato conhecido no acumulado (AAAA-MM-DD)',key='study_last_contact') if kind=='acumulado' else None
            if compact and card_eligible:
                cards_created=st.number_input('Flashcards criados (opcional)',0,5000,0,key='study_cards_created')
            if compact:
                advanced=st.form_submit_button('Registro avançado',key='study_quick_advanced',type='tertiary')
        result_label='Contato sem questões' if kind=='contato' else f'{correct}/{n} acertos' if correct is not None else f'Acerto aproximado: {percent}%' if percent is not None else 'Acertos não informados'
        detail=f"Tema: {chosen['path'][-1]} · Data: {day.strftime('%d/%m/%Y') if day else 'não informada'}\n\n{n} questões · {result_label}"
        if confident is not None:detail+=f' · {confident}/{n} com convicção'
        if cards_created:detail+=f' · {cards_created} novos flashcards'
        members=chosen['group_member_paths'] if chosen.get('fragment_group') else []
        if members:
            detail+='\n\nSubtemas: '+' · '.join(' › '.join(p[len(chosen['theme_path']):]) for p in members)
        detail+='\n\nO resultado atualizará o desempenho e as próximas revisões.'
        review_error=(f'Você informou {n} questões, mas este retorno tem apenas {review_available} disponíveis. Se fez uma lista do tema, escolha “Esta foi uma lista do tema” abaixo. Os valores digitados serão mantidos.'
                      if review_available is not None and n>review_available else None)
        general_hint=st.empty()
        entry=StudyEntry(lookup[selected]['path'],day.isoformat() if day else '',int(n),int(correct) if correct is not None else None,percent,kind,mode,duration,last or None,
                         confident_correct=int(confident) if confident is not None else None,review_of=st.session_state.get('study_review_of'),cards_created=int(cards_created),fragment_members=members)
        def validate():
            errors=entry_validation(entry)
            if review_error and not errors:errors={'general':review_error}
            if 'correct' in errors:correct_hint.error(errors['correct'])
            elif 'confident' in errors:confident_hint.error(errors['confident'])
            elif errors:general_hint.error(errors['general'])
            return not errors
        if compact:
            with st.container(key='ritmo_record_actions',horizontal=True,horizontal_alignment='right'):
                cancel=st.form_submit_button('Cancelar',key='study_quick_cancel')
                submitted=st.form_submit_button('Revisar registro',key='study_quick_review',type='primary')
        else:
            submitted=confirm_submit('Salvar resultado e atualizar meu plano',type='primary',action_key='study_registration_ui_129',details=detail,validate=validate)
        if review_parent and not editing:
            st.caption('Listas não encerram lotes vinculados.')
            st.form_submit_button('Esta foi uma lista do tema',key='study_detach_review',on_click=_detach_review)
    if compact:
        if cancel:
            _discard_quick()
            st.rerun()
        if advanced:
            _advanced_from_quick()
            st.rerun()
        if submitted and validate():
            _keep_quick_fields()
            st.session_state['study_confirm_entry']={'entry':entry,'selected':selected,'token':service.agenda.token(),
                                                    'day':today_local().isoformat(),'created':time.monotonic(),'editing':editing}
            st.rerun()
        return
    if submitted:
        if validate():_save_result(service,entry,selected,editing)
        return
    if editing or review_parent:st.button('Registrar outro estudo',on_click=go_record,args=(selected,20))
    with st.expander('Importar vários resultados de uma vez'):
        st.write('CSV/TSV de blocos ou acumulados, ou tabela colada. Use id_sessao para identificar cada lançamento; reimportar o mesmo arquivo não duplica o histórico. Acertos e percentual são alternativas.')
        template='id_sessao;tema;data;tipo;modalidade;questoes;acertos;percentual;minutos;ultimo_contato;versao;acertos_conviccao;revisao_de;cards_criados\n'
        st.download_button('Baixar cabeçalho da tabela',template.encode('utf-8-sig'),'resultados_modelo.csv','text/csv')
        upload=st.file_uploader('Resultados CSV ou TSV',type=['csv','tsv'],key='study_upload')
        pasted=st.text_area('Ou cole a tabela de resultados',key='study_paste')
        if confirm_button('Importar resultados',disabled=not upload and not pasted.strip(),action_key='study_registration_ui_154'):
            text=upload.getvalue().decode('utf-8-sig') if upload else pasted
            count=notify_success(service.import_text(text),'Importação processada.')
            _updated_day_capture(service)
            st.session_state['adaptive_notice']=f'{count} lançamentos processados. Reenvios idênticos foram reconhecidos.'
            st.rerun()
    with st.expander('Corrigir ou desconsiderar um lançamento'):
        active=service.store.active(today_local().isoformat())
        if active:
            by_id={s['session_id']:s for s in active}
            chosen=st.selectbox('Registro',list(by_id),format_func=lambda key:f"{by_id[key]['entry']['day']} · {' → '.join(by_id[key]['entry']['path'])} · {by_id[key]['entry']['questions']} questões")
            event=by_id[chosen]
            st.caption('Desconsiderar remove a contribuição do cálculo, preservando o histórico.')
            st.button('Editar este lançamento',on_click=edit_entry,args=(event,))
            if confirm_button('Desconsiderar este lançamento',action_key='study_registration_ui_167'):
                notify_success(service.store.void(chosen,event['version']),'Alterações salvas.')
                _updated_day_capture(service)
                st.session_state['adaptive_notice']='Lançamento desconsiderado. O histórico foi preservado.'
                st.rerun()
