"""Painel de atenção e lacunas de cobertura."""
import hashlib
from html import escape
from inspect import signature
import json

import streamlit as st

from .attention_priority import FOCUS_LIMIT,HALF_LIFE_DAYS,RECENT_DAYS,rank_attention
from .study_attention import GROUPS,HIGH_INCIDENCE,attention_overview,attention_filter,attention_table
from .ui_help import explain


TABLE_OPTIONS={'placeholder':'—'} if 'placeholder' in signature(st.dataframe).parameters else {}


def _open_topic(path):
    from .study_tables_ui import _clear_filters
    from .study_navigation_ui import go_view
    _clear_filters()
    st.session_state['statistics_search']=' → '.join(path)
    st.session_state['statistics_area']=path[0]
    st.session_state['statistics_focus']='Todos os temas'
    st.session_state['topics_tabs']='Desempenho dos temas'
    go_view('Plano de questões','Temas e estatísticas')


def _focus_card(row, today_topics, reservations, go_record):
    topic = row['topic_id']
    rank = row['study_rank']
    first = rank == 1
    source = next((i for i in row['incidences'] if i['exact']), None)
    metrics = [('Questões no app', str(row['recorded_attempts']))]
    if source is not None:
        incidence = f"{source['value']:g}".replace('.', ',')
        incidence += '%' if source['unit'] == 'percentual' else ' questão' if source['value'] == 1 else ' questões'
        metrics.append(('Incidência nas bancas', incidence))
    if row['recent_attempts']:
        metrics.append(('Acertos recentes', f"{row['recent_correct']}/{row['recent_attempts']}"))
    stats = ''.join(
        f'<div><dt>{escape(label)}</dt><dd>{escape(value)}</dd></div>'
        for label, value in metrics
    )
    reasons = list(row['priority_reasons'])
    if topic in today_topics:
        reasons.append('No plano de hoje')
    elif topic in reservations:
        reasons.append('Reserva em ' + '/'.join(reversed(reservations[topic].split('-'))))
    detail = f'<p class="o-attention-reason">{escape(" · ".join(reasons))}</p>' if reasons else ''
    card_type = 'lead' if first else 'item'
    with st.container(key=f'attention-card-{card_type}-{topic}'):
        st.html(
            f'<h3 class="o-attention-name"><span class="o-attention-rank">{rank}.</span>'
            f'{escape(row["path"][-1])}</h3>'
            f'<dl class="o-attention-stats">{stats}</dl>{detail}'
        )
        st.button('Registrar prática', key='attention_focus_record_'+topic, on_click=go_record,
                  args=(topic, row['questions']), type='primary' if first else 'secondary')


def _render_focus(rows, view, go_record):
    focus = [row for row in rows[:FOCUS_LIMIT] if row['study_rank'] is not None]
    with st.container(key='attention-focus-heading'):
        st.subheader('Estude primeiro')
    if not focus:
        st.caption('Registre resultados por tema para receber sugestões com base no seu desempenho.')
        return
    today_topics = {item['topic_id'] for item in view.get('plan', {}).get('items', [])}
    reservations = {row['topic_id']: row['date'] for row in view.get('agenda', {}).get('rows', [])
                    if row.get('remaining', 0) > 0}
    _focus_card(focus[0], today_topics, reservations, go_record)
    with st.container(key='attention-card-grid'):
        for start in range(1, len(focus), 2):
            columns = st.columns(2, gap='medium')
            for column, row in zip(columns, focus[start:start+2]):
                with column:
                    _focus_card(row, today_topics, reservations, go_record)


def render_attention(service,view,day,go_record,*,results=(),records=()):
    model=attention_overview(view,service.guide.datasets(),day)
    with st.container(key='bento-attention'):
        if not model['rows']:
            st.caption('Importe um relatório com temas específicos para cruzar incidência, resultados e contatos.')
            return
        model['rows']=rank_attention(model['rows'],view,day,results,records)
        model['counts']['Atenção']=sum(row['attention'] for row in model['rows'])
        _render_focus(model['rows'],view,go_record)
        with st.expander('Consultar lista completa'):
            _render_attention_catalog(model,go_record)


