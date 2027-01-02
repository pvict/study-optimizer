"""Treino R+ complementar. Não cria StudyEntry nem MockExam, ou dívida R1."""
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from uuid import uuid4
import json

from .models import normalize_path
from .planner_service import today_local, valid_date
from .study_attention import attention_overview
from .study_models import AdaptiveProfile
from .study_replanning import effective_routine
from .rplus_sources import public_sources


PROTECTED={'mock_day','mock_reserved','final_review','final_rest','external_day'}
MIN_QUESTIONS=8


def _key(path):return tuple(normalize_path(path))


def _int(value,low,high,label):
    if type(value) is not int or not low<=value<=high:raise ValueError(f'{label}: informe um inteiro entre {low} e {high}.')
    return value


@dataclass(frozen=True)
class RPlusSettings:
    sessions_per_week:int=0
    questions:int=15
    preferred_days:tuple=(1,3)
    daily_ceiling:int=150
    start_day:str|None=None

    def validate(self):
        _int(self.sessions_per_week,0,2,'Treinos por semana')
        _int(self.questions,MIN_QUESTIONS,30,'Questões do treino')
        _int(self.daily_ceiling,MIN_QUESTIONS,1000,'Limite combinado diário')
        if self.questions>self.daily_ceiling:raise ValueError('O treino deve caber no limite combinado diário.')
        if (not isinstance(self.preferred_days,(list,tuple)) or not 1<=len(self.preferred_days)<=2 or
            any(type(d) is not int or not 0<=d<=6 for d in self.preferred_days) or
            len(set(self.preferred_days))!=len(self.preferred_days) or len(self.preferred_days)<self.sessions_per_week):
            raise ValueError('Escolha dias preferidos distintos para os treinos.')
        if self.start_day is not None:valid_date(self.start_day)
        return self


def schedule_slots(settings,as_of,profile,days,overrides,results,skipped,*,weeks=4,today_load=None,protected_days=(),daily=None,fixed=None):
    """Previsão por semana civil, com recuperações dentro da cota de R+."""
    settings.validate();anchor=valid_date(as_of);_int(weeks,1,12,'Semanas')
    if not settings.sessions_per_week:return []
    start=max(anchor,valid_date(settings.start_day) if settings.start_day else anchor,
              valid_date(profile.start_date) if profile.start_date else anchor)
    end=valid_date(profile.exam_date)
    occupied={date.fromisoformat(r['day']) for r in results if r['day']<=as_of}
    occupied.update(date.fromisoformat(d) for d in skipped if d<=as_of)
    monday=anchor-timedelta(days=anchor.weekday());output=[]
    for offset in range(weeks):
        first=monday+timedelta(weeks=offset);last=first+timedelta(days=6)
        completed=sorted(d for d in occupied if first<=d<=last)
        count=max(0,settings.sessions_per_week-len(completed))
        if not count:continue
        candidates={}
        for i in range(7):
            day=first+timedelta(days=i);key=day.isoformat();cfg=days.get(key,{'questions':profile.max_questions,'kind':'normal'})
            over=overrides.get(key,{})
            if day<start or day>end or key in protected_days or day in occupied or cfg.get('kind')!='normal' or over.get('mode') in PROTECTED or over.get('area_reserved',0):continue
            _,budget=effective_routine(profile,cfg,over)
            if budget<=0:continue
            extra=sum(e['questions'] for e in cfg.get('extra_topics',[]))
            load=budget+over.get('recovery_reserved',0)+extra
            if day==anchor and today_load is not None:load=max(load,today_load)
            if day==anchor and daily is not None:
                if daily['slot']:candidates[day]=daily['slot']['primary_load']
            elif load+settings.questions<=settings.daily_ceiling:
                candidates[day]=load
        chosen=[]
        preferences=sorted(settings.preferred_days[:settings.sessions_per_week])[len(completed):]
        if daily and daily['slot'] and anchor in candidates and first<=anchor<=last:
            chosen.append(anchor)
            preferences.remove(min(preferences,key=lambda d:abs((anchor-(first+timedelta(days=d))).days)))
        for dt in sorted(candidates):
            saved = (fixed or {}).get(dt.isoformat())
            if not saved or not preferences or dt in chosen or candidates[dt]+saved['quantity']>settings.daily_ceiling:
                continue
            if all(abs((dt-other).days)>=2 for other in completed+chosen):
                chosen.append(dt)
                preferences.remove(min(preferences,key=lambda d:abs(dt.weekday()-d)))
        for preferred in preferences:
            ideal=first+timedelta(days=preferred)
            allowed=[d for d in candidates if d not in chosen and all(abs((d-other).days)>=2 for other in completed+chosen)]
            if not allowed:continue
            day=min(allowed,key=lambda d:(abs((d-ideal).days),d<ideal,d))
            chosen.append(day)
            if len(chosen)>=count:break
        output.extend({'date':d.isoformat(),'questions':settings.questions,'primary_load':candidates[d]} for d in sorted(chosen))
    return output


