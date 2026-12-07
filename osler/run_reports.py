"""Cruzamento, classificação e checklists documentais no portal React."""
from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from .assessment_service import AssessmentService, classification_csv, result_records
from .classification import ClassifierConfig
from .longitudinal import compare_reports, decision_timeline
from .matching_exports import matching_csv, matching_json, unified_records
from .matching_service import approve_match, export_matching, load_matching, revoke_match
from .observations import Observation
from .planner_service import PlannerService, today_local, valid_date
from .planner_storage import TRANSITIONS


Digest = Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')]


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Pair(Input):
    qbank: Digest
    flashcards: Digest


class Match(Pair):
    q_index: Annotated[int, Field(strict=True, ge=0)]
    f_index: Annotated[int, Field(strict=True, ge=0)]
    note: str = Field(min_length=1, max_length=1000)


class Id(Input):
    id: Annotated[int, Field(strict=True, ge=1)]


class DocumentReview(Pair):
    day: str
    criteria: dict[str, int | float | dict[str, float]] = Field(default_factory=dict, max_length=20)


class ObservationCsv(Pair):
    csv: str = Field(min_length=1, max_length=2_000_000)


class ObservationInput(Pair):
    row_id: str = Field(min_length=1, max_length=200)
    revision: int = Field(ge=0)
    values: dict[str, str | int | float | bool | None] = Field(max_length=50)


class ObservationVoid(Id):
    revision: int = Field(ge=1)


class Batch(DocumentReview):
    row_ids: list[str] = Field(min_length=1, max_length=500)
    name: str = Field(min_length=1, max_length=200)
    note: str = Field(min_length=1, max_length=1000)


class ItemChange(Id):
    status: str | None = None
    revision: int = Field(ge=1)
    day: str
    note: str = Field(min_length=1, max_length=1000)
    review_day: str | None = None


def _config(values):
    try:
        return ClassifierConfig(**values).validate()
    except TypeError:
        raise ValueError('Critérios de classificação inválidos.') from None


