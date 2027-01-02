"""API e interface do Ritmo R1 em uma única origem no Cloud Run."""
from calendar import Calendar
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
import os
from pathlib import Path
import tempfile
from threading import Lock
import tomllib
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from google.auth import exceptions as auth_errors
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from cachecontrol import CacheControl
import requests
from pydantic import BaseModel, ConfigDict, Field

from .adaptive_service import AdaptiveService
from .cloud_postgres import SupabasePostgres
from .cloud_store import CloudError, CloudWorkspace
from .error_cards_service import ErrorCardsService
from .home_calendar import calendar_activity
from .home_overdue import overdue_activities, overdue_card
from .home_priorities import priority_analysis
from .mock_exams import MockExams
from .models import stable_topic_id
from .planner_service import today_local
from .storage import Repository
from .study_attention import topic_accuracy
from .study_dashboard import date_label, hero_state
from .study_feedback import block_label, day_activity, result_feedback, study_signal_labels
from .study_models import StudyEntry


ROOT = Path(__file__).resolve().parents[1]
IAP_CERTS = 'https://www.gstatic.com/iap/verify/public_key'
IAP_ISSUER = 'https://cloud.google.com/iap'
_workspace_lock = Lock()


class BlockResult(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: UUID
    day: date
    topic_id: str = Field(min_length=1, max_length=128)
    questions: int = Field(strict=True, ge=1, le=1000000)
    correct: int = Field(strict=True, ge=0, le=1000000)
    confident_correct: int | None = Field(default=None, strict=True, ge=0, le=1000000)
    cards_created: int = Field(default=0, strict=True, ge=0, le=5000)


@dataclass(frozen=True)
class Config:
    audience: str = ''
    owner: str = ''
    secret: str = ''
    local: Path | None = None
    allow_writes: bool = False

    @classmethod
    def environment(cls):
        local = os.environ.get('RITMO_LOCAL_DATA')
        return cls(
            audience=os.environ.get('RITMO_IAP_AUDIENCE', ''),
            owner=os.environ.get('RITMO_OWNER_EMAIL', '').casefold(),
            secret=os.environ.get('RITMO_STORAGE_SECRET', ''),
            local=Path(local) if local and not os.environ.get('K_SERVICE') else None,
            allow_writes=os.environ.get('RITMO_ENABLE_WRITES') == '1',
        )


@lru_cache(maxsize=1)
def _google_request():
    return GoogleRequest(session=CacheControl(requests.Session()))


def _identity(config, assertion):
    if not config.audience or not config.owner or not assertion:
        raise HTTPException(401, 'Entre com a conta autorizada.')
    try:
        claims = id_token.verify_token(assertion, _google_request(), audience=config.audience,
                                       certs_url=IAP_CERTS, clock_skew_in_seconds=30)
    except auth_errors.TransportError:
        raise HTTPException(503, 'O login do Google está indisponível. Tente novamente.') from None
    except (auth_errors.GoogleAuthError, TypeError, ValueError):
        raise HTTPException(401, 'Sessão inválida. Entre novamente.') from None
    email = claims.get('email')
    if claims.get('iss') != IAP_ISSUER or not isinstance(email, str) or email.casefold() != config.owner:
        raise HTTPException(403, 'Esta conta não tem acesso ao Ritmo R1.')


def _workspace(secret):
    # O lru_cache pode executar uma função duas vezes em chamadas simultâneas.
    # Hoje e Agenda precisam compartilhar o mesmo lock e dono do workspace.
    with _workspace_lock:
        return _cached_workspace(secret)


@lru_cache(maxsize=1)
def _cached_workspace(secret):
    try:
        with Path(secret).open('rb') as source:
            config = tomllib.load(source)['cloud']
        remote = SupabasePostgres(config['host'], config['user'], config['password'])
    except (OSError, ValueError, KeyError):
        raise HTTPException(503, 'O armazenamento do Ritmo R1 ainda não foi configurado.') from None
    path = Path(tempfile.gettempdir()) / 'ritmo-cloud-run' / str(os.getpid()) / 'data'
    return CloudWorkspace(path, remote)


@contextmanager
def _service(config, *, write=False):
    if config.local is not None:
        if not (config.local/'osler.sqlite3').is_file():
            raise HTTPException(503, 'Base de estudo local indisponível.')
        yield AdaptiveService(Repository(config.local))
        return
    workspace = _workspace(config.secret)
    with workspace.cycle(read_only=not write):
        if not workspace.initialized:
            raise HTTPException(503, 'O histórico ainda não está disponível no armazenamento online.')
        yield AdaptiveService(Repository(workspace.root))


def _blocks(plan):
    return [*plan['items'], *plan.get('optional_items', [])]


def _ordinary_block(item):
    return not item.get('group_members') and not item.get('fragment_group') and item.get('review_kind') not in {'lot_only', 'combined'}


def _block(item, day, view, area_exam_keys):
    from .balanced_reviews import first_block_action, review_parts
    from .group_split import can_split
    from .planner_completion import can_skip_complement, partial_block_context
    action = first_block_action(item, day, view['profile']['review_strategy'])
    if item.get('manual_pending') and action['kind'] == 'record':
        action['mode'] = 'mistas'
    accuracy = topic_accuracy(item)
    label = block_label(item, area_exam_keys)
    selection=None
    if label=='Novo':
        protected = view['plan'].get('capacity',{}).get('protected_intake_topic')==item['topic_id']
        selection={'reason':('Vaga de cobertura de um tema que aguardava primeiro contato' if protected else
                             'Agrupamento de primeiro contato' if item.get('group_members') else
                             'Primeiro contato na ordem de incidência e dentro das vagas do dia'),
                   'general':item.get('general_incidence_count',(item.get('planner_snapshot') or {}).get('available_questions',item.get('total',0))),
                   'sources':item.get('new_topic_sources',[])}
    return {
        'id': item['topic_id'], 'path': item['path'], 'questions': item['questions'], 'stage': item['stage'],
        'label': label, 'selection':selection,
        'practice': {
            'done': item.get('question_exposure', 0),
            'accuracy_pct': round(100 * accuracy['rate'], 1) if accuracy['rate'] is not None else None,
            'sample': accuracy['n'], 'mode': accuracy['mode'], 'approximate': accuracy['approximate'],
        },
        'register': _ordinary_block(item), 'group': item.get('group_member_paths', []),
        'group_screening': item.get('group_screening',[]) if item['questions']>=item.get('group_minimum_questions',0) and item.get('review_kind')!='lot_only' else [],
        'can_split': can_split(view, item),
        'signals': study_signal_labels(item, day),
        'action': action,
        'parts': review_parts(item, day) if item.get('review_kind') in {'lot_only', 'combined'} else None,
        'return_available': any(lot['due_date'] <= day for lot in item.get('pending_reviews', [])),
        'extra': item.get('added_by_user', False),
        'fragment': bool(item.get('fragment_group')),
        'swappable': not item.get('manual_pending'),
        'partial': partial_block_context(view, item),
        'skip_complement': can_skip_complement(item, day),
    }


def _today(service, view, writes):
    from .exam_coverage import exam_coverage
    from .rplus import RPlusService
    plan, day = view['plan'], view['date']
    results = MockExams(service.repository).active()
    area_exam_keys = {r['exam_key'] for r in results if r['exam'].get('practice_id')}
    datasets = service.guide.datasets()
    priorities = priority_analysis(view, datasets, results, view['agenda']['active'])
    coverage = exam_coverage(view, datasets, priorities['errors'])
    activity = day_activity(view)
    cards = ErrorCardsService(service.repository).overview(day, question_view=view)
    kind = 'external' if plan.get('routine_override', {}).get('mode') == 'external_day' else hero_state(view)
    rplus = RPlusService(service)
    optional_training = rplus.plan(view, weeks=1, only_day=day) if rplus.settings().sessions_per_week else []
    overdue = overdue_activities(service, view, results, include_today=True)
    in_plan = sum(bool(i.get('recovery_date')) for i in overdue if i['kind']=='review')
    overdue.sort(key=lambda i: bool(i.get('recovery_date')))
    from .training_recovery import pending_sessions, public_item
    trainings = pending_sessions(service, view, results=results)
    sessions = [public_item(next(i for i in trainings if i['kind']==kind))
                for kind in ('rplus','area','mock') if any(i['kind']==kind for i in trainings)]
    # Mostra uma ocorrência de cada tipo antes de preencher o restante com revisões.
    overdue = sessions + [i for i in overdue if i['kind']=='review'] + [
        public_item(i) for i in trainings if all(i['id']!=r['id'] for r in sessions)]
    recovery = view['agenda'].get('quantity_recovery') or {}
    return {
        'day': day, 'label': date_label(day), 'kind': kind, 'writes': writes,
        'target': plan['target_questions'], 'done': plan['done_questions'], 'pending': plan['questions'],
        'planning_token': view['planning_token'],
        'can_publish_day': bool(writes and view['profile']['review_strategy']=='coverage_v3'
                                and not plan.get('not_started') and not plan.get('daily_anchor_id')),
        'completions': plan.get('planner_completions', []),
        'deferred_returns': [row for row in view['agenda'].get('return_deferrals', []) if row['created_day'] == day],
        'new_floor': plan.get('capacity', {}).get('new_floor', {}),
        'has_external_reviews': bool(recovery and (recovery['remaining'] or recovery['done_today'])),
        'rplus': optional_training,
        'overdue': {**overdue_card(overdue), 'in_plan': in_plan},
        'external_count': recovery.get('questions',{}).get(day,0),
        'fixed_day': day in service.store.days(),
        'theme_capacity': plan['base_questions'],
        'coverage': {key: coverage[key] for key in (
            'total', 'practiced', 'remaining', 'practiced_pct', 'incidence_pct', 'incident_remaining', 'focus',
            'first_contact_questions', 'unseen', 'partial', 'small_bank',
        )},
        'blocks': [_block(i, day, view, area_exam_keys) for i in plan['items']],
        'optional': [_block(i, day, view, area_exam_keys) for i in plan.get('optional_items', [])],
        'completed': [{'id': s['session_id'], 'path': s['entry']['path'], 'questions': s['entry']['questions'],
                       'correct': s['entry'].get('correct'),
                       **({'topic_id': stable_topic_id(s['entry']['path']), 'event': s} if writes else {})}
                      for s in activity['events']],
        'priorities': [{'path': row['path'], 'errors': row['known_errors'],
                        'results': row['full_results'] + row['area_results']}
                       for row in priorities['highlights']],
        'flashcards': [{'path': item['path'], 'count': item['planned']} for item in cards['items']],
        'flashcards_overdue': len(cards['overdue']),
        'flashcard_status': {key: cards[key] for key in ('active', 'done_today')},
        'area_tasks': [{key: t.get(key) for key in ('id','institution','area','questions','completed','missed_date')}
                       for t in plan.get('area_tasks', [])],
    }


def _month(service, view, today, reference):
    dates = list(Calendar().itermonthdates(reference.year, reference.month))
    schedule = next((r for r in reversed(view['agenda']['active']) if r.get('scope') == 'mock_schedule'), {})
    mock_dates = {}
    for row in schedule.get('occurrences', []):
        if row.get('date') and row.get('status') == 'reserved':
            mock_dates.setdefault(row['date'], []).append(row.get('name') or 'Simulado completo')
    horizon = max(1, min(548, (dates[-1]-today).days+1))
    notes, rest, blocks, rplus = calendar_activity(service, view, today, horizon, mock_dates,
                                                   MockExams(service.repository).active())
    for row in service.agenda.daily_plans():
        day = row['plan']['date']
        if dates[0].isoformat() <= day < today.isoformat() and row['plan']['items'] and not notes[day]:
            notes[day].append('Plano salvo')
    return [{'day': d.isoformat(), 'label': date_label(d.isoformat()),
             'outside': d.month != reference.month, 'rest': d.isoformat() in rest,
             'activities': list(dict.fromkeys(notes[d.isoformat()])),
             'rplus': list(dict.fromkeys(rplus[d.isoformat()])),
             'blocks': blocks.get(d.isoformat(), [])} for d in dates]


def _record(service, payload):
    day = today_local().isoformat()
    session_id = f'ritmo-web-{payload.request_id.hex}'
    view = service.overview(day)
    saved = next((e['entry'] for e in view['sessions'] if e['session_id'] == session_id), None)
    if saved is not None:
        fields = ('questions','correct','confident_correct','cards_created')
        if saved['day'] != payload.day.isoformat() or stable_topic_id(saved['path']) != payload.topic_id or any(
            saved.get(field, 0 if field == 'cards_created' else None) != getattr(payload, field)
            for field in fields
        ):
            raise HTTPException(409, 'Este registro já foi salvo. Confira o histórico.')
        return view, session_id
    if payload.day.isoformat() != day:
        raise HTTPException(409, 'O dia de estudo mudou. Abra o plano atualizado antes de registrar.')
    item = next((i for i in _blocks(view['plan']) if i['topic_id'] == payload.topic_id), None)
    if item is None or not _ordinary_block(item):
        raise HTTPException(409, 'O plano mudou. Abra o plano atualizado antes de registrar este bloco.')
    mode = ('mistas' if item.get('manual_pending') or item['new_questions'] and item['repeat_questions']
            else 'repetidas' if item['repeat_questions'] else 'novas')
    entry = StudyEntry(item['path'], day, payload.questions, payload.correct, mode=mode,
                       confident_correct=payload.confident_correct, cards_created=payload.cards_created)
    entry.validate()
    service.remember_day(view)
    service.save_entry(entry, session_id)
    return service.overview(day), session_id


def create_app(config=None, *, lifespan=None, complete_home=False):
    config = config or Config.environment()
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    def authenticated(request: Request):
        if config.local is None:
            _identity(config, request.headers.get('X-Goog-IAP-JWT-Assertion'))

    def write_access(request: Request):
        if not config.allow_writes:
            raise HTTPException(403, 'Esta versão está em modo de consulta.')
        if request.headers.get('X-Ritmo-Request') != '1' or not request.headers.get('Content-Type','').startswith('application/json'):
            raise HTTPException(403, 'Abra o formulário no Ritmo R1.')

    @api.get('/_ritmo_health', include_in_schema=False)
    def health():
        return {'status': 'ok'}

    @api.middleware('http')
    async def privacy(request, call_next):
        response = await call_next(request)
        if not request.url.path.startswith(('/assets/', '/static/')):
            response.headers['Cache-Control'] = 'private, no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['X-Frame-Options'] = 'DENY'
        return response

    @api.exception_handler(CloudError)
    def storage_error(_, exc):
        return JSONResponse({'detail': str(exc)}, status_code=503)

    @api.get('/api/today', dependencies=[Depends(authenticated)])
    def today():
        with _service(config) as service:
            day = today_local().isoformat()
            return _today(service, service.overview(day), config.allow_writes)

    @api.post('/api/today/publish', dependencies=[Depends(authenticated), Depends(write_access)])
    def publish_today(day: date, token: str):
        with _service(config, write=True) as service:
            current = today_local().isoformat()
            if day.isoformat()!=current:
                raise HTTPException(409, 'O dia mudou. Atualize o plano.')
            view=service.overview(current)
            if token!=view['planning_token']:
                raise HTTPException(409, 'O plano mudou. Atualize a página.')
            if view['profile']['review_strategy']=='coverage_v3' and not view['plan'].get('daily_anchor_id'):
                try:
                    service.remember_day(view)
                except ValueError as exc:
                    raise HTTPException(409,str(exc)) from None
            return {'planning_token':service.agenda.token()}

    @api.get('/api/agenda', dependencies=[Depends(authenticated)])
    def agenda(month: str | None = Query(default=None, pattern=r'^\d{4}-\d{2}$')):
        day = today_local()
        lower = (day-timedelta(days=90)).replace(day=1)
        upper = (day+timedelta(days=547)).replace(day=1)
        try:
            reference = date.fromisoformat(f'{month}-01') if month else day.replace(day=1)
        except ValueError:
            raise HTTPException(422, 'Escolha um mês válido.') from None
        if not lower <= reference <= upper:
            raise HTTPException(422, 'Este mês está fora do período do calendário.')
        with _service(config) as service:
            return {'today': day.isoformat(), 'month': reference.isoformat(), 'first_month': lower.isoformat(),
                    'writes': config.allow_writes,
                    'last_month': upper.isoformat(),
                    'days': _month(service, service.overview(day.isoformat()), day, reference)}

    @api.post('/api/blocks', dependencies=[Depends(authenticated), Depends(write_access)])
    def save_block(payload: BlockResult):
        try:
            with _service(config, write=True) as service:
                view, session = _record(service, payload)
                result = result_feedback(view, session)
                return {'accuracy': result['accuracy_pct'], 'conviction': result['conviction_pct'],
                        'next_contact': result['next_contact'], 'session_id': session, 'today': _today(service, view, True)}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    from .run_features import feature_routes
    api.include_router(feature_routes(lambda write=False: _service(config, write=write),
                                      authenticated, write_access, allow_writes=config.allow_writes))

    bundle = ROOT/'web'/'dist'
    if (bundle/'assets').is_dir():
        api.mount('/assets', StaticFiles(directory=bundle/'assets'))
    api.mount('/static', StaticFiles(directory=ROOT/'static'))

    def interface():
        if not (bundle/'index.html').is_file():
            raise HTTPException(503, 'Compile a interface antes de abrir o aplicativo.')
        return FileResponse(bundle/'index.html')

    for path in ('/painel/', '/painel/agenda', '/painel/provas', '/painel/flashcards',
                 '/painel/progresso', '/painel/ajustes', '/painel/reagendador'):
        api.add_api_route(path, interface, methods=['GET'], dependencies=[Depends(authenticated)], include_in_schema=False)
    if complete_home:
        @api.get('/', dependencies=[Depends(authenticated)], include_in_schema=False)
        def complete():
            return RedirectResponse('/completo/')

        @api.get('/agenda', dependencies=[Depends(authenticated)], include_in_schema=False)
        def previous_agenda(request: Request):
            query = f'?{request.url.query}' if request.url.query else ''
            return RedirectResponse('/painel/agenda'+query)
    else:
        for path in ('/', '/agenda', '/provas', '/flashcards', '/progresso', '/ajustes', '/reagendador'):
            api.add_api_route(path, interface, methods=['GET'], dependencies=[Depends(authenticated)], include_in_schema=False)

        @api.get('/completo/', dependencies=[Depends(authenticated)], include_in_schema=False)
        def previous_home():
            return RedirectResponse('/')

    return api


app = create_app()
