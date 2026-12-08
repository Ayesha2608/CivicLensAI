import os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError,SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from .database import configured_url,postgres_required
from .migrate import migrate
from .routes import router
from .auth import router as auth_router
from .evidence import router as evidence_router
from .storage import LocalEvidenceStorage
from .limits import BodyLimitMiddleware
from .geography import haversine
from .inspections import router as inspection_router
from .work_orders import router as work_router
from .operations import router as operations_router
from .ai.settings import AISettings
from .ai.routes import router as ai_router
from .administration.routes import router as administration_router
from .administration.retention import router as retention_router
from .ai.assistant import router as assistant_router
from .ai.guidance import router as guidance_router

def create_app(database_url: str | None = None, upload_dir: Path | None = None):
    settings=AISettings.from_env()
    url = configured_url(database_url)
    require_postgres=postgres_required()
    engine = create_engine(url, connect_args={'check_same_thread':False} if url.get_backend_name()=='sqlite' else {},pool_pre_ping=url.get_backend_name()!='sqlite')
    if url.get_backend_name()=='sqlite':
        @event.listens_for(engine,'connect')
        def enable_foreign_keys(connection, _):
            connection.execute('PRAGMA foreign_keys=ON')
            connection.create_function('distance_m',4,haversine,deterministic=True)
    @asynccontextmanager
    async def lifespan(app):
        try:
            try:
                migrate(engine)
            except OperationalError:
                if require_postgres:
                    raise RuntimeError('PostgreSQL startup connection failed. Check the database host, credentials, and network access.') from None
                raise
            except SQLAlchemyError:
                if require_postgres:
                    raise RuntimeError('PostgreSQL schema initialization failed. Check PostGIS and database migration permissions.') from None
                raise
            app.state.upload_dir.mkdir(parents=True, exist_ok=True)
            yield
        finally:
            engine.dispose()
    app = FastAPI(title='CivicLens AI', version='0.1.0', lifespan=lifespan)
    @app.exception_handler(RequestValidationError)
    async def validation_error(request,exc):
        # Never echo passwords or non-JSON values such as Infinity in errors.
        return JSONResponse(status_code=422,content={'detail':[
            {'loc':list(error['loc']),'msg':error['msg'],'type':error['type']} for error in exc.errors()
        ]})
    app.add_middleware(BodyLimitMiddleware)
    origins = [origin.strip() for origin in os.getenv('CIVICLENS_ALLOWED_ORIGINS','').split(',') if origin.strip()]
    if '*' in origins:
        raise ValueError('Configure explicit frontend origins')
    if origins:
        app.add_middleware(CORSMiddleware,allow_origins=origins,allow_credentials=False,
            allow_methods=['GET','POST','PUT','PATCH','DELETE'],allow_headers=['Authorization','Content-Type','Idempotency-Key'])
    app.state.sessions = sessionmaker(engine, expire_on_commit=False)
    app.state.ai_settings=settings
    app.state.upload_dir = upload_dir or Path(os.getenv('UPLOAD_DIR','uploads'))
    app.state.storage=LocalEvidenceStorage(app.state.upload_dir)
    app.include_router(router, prefix='/api')
    app.include_router(auth_router,prefix='/api')
    app.include_router(evidence_router,prefix='/api')
    app.include_router(inspection_router,prefix='/api')
    app.include_router(work_router,prefix='/api')
    app.include_router(operations_router,prefix='/api')
    app.include_router(ai_router,prefix='/api')
    app.include_router(administration_router,prefix='/api')
    app.include_router(retention_router,prefix='/api')
    app.include_router(assistant_router,prefix='/api')
    app.include_router(guidance_router,prefix='/api')
    return app

app = create_app()
