"""Recursos HTTP da interface React. Os serviços Python continuam donos das regras."""
import base64
from collections import OrderedDict
from dataclasses import asdict
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from .backups import create_backup, inspect_backup, restore_backup
from .cloud_store import _active
from .consolidated_export import consolidated_csv
from .error_cards_service import ErrorCardsService
from .exam_goals import ExamGoals, ExamTarget
from .guide import GuideSettings
from .grouped_extra import extra_registration_groups, record_grouped_extra
from .grouping_service import apply_grouping, history as grouping_history, preview_grouping
from .home_priorities import priority_analysis
from .mentor import checkin_payload, latest_checkin, mentor_report
from .mock_exams import MockExam, MockExams
from .models import normalize_path, stable_topic_id
from .planner_completion import complete_partial_block
from .planner_service import today_local, valid_date
from .practical_reduction import PracticalReductionService
from .recovery import RecoveryService
from .rplus import RPlusService, RPlusSettings
from . import progress_report
from .study_attention import attention_filter, attention_overview
from .study_feedback import result_feedback
from .study_models import AdaptiveProfile, StudyEntry
from .study_errors import CAUSES, ErrorStore, StudyError


Int = Annotated[int, Field(strict=True, ge=0, le=1_000_000)]
Text = Annotated[str, Field(min_length=1, max_length=200)]
Day = Annotated[str, Field(pattern=r'^\d{4}-\d{2}-\d{2}$')]
StudyMode = Literal['novas', 'repetidas', 'mistas']
ProgressSource = Literal['all', 'lists', 'new', 'mixed', 'repeated', 'exam', 'area', 'rplus']
ProgressPeriod = Literal['7', '30', '90', '365']


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Expected(Input):
    token: Text


class Goal(Input):
    day: Day
    questions: Int
    kind: Literal['normal', 'plantao', 'descanso'] = 'normal'


class Confirm(Input):
    preview: UUID


class Extra(Input):
    day: Day
    topic_id: Text
    questions: Int
    revision: Int
    over_limit: bool = False


class RemoveExtra(Input):
    day: Day
    topic_id: Text
    revision: Int


class DayTopic(Input):
    day: Day
    topic_id: Text


class DayTopicAction(DayTopic, Expected):
    pass


class GroupSplit(Input):
    topic_id: Text
    start: Day | None = None
    questions: Annotated[int, Field(strict=True, ge=4, le=30)]
    per_day: Annotated[int, Field(strict=True, ge=1, le=4)]


class DayDecision(Expected):
    day: Day
    id: Int


class Swap(DayTopicAction):
    target_id: Text


class Counts(Input):
    questions: Int
    correct: Int
    confident_correct: Int | None = None


class GroupedExtra(Expected):
    group_id: Text
    day: Day
    mode: StudyMode
    request_id: UUID
    results: dict[Text, Counts] = Field(min_length=1, max_length=100)


class StudyResult(Input):
    request_id: UUID
    day: Day
    topic_id: Text
    kind: Literal['bloco', 'acumulado', 'contato'] = 'bloco'
    mode: StudyMode = 'mistas'
    questions: Int = 0
    correct: Int | None = None
    confident_correct: Int | None = None
    percent: float | None = None
    minutes: float | None = None
    last_contact: Day | None = None
    cards_created: Int = 0
    review_of: Text | None = None
    fragment_members: list[list[Text]] | None = None
    session_id: Text | None = None
    version: Int = 0


class Version(Input):
    key: Text
    version: Int


class TextImport(Input):
    text: str = Field(min_length=1, max_length=1_000_000)


class CardsLog(Expected):
    day: Day
    topic_id: Text
    covered: Int
    repeats: Int = 0
    recalled: Int | None = None
    request_id: UUID


class CardsSettings(Expected):
    daily: Int
    days: dict[Day, Int] = Field(max_length=548)


class CardsImport(Input):
    filename: Text
    html: str = Field(min_length=1, max_length=8_000_000)
    day: Day
    scope: Literal['pending', 'inventory', 'pass']
    new_pass: bool = False
    carry_schedule: bool = False


class PlannerImport(Input):
    filename: Text
    html: str = Field(min_length=1, max_length=8_000_000)
    day: Day
    include_incidence: bool = False
    institutions: list[Text] = Field(default_factory=list, max_length=40)
    preserve_missing_incidence: bool = False


class UploadedDocument(Input):
    filename: Text
    contents: str = Field(min_length=1, max_length=26_000_000)


class CardsUndo(Expected):
    id: Int


class AreaCounts(Input):
    area: Text
    questions: Int
    correct: Int


class TopicCounts(Input):
    path: list[Text] = Field(min_length=1, max_length=12)
    questions: Int
    correct: Int


class ExamError(Input):
    path: list[Text] = Field(min_length=1, max_length=12)
    errors: Int | None = None
    cause: Text | None = None


class SessionReview(Input):
    errors: list[ExamError] = Field(default_factory=list, max_length=500)
    doubts: list[list[Text]] = Field(default_factory=list, max_length=500)


class ExamResult(Input):
    request_id: UUID
    key: Text | None = None
    version: Int = 0
    day: Day
    questions: Int
    correct: Int
    name: Text
    kind: Literal['prova_oficial', 'prova_anterior', 'simulado_cursinho', 'outro'] = 'prova_anterior'
    institution: Text | None = None
    target_id: Text | None = None
    blank: Int | None = None
    minutes_used: float | None = None
    minutes_allowed: float | None = None
    score: float | None = None
    max_score: float | None = None
    conditions: Literal['realista', 'nao_realista'] = 'nao_realista'
    unseen_questions: bool = False
    note: str = Field(default='', max_length=1000)
    areas: list[AreaCounts] = Field(default_factory=list, max_length=10)
    topics: list[TopicCounts] = Field(default_factory=list, max_length=500)
    review: SessionReview | None = None


class AreaLog(Expected):
    occurrence_id: Text
    day: Day
    questions: Int
    correct: Int
    unseen: bool = False
    review: SessionReview | None = None


class AreaPlan(Input):
    first: Day
    end: Day
    frequency: Int
    questions: Int
    institutions: list[Text] = Field(min_length=1, max_length=10)
    exceptions: dict[Text, Day | None] = Field(default_factory=dict, max_length=160)
    topic_dates: dict[Text, Day] = Field(default_factory=dict, max_length=160)


class AreaInstitution(Input):
    occurrence_id: Text
    institution: Text


class ExamPlan(Input):
    first_day: Day
    interval: Int
    end: Day


class ExamMove(Input):
    occurrence_id: Text
    new_day: Day | None
    name: Text | None = None


class ExamErrors(Expected):
    key: Text
    version: Int
    annotation_id: Int
    errors: list[ExamError] = Field(max_length=500)
    doubts: list[list[Text]] | None = Field(default=None,max_length=500)


class CorrectionPlan(Input):
    exam_keys: list[Text] = Field(min_length=1, max_length=50)
    start: Day
    questions: Int = 30
    reorder: bool = False


class CorrectionDay(Input):
    source_id: Text
    day: Day


class RPlusConfig(Expected):
    sessions_per_week: Int
    questions: Int
    preferred_days: tuple[Int, ...] = Field(min_length=1, max_length=2)
    daily_ceiling: Int
    start_day: Day | None = None


class RPlusLog(Expected):
    path: list[Text] = Field(min_length=1, max_length=12)
    day: Day
    questions: Int
    correct: Int
    source: str = Field(default='', max_length=300)
    result_id: Text | None = None
    expected_version: Int = 0
    review: SessionReview | None = None


class RPlusSource(Expected):
    path: list[Text] = Field(min_length=1, max_length=12)
    available: Int = Field(ge=0, le=100000)
    source: Text = Field(max_length=200)


class RPlusVoid(Expected):
    result_id: Text
    expected_version: Int


