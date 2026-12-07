from fastapi import Request
import os
from sqlalchemy.engine import URL


def configured_url():
    explicit=os.getenv('DATABASE_URL')
    if explicit:
        return explicit
    if os.getenv('POSTGRES_HOST'):
        return URL.create('postgresql+psycopg',username=os.getenv('POSTGRES_USER','civiclens'),
                          password=os.environ['POSTGRES_PASSWORD'],host=os.environ['POSTGRES_HOST'],
                          port=int(os.getenv('POSTGRES_PORT','5432')),database=os.getenv('POSTGRES_DB','civiclens'))
    return 'sqlite:///./civiclens.db'

def session(request: Request):
    with request.app.state.sessions() as db:
        yield db
