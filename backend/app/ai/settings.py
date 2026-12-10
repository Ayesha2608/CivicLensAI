import os
from dataclasses import dataclass,field,replace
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

    plan_gemini_model: str=''
    plan_groq_model: str=''
    vision_provider: str=''
    vision_api_key: str=field(default='',repr=False)

    def for_planning(self):
        if self.plan_groq_model:
            if self.provider!='groq':
                raise ValueError('AI_PLAN_GROQ_MODEL requires AI_PROVIDER=groq')
            return replace(self,chat_model=self.plan_groq_model,plan_groq_model='')
        if not self.plan_gemini_model:
            return self
        return replace(self,provider='gemini',api_key=self.vision_api_key,
                       chat_model=self.plan_gemini_model,vision_provider='',plan_gemini_model='')

    def validate(self):
        if self.plan_gemini_model and self.plan_groq_model:
            raise ValueError('Set only one planning model override')
        if self.mode=='live' and self.plan_gemini_model and not self.vision_api_key:
            raise ValueError('AI_PLAN_GEMINI_MODEL requires GEMINI_API_KEY')
        if self.vision_provider not in ('','gemini'):
            raise ValueError('AI_VISION_PROVIDER must be blank or gemini')
        if self.mode=='live' and self.vision_provider=='gemini' and not (self.vision_api_key and self.vision_model):
            raise ValueError('Gemini vision requires a key and model')
        if self.mode not in ('disabled','live'):
            raise ValueError('AI_MODE must be disabled or live; no mock mode exists')
        if self.mode=='live' and (self.provider not in ('groq','huggingface','gemini') or not self.api_key or not self.chat_model):
            raise ValueError('Real AI provider, credentials and chat model are not configured')

    @classmethod
    def from_env(cls):
        provider=os.getenv('AI_PROVIDER','groq')
        result=cls(mode=os.getenv('AI_MODE','disabled'),provider=provider,
                   api_key=os.getenv('GROQ_API_KEY' if provider=='groq' else 'HF_TOKEN',''),
                   chat_model=os.getenv('AI_CHAT_MODEL',''),vision_model=os.getenv('AI_VISION_MODEL',''),
                   plan_groq_model=os.getenv('AI_PLAN_GROQ_MODEL','').strip(),
                   plan_gemini_model=os.getenv('AI_PLAN_GEMINI_MODEL','').strip(),
                   vision_provider=os.getenv('AI_VISION_PROVIDER',''),vision_api_key=os.getenv('GEMINI_API_KEY',''),
                   speech_model=os.getenv('AI_SPEECH_MODEL',''),chroma_path=os.getenv('CHROMA_PATH','./chroma'))
        result.validate();return result