def rank_candidates(view,datasets,sources,results,as_of,planned=(),*,attention_rows=None):
    """Cruzamento de incidência específica R1 e presença R+ comprovada.

    Peso operacional, não probabilidade: base já praticada, lacuna moderada,
    tempo desde o contato, rodízio de áreas e referências de edições distintas.
    """
    day=valid_date(as_of);states={_key(t['path']):t for t in view['states']}
    source_map={_key(r['path']):r for r in sources}
    occupied=[r for r in results if r['day']<=as_of]+[r for r in planned if r['day']<=as_of]
    recent=[r for r in occupied if 0<=(day-date.fromisoformat(r['day'])).days<28]
    area_counts=Counter(area for _,area in {(r['day'],_key(r['path'][:1])) for r in recent})
    recent_paths={_key(r['path']) for r in recent if (day-date.fromisoformat(r['day'])).days<14}
    result=[]
    # A incidência e o histórico do R1 são observados na data da visão, não no futuro.
    rows=attention_overview(view,datasets,view['date'])['rows'] if attention_rows is None else attention_rows
    for row in rows:
        key=_key(row['path']);source=source_map.get(key);t=states[key]
        if not source or key in recent_paths or row['never_practiced']:continue
        available=source['available']
        if available is not None and available<MIN_QUESTIONS:continue
        exact=[i for i in row['incidences'] if i['exact'] and i['value']>0]
        if not exact:continue
        minimum=view['profile'].get('min_block',10)
        stats=t.get('performance') or {};rate=stats.get('observed') if stats.get('exact_n',0)>=minimum else None
        if t.get('weak_recent_transfer') or rate is not None and rate<.60:continue
        # Sem acerto objetivo suficiente, não se inventa uma lacuna percentual.
        deficit=max(0,view['profile'].get('target_accuracy',90)/100-rate) if rate is not None else 0
        age=min(90,row['days_without_contact'] or 0)
        editions=len({r['year'] for r in source['references'] if 'year' in r})
        prior=[r for r in results if r['day']<=as_of and _key(r['path'])==key]
        n_rplus=sum(r['questions'] for r in prior);k_rplus=sum(r['correct'] for r in prior)
        # R+ usa uma base própria. O pequeno bônus é amortecido por uma
        # prior Beta(2,2) e nunca altera a dificuldade, a meta ou o calendário R1.
        rplus_factor=1+.20*max(0,.80-(k_rplus+2)/(n_rplus+4)) if n_rplus else 1
        importance=max(.000001,row['importance'])
        score=importance*(1+deficit)*(1+age/180)*(1+.15*min(2,max(0,editions-1)))*rplus_factor/(1+area_counts[_key(row['path'][:1])])
        result.append({'topic_id':row['topic_id'],'path':list(row['path']),'incidences':exact,'available':available,
                       'references':source['references'],'source':source.get('source','Fonte informada'),
                       'score':score,'r1_rate':rate,'r1_n':stats.get('exact_n',0) if rate is not None else None,
                       'rplus_rate':k_rplus/n_rplus if n_rplus else None,'rplus_n':n_rplus})
    return sorted(result,key=lambda r:(-r['score'],r['path']))