class Grouping(Input):
    mode: Literal['osler', 'balanced', 'custom']
    paths: list[list[Text]] = Field(default_factory=list, max_length=1000)


class Profile(Expected):
    id: Int
    exam_date: Day
    start_date: Day | None = None
    target_accuracy: float
    max_questions: Int
    max_topics: Int
    minutes_per_question: float
    new_share: float
    minimum_new_share: float
    workload_mode: Literal['fixed', 'adaptive']
    mock_cadence_days: Int | None = None


class Checkin(Expected):
    questions: Int
    cards: Int
    theory: Int


class ErrorNote(Input):
    session_id: Text
    cause: Text
    note: str = Field(max_length=280)
    critical: bool = False


class ErrorClose(Version):
    action: Literal['resolve', 'void']


class DateRange(Input):
    start: Day
    days: Annotated[int, Field(strict=True, ge=1, le=90)]


class Replan(DateRange):
    mode: Literal['balanced', 'reviews', 'extra']
    selected: list[Text] | None = None
    extra_questions: Int = 20


class OverdueRequest(Input):
    start: Day
    selected: list[Text] = Field(min_length=1, max_length=500)


class ScheduleRequest(Input):
    token: Text
    start: Day
    selected: list[Text] = Field(max_length=5000)
    trainings: list[Text] = Field(default_factory=list, max_length=500)
    cards: bool = Field(strict=True)
    preserve_dates: bool = Field(strict=True)


class CancelPlan(Expected):
    id: Int


class RecoveryPlan(Input):
    total: Int
    daily: Int
    limit: Int | None = None
    target: Int
    ceiling: Int
    start: Day
    html: str | None = Field(default=None, max_length=8_000_000)
    filename: Text | None = None


class RecoveryLog(Expected):
    day: Day
    count: Int
    returning: Int | None = None


class ReductionDecision(Input):
    kind: Literal['aplicado', 'manter', 'reabrir', 'estender', 'reativado']
    topic_ids: list[Text] = Field(min_length=1, max_length=500)
    day: Day
    signature: Text
    expected_id: Int


class DocumentReductionDecision(ReductionDecision):
    kind: Literal['aplicado', 'manter', 'reabrir']
    min_answers: Annotated[int, Field(strict=True, ge=1, le=100000)]
    min_accuracy: Annotated[int, Field(strict=True, ge=1, le=100)]
    min_cards: Annotated[int, Field(strict=True, ge=1, le=100000)]


class FlashcardLoad(Expected):
    limit: Int
    forecast_days: Literal[7, 30, 60]
    forecast_count: Int
    other_daily: Int = 0
    peak_daily: Int | None = None
    responses: Int | None = None
    returns: Int | None = None


class Institutions(Input):
    id: Int
    names: list[Text] = Field(max_length=60)


class Target(Input):
    key: Text | None = None
    version: Int = 0
    institution: Text
    exam_date: Day
    cutoff_score: float
    max_score: float
    cutoff_source: Text
    exam_year: Int | None = None
    registration_deadline: Day | None = None
    cutoff_confidence: Literal['informado', 'conferido', 'estimado'] = 'informado'
    score_basis: Literal['nao_informada', 'percentual_objetivo', 'pontuacao_ponderada'] = 'nao_informada'
    notes: str = Field(default='', max_length=2000)


class ReviewStrategy(Input):
    strategy: Literal['legacy_v1', 'balanced_v2', 'coverage_v3']
    return_mode: Literal['linked', 'theme']
    weekly_questions: Int | None = None


class FinalReview(Input):
    target_id: Text
    start: Day
    questions: Int


class Triage(Input):
    days: Int
    frequency_factor: Annotated[float, Field(ge=1, le=3)]
    defer_days: Annotated[int, Field(strict=True, ge=0, le=14)]


class ExamWeights(Input):
    weights: dict[Text, float] = Field(max_length=60)
    approach_days: Int


class ParameterSelection(Input):
    version: Int
    id: Int


class Previews:
    """Uma confirmação usa a prévia gerada pelo servidor, com validade curta."""
    def __init__(self):
        self._items = OrderedDict()
        self._lock = Lock()

    def put(self, kind, data, visible):
        key = uuid4()
        with self._lock:
            now=monotonic()
            for expired in [key for key,item in self._items.items() if item[0]<=now]:
                self._items.pop(expired)
            self._items[key] = (now + 900, kind, data)
            while len(self._items) > 16:
                self._items.popitem(last=False)
        return {'preview': key, **visible}

    def get(self, key, kind):
        with self._lock:
            item = self._items.get(key)
            if item is None or item[0] < monotonic() or item[1] != kind:
                raise HTTPException(409, 'A prévia expirou. Gere outra antes de aplicar.')
            return item[2]

    def done(self, key):
        with self._lock:
            self._items.pop(key, None)


def _catalog(service, day):
    from .topic_catalog import is_practice_topic
    return [{'id': t['topic_id'], 'path': t['path'], 'registered': is_practice_topic(t) or bool(t.get('group_members')),
             'members': t.get('group_member_paths', []), 'fragment': bool(t.get('fragment_group'))}
            for t in service.registration_catalog(day)]


def _record_study(service, payload):
    day = today_local().isoformat()
    session_id = payload.session_id or f'ritmo-web-{payload.request_id.hex}'
    saved = next((r for r in service.store.active(day) if r['session_id'] == session_id), None)
    if not payload.session_id and saved:
        values = payload.model_dump(exclude={'request_id', 'topic_id', 'session_id', 'version', 'fragment_members'})
        if stable_topic_id(saved['entry']['path']) != payload.topic_id or any(
            saved['entry'].get(k, 0 if k == 'cards_created' else None) != v for k, v in values.items()
        ):
            raise HTTPException(409, 'Este registro já foi salvo. Confira o histórico.')
        return result_feedback(service.overview(day), session_id)
    topic = next((t for t in _catalog(service, day) if t['id'] == payload.topic_id), None)
    if not topic or not topic['registered'] and payload.kind == 'bloco' and not payload.version:
        raise ValueError('Escolha um tema disponível para registro.')
    if payload.session_id and (not saved or not payload.version):
        raise ValueError('Este registro mudou. Atualize o histórico.')
    entry = StudyEntry(
        topic['path'], payload.day, questions=payload.questions, correct=payload.correct, percent=payload.percent,
        kind=payload.kind, mode=payload.mode, minutes=payload.minutes, last_contact=payload.last_contact,
        confident_correct=payload.confident_correct, review_of=payload.review_of, cards_created=payload.cards_created,
        fragment_members=payload.fragment_members or [],
        group_block=saved['entry'].get('group_block') if saved and saved['entry']['day']==payload.day
        and saved['entry']['path']==topic['path'] and payload.kind=='bloco' and not payload.review_of else None,
        **({'source': saved['entry']['source']} if saved else {}),
    )
    entry.validate()
    service._validate_entry(entry, editing=payload.version > 0)
    if payload.day == day and payload.kind == 'bloco':
        service.remember_day(service.overview(day))
    service.save_entry(entry, session_id, payload.version)
    return result_feedback(service.overview(day), session_id)


def _attachment(content, filename, media_type):
    return Response(content=content, media_type=media_type,
                    headers={'Content-Disposition': f'attachment; filename="{filename}"'})


def _document_bytes(payload):
    try:
        return base64.b64decode(payload.contents, validate=True)
    except ValueError:
        raise HTTPException(422, 'Não foi possível ler este arquivo. Selecione o original novamente.') from None


