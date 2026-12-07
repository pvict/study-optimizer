"""Roteiro, simulações de capacidade e medições no portal web."""
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from .guide import GuideSettings
from .planning import Measurement, RoutineConfig
from .planning_service import PlanningService
from .planner_service import today_local


DayKind = Literal['normal', 'plantao', 'descanso']
Minutes = Annotated[int, Field(strict=True, ge=1, le=720)]


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class GuideSettingsInput(Input):
    id: int | None = None
    normal_minutes: Minutes
    shift_minutes: Minutes


class GuideLog(Input):
    status: Literal['feito', 'parcial', 'descanso']
    path: list[str] = Field(default_factory=list, max_length=12)
    feedback: Literal['nao_registrei', 'dificil', 'tranquilo'] = 'nao_registrei'


class Scenario(Input):
    config: dict = Field(max_length=11)
    measurement_id: int | None = None
    name: str | None = Field(default=None, max_length=200)

    def routine(self):
        try:
            return RoutineConfig.from_dict(self.config)
        except (TypeError, KeyError, AttributeError):
            raise ValueError('Confira os dias, perfis e limites do cenário.') from None


class MeasurementInput(Input):
    kind: Literal['revisoes_periodo', 'revisoes_high_yield', 'cartoes_pendentes']
    count: Annotated[int, Field(strict=True, ge=0, le=100_000_000)]
    observed_date: str
    source: str = Field(min_length=1, max_length=300)
    horizon_days: int | None = None
    approximate: bool = False
    note: str = Field(default='', max_length=2000)


def tool_routes(run, write):
    router = APIRouter(prefix='/tools')

    @router.get('/guide')
    def guide(minutes: int | None = Query(default=None, ge=1, le=720), kind: DayKind = 'normal'):
        def read(service):
            result = service.guide.guide(today_local().isoformat(), minutes, kind)
            result.pop('classification', None)
            return {**result, 'days': service.guide.days()[:14], 'settings_id': service.guide.settings()['id']}
        return run(read)

    @router.post('/guide/settings', dependencies=write)
    def guide_settings(payload: GuideSettingsInput):
        def save(service):
            current = service.guide.settings()['settings']
            config = GuideSettings(**{**current, **payload.model_dump(exclude={'id'})})
            return service.guide.save_settings(config, payload.id)
        return {'saved': run(save, save=True)}

    @router.post('/guide/log', dependencies=write)
    def guide_log(payload: GuideLog):
        return {'saved': run(lambda service: service.guide.save_day(
            today_local().isoformat(), payload.status, payload.path, payload.feedback), save=True)}

    @router.get('/scenarios')
    def scenarios():
        def read(service):
            model = PlanningService(service.repository)
            day = today_local().isoformat()
            return {'day': day, 'default': RoutineConfig(start_date=day).to_dict(),
                    'profiles': model.profiles(), 'measurements': model.measurements()}
        return run(read)

    @router.post('/scenarios/preview')
    def scenario_preview(payload: Scenario):
        return run(lambda service: PlanningService(service.repository).simulate(
            payload.routine(), payload.measurement_id))

    @router.post('/scenarios/save', dependencies=write)
    def scenario_save(payload: Scenario):
        def save(service):
            model = PlanningService(service.repository)
            config = payload.routine()
            result = model.simulate(config, payload.measurement_id)
            if payload.name:
                model.save_profile(payload.name, config)
            return model.export(result).folder.name
        return {'saved': run(save, save=True)}

    @router.post('/scenarios/measurement', dependencies=write)
    def measurement_save(payload: MeasurementInput):
        measurement = Measurement(**payload.model_dump())
        return {'saved': run(lambda service: PlanningService(service.repository).save_measurement(measurement), save=True)}

    return router