def report_routes(run, write, attachment):
    router = APIRouter(prefix='/reports')

    @router.get('/matching')
    def matching(qbank: Digest, flashcards: Digest, threshold: float = Query(.86, ge=.5, le=.99),
                 format: Literal['data', 'csv', 'json'] = 'data'):
        def read(s):
            repo = s.repository
            data = load_matching(repo, qbank, flashcards, threshold)
            if format == 'csv':
                return attachment(matching_csv(data), 'tabela-unificada.csv', 'text/csv')
            if format == 'json':
                return attachment(matching_json(data), 'cruzamento.json', 'application/json')
            q_report, f_report = repo.get_report(qbank), repo.get_report(flashcards)
            return {'stats': data.stats, 'rows': unified_records(data),
                    'active': [{**r, 'q_path': q_report.records[r['qbank_ordinal']].path,
                                'f_path': f_report.records[r['flashcards_ordinal']].path} for r in repo.active_matches(qbank, flashcards)],
                    'suggestions': [{**asdict(r), 'q_path': q_report.records[r.qbank_index].path,
                                     'f_path': f_report.records[r.flashcards_index].path} for r in data.suggestions],
                    'q_free': [{'index': r.qbank_index, 'path': r.qbank.path} for r in data.rows
                               if r.association == 'somente_qbank' and r.qbank.is_leaf],
                    'f_free': [{'index': r.flashcards_index, 'path': r.flashcards.path} for r in data.rows
                               if r.association == 'somente_flashcards' and r.flashcards.is_leaf],
                    'findings': [r.message for r in data.findings]}
        try:
            return run(read)
        except KeyError:
            raise HTTPException(404, 'Selecione dois relatórios disponíveis.') from None

    @router.post('/matching', dependencies=write)
    def matching_approve(payload: Match):
        return {'saved': run(lambda s: approve_match(s.repository, payload.qbank, payload.flashcards,
                                                       payload.q_index, payload.f_index, payload.note), save=True)}

    @router.post('/matching/undo', dependencies=write)
    def matching_undo(payload: Id):
        run(lambda s: revoke_match(s.repository, payload.id), save=True)
        return {'saved': True}

    @router.post('/matching/save', dependencies=write)
    def matching_save(payload: Pair):
        info = run(lambda s: export_matching(s.repository, load_matching(s.repository, payload.qbank, payload.flashcards)),
                   save=True)
        return {'saved': info.folder.name}

    @router.get('/compare')
    def compare(older: Digest, newer: Digest):
        return run(lambda s: compare_reports(s.repository, older, newer))

    @router.get('/audit')
    def audit():
        return run(lambda s: {'events': s.repository.audit_events(), 'decisions': decision_timeline(s.repository)})

    @router.get('/dashboard')
    def dashboard(qbank: Digest, flashcards: Digest):
        from .dashboard import build_dashboard
        return run(lambda s: build_dashboard(s.repository, qbank, flashcards, today_local().isoformat()))

    def classify_pair(payload):
        def read(s):
            valid_date(payload.day)
            service = AssessmentService(s.repository)
            result = service.analyze(load_matching(s.repository, payload.qbank, payload.flashcards),
                                     payload.day, _config(payload.criteria))
            return {'stats': result['stats'], 'rows': result_records(result), 'items': result['items']}
        return run(read)

    @router.get('/classification')
    def classification_default(qbank: Digest, flashcards: Digest, day: str):
        return classify_pair(DocumentReview(qbank=qbank, flashcards=flashcards, day=day))

    @router.post('/classification')
    def classification(payload: DocumentReview):
        return classify_pair(payload)

    @router.get('/classification/export')
    def classification_export(qbank: Digest, flashcards: Digest, day: str, format: Literal['csv', 'template'] = 'csv'):
        def read(s):
            valid_date(day)
            service = AssessmentService(s.repository)
            data = load_matching(s.repository, qbank, flashcards)
            return service.csv_template(data, day) if format == 'template' else classification_csv(service.analyze(data, day))
        return attachment(run(read), 'indicadores.csv' if format == 'template' else 'classificacao.csv', 'text/csv')

    @router.post('/classification/save', dependencies=write)
    def classification_save(payload: DocumentReview):
        def save(s):
            service = AssessmentService(s.repository)
            result = service.analyze(load_matching(s.repository, payload.qbank, payload.flashcards),
                                     payload.day, _config(payload.criteria))
            return service.export(result).folder.name
        return {'saved': run(save, save=True)}

    @router.get('/classification/observation')
    def observations(row_id: str = Query(min_length=1, max_length=200)):
        return run(lambda s: AssessmentService(s.repository).store.history(row_id))

    @router.post('/classification/observation', dependencies=write)
    def observation(payload: ObservationInput):
        def save(s):
            service = AssessmentService(s.repository)
            try:
                item = Observation(**payload.values)
            except TypeError as exc:
                raise ValueError('Confira os campos da observação.') from exc
            return service.save_observation(load_matching(s.repository, payload.qbank, payload.flashcards),
                                            payload.row_id, item, payload.revision)
        return {'saved': run(save, save=True)}

    @router.post('/classification/observation/undo', dependencies=write)
    def observation_undo(payload: ObservationVoid):
        run(lambda s: AssessmentService(s.repository).revoke(payload.id, payload.revision), save=True)
        return {'saved': True}

    @router.post('/classification/import', dependencies=write)
    def classification_import(payload: ObservationCsv):
        return {'saved': run(lambda s: AssessmentService(s.repository).import_csv(
            load_matching(s.repository, payload.qbank, payload.flashcards), payload.csv.encode('utf-8')), save=True)}

    @router.get('/checklists')
    def checklists():
        day = today_local().isoformat()
        return run(lambda s: {'day': day, 'batches': PlannerService(s.repository).list_batches(), 'transitions': TRANSITIONS})

    @router.get('/checklists/{id}')
    def checklist(id: int):
        return run(lambda s: PlannerService(s.repository).get_batch(id))

    @router.get('/checklists/{id}/csv')
    def checklist_csv(id: int):
        from .planner_exports import checklist_csv as export
        return attachment(run(lambda s: export(PlannerService(s.repository).get_batch(id))), 'checklist.csv', 'text/csv')

    @router.post('/checklists', dependencies=write)
    def checklist_create(payload: Batch):
        return {'saved': run(lambda s: PlannerService(s.repository).create_batch(
            load_matching(s.repository, payload.qbank, payload.flashcards), payload.row_ids, payload.name, payload.note,
            payload.day, _config(payload.criteria)), save=True)}

    @router.post('/checklists/item', dependencies=write)
    def checklist_update(payload: ItemChange):
        def save(s):
            service = PlannerService(s.repository)
            if payload.status:
                service.transition(payload.id, payload.status, payload.note, payload.revision, payload.day,
                                   confirmed=True, reevaluation_date=payload.review_day)
            else:
                service.update_item(payload.id, payload.note, payload.review_day, payload.revision)
        run(save, save=True)
        return {'saved': True}

    return router
