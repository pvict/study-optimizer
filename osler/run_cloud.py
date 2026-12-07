"""Entrada única do Cloud Run para a interface completa e o painel web."""
from contextlib import asynccontextmanager
import os
from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from .run_web import Config, ROOT, _identity, create_app


class PrivateStudy:
    """Verifica a identidade antes de entregar HTTP ou WebSocket ao Streamlit."""

    def __init__(self, app, config):
        self.app = app
        self.config = config

    async def __call__(self, scope, receive, send):
        if scope['type'] in {'http', 'websocket'} and self.config.local is None:
            assertion = Headers(scope=scope).get('X-Goog-IAP-JWT-Assertion')
            try:
                await run_in_threadpool(_identity, self.config, assertion)
            except HTTPException as exc:
                if scope['type'] == 'websocket':
                    await send({'type': 'websocket.close', 'code': 1008})
                else:
                    await JSONResponse({'detail': exc.detail}, status_code=exc.status_code,
                                       headers={'Cache-Control': 'private, no-store'})(scope, receive, send)
                return
        await self.app(scope, receive, send)


def create_cloud_app(config=None):
    import streamlit as st

    config = config or Config.environment()
    script = ROOT/('app.py' if config.local is not None else 'cloud_app.py')
    study = st.App(script)

    @asynccontextmanager
    async def lifespan(portal):
        async with study.lifespan()(portal):
            yield

    portal = create_app(config, lifespan=lifespan, complete_home=True)
    portal.mount('/completo', PrivateStudy(study, config), name='ritmo_completo')
    return portal


app = create_app() if os.environ.get('RITMO_REACT_HOME') == '1' else create_cloud_app()
