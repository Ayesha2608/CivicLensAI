from sqlalchemy import create_engine,inspect,text
from app.migrate import migrate

def test_version_four_creates_empty_operational_tables_and_is_repeatable(tmp_path):
    engine=create_engine(f"sqlite:///{tmp_path/'upgrade.db'}")
    with engine.begin() as db:
        db.execute(text('CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY)'))
        db.execute(text('INSERT INTO schema_migrations VALUES (1),(2),(3)'))
        db.execute(text('CREATE TABLE users (id VARCHAR(36) PRIMARY KEY)'))
        db.execute(text('CREATE TABLE incidents (id VARCHAR(36) PRIMARY KEY)'))
        db.execute(text("INSERT INTO incidents VALUES ('preserved-fixture')"))
    migrate(engine);migrate(engine)
    with engine.connect() as db:
        for table in ['inspection_batches','inspections','work_orders','work_events','duplicate_reviews']:
            assert table in inspect(db).get_table_names()
            assert db.execute(text(f'SELECT COUNT(*) FROM {table}')).scalar()==0
        assert db.execute(text('SELECT id FROM incidents')).scalar()=='preserved-fixture'
        assert db.execute(text('SELECT COUNT(*) FROM schema_migrations WHERE version=4')).scalar()==1
    engine.dispose()
