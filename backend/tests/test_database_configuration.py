from sqlalchemy.engine import make_url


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
