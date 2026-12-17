"""Correção do gabarito: tarefas de feedback distintas de novas questões."""
from datetime import timedelta
from hashlib import sha256
from collections import defaultdict
from .planning import _date
from .study_agenda import effective_applies
from .exam_practice import EXCLUSIVE

FEEDBACK_DAILY_REFERENCE=15


def feedback_id(exam_key,topic_id,version,annotation_id):
    return sha256(f'{exam_key}:{topic_id}:{version}:{annotation_id}'.encode()).hexdigest()[:32]


def pending_feedback(records,results,day):
    versions={r['exam_key']:r['version'] for r in results if r.get('action','save')=='save'}
    annotations={r['exam_key']:r['id'] for r in records if r.get('kind')=='mock.errors' and r.get('created_day','0001')<=day}
    done={key for r in records if r.get('kind')=='mock.feedback_complete' and r.get('created_day','0001')<=day
          for key in r.get('feedback_ids',[])}
    tasks={}
    for r in effective_applies(records,day):
        for item in r.get('feedback_rows',[]):
            if (item['exam_version']==versions.get(item['exam_key']) and
                    item['annotation_id']==annotations.get(item['exam_key'],0)):
                tasks[item['feedback_id']]=item
    return sorted([r for key,r in tasks.items() if key not in done],key=lambda r:(r['date'],-r.get('weight',0),r['path']))


def schedule_feedback(items,start,profile,settings,overrides,*,reserved=(),days=90):
    """Referência operacional de 15 erros originais; não credita acertos."""
    available=[]
    for offset in range(days):
        day=(_date(start)+timedelta(days=offset)).isoformat()
        if day>profile.exam_date:break
        if settings.get(day,{}).get('kind')=='descanso' or overrides.get(day,{}).get('mode') in EXCLUSIVE|{'external_day'}:continue
        available.append(day)
    capacity=defaultdict(int); rows=[]; left=[]
    for row in reserved:
        capacity[row['date']]+=row['errors'] or 1
    for item in sorted(items,key=lambda r:(-r.get('weight',0),r['path'],r['exam_key'])):
        units=item['errors'] or 1
        chosen=next((d for d in available if d>=item.get('not_before',start) and
                     (capacity[d]+units<=FEEDBACK_DAILY_REFERENCE or not capacity[d] and units>FEEDBACK_DAILY_REFERENCE)),None)
        if chosen is None:left.append(item);continue
        capacity[chosen]+=units
        rows.append({**item,'date':chosen})
    return rows,left
