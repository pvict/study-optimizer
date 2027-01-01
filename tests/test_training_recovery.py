from datetime import timedelta

import pytest

from osler.guide import GuideSettings
from osler.planner_service import today_local
from osler.rescheduler import status, preview_schedule, apply_schedule
from osler.rplus import RPlusService, RPlusSettings
from osler.study_models import StudyEntry
from osler.training_recovery import rplus_pending
from test_mock_schedule import configured


def test_saved_rplus_forecast_is_superseded_and_skips_are_respected():
    start = '2026-10-01'
    slot = dict(date='2026-10-02', questions=15, path=['A', 'B'], topic_id='t')
    def snapshot(day, upcoming):
        return dict(kind='daily_schedule',plan=dict(date=day),
                    daily_activities={'rplus':dict(slot=None, upcoming=upcoming, through='2026-10-10')})
    past = snapshot(start, [slot])
    assert len(rplus_pending([past], [], '2026-10-03')) == 1
    assert not rplus_pending([past,snapshot(slot['date'],[])], [], '2026-10-03')
    assert not rplus_pending([past,dict(kind='rplus.skip', day=slot['date'])], [], '2026-10-03')
    assert not rplus_pending([past], [dict(day='2026-10-03',path=slot['path'])], '2026-10-04')
    assert rplus_pending([past], [dict(day=slot['date'],path=['A','Outro tema'])], '2026-10-04')
    recovery = dict(kind='training.recover',created_day='2026-10-03',moves=[
        dict(id='rplus:2026-10-02',origin=slot['date'],date='2026-10-05',slot=slot,history=[slot['date']])])
    assert rplus_pending([past,recovery], [], '2026-10-06')[0]['due']=='2026-10-05'
    assert not rplus_pending([past,recovery], [dict(day='2026-10-05',path=slot['path'])], '2026-10-06')


def test_training_recovery_commit_and_completion(tmp_path, sample_pdf):
    service, topic = configured(tmp_path, sample_pdf)
    path = topic.qbank.path
    today = today_local()
    def dt(i):
        return (today + timedelta(days=i)).isoformat()
    def append(**fields):
        service.agenda.append(fields, service.agenda.token())

    service.guide.store.save_settings(GuideSettings(institutions=['USP']),service.guide.settings()['id'])
    service.guide.store.save_dataset(dict(observed_date=dt(-1),unit='questoes',institutions=['USP'],
                                         rows=[dict(path=path,value=10,band='alta')]))
    service.save_entry(StudyEntry(path,dt(-1),20,correct=18),'before')
    rp=RPlusService(service)
    rp.set_source(path,20,'Banco de teste',service.agenda.token())
    rp.configure(RPlusSettings(sessions_per_week=1, preferred_days=(today.weekday(),)),service.agenda.token())
    slot=rp.plan(service.overview(dt(0)),weeks=1)[0]
    append(kind='daily_schedule',plan=dict(date=dt(-1),items=[]),daily_activities={
        'rplus':dict(slot={**slot,'date':dt(-1)},version=1)})
    append(kind='reschedule.apply',scope='area_practice',created_day=dt(-5),rows=[],cutoff=0,
           occurrences=[dict(id='a',original_date=dt(-2),date=dt(-2),questions=20,area='Pediatria',institution='USP')],
           request=dict(end=dt(30)))
    append(kind='reschedule.apply',scope='mock_schedule',created_day=dt(-5),rows=[],cutoff=0,
           occurrences=[dict(occurrence_id=dt(-3),original_date=dt(-3),date=dt(-3),status='reserved'),
                        dict(occurrence_id=dt(-4),original_date=dt(-4),date=None,status='removed')],
           overrides={dt(-3):dict(mode='mock_reserved')},request=dict(end=dt(30)))
    service.configure_day(dt(1),40,'descanso',0)
    context=status(service)
    assert {r['kind'] for r in context['trainings']} == {'rplus','area','mock'}
    ids=[r['id'] for r in context['trainings']]
    def preview(selected):
        return preview_schedule(service,token=context['token'],start=dt(1),selected=[],
                                cards=False,preserve_dates=True,trainings=selected)
    with pytest.raises(ValueError):
        preview(ids+ids)
    full=preview_schedule(service, token=context['token'], start=service.store.profile()['profile']['exam_date'],
                          selected=[], cards=False, preserve_dates=True, trainings=ids)
    assert not full['summary']['can_apply'] and not full['events']
    proposal=preview(ids)
    dates={r['kind']:r['date'] for r in proposal['summary']['trainings']}
    assert all(d and d>dt(1) for d in dates.values()) and len(set(dates.values()))==3
    assert service.agenda.token()==context['token']
    apply_schedule(service,proposal)
    with pytest.raises(ValueError):
        apply_schedule(service,proposal)
    assert not status(service)['trainings']
    view=service.overview(dt(0))
    assert view['agenda']['overrides'][dates['mock']]['mode']=='mock_reserved'
    assert view['agenda']['overrides'][dates['area']]['area_reserved']==20
    assert service.area_schedule()['occurrences'][0]['date']==dates['area']
    assert service.mock_schedule()['occurrences'][0]['date']==dates['mock']
    assert next(r for r in rp.plan(view) if r.get('recovery_id'))['date']==dates['rplus']
    rp.save_result(path,dt(-1),15,12,'Correção',service.agenda.token())
    assert not any(r.get('recovery_id') for r in rp.plan(service.overview(dt(0))))
