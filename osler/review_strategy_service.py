"""Mudança versionada de política com prévia reproduzível e histórico local."""
from dataclasses import replace
from .study_models import AdaptiveProfile
from .planner_service import today_local
from .planning import _date
from .study_calendar import forecast_calendar
from .mock_schedule import calendar_changes
from .balanced_reviews import STRATEGIES


class ReviewStrategyServiceMixin:
    def review_strategy_history(self):
        return [r for r in self.agenda.records() if r.get('kind')=='review_strategy.change']

    def preview_review_strategy(self,strategy,return_mode=None,weekly_questions=None):
        if strategy not in STRATEGIES: raise ValueError('Escolha uma estratégia de revisão válida.')
        day=today_local().isoformat(); token=self.agenda.token(); record=self.store.profile()
        original=AdaptiveProfile(**record['profile'])
        weekly=(original.weekly_questions or 425) if weekly_questions is None and strategy=='coverage_v3' else original.weekly_questions if weekly_questions is None else weekly_questions
        effective=replace(original,review_strategy=strategy,return_mode=return_mode or record['profile']['return_mode'],weekly_questions=weekly).validate()
        before=self.overview(day); after=self.overview(day,_profile_override=effective.to_dict())
        extended='coverage_v3' in {strategy,original.review_strategy}
        count=max(1,min(90 if extended else 28,(_date(effective.exam_date)-_date(day)).days+1))
        def forecast(view):
            return forecast_calendar(view['planning_states'],AdaptiveProfile(**view['profile']),day,count,
                view['sessions'],self.store.days(),view['plan'],view['agenda'],next_contact_only=True)
        a,b=forecast(before),forecast(after)
        def summary(view):
            p=view['profile']; plan=view['plan']
            return {'strategy':p['review_strategy'],'max_questions':p['max_questions'],'max_topics':p['max_topics'],
                    'target_accuracy':p['target_accuracy'],'area_targets':p['area_targets'],'exam_date':p['exam_date'],
                    'today_questions':plan['questions'],'done_questions':plan['done_questions'],
                    'today_target':plan['target_questions'],
                    'today':[{'topic_id':t['topic_id'],'path':t['path'],'questions':t['questions']} for t in plan['items']],
                    'weekly_routine':view['agenda'].get('weekly_routine'),
                    'planning_units':len(view['planning_states']),
                    'groups':sum(bool(t.get('group_members')) for t in view['planning_states'])}
        def horizon(view,days,n):
            states={t['topic_id']:t for t in view['planning_states']}
            planned={}; corrections=set(); short=0; volume=0; peak=0
            for row in days[:n]:
                volume+=row['questions'];peak=max(peak,row['questions'])
                for item in row['items']:
                    tid=item['topic_id'];planned.setdefault(tid,item)
                    if item.get('correction'):corrections.add(tid)
                    state=states.get(tid,{})
                    last=state.get('last_contact')
                    if last and not item.get('correction') and 0<(_date(row['date'])-_date(last)).days<7:short+=1
            atomic={t['topic_id']:t for t in view['states'] if not t.get('group_members')}
            scope={child for tid in planned for child in (states.get(tid,{}).get('group_members') or [tid])}
            important={tid for tid,t in atomic.items() if t.get('incidence_known') and t.get('incidence_strength',0)>=.20 and t.get('question_exposure',0)<view['profile']['parameter_values']['sufficient_sample']}
            return {'units':len(planned),'new_units':sum(bool(states.get(tid,{}).get('is_new_for_day')) for tid in planned),
                    'individual_scope':len(scope),'new_individual_scope':sum(bool(atomic.get(tid,{}).get('is_new_for_day')) for tid in scope),
                    'incident_low_practice_planned':len(important&scope),'incident_low_practice_waiting':len(important-scope),
                    'reinforced_topics':len(corrections),'short_ordinary_contacts':short,'questions':volume,'peak_day':peak}
        old={t['topic_id']:t for t in before['states']}; changes=[]
        fields=['theme_recommended_questions','review_interval_days','theme_review_due','priority','learning_state']
        for t in after['states']:
            previous=old.get(t['topic_id'])
            if previous and any(previous.get(k)!=t.get(k) for k in fields):
                changes.append({'topic_id':t['topic_id'],'path':t['path'],
                    'before':{k:previous.get(k) for k in fields},'after':{k:t.get(k) for k in fields}})
        if token!=self.agenda.token(): raise ValueError('Os dados mudaram. Recalcule a prévia.')
        old_groups={t['topic_id'] for t in before['planning_states'] if t.get('group_members')}
        new_groups=[{'path':t['path'],'members':t['group_member_paths']} for t in after['planning_states'] if t.get('group_members') and t['topic_id'] not in old_groups]
        return {'strategy':strategy,'return_mode':effective.return_mode,'weekly_questions':weekly,'token':token,'created_day':day,'profile_id':record['id'],
                'before':summary(before),'after':summary(after),'state_changes':changes,
                'contacts':calendar_changes(a,b,include_quantities=True,include_additions=True),'window_end':b[-1]['date'],
                'horizons':[{'days':n,'before':horizon(before,a,n),'after':horizon(after,b,n)} for n in sorted({min(count,n) for n in (30,60,90)})],
                'new_groups':new_groups}

    def apply_review_strategy(self,preview):
        if preview['token']!=self.agenda.token() or preview['created_day']!=today_local().isoformat():
            raise ValueError('Os dados mudaram. Recalcule a prévia.')
        if self.preview_review_strategy(preview['strategy'],preview['return_mode'],preview.get('weekly_questions'))!=preview: raise ValueError('A prévia mudou. Recalcule antes de aplicar.')
        record=self.store.profile()
        return self.store.save_profile(replace(AdaptiveProfile(**record['configured_profile']),review_strategy=preview['strategy'],return_mode=preview['return_mode'],weekly_questions=preview['weekly_questions']),
            preview['profile_id'],expected_planning_token=preview['token'],audit_preview=preview)
