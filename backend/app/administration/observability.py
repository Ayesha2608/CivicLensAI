import os
from functools import wraps
from time import monotonic
from uuid import uuid4
import logging
from datetime import datetime,timedelta
from uuid import UUID
from .models import AITrace


def trace_payload(values):
    safe={}
    for key,allowed in {'operation':{'chat','transcription','retrieve','evaluate','refine','draft','assessment_graph'},'status':{'success','failed'},'provider':{'groq','huggingface','gemini'}}.items():
        if values.get(key) in allowed:safe[key]=values[key]
    for key in ('duration_ms','prompt_tokens','completion_tokens','total_tokens'):
        value=values.get(key)
        if type(value) is int and value>=0:safe[key]=value
    return safe


def recorder(sessions):
    def record(values):
        try:
            with sessions() as db:
                db.add(AITrace(metadata_values=trace_payload(values)));db.commit()
        except Exception:
            # Business processing must not be retried because monitoring storage failed.
            logging.getLogger(__name__).warning('AI metadata recording failed')
    return record


def export_trace(trace,client=None):
    if os.getenv('CIVICLENS_LANGSMITH_EXPORT','false').lower()!='true':
        raise ValueError('LangSmith metadata export is disabled')
    if not os.getenv('LANGSMITH_API_KEY') or not os.getenv('LANGSMITH_PROJECT'):
        raise ValueError('LangSmith export is not configured')
    if client is None:
        from langsmith import Client
        client=Client(api_url='https://api.smith.langchain.com',api_key=os.environ['LANGSMITH_API_KEY'],
                      auto_batch_tracing=False,hide_inputs=True,hide_outputs=True)
    ended=datetime.fromisoformat(trace.created_at)
    client.create_run(id=UUID(trace.id),name='civiclens.'+trace.metadata_values.get('operation','provider_call'),
                      run_type={'retrieve':'retriever','chat':'llm'}.get(trace.metadata_values.get('operation'),'chain'),
                      project_name=os.environ['LANGSMITH_PROJECT'],inputs={},outputs={},
                      start_time=ended-timedelta(milliseconds=trace.metadata_values.get('duration_ms',0)),end_time=ended,
                      extra={'metadata':trace_payload(trace.metadata_values)})

 
def safe_stage(name, function):
    """Opt-in external spans contain only stage name, duration and success/failure."""
    @wraps(function)
    def invoke(*args, **kwargs):
        if os.getenv('CIVICLENS_LANGSMITH_STAGES')!='true' or not (
            os.getenv('LANGSMITH_API_KEY') and os.getenv('LANGSMITH_PROJECT')
            and os.getenv('CIVICLENS_LANGSMITH_EXPORT')=='true'
        ):
            return function(*args,**kwargs)
        started=monotonic()
        status='failed'
        try:
            result=function(*args,**kwargs)
            status='success'
            return result
        finally:
            try:
                trace=AITrace(id=str(uuid4()),created_at=datetime.now().astimezone().isoformat(),
                    metadata_values={'operation':name,'status':status,'duration_ms':int((monotonic()-started)*1000)})
                export_trace(trace)
            except Exception:
                logging.getLogger(__name__).warning('LangSmith stage metadata export failed')
    return invoke
