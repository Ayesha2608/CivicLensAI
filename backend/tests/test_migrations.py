from sqlalchemy import create_engine, event, text, inspect
from sqlalchemy.orm import Session
from app.migrate import migrate
from app.models import Base,Incident,LifecycleEvent,User
from app.operations_models import WorkEvent,WorkOrder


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


def test_work_assignment_upgrade_preserves_existing_orders_and_history(tmp_path):
    engine=create_engine(f"sqlite:///{tmp_path / 'work-upgrade.db'}")

    @event.listens_for(engine,'connect')
    def enable_foreign_keys(connection,_):
        connection.execute('PRAGMA foreign_keys=ON')

    columns=[model.__table__.c.assignee_id for model in (WorkOrder,WorkEvent)]
    try:
        for column in columns:
            column.nullable=False
        Base.metadata.create_all(engine)
    finally:
        for column in columns:
            column.nullable=True
    with Session(engine) as db:
        user=User(username='legacy-worker',role='staff',password_hash='unused')
        complaint=Incident(title='Legacy incident',description='Existing work history',source='citizen',
                           latitude=0,longitude=0)
        db.add_all([user,complaint])
        db.flush()
        order=WorkOrder(incident_id=complaint.id,title='Legacy order',instructions='Existing instructions',
                        created_by=user.id,assignee_id=user.id)
        order.events.append(WorkEvent(actor_id=user.id,status='planned',note='Existing event',assignee_id=user.id))
        db.add(order)
        db.execute(text('CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY)'))
        db.execute(text('INSERT INTO schema_migrations VALUES (1),(2),(3),(4),(5),(6),(7),(8),(9)'))
        db.commit()
    migrate(engine)
    migrate(engine)
    with engine.connect() as connection:
        assert connection.execute(text('SELECT title FROM work_orders')).scalar_one()=='Legacy order'
        assert connection.execute(text('SELECT note FROM work_events')).scalar_one()=='Existing event'
        assert not connection.execute(text('PRAGMA foreign_key_check')).all()
        for table in ('work_orders','work_events'):
            assert next(col for col in inspect(connection).get_columns(table) if col['name']=='assignee_id')['nullable']
    engine.dispose()


def test_location_upgrade_keeps_existing_report_and_history(tmp_path):
    engine=create_engine(f"sqlite:///{tmp_path / 'location-upgrade.db'}")

    @event.listens_for(engine,'connect')
    def enable_foreign_keys(connection,_):
        connection.execute('PRAGMA foreign_keys=ON')

    coordinates=[Incident.__table__.c.latitude,Incident.__table__.c.longitude]
    try:
        for column in coordinates:
            column.nullable=False
        Base.metadata.create_all(engine)
    finally:
        for column in coordinates:
            column.nullable=True
    with Session(engine) as db:
        record=Incident(title='Existing report',description='Existing location',source='citizen',latitude=31,longitude=74)
        record.events.append(LifecycleEvent(status='submitted',reason='Original record'))
        db.add(record)
        db.execute(text('CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY)'))
        db.execute(text('INSERT INTO schema_migrations VALUES (1),(2),(3),(4),(5),(6),(7),(8),(9),(10),(11)'))
        db.commit()
    migrate(engine)
    with Session(engine) as db:
        record=db.query(Incident).one()
        assert (record.latitude,record.longitude)==(31,74)
        assert record.events[0].reason=='Original record'
        db.add(Incident(title='Location pending',description='New report without a pin',
                        source='citizen',location_description='Outside the market'))
        db.commit()
        assert db.execute(text('PRAGMA foreign_keys')).scalar_one()==1
        assert not db.execute(text('PRAGMA foreign_key_check')).all()
    engine.dispose()
