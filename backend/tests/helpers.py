import io
import wave
from PIL import Image
from sqlalchemy import select
from app.models import User

def authenticate_operator(client,role='staff',username='isolated-staff-fixture'):
    credentials={'username':username,'password':'Only a temporary test password 482!'}
    if client.post('/api/auth/register',json=credentials).status_code!=201:
        raise AssertionError('Test registration failed')
    with client.app.state.sessions() as db:
        user=db.scalar(select(User).where(User.username==credentials['username']))
        user.role=role;db.commit()
    response=client.post('/api/auth/login',json=credentials)
    assert response.status_code==200
    client.headers['Authorization']='Bearer '+response.json()['access_token']
    return client.get('/api/auth/me').json()

def jpeg_bytes():
    output=io.BytesIO()
    Image.new('RGB',(2,2)).save(output,format='JPEG')
    return output.getvalue()

def wav_bytes():
    output=io.BytesIO()
    with wave.open(output,'wb') as audio:
        audio.setnchannels(1);audio.setsampwidth(2);audio.setframerate(8000)
        audio.writeframes(b'\x00\x00'*80)
    return output.getvalue()