def feature_routes(storage, authenticate, write_access, *, allow_writes=False):
    router = APIRouter(prefix='/api/study', dependencies=[Depends(authenticate)])
    write = [Depends(write_access)]
    previews = Previews()

    @lru_cache(maxsize=2)
    def next_contacts(root, day, token, max_days=548):
        from .adaptive_service import AdaptiveService
        from .storage import Repository
        from .topic_contacts import forecast_topic_contacts
        service = AdaptiveService(Repository(root))
        view = service.overview(day)
        if view['planning_token'] != token:
            raise ValueError('O plano mudou. Atualize a consulta.')
        return forecast_topic_contacts(service, view, max_days=max_days)

    def run(action, *, save=False):
        try:
            with storage(save) as service:
                return action(service)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        except FileNotFoundError:
            raise HTTPException(404, 'O arquivo solicitado não está disponível.') from None
        except OSError:
            raise HTTPException(503, 'O armazenamento não respondeu. Confira o histórico antes de repetir a operação.') from None

    def preview(kind, build, summary=lambda data: data):
        data = run(build)
        return previews.put(kind, data, summary(data))

    def apply(kind, payload, action):
        data = previews.get(payload.preview, kind)
        result = run(lambda s: action(s, data), save=True)
        previews.done(payload.preview)
        return {'saved': result}

    @router.get('/catalog')
    def catalog():
        day = today_local().isoformat()
        return run(lambda s: {'day': day, 'topics': _catalog(s, day)})

    @router.get('/day')
    def study_day(day: Day | None = None):
        day = day or today_local().isoformat()

        def read(s):
            valid_date(day)
            view = s.overview(day)
            settings = s.store.day(day, view['profile']['max_questions'])
            rows = view['agenda']
            return {'day': day, 'extra': settings, 'token': view['planning_token'],
                    'groups': extra_registration_groups(view),
                    'returns': [row for row in rows.get('return_deferrals', []) if row['created_day'] == day],
                    'completions': view['plan'].get('planner_completions', []),
                    'strategy': view['profile']['review_strategy']}
        return run(read)

    @router.post('/day/goal/preview')
    def goal(payload: Goal):
        return preview('goal', lambda s: s.preview_day_goal(**payload.model_dump()))

    @router.post('/day/goal/apply', dependencies=write)
    def goal_apply(payload: Confirm):
        return apply('goal', payload, lambda s, p: s.apply_day_goal(p))

    @router.post('/day/extra', dependencies=write)
    def extra(payload: Extra):
        return {'saved': run(lambda s: s.add_topic(payload.day, payload.topic_id, payload.questions,
                                                  payload.revision, over_limit=payload.over_limit), save=True)}

    @router.post('/day/extra/remove', dependencies=write)
    def remove_extra(payload: RemoveExtra):
        return {'saved': run(lambda s: s.remove_added_topic(payload.day, payload.topic_id, payload.revision), save=True)}

    @router.post('/day/return/preview')
    def return_preview(payload: DayTopic):
        return preview('return', lambda s: s.preview_return_deferral(payload.day, payload.topic_id),
                       lambda p: {k: p[k] for k in ('available_from', 'replacements')})

    @router.post('/day/return/apply', dependencies=write)
    def return_apply(payload: Confirm):
        return apply('return', payload, lambda s, p: s.defer_return(p['day'], p['topic_id'], p['token']))

    @router.post('/day/return/undo', dependencies=write)
    def return_undo(payload: DayDecision):
        return {'saved': run(lambda s: s.undo_return_deferral(payload.day, payload.id, payload.token), save=True)}

    @router.get('/day/swap')
    def swap_options(day: Day, topic_id: Text):
        def read(s):
            options = s.swap_options(day, topic_id)
            return {k: options.get(k) for k in ('manual', 'recommended', 'token', 'return_plan')}
        return run(read)

    @router.post('/day/swap', dependencies=write)
    def swap_apply(payload: Swap):
        return {'saved': run(lambda s: s.swap_topic(payload.day, payload.topic_id, payload.target_id,
                                                   payload.token), save=True)}

    @router.post('/day/complete', dependencies=write)
    def complete_block(payload: DayTopicAction):
        return {'saved': run(lambda s: complete_partial_block(s, payload.day, payload.topic_id,
                                                               payload.token), save=True)}

    @router.post('/day/complement/skip', dependencies=write)
    def skip_complement(payload: DayTopicAction):
        return {'saved': run(lambda s: s.skip_planner_complement(payload.day, payload.topic_id,
                                                                payload.token), save=True)}

    @router.post('/day/complement/restore', dependencies=write)
    def restore_complement(payload: DayDecision):
        return {'saved': run(lambda s: s.restore_planner_complement(payload.day, payload.id, payload.token), save=True)}

    @router.get('/trajectory')
    def trajectory(topic_id: Text):
        from .topic_trajectory import topic_trajectory
        day = today_local().isoformat()

        def read(s):
            view = s.overview(day)
            topic = next((row for row in [*view['planning_states'], *view['states']] if row['topic_id'] == topic_id), None)
            if topic is None:
                raise HTTPException(404, 'Tema indisponível para calcular próximas revisões.')
            profile = AdaptiveProfile(**view['profile'])
            return {'reason': topic.get('dose_reason'), **topic_trajectory(topic, profile, day)}
        return run(read)

    @router.post('/day/group-split/preview')
    def split_preview(payload: GroupSplit):
        from .group_split import preview_split
        return preview('group-split', lambda s: preview_split(s, payload.topic_id, payload.start,
                                                             payload.questions, payload.per_day),
                       lambda p: {k:p[k] for k in ('rows','conflicts','unassigned','before','after','can_apply','changed_dates')})

    @router.post('/day/group-split/apply', dependencies=write)
    def split_apply(payload: Confirm):
        from .group_split import apply_split
        return apply('group-split', payload, apply_split)

    @router.post('/day/grouped-extra', dependencies=write)
    def grouped_extra(payload: GroupedExtra):
        values = {key: (row.questions, row.correct, row.confident_correct) for key, row in payload.results.items()}
        saved = run(lambda s: record_grouped_extra(s, payload.group_id, values, payload.day, payload.mode,
                                                   payload.request_id.hex, payload.token), save=True)
        return {'saved': saved}

    @router.post('/day/grouped-result', dependencies=write)
    def grouped_result(payload: GroupedExtra):
        values = {key:(row.questions,row.correct,row.confident_correct) for key,row in payload.results.items()}
        return run(lambda s: record_grouped_extra(s,payload.group_id,values,payload.day,payload.mode,
                                                  payload.request_id.hex,payload.token,planned=True), save=True)

    @router.get('/results')
    def results(day: Day | None = None, page: int = Query(1, ge=1, le=10000)):
        def read(s):
            rows = sorted(s.store.active(today_local().isoformat()), key=lambda r: (r['entry']['day'], r['id']), reverse=True)
            if day:
                rows = [r for r in rows if r['entry']['day'] == day]
            return {'total': len(rows), 'rows': rows[(page-1)*30:page*30]}
        return run(read)

    @router.post('/results', dependencies=write)
    def save_study(payload: StudyResult):
        return run(lambda s: _record_study(s, payload), save=True)

    @router.post('/results/void', dependencies=write)
    def void_study(payload: Version):
        return {'saved': run(lambda s: s.store.void(payload.key, payload.version), save=True)}

    @router.post('/results/import', dependencies=write)
    def import_study(payload: TextImport):
        return {'saved': run(lambda s: s.import_text(payload.text), save=True)}

    @router.get('/cards')
    def cards():
        def read(s):
            view = ErrorCardsService(s.repository).overview()
            data = {k: view[k] for k in ('day', 'token', 'settings', 'budget', 'budget_reason', 'done_today',
                                         'remaining', 'covered', 'unallocated', 'items', 'history', 'active',
                                         'queue_start', 'recovery_deck_dates', 'overdue')}
            data['scheduled_until'] = (view['card_plan'] or {}).get('end')
            ranked = {row['topic_id']: row for row in view['ranked']}
            snapshot = view['snapshot'] or {}
            data['topics'] = [
                {**row, **ranked.get(row['topic_id'], {'remaining': 0 if view['active'] else row['count'],
                                                      'priority': 'Concluído' if view['active'] else 'Inventário'})}
                for row in (view['topics'] if view['active'] else snapshot.get('tree', {}).get('topics', []))
            ]
            data['snapshot'] = {k: snapshot.get(k) for k in ('filename', 'observed_day', 'scope')}
            data['unresolved'] = snapshot.get('tree', {}).get('unresolved', [])
            return data
        return run(read)

    @router.get('/cards/forecast')
    def cards_forecast(days: int = Query(60, ge=1, le=548)):
        def read(s):
            cards_service = ErrorCardsService(s.repository)
            return cards_service.forecast(cards_service.overview(), days)
        return run(read)

    @router.post('/cards/reschedule/preview')
    def cards_reschedule_preview():
        return preview('cards-reschedule', lambda s: ErrorCardsService(s.repository).preview_reschedule(),
                       lambda p: {key: p[key] for key in ('rows', 'moves', 'unassigned', 'end', 'day')})

    @router.post('/cards/reschedule/apply', dependencies=write)
    def cards_reschedule_apply(payload: Confirm):
        return apply('cards-reschedule', payload,
                     lambda s, p: ErrorCardsService(s.repository).apply_reschedule(p))

    @router.post('/cards/record', dependencies=write)
    def cards_record(payload: CardsLog):
        def save(s):
            service = ErrorCardsService(s.repository)
            values = payload.model_dump(exclude={'request_id', 'token'})
            key = 'react-' + payload.request_id.hex
            existing = next((r for r in service.history() if r.get('session_key') == key), None)
            if existing:
                if existing['voided'] or any(existing[field] != value for field, value in values.items()):
                    raise HTTPException(409, 'Este registro já foi usado. Confira o histórico de cards.')
                return existing['id']
            view = service.overview()
            if payload.token != view['token']:
                raise HTTPException(409, 'A fila de cards mudou. Atualize os dados antes de registrar.')
            service.remember_day(view)
            return service.record(session_key=key, token=service.token(), **values)
        return {'saved': run(save, save=True)}

    @router.post('/cards/undo', dependencies=write)
    def cards_undo(payload: CardsUndo):
        return {'saved': run(lambda s: ErrorCardsService(s.repository).undo(payload.id, payload.token), save=True)}

    @router.post('/cards/settings', dependencies=write)
    def cards_settings(payload: CardsSettings):
        return {'saved': run(lambda s: ErrorCardsService(s.repository).configure(**payload.model_dump()), save=True)}

    @router.post('/cards/import/preview')
    def cards_import(payload: CardsImport):
        raw = payload.html.encode('utf-8')

        def read(s):
            service = ErrorCardsService(s.repository)
            report = service.preview_html(raw, payload.filename, payload.day, payload.scope, carry_schedule=payload.carry_schedule)
            return {'request': payload, 'raw': raw, 'token': report['token'], 'report': report}
        return preview('cards-import', read, lambda p: {'summary': {
            k:v for k,v in p['report'].items() if k not in {'token','carried_schedule'}}})

    @router.post('/cards/import/apply', dependencies=write)
    def cards_import_apply(payload: Confirm):
        def save(s, p):
            request = p['request']
            return ErrorCardsService(s.repository).import_html(p['raw'], request.filename, request.day, request.scope,
                                                               p['token'], new_pass=request.new_pass, carry_schedule=request.carry_schedule)
        return apply('cards-import', payload, save)

    @router.get('/reduction')
    def card_reduction():
        def read(s):
            view = PracticalReductionService(s.repository).current_overview(today_local().isoformat())
            return {k: view[k] for k in ('date', 'signature', 'event_id', 'all_suggestions', 'confirmation_candidates',
                                         'reevaluate', 'active_pauses', 'history', 'load', 'planning_token')}
        return run(read)

    @router.post('/reduction', dependencies=write)
    def record_reduction(payload: ReductionDecision):
        return {'saved': run(lambda s: PracticalReductionService(s.repository).record_current(
            **payload.model_dump()), save=True)}

    @router.get('/reduction/documents')
    def document_reduction(daily: int = Query(500, ge=1, le=100000),
                           min_answers: int = Query(30, ge=1, le=100000),
                           min_accuracy: int = Query(85, ge=1, le=100),
                           min_cards: int = Query(20, ge=1, le=100000),
                           format: Literal['json', 'csv'] = 'json'):
        day = today_local().isoformat()

        def read(s):
            info = PracticalReductionService(s.repository).overview(
                day, daily, min_answers=min_answers, min_accuracy=min_accuracy, min_cards=min_cards)
            return {**info, 'day': day}
        result = run(read)
        if format == 'json':
            return result
        from csv import writer
        from io import StringIO
        from .exports import _safe_cell

        file = StringIO()
        csv = writer(file, delimiter=';')
        csv.writerow(('Tema', 'Respondidas no PDF', 'Cartões já estudados', 'Ação'))
        csv.writerows((_safe_cell(' › '.join(row['path'])), row['answered_pdf'], row['studied_cards'],
                       _safe_cell(row['action'])) for row in result['triage'])
        return _attachment(file.getvalue().encode('utf-8-sig'), 'triagem-por-pdf.csv', 'text/csv')

    @router.post('/reduction/documents', dependencies=write)
    def record_document_reduction(payload: DocumentReductionDecision):
        return {'saved': run(lambda s: PracticalReductionService(s.repository).record(
            **payload.model_dump()), save=True)}

    @router.post('/reduction/load', dependencies=write)
    def record_flashcard_load(payload: FlashcardLoad):
        from .flashcard_load import load_payload, load_report
        day = today_local().isoformat()

        def save(s):
            record = load_payload(day, **payload.model_dump(exclude={'token'}))
            previous = load_report(s.agenda.records(), day)['latest']
            record['previous_id'] = previous['id'] if previous else None
            return s.agenda.append(record, payload.token)
        return {'saved': run(save, save=True)}

    @router.get('/exams')
    def exams():
        def read(s):
            today = today_local().isoformat()
            results = MockExams(s.repository).active()
            return {'day': today, 'token': s.agenda.token(), 'end': s.store.profile()['profile']['exam_date'],
                    'results': [{k: r[k] for k in ('exam_key', 'version', 'exam')} for r in reversed(results)],
                    'targets': ExamGoals(s.repository).active(), 'area': s.area_schedule(), 'full': s.mock_schedule(),
                    'corrections': s.exam_learning_agenda(),
                    'review_results': [{'exam_key':r['exam_key'],'exam':{k:r['exam'].get(k) for k in
                        ('name','day','correct','questions','training_kind','review')}} for r in reversed(s.correction_results())]}
        return run(read)

    @router.post('/exams/result', dependencies=write)
    def exam_result(payload: ExamResult):
        def save(s):
            exams = MockExams(s.repository)
            key = payload.key or f'ritmo-web-{payload.request_id.hex}'
            old = next((r for r in exams.active() if r['exam_key'] == key), None)
            values = payload.model_dump(exclude={'key', 'version', 'request_id'})
            if values['review'] is not None:
                values['review']=s.check_session_review(values['review'],payload.questions-payload.correct)
            elif old and payload.key:
                values['review']=old['exam'].get('review')
                if values['review'] and values['review']['errors'] and (
                        payload.questions-payload.correct!=old['exam']['questions']-old['exam']['correct']):
                    values['review']={**values['review'],'needs_check':True}
            if old and not payload.key:
                if old['exam'] == MockExam(**values).to_dict():
                    return {'exam_key': key, 'version': old['version']}
                raise HTTPException(409, 'Este resultado já foi salvo. Confira em Provas.')
            area_id = (old or {}).get('exam', {}).get('practice_id')
            if area_id:
                values['practice_id'] = area_id
            return exams.save(MockExam(**values), exam_key=key, expected_version=payload.version)
        return {'saved': run(save, save=True)}

    @router.post('/exams/void', dependencies=write)
    def exam_void(payload: Version):
        return {'saved': run(lambda s: MockExams(s.repository).void(payload.key, payload.version), save=True)}

    @router.post('/exams/convert', dependencies=write)
    def exam_convert(payload: Version):
        from .mock_exams import convert_to_entries
        return {'saved': run(lambda s: convert_to_entries(s, payload.key, payload.version), save=True)}

    @router.post('/exams/retract', dependencies=write)
    def exam_retract(payload: Version):
        from .mock_exams import retract_conversion
        return {'saved': run(lambda s: retract_conversion(s, payload.key, payload.version), save=True)}

    @router.post('/exams/day/preview')
    def mock_day_preview(payload: Version):
        return preview('mock-day', lambda s: s.preview_mock_day(payload.key, payload.version))

    @router.post('/exams/day/apply', dependencies=write)
    def mock_day_apply(payload: Confirm):
        return apply('mock-day', payload, lambda s, p: s.mark_mock_day(p['exam_key'], p['version'], p))

    @router.post('/exams/area/result', dependencies=write)
    def area_log(payload: AreaLog):
        return {'saved': run(lambda s: s.register_area_result(**payload.model_dump()), save=True)}

    @router.post('/exams/area/preview')
    def area_plan(payload: AreaPlan):
        return preview('area', lambda s: s.preview_area_schedule(**payload.model_dump()))

    @router.post('/exams/area/apply', dependencies=write)
    def area_apply(payload: Confirm):
        return apply('area', payload, lambda s, p: s.apply_area_schedule(p))

    @router.post('/exams/area/institution/preview')
    def area_institution_preview(payload: AreaInstitution):
        return preview('area-institution', lambda s: s.preview_area_institution(**payload.model_dump()))

    @router.post('/exams/area/institution/apply', dependencies=write)
    def area_institution_apply(payload: Confirm):
        return apply('area-institution', payload, lambda s, p: s.apply_area_institution(p))

    @router.post('/exams/schedule/preview')
    def schedule(payload: ExamPlan):
        return preview('exam-schedule', lambda s: s.preview_mock_schedule(**payload.model_dump()))

    @router.post('/exams/schedule/move')
    def move_exam(payload: ExamMove):
        return preview('exam-schedule', lambda s: s.preview_mock_move(**payload.model_dump()))

    @router.post('/exams/schedule/apply', dependencies=write)
    def exam_schedule_apply(payload: Confirm):
        return apply('exam-schedule', payload, lambda s, p: s.apply_mock_schedule(p))

    @router.get('/exams/errors')
    def exam_errors(key: Text):
        return run(lambda s: {**s.mock_errors(key), 'token': s.agenda.token(),'causes':CAUSES})

    @router.post('/exams/errors', dependencies=write)
    def save_exam_errors(payload: ExamErrors):
        rows = [row.model_dump() for row in payload.errors]
        return {'saved': run(lambda s: s.save_mock_errors(payload.key, payload.version, rows, payload.annotation_id,
                                                          payload.token,doubts=payload.doubts), save=True)}

    @router.post('/exams/correction/preview')
    def correction(payload: CorrectionPlan):
        return preview('exam-correction', lambda s: s.preview_mock_corrections(**payload.model_dump()))

    @router.post('/exams/correction/apply', dependencies=write)
    def correction_apply(payload: Confirm):
        return apply('exam-correction', payload, lambda s, p: s.apply_mock_correction(p))

    @router.post('/exams/correction/day/preview')
    def correction_day(payload: CorrectionDay):
        return preview('correction-day', lambda s: s.preview_correction_day(**payload.model_dump()))

    @router.post('/exams/correction/day/apply', dependencies=write)
    def correction_day_apply(payload: Confirm):
        return apply('correction-day', payload, lambda s, p: s.apply_correction_day(p))

    @router.get('/rplus')
    def rplus():
        def read(s):
            day = today_local().isoformat()
            view = s.overview(day)
            service = RPlusService(s)
            return {'day': day, 'settings': asdict(service.settings()), 'token': view['planning_token'],
                    'sources': service.sources(view['states']), 'plan': service.plan(view), 'results': service.results()}
        return run(read)

    @router.post('/rplus/settings', dependencies=write)
    def rplus_config(payload: RPlusConfig):
        settings = RPlusSettings(**payload.model_dump(exclude={'token'}))
        return {'saved': run(lambda s: RPlusService(s).configure(settings, payload.token), save=True)}

    @router.post('/rplus/result', dependencies=write)
    def rplus_save(payload: RPlusLog):
        return {'saved': run(lambda s: RPlusService(s).save_result(**payload.model_dump()), save=True)}

    @router.post('/rplus/source', dependencies=write)
    def rplus_source(payload: RPlusSource):
        return {'saved': run(lambda s: RPlusService(s).set_source(**payload.model_dump()), save=True)}

    @router.post('/rplus/void', dependencies=write)
    def rplus_void(payload: RPlusVoid):
        return {'saved': run(lambda s: RPlusService(s).void_result(**payload.model_dump()), save=True)}

    @router.post('/rplus/skip', dependencies=write)
    def rplus_skip(payload: Expected):
        return {'saved': run(lambda s: RPlusService(s).skip_today(payload.token), save=True)}

    @router.get('/attention')
    def attention(search: str = Query('', max_length=160), mode: str = Query('Atenção', max_length=40),
                  page: int = Query(1, ge=1, le=10000),
                  order: Literal['priority', 'incidence_desc', 'incidence_asc'] = 'priority'):
        def by_incidence(row):
            value = next((item['value'] for item in row['incidences'] if item['unit'] == 'questoes' and item['exact']), None)
            return (value is None, 0 if value is None else -value if order == 'incidence_desc' else value)

        def read(s):
            from .attention_priority import FOCUS_LIMIT, rank_attention
            day = today_local().isoformat()
            view = s.overview(day)
            datasets = s.guide.datasets()
            report = attention_overview(view, datasets, day)
            ranked = rank_attention(report['rows'], view, day, MockExams(s.repository).active(), s.agenda.records())
            rows = attention_filter(ranked, mode, search)
            if order != 'priority':
                rows.sort(key=by_incidence)
            return {'total': len(rows), 'rows': [{k: v for k, v in row.items() if k != '_order'}
                                                for row in rows[(page-1)*25:page*25]],
                    'highlights': [r for r in ranked if r['study_rank'] is not None][:FOCUS_LIMIT],
                    'counts': report['counts']}
        return run(read)

    @router.get('/topics')
    def topics(search: str = Query('', max_length=160), area: str = Query('', max_length=120),
               period: str = Query('Todo o período', max_length=30), mode: str = Query('Todas', max_length=20),
               state: str = Query('', max_length=35), day: Day | None = None,
               with_snapshot: bool = True, calendar: bool = False, page: int = Query(1, ge=1, le=10000)):
        from .confidence_presentation import confidence_presentation
        from .study_statistics import topic_statistics
        from .topic_contacts import apply_next_contacts
        today = today_local().isoformat()
        reference = day or today

        def read(s):
            valid_date(reference, past=True)
            view = s.overview(today)
            states = [row for row in view['states'] if not row.get('historical_aggregate')]
            rows = topic_statistics(states, view['sessions'], period, reference, mode)
            areas = sorted({row['Área'] for row in rows})
            query = normalize_path([search.strip()])[0] if search.strip() else ''
            rows = [row for row in rows if (not area or row['Área'] == area) and (not state or row['Estado'] == state)
                    and (not query or query in normalize_path([row['Caminho']])[0])]
            visible = rows[(page-1)*25:page*25]
            confidence = confidence_presentation(visible, view['sessions'], period, reference, mode,
                                                 include_snapshot=with_snapshot)
            by_id = {row['topic_id']: row for row in states}
            for row in confidence:
                row['small_bank'] = bool(by_id.get(row['topic_id'], {}).get('small_bank'))
            coverage = None
            if calendar:
                forecast = next_contacts(s.repository.root, today, view['planning_token'])
                confidence = apply_next_contacts(confidence, forecast)
                coverage = forecast.get('coverage')
            return {'rows': confidence, 'total': len(rows), 'day': today, 'areas': areas,
                    'coverage': coverage}
        return run(read)

    @router.get('/progress/summary')
    def progress_summary(days: ProgressPeriod = '7', source: ProgressSource = 'all'):
        today = today_local().isoformat()
        return run(lambda s: progress_report.summary(s, today, int(days), source))

    @router.get('/progress/breakdown')
    def progress_breakdown(days: ProgressPeriod = '30', source: ProgressSource = 'all',
                           dimension: Literal['area', 'topic'] = 'area',
                           order: Literal['adjusted', 'errors', 'rate', 'practice', 'contact'] = 'adjusted',
                           search: str = Query('', max_length=160), area: str = Query('', max_length=160),
                           minimum: int = Query(0, ge=0, le=1000), page: int = Query(1, ge=1, le=10000)):
        today = today_local().isoformat()
        return run(lambda s: progress_report.breakdown(s, today, int(days), source, dimension, order, minimum, search, area, page))

    @router.get('/progress/history')
    def progress_history(period: Literal['day', 'week'] = 'day', day: Day | None = None,
                         offset: int = Query(0, ge=0, le=7)):
        from .planning import _date
        today = today_local().isoformat()
        end = day or (_date(today) - timedelta(days=offset)).isoformat()

        def read(s):
            valid_date(end, past=True)
            reference = _date(end)
            start = reference - timedelta(days=reference.weekday()) if period == 'week' else reference
            last = min(_date(today), start + timedelta(days=6)) if period == 'week' else reference
            return {**progress_report.history(s, today, start.isoformat(), last.isoformat()), 'writes': allow_writes}
        return run(read)

    @router.get('/performance')
    def performance(period: Literal['4', '8', 'all'] = '8'):
        from .evolution_performance import performance_history
        from .mentor import weekly_window
        from .observed_history import observed_history

        def read(s):
            day = today_local().isoformat()
            sessions = s.store.active(day)
            exams = MockExams(s.repository).active()
            cards = ErrorCardsService(s.repository).history()
            agenda = s.agenda.active(sessions, day)
            history = observed_history(sessions, day, AdaptiveProfile(**s.store.profile()['profile']),
                                       s.store.days(), agenda['overrides'],
                                       weeks=None if period == 'all' else int(period),
                                       area_results=agenda.get('area_results', []))
            return {'day': day, 'performance': performance_history(sessions, day),
                    'history': history, 'weeks': [weekly_window(day, sessions, exams, cards, offset=i*7)
                                                  for i in range(len(history['weeks']))]}
        return run(read)

    @router.get('/evolution')
    def evolution(scenario: Literal['progressive', 'unchanged'] = 'progressive',
                  questions: int | None = Query(None, ge=1, le=1000)):
        from .evolution_performance import performance_outlook

        def read(s):
            result = s.evolution_context(questions=questions, spacing_scenario=scenario)
            model = result['performance']
            return {**result, 'outlooks': {p['date']: performance_outlook(model, p['date'])
                                           for p in result['snapshot']['points']}}
        return run(read)

    @router.get('/mentor')
    def mentor():
        def read(s):
            day = today_local().isoformat()
            view = s.overview(day)
            report = mentor_report(s, view, MockExams(s.repository).active(), ExamGoals(s.repository).active(),
                                   s.agenda.records(), ErrorCardsService(s.repository).overview(question_view=view))
            return {'day': day, 'token': view['planning_token'], **report}
        return run(read)

    @router.get('/mentor/coverage-forecast')
    def mentor_coverage_forecast():
        from .exam_coverage import forecast_coverage,specialty_forecast

        def read(s):
            day = today_local().isoformat()
            view = s.overview(day)
            forecast = next_contacts(s.repository.root, day, view['planning_token'], 90)
            return {'horizons': forecast_coverage(view, forecast, s.guide.datasets()),
                    'specialties':specialty_forecast(view,forecast),'until':forecast['end'],
                    'rotation_start':view['profile'].get('specialty_coverage_start')}

        return run(read)

    @router.get('/mentor/coverage-categories')
    def mentor_coverage_categories():
        from .exam_coverage import coverage_categories
        from .home_priorities import priority_analysis

        def read(s):
            day = today_local().isoformat()
            view = s.overview(day)
            datasets = s.guide.datasets()
            results = MockExams(s.repository).active()
            errors = priority_analysis(view, datasets, results, s.agenda.records())['errors']
            return coverage_categories(view, datasets, errors)

        return run(read)

    @router.post('/mentor/checkin', dependencies=write)
    def mentor_save(payload: Checkin):
        day = today_local().isoformat()

        def save(s):
            last = latest_checkin(s.agenda.records(), day)
            data = checkin_payload(day, payload.questions, payload.cards, payload.theory,
                                   previous_id=(last or {}).get('id'))
            return s.agenda.append(data, payload.token)
        return {'saved': run(save, save=True)}

    @router.get('/history.csv')
    def history_export():
        data = run(lambda s: consolidated_csv(s, today_local().isoformat()))
        return _attachment(data, 'historico-consolidado.csv', 'text/csv')

    @router.get('/errors')
    def errors():
        def read(s):
            store = ErrorStore(s.repository)
            return {'active': store.active(today_local().isoformat()), 'causes': CAUSES, 'events': store.events()}
        return run(read)

    @router.post('/errors', dependencies=write)
    def add_error(payload: ErrorNote):
        def save(s):
            row = next((r for r in s.store.active(today_local().isoformat()) if r['session_id'] == payload.session_id), None)
            if row is None or row['entry']['kind'] != 'bloco':
                raise ValueError('Escolha um bloco de questões ativo.')
            entry = row['entry']
            note = StudyError(entry['path'], entry['day'], payload.cause, payload.note, payload.session_id, payload.critical)
            return ErrorStore(s.repository, catalog=s.catalog).save(note)
        return {'saved': run(save, save=True)}

    @router.post('/errors/close', dependencies=write)
    def close_error(payload: ErrorClose):
        def save(s):
            store = ErrorStore(s.repository)
            action = store.resolve if payload.action == 'resolve' else store.void
            return action(payload.key, payload.version)
        return {'saved': run(save, save=True)}

    @router.get('/errors.csv')
    def errors_export():
        return _attachment(run(lambda s: ErrorStore(s.repository).export_csv()), 'erros-estudo.csv', 'text/csv')

    @router.get('/replan')
    def replan():
        def read(s):
            report = s.replanning()
            return {'token': report['token'], 'day': report['view']['date'],
                    'backlog': [{k: r.get(k) for k in ('topic_id', 'path', 'original_due', 'questions', 'days_late')}
                                for r in report['backlog']],
                    'active': [{k: r.get(k) for k in ('id', 'scope', 'mode', 'start', 'created_day', 'overrides', 'split_group')}
                               for r in report['active'] if r.get('scope') not in {'mock_schedule', 'area_practice'}]}
        return run(read)

    @router.get('/rescheduler')
    def rescheduler_status():
        from .rescheduler import status
        return {**run(status), 'writes': allow_writes}

    @router.post('/rescheduler/today', dependencies=write)
    def rescheduler_today(payload: DayTopicAction):
        from .rescheduler import add_overdue_today
        return {'saved':run(lambda s: add_overdue_today(s, **payload.model_dump()), save=True)}

    @router.post('/rescheduler/preview', dependencies=write)
    def rescheduler_preview(payload: ScheduleRequest):
        from .rescheduler import preview_schedule
        return preview('rescheduler', lambda s: preview_schedule(s, **payload.model_dump()), lambda p: p['summary'])

    @router.post('/rescheduler/apply', dependencies=write)
    def rescheduler_apply(payload: Confirm):
        from .rescheduler import apply_schedule
        return apply('rescheduler', payload, apply_schedule)

    @router.get('/overdue')
    def overdue():
        from .home_overdue import overdue_activities
        day = today_local()

        def read(s):
            view = s.overview(day.isoformat())
            earliest = max((day + timedelta(days=1)).isoformat(), view['profile']['start_date'] or day.isoformat())
            return {'items': overdue_activities(s, view), 'earliest': earliest,
                    'last': min(view['profile']['exam_date'], (day + timedelta(days=547)).isoformat())}
        return run(read)

    @router.post('/overdue/preview', dependencies=write)
    def overdue_preview(payload: OverdueRequest):
        from .home_overdue import preview_overdue
        return preview('overdue', lambda s: preview_overdue(s, payload.start, payload.selected),
                       lambda p: {'entries': p['entries'], 'end': p['end']})

    @router.post('/overdue/apply', dependencies=write)
    def overdue_apply(payload: Confirm):
        from .home_overdue import apply_overdue
        return apply('overdue', payload, apply_overdue)

    @router.get('/capacity')
    def capacity(start: Day):
        return run(lambda s: s.workload_comparison(start, 14))

    @router.post('/replan/preview')
    def replan_preview(payload: Replan):
        return preview('replan', lambda s: s.preview_replan(**payload.model_dump()))

    @router.post('/replan/apply', dependencies=write)
    def replan_apply(payload: Confirm):
        return apply('replan', payload, lambda s, p: s.apply_replan(p))

    @router.post('/replan/cancel', dependencies=write)
    def replan_cancel(payload: CancelPlan):
        return {'saved': run(lambda s: s.cancel_replan(payload.id, payload.token), save=True)}

    @router.post('/prevention/preview')
    def prevention_preview(payload: Replan):
        return preview('prevention', lambda s: s.preview_prevention(**payload.model_dump()))

    @router.post('/prevention/apply', dependencies=write)
    def prevention_apply(payload: Confirm):
        return apply('prevention', payload, lambda s, p: s.apply_prevention(p))

    @router.get('/recovery')
    def recovery():
        def read(s):
            day = today_local().isoformat()
            view = s.overview(day)
            plan = view['agenda'].get('quantity_recovery')
            summary = None if plan is None else {k: plan[k] for k in ('remaining', 'due_now', 'done_today', 'future_returns')}
            if summary is not None and day < plan['config']['start']:
                summary['due_now'] = 0
            return {'day': day, 'token': view['planning_token'], 'current': summary,
                    'settings': RecoveryService(s.repository).settings(),
                    'reserved': view['plan']['routine_override'].get('recovery_reserved', 0)}
        return run(read)

    @router.post('/recovery/preview')
    def recovery_preview(payload: RecoveryPlan):
        def read(s):
            day = today_local().isoformat()
            valid_date(payload.start)
            if payload.start < day or not 1 <= payload.daily <= 1000 \
                    or not 1 <= payload.target <= payload.ceiling <= 2000 or not 0 <= payload.total <= 100000:
                raise ValueError('Confira a data, o saldo e os volumes de revisões e flashcards.')
            view = s.overview(day)
            cards = ErrorCardsService(s.repository)
            raw = payload.html.encode('utf-8') if payload.html else None
            filename = payload.filename or 'arvore-colada.html'
            if raw:
                tree = cards.preview_html(raw, filename, day, 'pass')['tree']
                if tree['unallocated']:
                    raise ValueError('Expanda todos os grupos do HTML antes de reservar decks completos.')
                topics, snapshot = tree['topics'], -1
            else:
                current = cards.overview(day, question_view=view)
                topics, snapshot = current['topics'], current['snapshot_id']
            recovery = RecoveryService(s.repository)
            proposed = {'id': -1, 'total': payload.total, 'daily': payload.daily, 'limit': payload.limit,
                        'card_target': payload.target, 'card_ceiling': payload.ceiling, 'start': payload.start,
                        'topics': topics, 'snapshot_id': snapshot, 'carried_returns': recovery.future_carry(day)}
            projected = recovery.projection(day, s.store.days(), view['agenda']['overrides'],
                                            view['profile']['exam_date'], proposed, view['agenda']['rows'])
            if projected['unassigned_questions'] or projected['unassigned_cards']:
                raise ValueError('A carga não cabe até a prova. Ajuste os limites ou antecipe a data.')
            return {**payload.model_dump(exclude={'html', 'filename'}), 'token': view['planning_token'],
                    'raw': raw, 'filename': filename, 'observed_day': day, 'question_rows': projected['questions'],
                    'deck_rows': projected['decks']}
        return preview('recovery', read, lambda p: {k: p[k] for k in ('total', 'daily', 'question_rows', 'deck_rows')})

    @router.post('/recovery/apply', dependencies=write)
    def recovery_apply(payload: Confirm):
        from .recovery_apply import apply_recovery

        def save(s, p):
            if p['observed_day'] != today_local().isoformat():
                raise ValueError('O dia de estudo mudou. Gere outra prévia.')
            return apply_recovery(s.repository, p)
        return apply('recovery', payload, save)

    @router.post('/recovery/record', dependencies=write)
    def recovery_record(payload: RecoveryLog):
        return {'saved': run(lambda s: RecoveryService(s.repository).record(
            payload.day, payload.count, payload.token, returning=payload.returning), save=True)}

    @router.post('/recovery/generated', dependencies=write)
    def recovery_generated(payload: RecoveryLog):
        return {'saved': run(lambda s: RecoveryService(s.repository).add_generated(
            payload.day, payload.count, payload.token), save=True)}

    @router.get('/profile')
    def profile():
        return run(lambda s: {**s.store.profile(), 'token': s.agenda.token()})

    @router.post('/profile', dependencies=write)
    def save_profile(payload: Profile):
        def save(s):
            current = s.store.profile()['configured_profile']
            updates = payload.model_dump(exclude={'id', 'token'})
            if updates['mock_cadence_days'] is None:
                updates.pop('mock_cadence_days')
            model = AdaptiveProfile(**{**current, **updates})
            return s.store.save_profile(model, payload.id or None, expected_planning_token=payload.token)
        return {'saved': run(save, save=True)}

    @router.get('/institutions')
    def institutions():
        def read(s):
            return {**s.guide.settings(),
                    'sources': [{k: r.get(k) for k in ('id', 'observed_date', 'institutions', 'unit', 'filename')}
                                for r in s.guide.datasets() if r.get('incidence_included') is not False]}
        return run(read)

    @router.post('/institutions', dependencies=write)
    def save_institutions(payload: Institutions):
        def save(s):
            old = s.guide.settings()['settings']
            model = GuideSettings(**{**old, 'institutions': list(dict.fromkeys(payload.names))})
            return s.guide.save_settings(model, payload.id or None)
        return {'saved': run(save, save=True)}

    @router.get('/targets')
    def targets():
        return run(lambda s: ExamGoals(s.repository).active())

    @router.post('/targets', dependencies=write)
    def save_target(payload: Target):
        item = ExamTarget(**payload.model_dump(exclude={'key', 'version'}))
        return {'saved': run(lambda s: ExamGoals(s.repository).save(
            item, target_id=payload.key, expected_version=payload.version), save=True)}

    @router.post('/targets/void', dependencies=write)
    def void_target(payload: Version):
        return {'saved': run(lambda s: ExamGoals(s.repository).void(payload.key, payload.version), save=True)}

    @router.post('/strategy/preview')
    def strategy_preview(payload: ReviewStrategy):
        return preview('strategy', lambda s: s.preview_review_strategy(**payload.model_dump()))

    @router.post('/strategy/apply', dependencies=write)
    def strategy_apply(payload: Confirm):
        return apply('strategy', payload, lambda s, p: s.apply_review_strategy(p))

    @router.post('/weights/preview')
    def weights_preview(payload: ExamWeights):
        return preview('weights', lambda s: s.preview_exam_weights(**payload.model_dump()))

    @router.post('/weights/apply', dependencies=write)
    def weights_apply(payload: Confirm):
        return apply('weights', payload, lambda s, p: s.apply_exam_weights(p))

    @router.post('/final-review/preview')
    def final_preview(payload: FinalReview):
        return preview('final', lambda s: s.preview_final_review(**payload.model_dump()))

    @router.post('/final-review/apply', dependencies=write)
    def final_apply(payload: Confirm):
        return apply('final', payload, lambda s, p: s.apply_final_review(p))

    @router.post('/triage/preview')
    def triage_preview(payload: Triage):
        return preview('triage', lambda s: s.preview_triage(**payload.model_dump()))

    @router.post('/triage/apply', dependencies=write)
    def triage_apply(payload: Confirm):
        return apply('triage', payload, lambda s, p: s.apply_triage(p))

    @router.get('/parameters')
    def parameters():
        from .algorithm_parameters import ParameterStore

        def read(s):
            store = ParameterStore(s.repository)
            current = store.current()
            return {'current': {**current, 'parameters': current['parameters'].to_dict()},
                    'versions': store.versions(), 'history': store.history()}
        return run(read)

    @router.post('/parameters', dependencies=write)
    def parameter_select(payload: ParameterSelection):
        from .algorithm_parameters import ParameterStore
        return {'saved': run(lambda s: ParameterStore(s.repository).select(payload.version, payload.id), save=True)}

    @router.get('/goal')
    def goal_reference():
        from .goal_risk import goal_risk_report
        return run(lambda s: goal_risk_report(s, today_local().isoformat()))

    @router.get('/parameters/calibration')
    def calibration():
        from .calibration_analysis import analyze_database
        return run(lambda s: analyze_database(s.repository.db_path, today_local().isoformat()))

    @router.get('/groupings')
    def groupings():
        def read(s):
            view = s.overview(today_local().isoformat())
            changes = grouping_history(s)
            return {'mode': view['profile']['grouping_mode'], 'paths': view['profile']['grouping_paths'],
                    'candidates': view['grouping_candidates'],
                    'active_groups': [{'path':t['path'],'members':t['group_member_paths']}
                                      for t in view['planning_states'] if t.get('group_members')],
                    'planning_units':len(view['planning_states']),
                    'history': [{k: r[k] for k in ('id', 'created_day', 'previous', 'mode') if k in r}
                                for r in reversed(changes)]}
        return run(read)

    @router.post('/groupings/preview')
    def group_plan(payload: Grouping):
        return preview('grouping', lambda s: preview_grouping(s, payload.mode, payload.paths),
                       lambda p: {k: p[k] for k in ('mode', 'before_units', 'after_units', 'groups', 'changes')})

    @router.post('/groupings/apply', dependencies=write)
    def grouping_apply(payload: Confirm):
        return apply('grouping', payload, apply_grouping)

    @router.get('/planner/import')
    def planner_imports():
        def read(s):
            rows = s.guide.datasets()
            return {'day': today_local().isoformat(),
                    'history': [{k: r.get(k) for k in ('observed_date', 'filename', 'received_rows', 'incidence_included')}
                                for r in reversed(rows) if r.get('source_kind') == 'manual_osler_planner_export'],
                    'institutions': next((r['institutions'] for r in reversed(rows)
                                          if r.get('incidence_included') is not False), [])}
        return run(read)

    @router.post('/planner/import/preview')
    def planner_import(payload: PlannerImport):
        from .planner_import import PlannerImportService
        raw = payload.html.encode('utf-8')
        return preview('planner-import', lambda s: (PlannerImportService(s.repository).preview(
            raw, **payload.model_dump(exclude={'html'})), raw),
            lambda p: {k: p[0].get(k) for k in ('observed_date', 'received_rows', 'matched_rows', 'preserved_topics',
                                                'preserved_incidence_count', 'duplicate_id', 'comparison', 'warnings')})

    @router.post('/planner/import/apply', dependencies=write)
    def planner_apply(payload: Confirm):
        from .planner_import import PlannerImportService
        return apply('planner-import', payload, lambda s, p: PlannerImportService(s.repository).apply(*p))

    @router.get('/library')
    def library():
        def read(s):
            entries = s.repository.list_reports()
            return [{**row, 'filename': s.repository.get_report(row['file_sha256']).filename} for row in entries]
        return run(read)

    @router.get('/library/{key}')
    def library_item(key: Annotated[str, Field(pattern=r'^[0-9a-f]{64}$')]):
        from .exports import record_dicts

        def read(s):
            report = s.repository.get_report(key)
            return {'filename': report.filename, 'kind': report.kind, 'day': report.report_date,
                    'scope': report.scope, 'pages': report.page_count, 'validation': report.status,
                    'rows': record_dicts(report)}
        return run(read)

    @router.get('/library/{key}/csv')
    def library_csv(key: Annotated[str, Field(pattern=r'^[0-9a-f]{64}$')]):
        from .exports import records_csv
        return _attachment(run(lambda s: records_csv(s.repository.get_report(key))), 'relatorio.csv', 'text/csv')

    @router.get('/library/{key}/pdf')
    def library_original(key: Annotated[str, Field(pattern=r'^[0-9a-f]{64}$')]):
        return _attachment(run(lambda s: s.repository.original_path(key).read_bytes()), 'relatorio-original.pdf',
                           'application/pdf')

    @router.post('/library/preview')
    def library_preview(payload: UploadedDocument):
        from .extraction import ImportFailure, extract_pdf
        raw = _document_bytes(payload)
        try:
            item = extract_pdf(raw, payload.filename)
        except (ImportFailure, ValueError) as exc:
            raise HTTPException(422, str(exc)) from None
        return previews.put('pdf-import', (raw, payload.filename), {
            'filename': item.filename, 'day': item.report_date, 'kind': item.kind, 'pages': item.page_count,
            'rows': len(item.records), 'status': item.status,
        })

    @router.post('/library/apply', dependencies=write)
    def library_apply(payload: Confirm):
        from .service import import_bytes

        def save(s, p):
            item = import_bytes(s.repository, *p)
            return {'state': item.state, 'id': item.report.file_sha256}
        return apply('pdf-import', payload, save)

    @router.get('/backup')
    def backup():
        data = run(lambda s: create_backup(s.repository).read_bytes())
        return _attachment(data, 'ritmo-r1-backup.zip', 'application/zip')

    @router.post('/backup/restore/preview')
    def restore_preview(payload: UploadedDocument):
        raw = _document_bytes(payload)

        def read(s):
            workspace = _active.get()
            if workspace is None:
                raise ValueError('Use a restauração local para uma base do computador.')
            return {'raw': raw, 'revision': workspace.revision, 'report': inspect_backup(raw)}
        return preview('restore', read, lambda p: {'summary': p['report']})

    @router.post('/backup/restore/apply', dependencies=write)
    def restore_apply(payload: Confirm):
        def save(s, p):
            workspace = _active.get()
            if workspace is None or workspace.revision != p['revision']:
                raise ValueError('O histórico mudou desde a prévia. Baixe uma cópia atual e prepare outra prévia.')
            repo = s.repository
            backup = create_backup(repo)
            with TemporaryDirectory(prefix='ritmo-restore-', dir=repo.root.parent) as temp:
                incoming = Path(temp)/'incoming'
                previous = Path(temp)/'previous'
                restore_backup(p['raw'], incoming)
                repo.root.rename(previous)
                try:
                    incoming.rename(repo.root)
                    (previous/'backups').rename(repo.root/'backups')
                except OSError:
                    if repo.root.exists():
                        repo.root.rename(incoming)
                    previous.rename(repo.root)
                    raise
                workspace.checkpoint()
            return backup.name
        return apply('restore', payload, save)

    from .run_reports import report_routes
    from .run_tools import tool_routes
    router.include_router(report_routes(run, write, _attachment))
    router.include_router(tool_routes(run, write))
    return router