class RPlusService:
    def __init__(self,service):self.service=service;self.agenda=service.agenda

    def _records(self):
        with self.service.repository._connection() as db:
            return [{'id':r['id'],**json.loads(r['payload'])} for r in db.execute(
                "SELECT id,payload FROM study_plan_runs WHERE json_extract(payload,'$.kind') LIKE 'rplus.%' ORDER BY id")]

    def settings(self,records=None):
        records=self._records() if records is None else records
        row=next((r for r in reversed(records) if r['kind']=='rplus.settings'),None)
        return RPlusSettings(**row['settings']).validate() if row else RPlusSettings()

    def configure(self,settings,token):
        settings.validate();data=asdict(settings)
        if settings.sessions_per_week and not data['start_day']:data['start_day']=today_local().isoformat()
        previous=next((r['id'] for r in reversed(self._records()) if r['kind']=='rplus.settings'),None)
        return self.agenda.append({'kind':'rplus.settings','created_day':today_local().isoformat(),'settings':data,'previous_id':previous},token)

    def _path(self,path):
        if not isinstance(path,list) or len(path)<2 or any(not isinstance(p,str) or not p.strip() for p in path):raise ValueError('Escolha um tema específico do catálogo.')
        catalog,_=self.service.catalog(today_local().isoformat())
        matches=[t['path'] for t in catalog if _key(t['path'])==_key(path) and t.get('is_leaf') is not False]
        if len(matches)!=1:raise ValueError('O tema não está no catálogo específico atual.')
        return list(matches[0])

    def set_source(self,path,available,source,token):
        path=self._path(path);_int(available,0,100000,'Questões disponíveis')
        if not isinstance(source,str) or not source.strip() or len(source)>200:raise ValueError('Informe a origem do recorte R+.')
        previous=next((r['id'] for r in reversed(self._records()) if r['kind']=='rplus.source' and _key(r['path'])==_key(path)),None)
        return self.agenda.append({'kind':'rplus.source','created_day':today_local().isoformat(),'path':path,
                                   'available':available,'source':source.strip(),'previous_id':previous},token)

    def sources(self,states,records=None):
        records=self._records() if records is None else records
        result={_key(r['path']):r for r in public_sources(states)}
        for r in records:
            if r['kind']=='rplus.source':
                k=_key(r['path']);result[k]={**result.get(k,{'references':[]}),
                    'path':r['path'],'source':r['source'],'available':r['available']}
        return list(result.values())

    def versions(self,records=None):
        return [r for r in (self._records() if records is None else records) if r['kind']=='rplus.result']

    def results(self,records=None):
        latest={r['result_id']:r for r in self.versions(records)}
        return sorted((r for r in latest.values() if r['action']=='save'),key=lambda r:(r['day'],r['id']),reverse=True)

    def save_result(self,path,day,questions,correct,source,token,*,result_id=None,expected_version=0,review=None):
        valid_date(day,past=True);_int(questions,1,1000,'Questões feitas');_int(correct,0,questions,'Acertos')
        if not isinstance(source,str) or not source.strip() or len(source)>200:raise ValueError('Informe a origem do treino R+.')
        result_id=result_id or uuid4().hex
        if not isinstance(result_id,str) or not result_id or len(result_id)>100:raise ValueError('Identificador de treino inválido.')
        versions=self.versions();current=next((r for r in reversed(versions) if r['result_id']==result_id),None)
        if (current['version'] if current else 0)!=expected_version or current and current['action']!='save':raise ValueError('O treino mudou. Atualize o histórico.')
        if current and isinstance(path,list) and path==current['path']:path=list(current['path'])
        else:path=self._path(path)
        if any(r['result_id']!=result_id and r['day']==day and _key(r['path'])==_key(path) for r in self.results()):raise ValueError('Já existe um treino neste tema e dia; edite o registro anterior.')
        payload={'kind':'rplus.result','action':'save','result_id':result_id,'version':expected_version+1,'created_day':today_local().isoformat(),
                 'day':day,'path':path,'questions':questions,'correct':correct,'source':source.strip()}
        if review is not None:
            payload['review']=self.service.check_session_review(review,questions-correct)
        elif current and current.get('review') is not None:
            payload['review']=current['review']
            if payload['review']['errors'] and questions-correct!=current['questions']-current['correct']:
                payload['review']={**payload['review'],'needs_check':True}
        return {**payload,'id':self.agenda.append(payload,token)}

    def void_result(self,result_id,expected_version,token):
        old=next((r for r in self.results() if r['result_id']==result_id),None)
        if not old or old['version']!=expected_version:raise ValueError('O treino mudou. Atualize o histórico.')
        payload={k:v for k,v in old.items() if k!='id'};payload.update(action='void',version=expected_version+1,created_day=today_local().isoformat())
        return self.agenda.append(payload,token)

    def skip_today(self,token):
        day=today_local().isoformat();view=self.service.overview(day)
        if not any(r['date']==day for r in self.plan(view,weeks=1)):raise ValueError('Não há treino R+ previsto hoje.')
        return self.agenda.append({'kind':'rplus.skip','day':day,'created_day':day},token)

    @staticmethod
    def _daily_version(records):
        return max((r['id'] for r in records if r['kind'] in {'rplus.settings','rplus.source'}),default=0)

    def _daily(self,view,records):
        activities=view['agenda'].get('daily_activities',{})
        daily=activities.get('rplus')
        if activities.get('day')==view['date'] and daily and daily['version']==self._daily_version(records):
            return daily
        return None

    def daily_commitment(self,view):
        records=self._records()
        if not self.settings(records).sessions_per_week:
            return None
        daily=self._daily(view,records)
        if daily is not None and 'through' in daily:
            return daily
        day=view['date']
        schedule=self.plan(view,weeks=2)
        anchor=valid_date(day)
        return {'version':self._daily_version(records),
                'slot':next((s for s in schedule if s['date']==day),None),
                'through':(anchor+timedelta(days=13-anchor.weekday())).isoformat(),
                'upcoming':[s for s in schedule if s['date']>day]}

    def plan(self,view,weeks=4,*,only_day=None):
        records=self._records();settings=self.settings(records)
        if not settings.sessions_per_week:return []
        results=self.results(records);skipped=[r['day'] for r in records if r['kind']=='rplus.skip']
        plan=view['plan'];over=view['agenda']['overrides'];current=plan.get('routine_override',{})
        today_load=max(plan['target_questions'],plan['done_questions']+plan['questions'])+current.get('recovery_reserved',0)
        profile=AdaptiveProfile(**view['profile'])
        exam_dates={profile.exam_date}|{r['date'] for r in self.service.exam_dates() if r['kind']=='exam_date'}
        protected=set(self.service.recorded_mock_days())|exam_dates|{(date.fromisoformat(d)-timedelta(days=1)).isoformat() for d in exam_dates}
        daily=self._daily(view,records)
        from .training_recovery import rplus_pending
        recoveries=rplus_pending(self.agenda.records(),results,view['date'])
        fixed={r['due']:r for r in recoveries if r['due']>=view['date']}
        late_ids={r['slot']['topic_id'] for r in recoveries if r['due']<view['date']}
        slots=schedule_slots(settings,view['date'],profile,self.service.store.days(),over,results,skipped,
                             weeks=weeks,today_load=today_load,protected_days=protected,daily=daily,fixed=fixed)
        if not slots or only_day and not any(s['date']==only_day for s in slots):return []
        sources=self.sources(view['states'],records);datasets=self.service.guide.datasets();planned=[];output=[]
        attention_rows=attention_overview(view,datasets,view['date'])['rows']
        for slot in slots:
            if daily and slot['date']==view['date'] and daily['slot']:
                output.append(daily['slot'])
                planned.append({'day':slot['date'],'path':daily['slot']['path']})
                continue
            if slot['date'] in fixed and slot['primary_load']+fixed[slot['date']]['quantity']<=settings.daily_ceiling:
                row=fixed[slot['date']]
                recovered={**row['slot'], **slot, 'questions':row['quantity'],
                           'recovery_id':row['id'], 'missed_date':row['origin']}
                output.append(recovered)
                planned.append({'day':slot['date'],'path':recovered['path']})
                continue
            candidates=rank_candidates(view,datasets,sources,results,slot['date'],planned,attention_rows=attention_rows)
            # Uma pendência não substitui a sessão regular sem a confirmação.
            if not candidates:continue
            regular=[c for c in candidates if c['topic_id'] not in late_ids]
            if regular:
                candidates=regular
            else:
                # Só há temas vencidos e nenhuma sessão regular possível.
                missed=next(r for r in recoveries if r['due']<view['date'] and r['slot']['topic_id']==candidates[0]['topic_id'])
                slot={**slot,'recovery_id':missed['id'],'missed_date':missed['origin'],'suggested':True}
                late_ids.discard(candidates[0]['topic_id'])
            chosen=candidates[0];available=chosen['available'];q=min(slot['questions'],available) if available is not None else slot['questions']
            # Conteúdo vizinho é opcional: mesma subespecialidade, sem
            # obrigar a repartição em minúsculas amostras independentes.
            related=[r['path'] for r in candidates[1:] if len(r['path'])>2 and len(chosen['path'])>2
                     and _key(r['path'][:2])==_key(chosen['path'][:2])][:2]
            output.append({**slot,**chosen,'questions':q,'related':related})
            planned.append({'day':slot['date'],'path':chosen['path']})
        return [r for r in output if r['date']==only_day] if only_day else output
