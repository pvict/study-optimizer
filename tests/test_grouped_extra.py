from copy import deepcopy

import pytest
from streamlit.testing.v1 import AppTest

from osler.adaptive_service import AdaptiveService
from osler.grouped_extra import extra_registration_groups,record_grouped_extra
from osler.models import stable_topic_id
from osler.storage import Repository

DAY='2026-10-15'
PATH=['Pediatria','Neonatologia','Infecções congênitas']


@pytest.fixture
def grouped_catalog(monkeypatch):
    def topic(path,total,leaf):
        return {'topic_id':stable_topic_id(path),'path':path,'total':total,'answered_pdf':0,
                'pdf_accuracy':{'value':None,'operator':None,'raw':'—'},'report_date':DAY,
                'studied_cards':None,'cards_reduced_day':None,'manual_context':None,'is_leaf':leaf,
                'is_practice_unit':leaf,'planner_snapshot':None}
    a,b,c=([*PATH,name] for name in ('CMV','Toxoplasmose','Sífilis'))
    topics=[topic(PATH,60,False),*(topic(path,20,True) for path in (a,b,c))]
    monkeypatch.setattr(AdaptiveService,'catalog',lambda self,day,include_parents=False:(
        deepcopy(topics if include_parents else topics[1:]),{'qbank':None,'flashcards':None}))
    return stable_topic_id(PATH),stable_topic_id(a),stable_topic_id(b),stable_topic_id(c)


def test_grouped_extra_never_records_parent_or_unselected_child(tmp_path,grouped_catalog):
    service=AdaptiveService(Repository(tmp_path))
    group,a,b,c=grouped_catalog
    snapshot=service.overview(DAY)
    assert set(extra_registration_groups(snapshot)[group]['members'])=={a,b,c}
    token=snapshot['planning_token']
    before=service.store.days()
    with pytest.raises(ValueError):
        record_grouped_extra(service,group,{a:(6,5,None),b:(4,5,None)},DAY,'mistas','invalid',token)
    assert not service.store.events()
    record_grouped_extra(service,group,{a:(6,5,None),b:(4,2,1)},DAY,'mistas','accepted',token)
    records=service.store.active(DAY)
    assert [(r['entry']['path'][-1],r['entry']['questions'],r['entry']['correct']) for r in records]==[
        ('CMV',6,5),('Toxoplasmose',4,2)]
    assert sum(r['entry']['questions'] for r in records)==10
    assert service.store.days()==before
    with pytest.raises(ValueError):
        record_grouped_extra(service,group,{a:(6,5,None)},DAY,'mistas','stale',token)
    assert len(service.store.active(DAY))==2


def test_grouped_extra_preview_and_save_are_inside_the_dialog(tmp_path,project_root,monkeypatch,grouped_catalog):
    group,a,b,_=grouped_catalog
    repo=Repository(tmp_path)
    monkeypatch.setenv('OSLER_DATA_DIR',str(tmp_path))
    app=AppTest.from_file(str(project_root/'app.py'),default_timeout=60).run()
    app.button(key='ritmo_list_extra').click().run()
    next(w for w in app.get('button_group') if w.key=='ritmo_extra_mode').set_value('Registrar agrupamento').run()
    app.radio(key='ritmo_grouped_extra_group').set_value(group).run()
    prefix=f'ritmo_grouped_extra_{group}_'
    next(w for w in app.get('button_group') if w.key==prefix+'members').set_value([a,b]).run()
    for topic,n,correct in ((a,6,5),(b,4,2)):
        app.number_input(key=prefix+topic+'_n').set_value(n)
        app.number_input(key=prefix+topic+'_a').set_value(correct)
    next(btn for btn in app.button if btn.label=='Revisar registro').click().run()
    assert not app.exception
    assert app.title[0].value=='Hoje'
    assert not AdaptiveService(repo).store.events()
    app.button(key='ritmo_grouped_extra_back').click().run()
    assert app.number_input(key=prefix+a+'_a').value==5
    next(btn for btn in app.button if btn.label=='Revisar registro').click().run()
    app.button(key='ritmo_grouped_extra_confirm').click().run()
    assert not app.exception
    assert app.session_state['today_blocks_tab']=='Feitas (2)'
    assert len(AdaptiveService(repo).store.active(DAY))==2
