"""Compromissos de flashcards por passagem, separados do histórico de respostas."""
from collections import defaultdict
from datetime import date, timedelta


HORIZON = 28


def current_plan(events, snapshot_id, day):
    for row in reversed(events):
        if row['kind'] == 'error_cards.reschedule' and row['snapshot_id'] == snapshot_id and row['day'] <= day:
            return row
        if row['kind'] == 'error_cards.snapshot' and row['id'] == snapshot_id and row.get('carried_schedule'):
            return {**row['carried_schedule'],'id':row['id'],'snapshot_id':snapshot_id}
    return None


def outstanding(row, progress, counts):
    topic_id = row['topic_id']
    covered = max(row['covered'], progress.get(topic_id, {}).get('covered', 0))
    return max(0, min(counts.get(topic_id, 0), row['covered'] + row['planned']) - covered)


def carry_import_schedule(events, old, new, progress, day, settings_id, *, legacy=()):
    """Rebase matching commitments onto an imported balance, without duplicating answers."""
    before={t['topic_id']:t for t in old['topics']}
    counts={t['topic_id']:t['count'] for t in before.values()}
    compatible={t['topic_id']:t['count'] for t in new['topics']
                if t['topic_id'] in before and t['source_paths']==before[t['topic_id']]['source_paths']}
    plan=current_plan(events,old['snapshot_id'],day)
    appointments={r['date']:list(r['items']) for r in (plan or {}).get('rows',[])}
    if not plan:
        appointments.update({row['date']:[{'topic_id':deck['topic_id'],'planned':deck['count'],
                                           'covered':progress.get(deck['topic_id'],{}).get('covered',0)}
                                          for deck in row['decks']] for row in legacy})
    for event in events:
        if event['kind']=='error_cards.daily_plan' and event['snapshot_id']==old['snapshot_id'] and event['id']>(plan or {}).get('id',0):
            appointments[event['day']]=event['items']
    carry={}; rows=[]; unmatched=set(); assigned=set()
    past=[(item['due'],item) for item in (plan or {}).get('carry',[])]
    for when, items in sorted(appointments.items()):
        if when>=day:
            slots=[]
            for item in items:
                tid=item['topic_id']
                quantity=outstanding(item,progress,counts)
                if quantity and tid not in compatible: unmatched.add(tid)
                if quantity:=min(quantity,compatible.get(tid,0)):
                    slots.append({**item,'path':before[tid]['path'],'covered':0,'planned':quantity})
                    assigned.add(tid)
            if slots: rows.append({'date':when,'items':slots})
        else:
            past.extend((when,item) for item in items)
    for when,item in past:
        tid=item['topic_id']
        quantity=outstanding(item,progress,counts)
        if quantity and tid not in compatible: unmatched.add(tid)
        if quantity:=min(quantity,compatible.get(tid,0)):
            previous=carry.get(tid)
            carry[tid]={**item,'path':before[tid]['path'],'covered':0,'planned':max(quantity,(previous or {}).get('planned',0)),
                        'due':min(when,(previous or {}).get('due',when))}
    if not rows and not carry:
        return None,{'future_decks':0,'overdue_decks':0,'unmatched_decks':len(unmatched)}
    return {'day':day,'end':(rows[-1]['date'] if rows else (date.fromisoformat(day)-timedelta(days=1)).isoformat()),
            'today_budget':0,'settings_id':settings_id,
            'rows':rows,'carry':list(carry.values())}, {
                'future_decks':len(assigned),'overdue_decks':len(carry),'unmatched_decks':len(unmatched)}


def overdue_decks(events, plan, snapshot_id, day, ranked, progress):
    counts = {row['topic_id']: row['count'] for row in ranked}
    scheduled = defaultdict(list)
    later_events = [event for event in events if event['id'] > (plan or {}).get('id', 0)]
    daily = {event['day']: event['items'] for event in later_events if event['kind'] == 'error_cards.daily_plan'
             and event['snapshot_id'] == snapshot_id and event['day'] < day}
    appointments = [(when, item) for when, items in daily.items() for item in items]
    if plan:
        appointments.extend((row['date'], item) for row in plan['rows'] if row['date'] < day for item in row['items'])
        appointments.extend((item['due'], item) for item in plan['carry'])
    for due, item in appointments:
        topic_id = item['topic_id']
        if quantity := outstanding(item, progress, counts):
            start = max(item['covered'], progress.get(topic_id, {}).get('covered', 0))
            scheduled[topic_id].append((start, start + quantity, due))

    def unpaid(intervals):
        total, end = 0, 0
        for start, stop, _ in sorted(intervals):
            total += max(0, stop - max(start, end))
            end = max(end, stop)
        return total

    return [{**item, 'due': min(due for _, _, due in scheduled[item['topic_id']]),
             'overdue_cards': unpaid(scheduled[item['topic_id']])}
            for item in ranked if item['topic_id'] in scheduled]


