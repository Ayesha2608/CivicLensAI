from fastapi import Request
import os
from sqlalchemy.engine import URL,make_url
from sqlalchemy.exc import ArgumentError


class DatabaseConfigurationError(RuntimeError):
    pass


def postgres_required():
    value=os.getenv('CIVICLENS_REQUIRE_POSTGRES','false').strip().lower()
    if value not in ('true','false'):
        raise DatabaseConfigurationError('CIVICLENS_REQUIRE_POSTGRES must be true or false.')
    return value=='true' or bool(os.getenv('RAILWAY_SERVICE_ID'))


def configured_url(override: str | URL | None = None):
    require_postgres=postgres_required()
    explicit=override or os.getenv('DATABASE_URL','').strip()
    host=os.getenv('POSTGRES_HOST','').strip()
    if explicit:
        try:url=make_url(explicit)
        except (ArgumentError,ValueError):
            raise DatabaseConfigurationError('DATABASE_URL is invalid. Check the connection URL in the backend configuration.') from None
        if url.drivername in ('postgres','postgresql'):
            url=url.set(drivername='postgresql+psycopg')
    elif host:
        password=os.getenv('POSTGRES_PASSWORD')
        if not password:
            raise DatabaseConfigurationError('POSTGRES_PASSWORD is missing.')
        try:port=int(os.getenv('POSTGRES_PORT','5432'))
        except ValueError:
            raise DatabaseConfigurationError('POSTGRES_PORT must be an integer from 1 to 65535.') from None
        if not 1<=port<=65535:
            raise DatabaseConfigurationError('POSTGRES_PORT must be an integer from 1 to 65535.')
        url=URL.create('postgresql+psycopg',username=os.getenv('POSTGRES_USER',None if require_postgres else 'civiclens'),
                       password=password,host=host,port=port,
                       database=os.getenv('POSTGRES_DB',None if require_postgres else 'civiclens'))
    else:
        if require_postgres:
            raise DatabaseConfigurationError('PostgreSQL is required. Set DATABASE_URL or configure POSTGRES_HOST and the other PostgreSQL variables.')
        return make_url('sqlite:///./civiclens.db')

    if require_postgres:
        if url.drivername!='postgresql+psycopg':
            raise DatabaseConfigurationError('PostgreSQL is required. Use a PostgreSQL connection URL with the psycopg driver.')
        if not all((url.host,url.username,url.password,url.database)):
            raise DatabaseConfigurationError('PostgreSQL requires a host, username, password, and database name.')
        if url.port is not None and not 1<=url.port<=65535:
            raise DatabaseConfigurationError('The PostgreSQL port must be between 1 and 65535.')
        if 'connect_timeout' not in url.query:
            url=url.update_query_dict({'connect_timeout':'10'})
    return url

def session(request: Request):
    with request.app.state.sessions() as db:
        yield db
