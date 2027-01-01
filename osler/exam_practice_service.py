"""Agenda de treinos e correções no mesmo histórico transacional do planejador."""
from copy import deepcopy
from datetime import timedelta

from .exam_practice import area_institutions,area_rotation,validate_errors,correction_doses,practice_context,next_correction_day,EXCLUSIVE
from .mock_exams import MockExam,MockExams
from .models import normalize_path,stable_topic_id
from .planning import _date,_number
from .planner_service import today_local
from .study_agenda import effective_applies
from .study_models import AdaptiveProfile


class ExamPracticeServiceMixin:
    def correction_results(self,records=None):
        from .rplus import RPlusService
        exams=MockExams(self.repository).active()
        for row in RPlusService(self).results(records):
            exam={**row,'name':'R+ · '+row['path'][-1],'training_kind':'rplus','topics':[]}
            exams.append({'exam_key':'rplus:'+row['result_id'],'version':row['version'],'exam':exam})
        return sorted(exams,key=lambda row:row['exam']['day'])

    def check_session_review(self,review,total_errors):
        from .exam_practice import validate_session_review
        catalog,_=self.catalog(today_local().isoformat())
        return validate_session_review(review,catalog,total_errors)

    def exam_learning_agenda(self):
        """Marcos de correção não são questões feitas nem dívida automática."""
        current=today_local().isoformat(); results=MockExams(self.repository).active()
        records=self.agenda.records();active=effective_applies(records,current);sources=[]
        for record in active:
            if record.get('scope') not in {'mock_schedule','area_practice'}: continue
            occurrences=record.get('occurrences',[])
            if record['scope']=='area_practice':occurrences=area_institutions(occurrences,records,current)
            for r in occurrences:
                if not r['date'] or r.get('status')=='blocked': continue
                is_area=record['scope']=='area_practice'
                linked=next((e for e in results if e['exam'].get('practice_id')==r['id']),None) if is_area else next((e for e in results if not e['exam'].get('practice_id') and e['exam']['day']==r['date']),None)
                if linked: continue
                sources.append({'source_id':('train:' if is_area else 'full:')+(r['id'] if is_area else r['occurrence_id']),
                    'source_day':r['date'],'name':r['institution']+' · '+r['area'] if is_area else 'Simulado completo','exam_key':None})
        correction_results=self.correction_results(records)
        reviews={r['exam_key']:self.mock_errors(r['exam_key'],results=[r],records=records) for r in correction_results}
        for r in correction_results:
            review=reviews[r['exam_key']]
            if not (review['errors'] or review['doubts']) and (
                    r['exam'].get('training_kind')=='rplus' or r['exam']['correct']==r['exam']['questions']):
                continue
            sources.append({'source_id':r['exam_key'],'source_day':r['exam']['day'],'name':r['exam']['name'],'exam_key':r['exam_key']})
        for source in sources:
            # A preferência de uma ocorrência acompanha o resultado registrado no mesmo dia.
            aliases={source['source_id']}
            if source['exam_key']:
                result=next(r for r in correction_results if r['exam_key']==source['exam_key'])
                pid=result['exam'].get('practice_id')
                if result['exam'].get('training_kind')!='rplus':
                    aliases.add('train:'+pid if pid else 'full:'+source['source_day'])
            choice=next((r for r in reversed(active) if r.get('scope')=='correction_day' and r['source_id'] in aliases),None)
            plan=self.correction_schedule(source['exam_key']) if source['exam_key'] else None
            source['date']=plan['start'] if plan else choice['date'] if choice else next_correction_day(source['source_day'])
            from .exam_practice import correction_sources
            coverage=(plan or {}).get('covered_by_exam',{}).get(source['exam_key'],
                [r['topic_id'] for r in (plan or {}).get('rows',[]) if source['exam_key'] in correction_sources(r)])
            context=reviews.get(source['exam_key'])
            topics={stable_topic_id(row['path']) for row in context['errors']} | {
                stable_topic_id(path) for path in context['doubts']} if context else set()
            source['needs_details']=not plan or not coverage or not topics.issubset(coverage)
            source['scheduled_topics']=len(coverage)
            pending=[r for r in (plan or {}).get('rows',[]) if source['exam_key'] in correction_sources(r)]
            source['first_reserved']=min((r['date'] for r in pending),default=None)
            source['needs_move']=source['date']<source['source_day']
            source['stale']=bool(context and context['stale'])
        return sorted(sources,key=lambda r:(r['date'],r['source_id']))

    def preview_correction_day(self,source_id,day):
        _date(day); current=today_local().isoformat()
        source=next((r for r in self.exam_learning_agenda() if r['source_id']==source_id),None)
        if not source or day<max(current,source['source_day']): raise ValueError('Escolha uma data de hoje em diante, após o simulado.')
        if day>self.store.profile()['profile']['exam_date']: raise ValueError('Use uma data dentro da preparação.')
        if source['exam_key'] and self.correction_schedule(source['exam_key']): raise ValueError('Há blocos de correção reservados. Refaça a prévia da distribuição para remanejá-los juntos.')
        old=next((r for r in reversed(effective_applies(self.agenda.records(),current)) if r.get('scope')=='correction_day' and r['source_id']==source_id),None)
        return {'source_id':source_id,'date':day,'before_date':source['date'],'created_day':current,'token':self.agenda.token(),
                'replaces_plan_id':old['id'] if old else None}

    def apply_correction_day(self,preview):
        self._practice_preview_current(preview)
        fresh=self.preview_correction_day(preview['source_id'],preview['date'])
        if fresh!=preview: raise ValueError('A agenda mudou. Recalcule a prévia.')
        return self.agenda.append({**fresh,'kind':'reschedule.apply','scope':'correction_day','rows':[],'cutoff':0},fresh['token'])

    def area_schedule(self):
        current=today_local().isoformat()
        records=self.agenda.records();active=effective_applies(records,current)
        record=next((deepcopy(r) for r in reversed(active) if r.get('scope')=='area_practice'),None)
        if not record: return None
        record['occurrences']=area_institutions(record['occurrences'],records,current)
        overrides={}; settings=self.store.days()
        for r in active: overrides.update(r.get('overrides',{}))
        from .training_recovery import apply_dates
        apply_dates([record, *(p for p in active if p.get('scope')=='mock_schedule')],
                    records, MockExams(self.repository).active(), current, overrides)
        exams={r['date'] for r in self.exam_dates() if r['kind']=='exam_date'}
        for row in record['occurrences']:
            day=row['date']
            if day and (day in exams or settings.get(day,{}).get('kind')=='descanso' or overrides.get(day,{}).get('mode') in EXCLUSIVE):
                row.update(status='blocked',reason='Conflito com prova, simulado completo ou programação protegida; mova este treino.')
        from .exam_practice import recover_area_occurrences
        p=AdaptiveProfile(**self.store.profile()['profile'])
        record['occurrences']=recover_area_occurrences(record['occurrences'],MockExams(self.repository).active(),today_local().isoformat(),
            min(p.exam_date,record['request']['end']),p,settings,overrides,self.store.active(today_local().isoformat()),exams)
        return record

    def preview_area_schedule(self,first,end,frequency,questions,institutions,exceptions=None,topic_dates=None):
        current=today_local().isoformat(); token=self.agenda.token(); old=self.area_schedule()
        p=AdaptiveProfile(**self.store.profile()['profile'])
        if end>p.exam_date or end>(_date(current)+timedelta(days=547)).isoformat(): raise ValueError('Use datas até a prova e até 18 meses à frente.')
        if first<max(current,p.start_date or current) and (not old or first!=old['request']['first']): raise ValueError('Comece a partir de hoje e do início da preparação.')
        if topic_dates is not None and (not isinstance(topic_dates,dict) or any(not isinstance(k,str) or not isinstance(v,str) for k,v in topic_dates.items())):
            raise ValueError('Informe os temas e suas datas na prévia.')
        if exceptions is not None and not isinstance(exceptions,dict): raise ValueError('Informe as mudanças por ocorrência.')
        old_dates=(old or {}).get('request',{}).get('topic_dates',{})
        sessions=self.store.active(current)
        previous_rows={r['topic_id']:r for r in self.agenda.active(sessions,current)['rows'] if old and r['plan_id']==old['id']}
        outstanding=set(previous_rows)
        topic_dates={k:v for k,v in (topic_dates or {}).items() if not (old_dates.get(k)==v and (v<current or k not in outstanding))}
        request=dict(first=first,end=end,frequency=frequency,questions=questions,institutions=institutions,exceptions=exceptions or {},topic_dates=topic_dates or {})
        reconfigured=bool(old and any(request[k]!=old['request'][k] for k in ('first','end','frequency','questions','institutions')))
        if reconfigured:
            valid_ids={r['id'] for r in area_rotation(first,end,frequency,questions,institutions)}
            request['exceptions']={k:v for k,v in request['exceptions'].items() if k in valid_ids}
        occurrences=area_institutions(area_rotation(first,end,frequency,questions,institutions),self.agenda.records(),current)
        if set(request['exceptions'])-{r['id'] for r in occurrences}: raise ValueError('Ocorrência desconhecida.')
        manual_dates=[]
        for row in occurrences:
            if row['id'] not in request['exceptions']: continue
            day=request['exceptions'][row['id']]
            if day is not None:
                _date(day)
                if not first<=day<=end: raise ValueError('Mova o treino dentro do período da série.')
                manual_dates.append(day)
            row['date']=day
        if len(manual_dates)!=len(set(manual_dates)): raise ValueError('Dois treinos manuais não podem ocupar a mesma data.')
        results=MockExams(self.repository).active(); protected={r['exam']['practice_id'] for r in results if r['exam'].get('practice_id')}
        if old:
            after={r['id']:r for r in occurrences}
            for row in old['occurrences']:
                if row['id'] in protected or row['original_date']<current and row['id'] not in (exceptions or {}):
                    if row['id'] in (exceptions or {}) and exceptions[row['id']]!=row['date']:
                        raise ValueError('Preserve treinos passados e com resultado. Mude apenas as próximas ocorrências.')
                    after[row['id']]=dict(row)
            occurrences=sorted(after.values(),key=lambda r:(r['original_date'],r['id']))
        base=self.agenda.active(sessions,current,excluded_plan_ids=[old['id']] if old else [])
        settings=self.store.days(); exams={r['date'] for r in self.exam_dates() if r['kind']=='exam_date'}
        from .exam_practice import recover_area_occurrences
        occurrences=recover_area_occurrences(occurrences,results,current,end,p,settings,base['overrides'],sessions,exams)
        from .study_calendar import forecast_calendar
        horizon=min(90,max(1,(_date(end)-_date(current)).days+1))
        def project(agenda):
            ov=self.overview(current,_agenda_override=agenda)
            return forecast_calendar(ov['planning_states'],p,current,horizon,sessions,settings,ov['plan'],agenda,next_contact_only=True)
        baseline=project(base)
        # Operational pressure, not a retention probability: retain the existing
        # incidence/performance ranking and avoid displacing urgent blocks.
        pressure={d['date']:sum(i['questions']*{'urgente':4,'alta':2}.get(i['priority'],1) for i in d['items']) for d in baseline}
        def unavailable(day,dose=questions):
            cfg=settings.get(day,{'kind':'normal','questions':p.max_questions})
            if day in exams: return 'prova'
            if cfg['kind']=='descanso': return 'descanso'
            if base['overrides'].get(day,{}).get('mode') in EXCLUSIVE: return 'programação protegida'
            from .study_replanning import effective_routine
            from .exam_practice import area_extra_volume
            _,budget=effective_routine(p,cfg,base['overrides'].get(day,{}))
            used=sum(s['entry']['questions'] for s in sessions if s['entry']['day']==day and s['entry']['kind']=='bloco')
            used+=area_extra_volume(results,sessions,day).get(day,0)
            if dose>max(0,budget-used): return 'capacidade diária insuficiente'
            return None
        fixed={r['date'] for r in occurrences if r['date'] and (r['date']<current or r['id'] in protected or r['id'] in request['exceptions'])}
        fixed_rows=[r for r in occurrences if r['date'] and (r['date']<current or r['id'] in protected or r['id'] in request['exceptions'])]
        if len(fixed)!=len(fixed_rows): raise ValueError('A data já contém outro treino, inclusive um resultado preservado.')
        occupied=set(fixed)
        for row in occurrences:
            day=row['date']
            if not day or day<current or row['id'] in protected: continue
            row.pop('status',None); row.pop('reason',None)
            if row['id'] in request['exceptions']:
                if unavailable(day): raise ValueError(f'Data manual {day} indisponível: {unavailable(day)}. Escolha uma data livre de programação protegida.')
                row['status']='manual'
                continue
            reason=unavailable(day)
            # Keep valid requested dates; only resolve conflicts/collisions.
            if reason or day in occupied:
                candidates=[(_date(day)+timedelta(days=o)).isoformat() for o in range(-7,8)]
                candidates=[d for d in candidates if max(current,first)<=d<=end and not unavailable(d) and d not in occupied
                            and all(abs((_date(d)-_date(other)).days)>=2 for other in occupied)]
                if candidates:
                    chosen=min(candidates,key=lambda d:(abs((_date(d)-_date(day)).days),pressure.get(d,0),d))
                    row.update(date=chosen,status='moved',reason=f'Remanejado de {day}: {reason or "proximidade de outro treino"}.')
                else: row.update(status='blocked',reason=f'Sem vaga próxima: {reason or "outro treino"}. Ajuste o período ou a carga.')
            occupied.add(row['date'])
        # A comparação usa o mesmo simulador dos próximos contatos; não assume melhora.
        view=self.overview(current); after=deepcopy(base); after['area_practice']=[r for r in occurrences if r['date'] and r.get('status')!='blocked']
        after['area_results']=[r for r in results if r['exam'].get('practice_id')]
        for day in {r['date'] for r in after['area_practice']}:
            if day and base['overrides'].get(day,{}).get('mode') not in EXCLUSIVE:
                after['overrides'][day]={**after['overrides'].get(day,{}),'area_reserved':practice_context(after,day)['reserved']}
        from .mock_schedule import calendar_changes
        options={}
        for day in baseline:
            for item in day['items']:
                options.setdefault(item['topic_id'],{**item,'date':day['date']})
        reservations={r['topic_id']:r for r in base['rows']}
        reservations.update(previous_rows)
        for key,item in options.items():
            if key in reservations: item['questions']=reservations[key]['remaining']
        rows=[]
        for topic_id,day in request['topic_dates'].items():
            _date(day)
            if topic_id not in options: raise ValueError('Escolha um tema presente nesta prévia.')
            item=options[topic_id]
            if not current<=day<=baseline[-1]['date'] or unavailable(day,item['questions']): raise ValueError('Data do tema fora da prévia, protegida ou sem capacidade. Escolha uma data livre.')
            rows.append({**reservations.get(topic_id,{}),'topic_id':topic_id,'path':item['path'],'date':day,'original_due':reservations.get(topic_id,{}).get('original_due',item['date']),
                         'questions':item['questions'],'remaining':item['questions'],'manual_date':True,'created_day':current,'cutoff':max((s['id'] for s in sessions),default=0),'plan_id':0})
        after['rows']=[r for r in after['rows'] if r['topic_id'] not in request['topic_dates']]+deepcopy(rows)
        projected=project(after)
        for row in rows:
            actual=sum(i['questions'] for d in projected if d['date']==row['date'] for i in d['items'] if i['topic_id']==row['topic_id'])
            if actual<row['questions']: raise ValueError(f'Sem capacidade para a dose completa de {row["path"][-1]} nessa data. Escolha outro dia.')
        changes=calendar_changes(project(view['agenda']),projected)
        if token!=self.agenda.token(): raise ValueError('Seu plano mudou. Recalcule a prévia.')
        return {'request':request,'occurrences':occurrences,'topic_changes':changes,'token':token,'created_day':current,
                'replaces_plan_id':old['id'] if old else None,'window_days':horizon,'rows':rows,
                'topic_options':[{'topic_id':i['topic_id'],'path':i['path'],'date':i['date'],'questions':i['questions'],'priority':i['priority']} for i in options.values()]}

    def apply_area_schedule(self,preview):
        self._practice_preview_current(preview)
        fresh=self.preview_area_schedule(**preview['request'])
        if fresh!=preview: raise ValueError('A programação mudou. Recalcule a prévia.')
        if any(r.get('status')=='blocked' for r in fresh['occurrences']): raise ValueError('Há treinos sem vaga. Ajuste a prévia antes de aplicar.')
        return self.agenda.append({**fresh,'kind':'reschedule.apply','scope':'area_practice','selected':list(fresh['request']['topic_dates']),
            'cutoff':max((e['id'] for e in self.store.events()),default=0)},fresh['token'])

    def _practice_preview_current(self,preview):
        if preview['created_day']!=today_local().isoformat() or preview['token']!=self.agenda.token():
            raise ValueError('O plano mudou. Recalcule a prévia.')

    def preview_area_institution(self, occurrence_id, institution):
        current=today_local().isoformat();token=self.agenda.token()
        schedule=self.area_schedule()
        row=next((r for r in (schedule or {}).get('occurrences',[]) if r['id']==occurrence_id),None)
        completed=any(r['exam'].get('practice_id')==occurrence_id for r in MockExams(self.repository).active())
        if not row or completed or not row['date']:
            raise ValueError('Escolha um treino programado e ainda sem resultado.')
        institution=institution.strip()
        if not institution or len(institution)>200 or normalize_path([institution])==normalize_path([row['institution']]):
            raise ValueError('Informe uma instituição diferente da atual.')
        return {'occurrence_id':occurrence_id,'institution':institution,'previous_institution':row['institution'],
                'date':row['date'],'area':row['area'],'questions':row['questions'],'created_day':current,'token':token}

    def apply_area_institution(self, preview):
        self._practice_preview_current(preview)
        fresh=self.preview_area_institution(preview['occurrence_id'],preview['institution'])
        if fresh!=preview:raise ValueError('O treino mudou. Confira a nova prévia.')
        return self.agenda.append({**fresh,'kind':'area.institution'},fresh['token'])

    def register_area_result(self,occurrence_id,day,questions,correct,*,unseen=False,token=None,review=None):
        old=self.area_schedule()
        row=next((r for r in (old or {}).get('occurrences',[]) if r['id']==occurrence_id),None)
        if not row or not row['date'] or row.get('status')=='blocked': raise ValueError('Escolha um treino programado e disponível.')
        checked=self.check_session_review(review,questions-correct) if review is not None else None
        exam=MockExam(day,questions,correct,kind='outro',institution=row['institution'],
            name=row['institution']+' · '+row['area'],unseen_questions=unseen,practice_id=occurrence_id,
            areas=[{'area':row['area'],'questions':questions,'correct':correct}],review=checked)
        return MockExams(self.repository).save(exam,expected_token=token)

    def mock_errors(self,exam_key,*,results=None,records=None):
        exam=next((r for r in (self.correction_results() if results is None else results) if r['exam_key']==exam_key),None)
        if not exam: raise ValueError('Escolha um resultado ativo.')
        last=next((r for r in reversed(self.agenda.records() if records is None else records)
                   if r.get('kind')=='mock.errors' and r['exam_key']==exam_key),None)
        initial=exam['exam'].get('review') or {}
        rows=last['errors'] if last else initial.get('errors') or None
        if rows is None:
            rows=[{'path':t['path'],'errors':t['questions']-t['correct']} for t in exam['exam']['topics'] if t['questions']>t['correct']]
        return {'exam':exam,'errors':rows,'doubts':(last or {}).get('doubts',initial.get('doubts',[])),
                'annotation_id':last['id'] if last else 0,
                'stale':last['exam_version']!=exam['version'] if last else bool(initial.get('needs_check'))}

    def save_mock_errors(self,exam_key,version,errors,expected_annotation_id,token,*,doubts=None):
        context=self.mock_errors(exam_key)
        if context['exam']['version']!=version or context['annotation_id']!=expected_annotation_id: raise ValueError('Os erros ou o resultado mudaram. Atualize a tela.')
        exam=context['exam']['exam']
        checked=self.check_session_review({'errors':errors,'doubts':context['doubts'] if doubts is None else doubts},
                                          exam['questions']-exam['correct'])
        return self.agenda.append({'kind':'mock.errors','created_day':today_local().isoformat(),'exam_key':exam_key,
            'exam_version':version,**checked,'previous_id':expected_annotation_id},token)

    def correction_schedule(self,exam_key):
        return next((r for r in reversed(effective_applies(self.agenda.records(),today_local().isoformat()))
            if r.get('scope')=='mock_correction' and exam_key in r.get('exam_keys',[r.get('exam_key')])),None)

    def preview_mock_correction(self,exam_key,start,questions=30):
        return self.preview_mock_corrections([exam_key],start,questions)

    def preview_mock_corrections(self,exam_keys,start,questions=30,*,reorder=False):
        """Uma fila de transferência para provas completas e treinos por área.

        Somente erros informados e pendências reais entram nela. Reservas
        flexíveis cedem prioridade sem perder histórico; a prévia é reversível.
        """
        from .exam_practice import (CORRECTION_POLICY,COVERAGE_CORRECTION_POLICY,broad_coverage,MAX_DAILY_CORRECTION,
                                    correction_sources,schedule_corrections,priority_regular_review)
        from .study_agenda import flexible_reservation
        from .study_allocation import topic_is_new
        current=today_local().isoformat(); _date(start)
        _number(questions,'Questões da correção por dia',positive=True,integer=True,maximum=1000)
        if not isinstance(exam_keys,list) or not exam_keys or any(not isinstance(k,str) for k in exam_keys):
            raise ValueError('Escolha pelo menos um resultado válido.')
        requested=list(dict.fromkeys(exam_keys))
        token=self.agenda.token(); catalog,_=self.catalog(current)
        view=self.overview(current); p=AdaptiveProfile(**view['profile'])
        if start<current or start>p.exam_date: raise ValueError('Escolha uma data de hoje em diante, dentro da preparação.')
        base=view['agenda']; pending={r['topic_id']:r for r in base['rows'] if r.get('correction') and correction_sources(r)}
        latest_plans={k:r for r in base['active'] if r.get('scope')=='mock_correction'
                      for k in r.get('exam_keys',[r.get('exam_key')])}
        records=self.agenda.records()
        active_results=self.correction_results(records)
        active_keys={e['exam_key'] for e in active_results}
        contexts={}
        checked={}
        refs={}
        annotations={r['id']:r for r in records if r.get('kind')=='mock.errors'}
        def get_context(key,required):
            if key in contexts:return contexts[key]
            if key not in active_keys:
                if required: raise ValueError('Escolha um resultado ativo.')
                return None
            context=self.mock_errors(key,results=active_results,records=records); exam=context['exam']
            if context['stale']:
                if required: raise ValueError('O resultado foi corrigido. Confira e salve novamente os temas errados.')
                return None
            if required and start<exam['exam']['day']: raise ValueError('Escolha uma data após o simulado.')
            try:
                from .exam_practice import validate_session_review
                review=validate_session_review(context,catalog,exam['exam']['questions']-exam['exam']['correct'])
            except ValueError:
                if required:raise
                return None
            topics={stable_topic_id(path):{'path':path,'doubt':True} for path in review['doubts']}
            for row in review['errors']:
                topics.setdefault(row['topic_id'],{}).update(row)
            contexts[key]=context; checked[key]=topics
            refs[key]={'version':exam['version'],'annotation_id':context['annotation_id']}
            return context
        for key in requested:get_context(key,True)
        grouped={}
        def include(key,tid,row):
            item=grouped.setdefault(tid,{'topic_id':tid,'path':row['path'],'source_counts':{},'source_doubt_keys':[]})
            if 'errors' in row:item['source_counts'][key]=row['errors']
            if row.get('doubt') and key not in item['source_doubt_keys']:item['source_doubt_keys'].append(key)
        covered={}
        def prior_coverage(key):
            old=latest_plans.get(key)
            old_ref=(old or {}).get('exam_refs',{}).get(key)
            if old_ref is None and old and old.get('exam_key')==key:
                old_ref={'version':old.get('exam_version'),'annotation_id':old.get('annotation_id')}
            if old_ref!=refs[key]:
                if not old_ref or old_ref.get('version')!=refs[key]['version']: return set()
                previous_id=old_ref.get('annotation_id')
                previous=annotations.get(previous_id,{})
                if previous_id==0:
                    exam=contexts[key]['exam']['exam']
                    previous=dict(exam.get('review') or {})
                    if not previous.get('errors'):
                        previous['errors']=[{'path':row['path'],'errors':row['questions']-row['correct']}
                                            for row in exam['topics'] if row['questions']>row['correct']]
                before={stable_topic_id(path):('doubt',None) for path in previous.get('doubts',[])}
                before.update({stable_topic_id(row['path']):('error',row['errors']) for row in previous.get('errors',[])})
                unchanged={tid for tid,row in checked[key].items()
                           if before.get(tid)==(('error',row['errors']) if 'errors' in row else ('doubt',None))}
            else:
                unchanged=set(checked[key])
            return unchanged & set((old or {}).get('covered_by_exam',{}).get(key,
                [r['topic_id'] for r in (old or {}).get('rows',[]) if key in correction_sources(r)]))
        for key in requested:
            covered[key]=prior_coverage(key)
            for tid,row in checked[key].items():
                # Uma prévia repetida não cria outro reforço já concluído.
                if tid in covered[key] and (tid not in pending or key not in correction_sources(pending[tid])):continue
                include(key,tid,row)
        # Compactar apenas reservas ainda pendentes de outros exames; nunca
        # ressuscitar os blocos concluídos nem inventar erros não informados.
        for tid,row in pending.items():
            sources=correction_sources(row)
            if not all(get_context(k,k in requested) is not None for k in sources):continue
            for key in sources:
                if tid in checked[key]:include(key,tid,checked[key][tid])
        valid_states={t['topic_id'] for t in catalog}
        states=[t for t in view['states'] if t['topic_id'] in valid_states and not t.get('group_members')]
        # Incidência individual só quando todos os resultados são da mesma
        # banca e há uma fonte específica importada. De outra forma, conjunta.
        institutions={context['exam']['exam'].get('institution') for context in contexts.values()}
        institution=next(iter(institutions)) if len(institutions)==1 else None
        datasets=[d for d in self.guide.datasets() if institution and
            {tuple(normalize_path([i])) for i in d['institutions']}=={tuple(normalize_path([institution]))}]
        basis=('Incidência conjunta disponível; dificuldade observada e recorrência dos erros. Pesos operacionais.' if view['incidence']['contexts'] else
               'Sem incidência importada: dificuldade observada e recorrência dos erros; pesos operacionais.')
        if datasets:
            from .adaptive_planning import incidence_weights
            incidence=incidence_weights(states,datasets,{institution:1},current,p.parameters)
            if incidence['contexts']:
                states=[{**t,'importance':incidence['weights'][t['topic_id']]} for t in states]
                basis=f'Incidência específica de {institution}; dificuldade observada e recorrência dos erros. Pesos operacionais.'
        compact=broad_coverage(p)
        policy=COVERAGE_CORRECTION_POLICY if compact else CORRECTION_POLICY
        errors=[]
        for item in grouped.values():
            counts=item['source_counts']
            source_keys=list(dict.fromkeys([*counts,*item['source_doubt_keys']]))
            known=sum(n for n in counts.values() if n is not None)
            unknown=sum(n is None for n in counts.values())
            fresh_severe=any(0<=(_date(current)-_date(contexts[k]['exam']['exam']['day'])).days<=14
                             and contexts[k]['exam']['exam']['correct']/contexts[k]['exam']['exam']['questions']<=.60
                             for k in counts)
            error_days=[contexts[k]['exam']['exam']['day'] for k in source_keys]
            age=max(0,(_date(current)-_date(max(error_days))).days)
            timing_weight=1+min(.4, .15*max(0,len(counts)-1))+.5*max(0,1-age/28)
            errors.append({**item,'errors':None if unknown else known,'known_errors':known,'unknown_error_results':unknown,
                           'weight_errors':known+unknown,
                           'doubt_only':not counts,
                           'first_error_day':min(error_days),'last_error_day':max(error_days),'timing_weight':timing_weight,
                           **({'fresh_severe':fresh_severe} if compact else {}),
                           'source_exam_keys':source_keys,'source_exam_key':source_keys[0]})
        doses=correction_doses(errors,states,p.min_block,compact=compact)
        selected=set(grouped)
        # Remover reservas antigas de erros retirados da anotação, desde que
        # não sejam compartilhadas com outra fonte válida.
        for tid,row in pending.items():
            if set(correction_sources(row))<=set(requested):selected.add(tid)
        replaced=[r for r in base['rows'] if r['topic_id'] in selected]
        adjusted=[]; shared=[]; retained=[]
        has_anchor=bool(view['plan'].get('daily_anchor_id'))
        pinned_today={i['topic_id'] for i in view['plan']['items']} if has_anchor else set()
        first_open=max(start,(_date(current)+timedelta(days=1)).isoformat()) if has_anchor else start
        for row in doses:
            prior=next((r for r in replaced if r['topic_id']==row['topic_id']),None)
            if prior and ((not prior.get('correction') and not flexible_reservation(prior))
                          or (prior['date']==current and row['topic_id'] in pinned_today)):
                # Uma data explicitamente escolhida pelo usuário continua
                # protegida. O mesmo bloco serve como contato de reforço.
                shared.append({**row,'questions':prior['remaining'],'date':prior['date'],
                               'original_due':prior['original_due'],'new_topic':prior.get('new_topic',False),
                               'manual_date':prior.get('manual_date',False),'shared_reservation':True})
                continue
            if (compact and not reorder and prior and prior.get('correction') and prior['date']>=current
                    and set(row['source_exam_keys'])==set(correction_sources(prior))
                    and all(row['topic_id'] in prior_coverage(k) for k in row['source_exam_keys'])):
                # Só antecipar quando a nova vaga existe. As reservas de
                # segurança conservam a data e a quantidade de prática.
                retained.append({**row,'questions':prior['remaining'],'date':prior['date'],
                                 'original_due':prior['original_due'],'not_before':first_open,
                                 'days_late':prior.get('days_late',0),'new_topic':False})
                continue
            if prior and prior.get('correction') and set(row['source_exam_keys'])<=set(correction_sources(prior)):
                row={**row,'questions':max(0,row['questions']-(prior['questions']-prior['remaining']))}
            earlier=(prior and prior.get('correction') and bool(set(correction_sources(prior))-set(requested)))
            not_before=first_open if has_anchor else max(current,min(start,prior['date'])) if earlier else start
            row={**row,'not_before':not_before,
                       'original_due':min(start,prior.get('original_due',start)) if prior and prior.get('correction') else start}
            if row['questions']:adjusted.append(row)
        usage={}
        by_path={tuple(normalize_path(t['path'])):t for t in states}
        from .mock_exams import _prefix
        converted_area_prefixes=tuple(_prefix(r['exam_key']) for r in base.get('area_results',[]))
        for session in view['sessions']:
            e=session['entry']
            if e['kind']=='bloco' and not session['session_id'].startswith(converted_area_prefixes):
                u=usage.setdefault(e['day'],{'total':0,'reviews':0,'slots':0,'new':0,'new_slots':0})
                u['total']+=e['questions'];u['reviews']+=e['questions'];u['slots']+=1
                state=by_path.get(tuple(normalize_path(e['path'])))
                if state and topic_is_new(state):u['new']+=e['questions'];u['new_slots']+=1
        usage.setdefault(current,{})['correction']=base.get('correction_done_today',0)
        # Shared user reservations remain fixed for the scheduler and are
        # attributed to the exams without requiring an additional block.
        schedule_base={**base,'priority_review_reserve':any(priority_regular_review(t,start,selected) for t in states),
                       'rows':[r for r in base['rows'] if r['topic_id'] not in selected]+
                       [{**r,'remaining':r['questions']} for r in shared]}
        first=min([start]+[r['not_before'] for r in adjusted])
        planned,unassigned=schedule_corrections(adjusted,p,first,questions,self.store.days(),schedule_base,usage,retained=retained)
        rows=[{**r,'correction':True,'reinforcement_policy':policy,
               'correction_daily_limit':min(questions,MAX_DAILY_CORRECTION)} for r in planned+shared]
        rows.sort(key=lambda r:(r['date'],-r['weight'],r['path']))
        if token!=self.agenda.token(): raise ValueError('Seu plano mudou. Recalcule a prévia.')
        primary=requested[0]; all_keys=list(dict.fromkeys(requested+[k for r in errors for k in correction_sources(r)]))
        coverage={k:sorted(prior_coverage(k)|{r['topic_id'] for r in errors if k in correction_sources(r)}) for k in all_keys}
        review_before={r['topic_id']:r['date'] for r in replaced}
        timing={'within_7':0,'within_14':0,'advanced':0,'later':0,'priority_before_14':0,'priority_after_14':0}
        top={r['topic_id'] for r in sorted(doses,key=lambda r:-r['weight']*r['timing_weight'])[:(len(doses)+3)//4]}
        two_weeks=(_date(current)+timedelta(days=14)).isoformat()
        for row in rows:
            row['previous_date']=review_before.get(row['topic_id'])
            row['days_since_error']=max(0,(_date(row['date'])-_date(row['last_error_day'])).days)
            wait=(_date(row['date'])-_date(current)).days
            timing['within_7']+=wait<=7
            timing['within_14']+=wait<=14
            if row['topic_id'] in top:
                timing['priority_after_14']+=wait<=14
                timing['priority_before_14']+=bool(row['previous_date'] and row['previous_date']<=two_weeks)
            if row['previous_date']:
                timing['advanced']+=row['date']<row['previous_date']
                timing['later']+=row['date']>row['previous_date']
        before_today={(r['topic_id'],r['date'],r['remaining']) for r in replaced if r['date']<=current}
        after_today={(r['topic_id'],r['date'],r['questions']) for r in rows if r['date']<=current}
        return {'exam_key':primary,'exam_version':refs[primary]['version'],'annotation_id':refs[primary]['annotation_id'],
                'exam_keys':all_keys,'requested_exam_keys':requested,'exam_refs':{k:refs[k] for k in all_keys},
                'covered_by_exam':coverage,
                'start':start,'questions':questions,'daily_limit':min(questions,MAX_DAILY_CORRECTION),
                'rows':rows,'selected':sorted(selected),'replaced':replaced,'unassigned':unassigned,'token':token,'timing':timing,
                'created_day':current,'overrides':{},'replaces_plan_id':None,'basis':basis,'reorder':reorder,
                'preserve_today':before_today==after_today,
                'policy':policy}

    def apply_mock_correction(self,preview):
        self._practice_preview_current(preview)
        fresh=self.preview_mock_corrections(preview.get('requested_exam_keys',[preview['exam_key']]),preview['start'],
                                            preview['questions'],reorder=preview.get('reorder',False))
        if fresh!=preview: raise ValueError('A correção mudou. Recalcule a prévia.')
        if fresh['unassigned']: raise ValueError('Há temas sem vaga. Amplie a carga ou antecipe a data antes de aplicar.')
        return self.agenda.append({**fresh,'kind':'reschedule.apply','scope':'mock_correction',
            'cutoff':max((e['id'] for e in self.store.events()),default=0)},fresh['token'])
