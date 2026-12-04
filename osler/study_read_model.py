"""Consultas de eventos sem inicializar stores ou executar migrações."""
import json
from .models import normalize_path


def read_events(repo,table):
    if table not in {'study_events','study_errors','mock_exams','study_plan_runs','weekly_reviews'}: raise ValueError('Tabela não permitida.')
    with repo._connection() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone(): return []
        rows=[dict(r) for r in db.execute('SELECT * FROM '+table+' ORDER BY id')]
    for row in rows:
        if 'payload' in row: row['data']=json.loads(row['payload'])
        if 'topic_path' in row: row['path']=json.loads(row['topic_path'])
    return rows


def latest_active(rows,key):
    latest={}
    for r in rows: latest[r[key]]=r
    return [r for r in latest.values() if r.get('action','save')=='save']


def completed_daily_plans(plans,done):
    """Keep genuinely completed blocks visible after a frozen list is emptied.

    Latest pending items remain authoritative. Only blocks with enough real
    attempts are restored from earlier captures; displaced/waived tasks do
    not become new obligations, and historical legacy days are unchanged.
    """
    grouped={}
    for row in plans:
        data=row['data']
        if data.get('kind')=='daily_schedule':
            grouped.setdefault(data['plan']['date'],[]).append(data)
    result={}
    for day,captures in grouped.items():
        latest=captures[-1]
        plan=latest['plan']
        if 'day_policy' not in latest and 'daily_anchor_id' not in latest:
            result[day]=plan;continue
        items={tuple(normalize_path(i['path'])):i for i in plan['items']}
        for capture in reversed(captures[:-1]):
            for item in capture['plan']['items']:
                path=tuple(normalize_path(item['path']))
                if path not in items and item['questions']<=done.get((day,path),0):
                    items[path]=item
        result[day]={**plan,'items':list(items.values())}
    return result


def waived_days(plans,as_of):
    from .study_agenda import effective_applies
    overrides={}
    for p in effective_applies([{'id':r['id'],**r['data']} for r in plans],as_of):
        overrides.update(p.get('overrides',{}))
    return {d for d,p in overrides.items() if p.get('mode') in {'mock_day','mock_reserved','final_rest','final_review'}}
