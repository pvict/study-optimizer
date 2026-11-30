"""Controle de carga: medir, reduzir seletivamente, medir novamente."""
import sqlite3
import streamlit as st

from .action_feedback import confirm_submit,notify_success
from .flashcard_load import load_payload
from .study_agenda import StudyAgenda


def render_load(repo,view,day):
    load=view['load'];latest=load['latest'];sample=load['sample']
    with st.container(border=True,key='fc_load_panel'):
        st.subheader('Carga sustentável de flashcards')
        a,b,c=st.columns(3,gap='medium')
        a.metric('Limite total de respostas/dia',load['limit'])
        b.metric('Programadas/dia',load['scheduled_limit'])
        c.metric('Reserva para retornos/dia',load['return_reserve'])
        if sample:
            st.caption(f"Retornos informados: {load['rate_used']:.0%} ({sample['returns']}/{sample['responses']}) · {sample['created_day']}.")
        else:
            st.caption('Reserva provisória de 30%. Informe suas respostas e retornos para calcular uma referência pessoal.')
        if latest:
            st.write(f"**{load['total_scheduled']:.0f}** revisões programadas/dia estimadas ({latest['forecast_days']} dias) · informado em {latest['created_day']}.")
            if load['excess_daily']:
                st.warning(f"Excesso aproximado de {load['excess_daily']:.0f} revisões programadas/dia. Reduza a carga ativa seletivamente; adiar sozinho não resolve.")
            elif not load['peak_excess']:
                st.success('A média informada cabe na referência; verifique os dias de pico e os retornos reais.')
            if load['peak_excess']:
                st.warning(f"O maior dia informado excede a referência programada em {load['peak_excess']:.0f} revisões. Mesmo uma média baixa não elimina picos.")
            if load['forecast_delta'] is not None:
                st.caption(f"Variação da previsão da plataforma no mesmo horizonte: {load['forecast_delta']:+.0f}/dia. Não é uma medida do efeito causal das suspensões.")
        else:
            st.write('Registre a previsão da plataforma para medir o excesso real.')
        with st.expander('Registrar ou atualizar previsão',expanded=latest is None):
            with st.form('fc_load_form'):
                limit=st.number_input('Limite total de respostas por dia',min_value=1,max_value=10000,value=load['limit'],step=25,key='fc_load_limit')
                horizons=[7,30,60]
                horizon=st.selectbox('Horizonte do gráfico (dias)',horizons,index=horizons.index(latest['forecast_days']) if latest else 1,key='fc_load_horizon')
                daily=st.number_input('Média diária prevista (sem reaprendizagens)',min_value=0,max_value=16000,
                                      value=round(load['forecast_daily']) if latest else None,step=25,key='fc_load_daily')
                peak=st.number_input('Maior barra diária (opcional)',min_value=0,max_value=100000,value=latest.get('peak_daily') if latest else None,step=25,key='fc_load_peak')
                other=st.number_input('Cards de erros/dia fora dessa previsão',min_value=0,max_value=10000,value=load['other_daily'],step=10,key='fc_load_other')
                st.caption('Use zero se seus cards de erros já estiverem incluídos no gráfico. Não conte duas vezes.')
                a,b=st.columns(2,gap='medium')
                responses=a.number_input('Respostas em uma amostra recente',min_value=1,max_value=100000,value=None,step=50,key='fc_load_responses')
                returns=b.number_input('Dessas, retornaram no dia seguinte?',min_value=0,max_value=100000,value=None,step=10,key='fc_load_returns')
                def validate():
                    if daily is None:raise ValueError('Informe a média diária da previsão.')
                    return load_payload(day,limit,horizon,daily*horizon,responses,returns,other_daily=other,peak_daily=peak)
                if confirm_submit('Salvar previsão e limite',key='fc_load_save',action_key='fc_load_save',
                                  details='Registra a estimativa local. Não altera o agendamento da Osler nem a meta de questões.',validate=validate):
                    try:
                        payload={**validate(),'previous_id':latest.get('id') if latest else None}
                        notify_success(StudyAgenda(repo).append(payload,view['planning_token']),'Carga de flashcards registrada.')
                        st.rerun()
                    except (ValueError,sqlite3.Error) as exc:st.error(str(exc))
        if len(load['history'])>1:
            with st.expander('Histórico das previsões'):
                st.dataframe([{'Data':r['created_day'],'Dias':r['forecast_days'],'Previsão média/dia':round(r['forecast_count']/r['forecast_days'],1),
                               'Pico diário':r.get('peak_daily'),'Extras fora do gráfico':r.get('other_daily',0),'Limite total':r['limit'],
                               'Retornos (%)':round(100*r['returns']/r['responses'],1) if r.get('responses') else None}
                              for r in reversed(load['history'])],hide_index=True,width='stretch')
        with st.expander('Como a reserva funciona'):
            st.write('Capacidade programada ≈ limite de respostas × (1 − fração que retorna). É uma aproximação de equilíbrio com retornos recorrentes, não o algoritmo da Osler. Registre nova previsão após suspender; confira picos, tempo de estudo e acertos. O saldo de cartões estudados não estima revisões poupadas.')
