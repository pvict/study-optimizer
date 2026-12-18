import unittest
import tempfile
from pathlib import Path
from datetime import date,timezone,timedelta
from unittest.mock import patch
from osler.error_cards import parse_error_cards


class RecoveryTests(unittest.TestCase):
    def test_service_keeps_external_counts_out_of_performance_and_detects_stale_save(self):
        from osler.storage import Repository
        from osler.adaptive_service import AdaptiveService
        from osler.recovery import RecoveryService
        with tempfile.TemporaryDirectory() as folder, patch('osler.planner_service.ZoneInfo',return_value=timezone(timedelta(hours=-3))):
            repo=Repository(Path(folder));a=AdaptiveService(repo);s=RecoveryService(repo)
            day=__import__('osler.planner_service',fromlist=['today_local']).today_local().isoformat()
            token=a.agenda.token();s.save(294,30,60,50,70,day,token)
            v=a.overview(day)
            self.assertEqual(v['plan']['routine_override']['recovery_reserved'],30)
            self.assertEqual(v['plan']['target_questions'],a.store.profile()['profile']['max_questions'])
            self.assertEqual(a.overview(day,questions=120)['plan']['target_questions'],120)
            token=a.agenda.token();s.record(day,20,token)
            with self.assertRaises(ValueError):s.record(day,5,token)
            v=a.overview(day)
            self.assertEqual(v['agenda']['quantity_recovery']['remaining'],274)
            self.assertEqual(v['plan']['routine_override']['recovery_reserved'],30)
            self.assertFalse(a.store.events())

    def test_html_ignores_training_counter(self):
        html='<div class="TreeNode-x" style="margin-left: 0px;"><span class="Label-x">Tema</span><p class="StatInfo-x">50</p><p class="StatInfo-x">8</p></div>'
        self.assertEqual(parse_error_cards(html)['total'],50)

    def test_external_schedule_conserves_count_and_skips_mock(self):
        from osler.recovery import project_questions
        rows=project_questions(294,30,'2026-11-14','2026-12-31',{}, {'2026-11-15':{'mode':'mock_reserved'}})
        self.assertEqual(sum(rows.values()),294)
        self.assertEqual(len(rows),10)
        self.assertNotIn('2026-11-15',rows)
        self.assertTrue(all(n<=30 for n in rows.values()))

    def test_decks_are_whole_and_large_deck_is_alone(self):
        from osler.recovery import project_decks
        topics=[{'topic_id':str(n),'path':['Area',str(n)],'count':n} for n in [20,30,65,133]]
        rows=project_decks(topics,{},'2026-11-14','2027-02-01',{}, {},50,70)
        self.assertEqual(sum(r['cards'] for r in rows),248)
        self.assertEqual(len([d for r in rows for d in r['decks']]),4)
        self.assertTrue(all(len(r['decks'])==1 for r in rows if r['cards']>70))
        self.assertTrue(all(d['count'] in [20,30,65,133] for r in rows for d in r['decks']))

    def test_missed_deck_carries_without_increasing_daily_target(self):
        from osler.recovery import project_decks
        topics=[{'topic_id':str(n),'path':['Area',str(n)],'count':n} for n in [20,30,65]]
        original=project_decks(topics,{},'2026-11-18','2027-01-01',{}, {},50,70)
        self.assertEqual(original[0]['cards'],50)
        rows=project_decks(topics,{'20':20},'2026-11-20','2027-01-01',
                           {'2026-11-20':{'kind':'descanso'}},{'2026-11-21':{'mode':'mock_reserved'}},50,70)
        self.assertEqual(sum(r['cards'] for r in rows),95)
        self.assertEqual(rows[0]['date'],'2026-11-22')
        self.assertEqual([t['topic_id'] for t in rows[0]['decks']],['30'])
        self.assertEqual(rows[1]['decks'][0]['topic_id'],'65')
        self.assertTrue(all(r['cards']<=70 for r in rows))

    def test_recovery_schedules_incident_deck_before_import_order(self):
        from osler.adaptive_service import AdaptiveService
        from osler.error_cards_service import ErrorCardsService
        from osler.guide_service import GuideService
        from osler.models import stable_topic_id
        from osler.planner_service import today_local
        from osler.recovery import RecoveryService
        from osler.storage import Repository
        from osler.study_models import AdaptiveProfile
        from test_adaptive_planning import topic
        from test_error_cards import node
        with tempfile.TemporaryDirectory() as folder:
            repo=Repository(Path(folder))
            a=AdaptiveService(repo)
            day=today_local().isoformat()
            html=('<div>'+node('Área',40,branch='down')+node('Raro',20,20)+node('Incidente',20,20)+'</div>').encode()
            cards=ErrorCardsService(repo)
            cards.import_html(html,'cards.html',day,'pending',cards.token())
            queue=cards._context(day)[2]
            catalog=[{**topic(name),'topic_id':stable_topic_id(['Área',name]),'is_leaf':True}
                     for name in ('Raro','Incidente')]
            datasets=[{'id':1,'institutions':['USP'],'observed_date':day,'unit':'questoes',
                       'rows':[{'path':['Área','Raro'],'value':1},{'path':['Área','Incidente'],'value':100}]}]
            a.store.save_profile(AdaptiveProfile(institution_weights={'USP':1}),0)
            service=RecoveryService(repo)
            service.save(0,10,60,20,20,day,a.agenda.token(),queue['topics'],queue['snapshot_id'])
            with patch.object(AdaptiveService,'catalog',return_value=(catalog,{})),patch.object(GuideService,'datasets',return_value=datasets):
                projection=service.projection(day,{}, {},a.store.profile()['profile']['exam_date'])
                self.assertEqual(projection['decks'][0]['decks'][0]['path'][-1],'Incidente')
                self.assertEqual(sum(r['cards'] for r in projection['decks']),40)
                from osler.study_models import StudyEntry
                a.save_entry(StudyEntry(['Área','Incidente'],day,10,7,cards_created=5),'created-after-recovery')
                refreshed=service.projection(day,{}, {},a.store.profile()['profile']['exam_date'])
                self.assertEqual(sum(r['cards'] for r in refreshed['decks']),45)
                self.assertEqual(sum(t['count'] for t in service.settings()['topics']),40)

    def test_finishing_daily_cards_does_not_offer_another_deck_today(self):
        from osler.recovery import project_decks
        topics=[{'topic_id':str(n),'path':['Area',str(n)],'count':n} for n in [20,30,65]]
        rows=project_decks(topics,{'20':20,'30':30},'2026-11-20','2027-01-01',{}, {},50,70,done_today=50)
        self.assertEqual(rows[0]['date'],'2026-11-21')

    def test_recording_same_sized_batches_is_not_silently_deduplicated(self):
        from osler.storage import Repository
        from osler.adaptive_service import AdaptiveService
        from osler.recovery import RecoveryService
        with tempfile.TemporaryDirectory() as folder, patch('osler.planner_service.ZoneInfo',return_value=timezone(timedelta(hours=-3))):
            repo=Repository(Path(folder));a=AdaptiveService(repo);s=RecoveryService(repo)
            day=__import__('osler.planner_service',fromlist=['today_local']).today_local().isoformat()
            s.save(100,30,60,50,70,day,a.agenda.token())
            s.record(day,10,a.agenda.token());s.record(day,10,a.agenda.token())
            self.assertEqual(a.overview(day)['agenda']['quantity_recovery']['remaining'],80)

    def test_external_reviews_do_not_reduce_theme_capacity(self):
        from osler.study_replanning import effective_routine
        from osler.study_models import AdaptiveProfile
        _,q=effective_routine(AdaptiveProfile(max_questions=120),{'questions':120},
                             {'recovery_limit':60,'recovery_reserved':30,'area_reserved':20})
        self.assertEqual(q,100)

    def test_extra_mode_adds_questions_independently_of_legacy_recovery_cap(self):
        from osler.study_replanning import effective_routine
        from osler.study_models import AdaptiveProfile
        _,q=effective_routine(AdaptiveProfile(max_questions=120),{'questions':120},
                             {'mode':'extra','extra_questions':20,'recovery_limit':60,'recovery_reserved':30})
        self.assertEqual(q,140)

    def test_external_logging_can_exceed_the_suggestion_after_ordinary_work(self):
        from osler.storage import Repository
        from osler.adaptive_service import AdaptiveService
        from osler.recovery import RecoveryService
        from osler.study_models import StudyEntry
        with tempfile.TemporaryDirectory() as folder, patch('osler.planner_service.ZoneInfo',return_value=timezone(timedelta(hours=-3))):
            repo=Repository(Path(folder));a=AdaptiveService(repo);s=RecoveryService(repo)
            day=__import__('osler.planner_service',fromlist=['today_local']).today_local().isoformat()
            a.store.save_batch([('ordinary',StudyEntry(['Area','Tema'],day,50,correct=25),0)])
            s.save(100,30,60,50,70,day,a.agenda.token())
            self.assertEqual(a.overview(day)['plan']['routine_override']['recovery_reserved'],30)
            s.record(day,45,a.agenda.token(),returning=7)
            view=a.overview(day)
            self.assertEqual(view['plan']['routine_override']['recovery_reserved'],45)
            self.assertEqual(view['agenda']['quantity_recovery']['due_now'],55)
            self.assertEqual(view['agenda']['quantity_recovery']['future_returns'][0]['count'],7)
            with self.assertRaises(ValueError):s.record(day,56,a.agenda.token())

    def test_large_deck_does_not_reduce_question_target(self):
        from osler.storage import Repository
        from osler.adaptive_service import AdaptiveService
        from osler.recovery import RecoveryService
        from osler.error_cards_service import ErrorCardsService
        html=b'<div class="TreeNode-x" style="margin-left: 0px;"><span class="Label-x">Tema</span><p class="StatInfo-x">100</p></div>'
        with tempfile.TemporaryDirectory() as folder, patch('osler.planner_service.ZoneInfo',return_value=timezone(timedelta(hours=-3))):
            repo=Repository(Path(folder));a=AdaptiveService(repo);s=RecoveryService(repo);c=ErrorCardsService(repo)
            day=__import__('osler.planner_service',fromlist=['today_local']).today_local().isoformat()
            c.import_html(html,'cards.html',day,'pass',c.token());snap=c.latest_snapshot()
            target=a.overview(day)['plan']['target_questions']
            s.save(100,30,60,50,70,day,a.agenda.token(),snap['tree']['topics'],snap['id'])
            self.assertEqual(a.overview(day)['plan']['target_questions'],target)
            c.record(snap['tree']['topics'][0]['topic_id'],day,100,0,None,'session-1',c.token())
            self.assertEqual(a.overview(day)['plan']['target_questions'],target)
            old_id=snap['id'];c.import_html(html,'cards.html',day,'pass',c.token(),new_pass=True)
            self.assertNotEqual(old_id,c.latest_snapshot()['id'])

    def test_configuration_can_return_to_previous_values(self):
        from osler.storage import Repository
        from osler.adaptive_service import AdaptiveService
        from osler.recovery import RecoveryService
        with tempfile.TemporaryDirectory() as folder, patch('osler.planner_service.ZoneInfo',return_value=timezone(timedelta(hours=-3))):
            repo=Repository(Path(folder));a=AdaptiveService(repo);s=RecoveryService(repo)
            day=__import__('osler.planner_service',fromlist=['today_local']).today_local().isoformat()
            for total in (100,200,100):s.save(total,30,60,50,70,day,a.agenda.token())
            self.assertEqual(s.settings()['total'],100)

    def test_failed_stage_does_not_import_snapshot_into_live_repository(self):
        from osler.storage import Repository
        from osler.adaptive_service import AdaptiveService
        from osler.recovery_apply import apply_recovery
        with tempfile.TemporaryDirectory() as folder, patch('osler.planner_service.ZoneInfo',return_value=timezone(timedelta(hours=-3))):
            repo=Repository(Path(folder));a=AdaptiveService(repo)
            day=__import__('osler.planner_service',fromlist=['today_local']).today_local().isoformat()
            token=a.agenda.token()
            p={'token':token,'total':100,'daily':30,'limit':60,'target':50,'ceiling':70,'start':day,
               'raw':b'invalid','filename':'bad.html','observed_day':day}
            with self.assertRaises(ValueError):apply_recovery(repo,p)
            self.assertEqual(a.agenda.token(),token)

    def test_successful_apply_keeps_created_cards_and_preserves_question_history(self):
        from osler.storage import Repository
        from osler.adaptive_service import AdaptiveService
        from osler.recovery_apply import apply_recovery
        from osler.recovery import RecoveryService
        from osler.study_models import StudyEntry
        with tempfile.TemporaryDirectory() as folder, patch('osler.planner_service.ZoneInfo',return_value=timezone(timedelta(hours=-3))):
            repo=Repository(Path(folder));a=AdaptiveService(repo)
            day=__import__('osler.planner_service',fromlist=['today_local']).today_local().isoformat()
            a.store.save_batch([('ordinary',StudyEntry(['Area','Tema'],day,10,correct=5,cards_created=12),0)])
            before=a.store.events();p={'token':a.agenda.token(),'total':100,'daily':30,'limit':60,'target':50,'ceiling':70,
                'start':day,'raw':None,'filename':None,'observed_day':day}
            self.assertTrue(apply_recovery(repo,p))
            self.assertEqual(a.store.events(),before)
            self.assertEqual(sum(t['count'] for t in RecoveryService(repo).settings()['topics']),12)


if __name__=='__main__':unittest.main()