def _render_attention_catalog(model,go_record):
    with st.container():
        counts=model['counts']
        st.write(f"**{counts['Atenção']} temas em atenção** · {model['incident_unpracticed']} incidentes sem prática")
        if model['max_gap'] is not None:
            count=model['over_gap_count']
            noun='tema' if count==1 else 'temas'
            summary=f"**{count} {noun} há mais de {model['max_gap']} dias sem contato**"
            share=model['over_gap_share']
            if share is not None:
                summary+=' · '+f'{share:.1%}'.replace('.',',')+' da incidência documentada'
            if model['unknown_contact']:
                summary+=f" · {model['unknown_contact']} sem data de contato"
            st.markdown(summary)
        explain('Sem prática significa sem questões registradas nesta base.')
        explain('Próxima revisão mostra o prazo atual por tema; consultar ou abrir um tema não reserva outro bloco hoje.')
        filters,search=st.columns([1,2])
        group=filters.selectbox('Ver temas',GROUPS,key='attention_group')
        if group=='Nunca praticados':explain('Ordem pela importância institucional já calculada no plano; temas com incidência específica vêm primeiro. Sem questões registradas não significa nunca estudado.')
        query=search.text_input('Buscar nos temas de atenção',placeholder='Digite um tema ou parte do caminho',key='attention_search')
        rows=attention_filter(model['rows'],group,query)
        st.caption(f'{len(rows)} de {counts[group]} temas')
        if rows:
            table=[{'Ordem de estudo':row['study_rank'],**details}
                   for row,details in zip(rows,attention_table(rows))]
            config={'Ordem de estudo':st.column_config.NumberColumn(format='%d'),
                    'Questões no app':st.column_config.NumberColumn(format='%d',
                        help='Total de questões nos blocos registrados no app, em todas as modalidades.'),
                    'Dias sem contato':st.column_config.NumberColumn(format='%d dias'),
                    'Fonte da incidência':None,'Por que olhar':None}
            for column in table[0]:
                if column.startswith('Incidência'):
                    config[column]=st.column_config.NumberColumn(
                        format='%.2f%%' if column.startswith('Incidência (%)') else '%d questões',
                        help='Valor específico do tema. — indica ausência de contagem individual; consulte a fonte nos detalhes do tema.')
            fingerprint=hashlib.sha256(json.dumps([r['topic_id'] for r in rows]).encode()).hexdigest()[:16]
            selected=st.dataframe(table,hide_index=True,width='stretch',height=min(350,72+35*len(rows)),
                         column_order=['Ordem de estudo','Tema','Questões no app',*[c for c in table[0] if c.startswith('Incidência')],
                                       'Dias sem contato','Próxima revisão','Acerto','Convicção','Último contato','Caminho'],
                         column_config=config,key='attention_table_'+fingerprint,on_select='rerun',selection_mode='single-row',
                         **TABLE_OPTIONS)
            indexes=selected.selection.rows
            index=indexes[0] if indexes else 0 if len(rows)==1 else None
            if index is None:
                st.caption('Selecione uma linha para abrir ou registrar o tema.')
            elif 0<=index<len(rows):
                row=rows[index]
                st.markdown('**'+table[index]['Caminho']+'**')
                left,right=st.columns(2)
                left.button('Abrir tema',key='attention_open',on_click=_open_topic,args=(row['path'],),width='stretch')
                right.button('Registrar resultado',key='attention_record',on_click=go_record,
                             args=(row['topic_id'],row['questions']),width='stretch',type='primary')
                explain(row['reason'])
                with st.expander('Fonte da incidência deste tema'):
                    st.write(table[index]['Fonte da incidência'])
        else:
            st.info('Nenhum tema neste recorte. Limpe a busca ou escolha Todos para consultar os demais.')
        with st.expander('Como ler os dados e a ordem'):
            st.write(f'Questões no app soma os blocos registrados em todas as modalidades. Acertos recentes usa questões novas e mistas com contagem de acertos nos últimos {RECENT_DAYS} dias.')
            st.write(f'A ordem cruza incidência individual nas bancas e dificuldade nos últimos {RECENT_DAYS} dias. O peso de um resultado cai pela metade a cada {HALF_LIFE_DAYS} dias. Erros em dias ou avaliações diferentes ganham peso. Uma amostra pequena tem menos influência. Temas incidentes com pouca prática também podem aparecer.')
            st.write('Fora do intervalo conta subtemas cujo último contato documentado passou do limite da rotina. A parcela de incidência usa as linhas específicas desses subtemas em relação às linhas de todos os subtemas mapeados, ponderadas pelos pesos das fontes ativas. Temas sem data conhecida ficam fora da contagem de atraso.')
            st.write(f'Pouca prática e alta incidência usa o critério de prática do plano e requer incidência específica, com peso de pelo menos {HIGH_INCIDENCE:.0%} do maior peso entre os temas.')
            st.write('Atenção reúne sinais do plano: dificuldade, revisões previstas, afastamento, temas incidentes sem questões registradas e medições ausentes. Sem contato inclui datas desconhecidas, identificadas sem atraso inventado.')
            st.write('Nunca praticados significa sem questões nos registros disponíveis. Um tema pode já ter contato por cartões. Ausência de registro não prova que você nunca estudou o assunto.')
            st.write('Acerto mostra a base selecionada pelo plano e sua modalidade; novas, mistas, repetidas e acumulados permanecem separados. Percentuais informados sem contagens exatas aparecem como aproximados. Convicção acumulada da Osler não mede acerto de primeira tentativa.')
            st.write('Incidência mostra a quantidade de questões do tema na tabela local. Instituições, data e valores de grupos ficam em Fonte da incidência deste tema. Fontes diferentes aparecem em colunas separadas, sem soma; percentuais mantêm sua unidade. Uma linha de grupo não vira incidência individual. Tabelas conjuntas não são separadas por instituição. Ausência não significa zero; data de PDF ou retrato não é data de estudo.')
            st.write('Recuperar de memória e distribuir contatos no tempo têm apoio experimental; estes intervalos e pesos são uma política operacional, sem calibração pessoal. Amostras pequenas e questões repetidas limitam a interpretação. A meta de 90% não é garantia de aprovação.')
            st.markdown('[Ensaio sobre retenção em educação médica](https://pubmed.ncbi.nlm.nih.gov/19930508/) · [Prática distribuída](https://escholarship.org/uc/item/3rr6q10c) · [Incerteza amostral (NIST)](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm)')
            st.caption('Os parâmetros do app são uma política de planejamento, não coeficientes científicos calibrados para sua aprovação. Consultar o painel não muda as datas nem registra estudo.')