def ordered_decks(ranked, overdue, history, day):
    due = {item['topic_id']: item['due'] for item in overdue}
    latest = {row['topic_id']: row for row in sorted(history, key=lambda row: (row['day'], row['id']))
              if row['recalled'] is not None}

    def priority(item):
        row = latest.get(item['topic_id'])
        total = row['covered'] + row['repeats'] if row else 0
        weakness = (1 - row['recalled'] / total) if total >= 5 else 0
        age = min(28, (date.fromisoformat(day) - date.fromisoformat(due[item['topic_id']])).days) if item['topic_id'] in due else 0
        value = item['score'] * (1 + .25 * weakness) * (1 + age / 112)
        return (-value, due.get(item['topic_id'], '9999'), item['path'])

    return sorted(ranked, key=priority)


def propose(view, capacity, *, preserve_dates=False):
    day = date.fromisoformat(view['day'])
    end = min(day + timedelta(days=HORIZON), date.fromisoformat(view['routine']['profile']['exam_date']))
    rows = []
    carry = []

    def slot(item, quantity):
        return {'topic_id': item['topic_id'], 'path': item['path'], 'planned': quantity,
                'covered': view['progress'].get(item['topic_id'], {}).get('covered', 0)}

    today_items = [slot(item, item['planned']) for item in view['items']]
    if today_items:
        rows.append({'date': view['day'], 'items': today_items})
    today_ids = {item['topic_id'] for item in today_items}
    pending = [item for item in ordered_decks(view['ranked'], view['overdue'], view['history'], view['day'])
               if item['topic_id'] not in today_ids]
    positions = {}
    reserved = {}
    if preserve_dates:
        for row in (view.get('card_plan') or {}).get('rows', []):
            if view['day'] < row['date'] <= end.isoformat():
                for item in row['items']:
                    reserved.setdefault(item['topic_id'], row['date'])
        late = {item['topic_id'] for item in view['overdue']}
        pending.sort(key=lambda item: item['topic_id'] not in late)
    for n in range(1, (end - day).days + 1):
        when = (day + timedelta(days=n)).isoformat()
        room = capacity(when)
        items, later = [], []
        if reserved:
            pending.sort(key=lambda item: reserved.get(item['topic_id']) != when)
        for item in pending:
            fixed = reserved.get(item['topic_id'])
            if fixed and fixed != when:
                later.append(item)
                continue
            if fixed and item['remaining'] > room:
                raise ValueError('Uma reserva de flashcards deixou de caber. Confira a carga ou permita reorganizar os decks futuros.')
            if item['remaining'] <= room:
                items.append(slot(item, item['remaining']))
                room -= item['remaining']
                positions[item['topic_id']] = when
            else:
                later.append(item)
        if items:
            rows.append({'date': when, 'items': items})
        pending = later
        if not pending:
            break
    moves = []
    for item in view['overdue']:
        tid = item['topic_id']
        when = view['day'] if tid in today_ids else positions.get(tid)
        moves.append({**slot(item, item['overdue_cards']), 'due': item['due'], 'date': when})
        covered_today = next((i['planned'] for i in today_items if i['topic_id'] == tid), 0)
        residual = item['overdue_cards'] - covered_today
        if residual > 0 and tid not in positions:
            record = slot(item, residual)
            carry.append({**record, 'covered': record['covered'] + covered_today, 'due': item['due']})
    return {'day': view['day'], 'end': end.isoformat(), 'today_budget': view['budget'],
            'rows': rows, 'carry': carry, 'moves': moves,
            'unassigned': len(pending), 'snapshot_id': view['snapshot_id'],
            'settings_id': view['settings'].get('id', 0)}
