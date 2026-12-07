"""Version 001 initialization. Future changes require new numbered migrations."""
import os
from sqlalchemy import create_engine, text, inspect
from .models import Base
from .database import configured_url
from . import operations_models  # Register version 4 tables with the shared metadata.
from .ai import models as ai_models
from .administration import models as administration_models
from .ai import assistant  # Version 7: persisted AI drafts and connected planning runs.

def migrate(engine):
    with engine.begin() as connection:
        if engine.dialect.name == 'postgresql':
            connection.execute(text('SELECT pg_advisory_xact_lock(7142026)'))
        connection.execute(text('CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY)'))
        if not connection.execute(text('SELECT version FROM schema_migrations WHERE version=1')).first():
            Base.metadata.create_all(connection)
            if engine.dialect.name == 'postgresql':
                connection.execute(text('CREATE EXTENSION IF NOT EXISTS postgis'))
                connection.execute(text('ALTER TABLE incidents ADD COLUMN location geography(Point,4326) GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(longitude,latitude),4326)::geography) STORED'))
                connection.execute(text('CREATE INDEX incidents_location_gist ON incidents USING GIST(location)'))
            connection.execute(text('INSERT INTO schema_migrations (version) VALUES (1)'))
        if not connection.execute(text('SELECT version FROM schema_migrations WHERE version=2')).first():
            columns = {c['name'] for c in inspect(connection).get_columns('lifecycle_events')}
            for name in ('previous_assignee','assignee'):
                if name not in columns:
                    connection.execute(text(f'ALTER TABLE lifecycle_events ADD COLUMN {name} VARCHAR(120)'))
            # Existing events have unknown historical owners; never invent a backfill.
            connection.execute(text('INSERT INTO schema_migrations (version) VALUES (2)'))
        if not connection.execute(text('SELECT version FROM schema_migrations WHERE version=3')).first():
            Base.metadata.create_all(connection)
            additions = {
                'incidents': {'owner_id':'VARCHAR(36) REFERENCES users(id)'},
                'lifecycle_events': {'actor_id':'VARCHAR(36) REFERENCES users(id)'},
                'evidence': {'digest':'VARCHAR(64)', 'created_at':'VARCHAR(40)', 'deleted_at':'VARCHAR(40)'},
            }
            for table, fields in additions.items():
                columns={column['name'] for column in inspect(connection).get_columns(table)}
                for name,sql_type in fields.items():
                    if name not in columns:
                        connection.execute(text(f'ALTER TABLE {table} ADD COLUMN {name} {sql_type}'))
            connection.execute(text('CREATE INDEX IF NOT EXISTS ix_incidents_owner_id ON incidents(owner_id)'))
            connection.execute(text('CREATE UNIQUE INDEX IF NOT EXISTS uq_evidence_incident_digest ON evidence(incident_id,digest)'))
            # Legacy owners, actors, evidence digests and creation dates are unknown.
            connection.execute(text('INSERT INTO schema_migrations (version) VALUES (3)'))
        if not connection.execute(text('SELECT version FROM schema_migrations WHERE version=4')).first():
            Base.metadata.create_all(connection)
            connection.execute(text('INSERT INTO schema_migrations (version) VALUES (4)'))
        if not connection.execute(text('SELECT version FROM schema_migrations WHERE version=5')).first():
            Base.metadata.create_all(connection)
            columns={column['name'] for column in inspect(connection).get_columns('evidence')}
            if 'version' not in columns:
                connection.execute(text('ALTER TABLE evidence ADD COLUMN version INTEGER NOT NULL DEFAULT 1'))
            connection.execute(text('INSERT INTO schema_migrations (version) VALUES (5)'))
        if not connection.execute(text('SELECT version FROM schema_migrations WHERE version=6')).first():
            Base.metadata.create_all(connection)
            connection.execute(text('INSERT INTO schema_migrations (version) VALUES (6)'))
        if not connection.execute(text('SELECT version FROM schema_migrations WHERE version=7')).first():
            Base.metadata.create_all(connection)
            connection.execute(text('INSERT INTO schema_migrations (version) VALUES (7)'))

        if not connection.execute(text('SELECT version FROM schema_migrations WHERE version=8')).first():
            columns={column['name'] for column in inspect(connection).get_columns('incidents')}
            if 'location_confidence' not in columns:
                connection.execute(text("ALTER TABLE incidents ADD COLUMN location_confidence VARCHAR(24) NOT NULL DEFAULT 'unverified'"))
            knowledge_columns={column['name'] for column in inspect(connection).get_columns('knowledge_documents')}
            for name,sql_type in [('category','VARCHAR(24)'),('publisher','VARCHAR(200)'),('page','INTEGER')]:
                if name not in knowledge_columns:
                    connection.execute(text(f'ALTER TABLE knowledge_documents ADD COLUMN {name} {sql_type}'))
            connection.execute(text('INSERT INTO schema_migrations (version) VALUES (8)'))

if __name__ == '__main__':
    migrate(create_engine(configured_url()))
