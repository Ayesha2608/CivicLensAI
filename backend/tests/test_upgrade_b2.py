from sqlalchemy import create_engine,text
from app.migrate import migrate

def test_populated_v2_upgrade_preserves_records_and_unknown_metadata(tmp_path):
    engine=create_engine(f"sqlite:///{tmp_path / 'v2.db'}")
    with engine.begin() as db:
        for sql in [
            'CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY)',
            'INSERT INTO schema_migrations VALUES (1),(2)',
            '''CREATE TABLE incidents (id VARCHAR(36) PRIMARY KEY,title VARCHAR(160),description TEXT,
               source VARCHAR(20),latitude FLOAT,longitude FLOAT,status VARCHAR(24),category VARCHAR(24),
               assignee VARCHAR(120),assessment JSON,created_at VARCHAR(40),version INTEGER)''',
            '''CREATE TABLE lifecycle_events (id VARCHAR(36) PRIMARY KEY,incident_id VARCHAR(36) REFERENCES incidents(id),
               status VARCHAR(24),reason VARCHAR(1000),previous_assignee VARCHAR(120),assignee VARCHAR(120),created_at VARCHAR(40))''',
            '''CREATE TABLE evidence (id VARCHAR(36) PRIMARY KEY,incident_id VARCHAR(36) REFERENCES incidents(id),
               filename VARCHAR(255),media_type VARCHAR(80),size INTEGER,storage_key VARCHAR(36),processing_status VARCHAR(32))''',
            "INSERT INTO incidents VALUES ('legacy-fixture','Upgrade fixture','Temporary migration fixture','citizen',0,0,'submitted','unclassified',NULL,NULL,'2026-01-01',1)",
            "INSERT INTO lifecycle_events VALUES ('event-fixture','legacy-fixture','submitted','Existing history',NULL,NULL,'2026-01-01')",
            "INSERT INTO evidence VALUES ('file-fixture','legacy-fixture','legacy.wav','audio/wav',100,'00000000-0000-0000-0000-000000000001','pending_adapter')",
        ]:
            db.execute(text(sql))
    migrate(engine);migrate(engine)
    with engine.connect() as db:
        assert tuple(db.execute(text('SELECT title,owner_id FROM incidents')).one())==('Upgrade fixture',None)
        assert tuple(db.execute(text('SELECT reason,actor_id FROM lifecycle_events')).one())==('Existing history',None)
        assert tuple(db.execute(text('SELECT filename,digest,created_at,deleted_at FROM evidence')).one())==('legacy.wav',None,None,None)
        assert db.execute(text('SELECT COUNT(*) FROM users')).scalar()==0
        assert db.execute(text('SELECT COUNT(*) FROM schema_migrations')).scalar()==13
    engine.dispose()
