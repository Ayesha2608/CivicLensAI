from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from fastapi.testclient import TestClient
import pytest

from app.database import DatabaseConfigurationError,configured_url,session
from app.main import create_app


def test_component_configuration_preserves_special_password(monkeypatch):
    from app.database import configured_url
    monkeypatch.delenv('DATABASE_URL',raising=False)
    for key,value in {'POSTGRES_HOST':'db','POSTGRES_USER':'civic','POSTGRES_PASSWORD':'isolated@password:/?#%','POSTGRES_DB':'civiclens'}.items():
        monkeypatch.setenv(key,value)
    url=make_url(configured_url())
    assert url.host=='db' and url.port==5432
    assert url.password=='isolated@password:/?#%'


def test_explicit_url_and_sqlite_default(monkeypatch):
    from app.database import configured_url
    monkeypatch.delenv('DATABASE_URL',raising=False)
    monkeypatch.delenv('POSTGRES_HOST',raising=False)
    assert make_url(configured_url()).drivername=='sqlite'
    monkeypatch.setenv('DATABASE_URL','sqlite:///chosen.db')
    monkeypatch.setenv('POSTGRES_HOST','db')
    assert make_url(configured_url()).database=='chosen.db'


def test_railway_never_uses_sqlite_when_postgres_is_missing(monkeypatch):
    monkeypatch.setenv('RAILWAY_SERVICE_ID','isolated-service-fixture')
    monkeypatch.setenv('CIVICLENS_REQUIRE_POSTGRES','false')
    monkeypatch.delenv('DATABASE_URL',raising=False)
    monkeypatch.delenv('POSTGRES_HOST',raising=False)
    with pytest.raises(DatabaseConfigurationError,match='POSTGRES_HOST'):
        configured_url()
    monkeypatch.setenv('DATABASE_URL','sqlite:///temporary.db')
    with pytest.raises(DatabaseConfigurationError,match='PostgreSQL is required'):
        configured_url()
    with pytest.raises(DatabaseConfigurationError,match='PostgreSQL is required'):
        create_app('sqlite:///temporary.db')


def test_required_postgres_url_uses_psycopg_and_preserves_tls_settings(monkeypatch):
    monkeypatch.setenv('CIVICLENS_REQUIRE_POSTGRES','true')
    monkeypatch.setenv('DATABASE_URL','postgres://fixture:p%40ss@example.invalid/civic?sslmode=require')
    url=configured_url()
    assert url.drivername=='postgresql+psycopg'
    assert url.password=='p@ss'
    assert url.query['sslmode']=='require'
    assert url.query['connect_timeout']=='10'
    monkeypatch.setenv('DATABASE_URL','invalid connection with fixture-secret')
    with pytest.raises(DatabaseConfigurationError,match='DATABASE_URL is invalid') as error:
        configured_url()
    assert 'fixture-secret' not in str(error.value)


def test_missing_postgres_password_and_invalid_port_are_explicit(monkeypatch):
    monkeypatch.setenv('CIVICLENS_REQUIRE_POSTGRES','true')
    monkeypatch.delenv('DATABASE_URL',raising=False)
    monkeypatch.setenv('POSTGRES_HOST','db')
    monkeypatch.setenv('POSTGRES_USER','fixture')
    monkeypatch.setenv('POSTGRES_DB','fixture')
    monkeypatch.delenv('POSTGRES_PASSWORD',raising=False)
    with pytest.raises(DatabaseConfigurationError,match='POSTGRES_PASSWORD is missing'):
        configured_url()
    monkeypatch.setenv('POSTGRES_PASSWORD','fixture-secret')
    monkeypatch.setenv('POSTGRES_PORT','99999')
    with pytest.raises(DatabaseConfigurationError,match='POSTGRES_PORT'):
        configured_url()


def test_required_postgres_startup_fails_without_logging_driver_error(monkeypatch,tmp_path):
    monkeypatch.setenv('CIVICLENS_REQUIRE_POSTGRES','true')

    def unavailable(engine):
        assert engine.dialect.name=='postgresql'
        raise OperationalError(None,None,Exception('fixture-secret'))

    monkeypatch.setattr('app.main.migrate',unavailable)
    app=create_app('postgresql://fixture:fixture-secret@db.invalid/civic',tmp_path/'uploads')
    with pytest.raises(RuntimeError,match='PostgreSQL startup connection failed') as error:
        with TestClient(app):
            pytest.fail('The application must not become ready')
    assert 'fixture-secret' not in str(error.value)
    assert error.value.__suppress_context__


def test_health_returns_service_unavailable_if_database_disconnects(tmp_path):
    app=create_app(f"sqlite:///{tmp_path/'health.db'}",tmp_path/'uploads')
    class UnavailableDatabase:
        def execute(self,statement):
            raise OperationalError(None,None,Exception('fixture-secret'))
    app.dependency_overrides[session]=UnavailableDatabase
    with TestClient(app) as client:
        response=client.get('/api/health')
    assert response.status_code==503
    assert response.json()=={'detail':'Database unavailable'}
