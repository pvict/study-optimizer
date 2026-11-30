"""Carga de revisões declarada pelo usuário, sem estimar economia por card suspenso."""
from math import floor
from .planning import _date

DEFAULT_LIMIT=500
REFERENCE_RATE=.30


def load_payload(day,limit,forecast_days,forecast_count,responses=None,returns=None,*,other_daily=0,peak_daily=None):
    _date(day)
    if type(limit) is not int or not 1<=limit<=10000:
        raise ValueError('Informe um limite diário positivo de respostas em cards.')
    if type(forecast_days) is not int or forecast_days not in {7,30,60}:
        raise ValueError('Escolha um horizonte de 7, 30 ou 60 dias.')
    if type(forecast_count) is not int or not 0<=forecast_count<=1000000:
        raise ValueError('Informe a soma prevista de revisões no horizonte.')
    if type(other_daily) is not int or not 0<=other_daily<=10000:
        raise ValueError('Informe a carga extra diária sem duplicar a previsão.')
    if peak_daily is not None and (type(peak_daily) is not int or not forecast_count/forecast_days<=peak_daily<=100000):
        raise ValueError('O pico diário deve ser igual ou maior que a média prevista.')
    if (responses is None)!=(returns is None) or responses is not None and (
            type(responses) is not int or type(returns) is not int or not 1<=responses<=100000 or not 0<=returns<=responses):
        raise ValueError('Informe as respostas e os retornos da mesma amostra; os retornos não podem exceder as respostas.')
    return {'kind':'flashcard.capacity','created_day':day,'limit':limit,'forecast_days':forecast_days,
            'forecast_count':forecast_count,'responses':responses,'returns':returns,'other_daily':other_daily,'peak_daily':peak_daily}


def load_report(records,as_of):
    _date(as_of)
    history=[r for r in records if r.get('kind')=='flashcard.capacity' and r['created_day']<=as_of]
    latest=history[-1] if history else None
    # Uma previsão posterior sem amostra não apaga o último valor, mas mostra a data.
    sample=next((r for r in reversed(history) if r.get('responses')),None)
    rate=sample['returns']/sample['responses'] if sample else REFERENCE_RATE
    limit=latest['limit'] if latest else DEFAULT_LIMIT
    scheduled=floor(limit*(1-rate)+1e-9)
    forecast=latest['forecast_count']/latest['forecast_days'] if latest else None
    previous=next((r for r in reversed(history[:-1]) if r['forecast_days']==latest['forecast_days']),None) if latest else None
    before=previous['forecast_count']/previous['forecast_days'] if previous else None
    other=latest.get('other_daily',0) if latest else 0
    peak=latest.get('peak_daily') if latest else None
    return {'limit':limit,'scheduled_limit':scheduled,'return_reserve':limit-scheduled,
            'observed_rate':rate if sample else None,'rate_used':rate,'sample':sample,
            'forecast_daily':forecast,'previous_daily':before,'forecast_delta':forecast-before if before is not None else None,
            'other_daily':other,'total_scheduled':forecast+other if forecast is not None else None,
            'peak_excess':max(0,peak+other-scheduled) if peak is not None else None,
            'excess_daily':max(0,forecast+other-scheduled) if forecast is not None else None,'latest':latest,'history':history}
