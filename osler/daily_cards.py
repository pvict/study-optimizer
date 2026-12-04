"""Stable first proposal of personal cards for the current study day."""


def daily_cards_plan(events,day,snapshot_id,settings_id,recovery_id,progress):
    anchor=next((e for e in reversed(events) if e['kind']=='error_cards.daily_plan' and e['day']==day),None)
    if not anchor or (anchor['snapshot_id'],anchor['settings_id'],anchor['recovery_id'])!=(snapshot_id,settings_id,recovery_id):
        return None
    return {i['topic_id']:max(0,i['planned']-max(0,
        progress.get(i['topic_id'],{}).get('covered',0)-i['covered'])) for i in anchor['items']}
