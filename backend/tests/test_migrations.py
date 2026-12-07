from sqlalchemy import create_engine, text, inspect
from app.migrate import migrate


def test_upgrade_preserves_old_events_without_fabricating_owners(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'upgrade.db'}")
    with engine.begin() as connection:
        connection.execute(text('CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY)'))
        connection.execute(text('INSERT INTO schema_migrations VALUES (1)'))
        connection.execute(text('CREATE TABLE lifecycle_events (id VARCHAR(36) PRIMARY KEY, reason VARCHAR(1000))'))
        connection.execute(text("INSERT INTO lifecycle_events VALUES ('fixture', 'Original event')"))
    migrate(engine)
    migrate(engine)
    with engine.connect() as connection:
        row = connection.execute(text('SELECT reason, previous_assignee, assignee FROM lifecycle_events')).one()
        assert tuple(row) == ('Original event',None,None)
        assert connection.execute(text('SELECT COUNT(*) FROM schema_migrations WHERE version=2')).scalar() == 1
    engine.dispose()
