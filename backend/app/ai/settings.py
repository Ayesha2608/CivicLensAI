import os
from dataclasses import dataclass,field
from pathlib import Path

@dataclass(frozen=True)
class AISettings:
    mode: str='disabled'
    provider: str='groq'
    api_key: str=field(default='',repr=False)
    chat_model: str=''
    vision_model: str=''
    speech_model: str=''
    chroma_path: str='./chroma'

    def validate(self):
        if self.mode not in ('disabled','live'):
            raise ValueError('AI_MODE must be disabled or live; no mock mode exists')
        if self.mode=='live' and (self.provider not in ('groq','huggingface') or not self.api_key or not self.chat_model):
            raise ValueError('Real AI provider, credentials and chat model are not configured')

    @classmethod
    def from_env(cls):
        provider=os.getenv('AI_PROVIDER','groq')
        result=cls(mode=os.getenv('AI_MODE','disabled'),provider=provider,
                   api_key=os.getenv('GROQ_API_KEY' if provider=='groq' else 'HF_TOKEN',''),
                   chat_model=os.getenv('AI_CHAT_MODEL',''),vision_model=os.getenv('AI_VISION_MODEL',''),
                   speech_model=os.getenv('AI_SPEECH_MODEL',''),chroma_path=os.getenv('CHROMA_PATH','./chroma'))
        result.validate();return result
