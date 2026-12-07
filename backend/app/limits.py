"""Bound request bodies before multipart parsing or credential processing."""
import json

class BodyLimitMiddleware:
    def __init__(self,app):
        self.app=app

    async def __call__(self,scope,receive,send):
        if scope['type']!='http':
            return await self.app(scope,receive,send)
        limit=21*1024*1024 if scope['path']=='/api/ai/report-drafts' else 11*1024*1024 if scope['path'].endswith('/evidence') else 64*1024
        chunks=[]; size=0
        while True:
            message=await receive()
            if message['type']=='http.disconnect':
                return
            data=message.get('body',b''); size+=len(data)
            if size>limit:
                payload=json.dumps({'detail':'Request body exceeds the allowed size'}).encode()
                await send({'type':'http.response.start','status':413,'headers':[(b'content-type',b'application/json')]})
                await send({'type':'http.response.body','body':payload})
                return
            chunks.append(data)
            if not message.get('more_body',False):
                break
        sent=False
        async def bounded_receive():
            nonlocal sent
            if not sent:
                sent=True
                return {'type':'http.request','body':b''.join(chunks),'more_body':False}
            return await receive()
        async def private_send(message):
            if message['type']=='http.response.start':
                headers=list(message.get('headers',[]))
                if not any(key.lower()==b'cache-control' for key,_ in headers):
                    headers.append((b'cache-control',b'no-store'))
                message={**message,'headers':headers}
            await send(message)
        await self.app(scope,bounded_receive,private_send)
