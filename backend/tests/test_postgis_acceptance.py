"""Opt-in integration against a dedicated disposable PostgreSQL database only."""
import os
from uuid import uuid4
import pytest
from sqlalchemy import create_engine,text
from sqlalchemy.orm import Session
from app.migrate import migrate
from app.models import Incident
from app.geography import nearby
from app.administration.intelligence import make_snapshot


def test_postgis_migrations_distance_and_administrative_snapshot():
    url=os.getenv('CIVICLENS_TEST_POSTGRES_URL')
    if not url:pytest.skip('No dedicated disposable PostgreSQL/PostGIS test database configured')
    if os.getenv('CIVICLENS_TEST_POSTGRES_DISPOSABLE')!='true':pytest.fail('Explicit disposable database acknowledgement is required')
    engine=create_engine(url)
    schema='civic_test_'+uuid4().hex
    try:
        with engine.connect() as connection:
            # Extension must be installed in the dedicated test database by its operator.
            assert connection.scalar(text("SELECT extname FROM pg_extension WHERE extname='postgis'"))=='postgis'
            assert connection.scalar(text("SELECT to_regclass('public.incidents')")) is None, 'Use an empty dedicated test database'
            connection.execute(text(f'CREATE SCHEMA {schema}'));connection.commit()
            connection.execute(text(f'SET search_path TO {schema}, public'));connection.commit()
            class BoundEngine:
                dialect=engine.dialect
                def begin(self):return connection.begin()
            # migrate needs a connection-yielding context, not a Transaction object.
            from contextlib import contextmanager
            @contextmanager
            def begin():
                with connection.begin():yield connection
            bound=BoundEngine();bound.begin=begin
            migrate(bound);migrate(bound)
            with Session(connection) as db:
                record=Incident(title='Isolated integration fixture',description='Temporary database test',source='inspection',latitude=0,longitude=179.999)
                db.add(record);db.commit()
                result=nearby(db,0,-179.999,1000,10,0)
                assert result['distance_method']=='postgis_spheroid' and result['total']==1
                assert 200<result['items'][0]['distance_m']<250
                snapshot=make_snapshot(db,'2000-01-01T00:00:00+00:00','2100-01-01T00:00:00+00:00')
                assert snapshot['metrics']['incidents.total']==1
                from app.operations import analytics
                result=analytics(db=db,user=None)
                assert result['total']==1 and result['severity_by_category'][0]['priority']=='unassessed'
                assert db.scalar(text('SELECT MAX(version) FROM schema_migrations'))==13
            connection.rollback()
            with connection.begin():
                connection.execute(text('ALTER TABLE incidents ALTER COLUMN latitude SET NOT NULL, ALTER COLUMN longitude SET NOT NULL'))
                connection.execute(text('DELETE FROM schema_migrations WHERE version=12'))
            migrate(bound)
            with Session(connection) as db:
                db.add(Incident(title='Description-only fixture',description='Temporary report without a pin',
                                source='citizen',location_description='Outside the market'))
                db.commit()
                assert nearby(db,0,-179.999,1000,10,0)['total']==1
                assert db.scalar(text('SELECT COUNT(*) FROM incidents WHERE location IS NULL'))==1
            connection.rollback()
            connection.execute(text('SET search_path TO public'));connection.commit()
    finally:
        with engine.begin() as cleanup:cleanup.execute(text(f'DROP SCHEMA IF EXISTS {schema} CASCADE'))
        engine.dispose()
