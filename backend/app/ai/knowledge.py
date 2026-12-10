import hashlib
import math
import re
import os
from pathlib import Path
from functools import lru_cache
from collections import Counter
from sqlalchemy import select
from .models import KnowledgeDocument,KnowledgeChunk

class DependencyUnavailable(Exception):pass

def retrieval_mode():
    mode=os.getenv('KNOWLEDGE_RETRIEVAL','semantic')
    if mode not in ('semantic','lexical'):raise ValueError('KNOWLEDGE_RETRIEVAL must be semantic or lexical')
    return mode

@lru_cache(maxsize=1)
def semantic_encoder():
    try:from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import ONNXMiniLM_L6_V2
    except ImportError:raise DependencyUnavailable('Install the AI runtime for local semantic embeddings') from None
    cache=os.getenv('CHROMA_EMBEDDING_CACHE')
    if cache:ONNXMiniLM_L6_V2.DOWNLOAD_PATH=Path(cache)
    return ONNXMiniLM_L6_V2(preferred_providers=['CPUExecutionProvider'])

def split_text(text: str,size: int=1500,overlap: int=150):
    if not 0<=overlap<size:raise ValueError('Invalid chunk overlap')
    chunks=[];start=0
    while start<len(text):
        end=min(start+size,len(text))
        chunks.append({'text':text[start:end],'start':start,'end':end})
        if end==len(text):break
        start=end-overlap
    return chunks

def lexical_embedding(text: str):
    """Feature-hashed lexical vector. No pretrained model or semantic claim."""
    vector=[0.0]*512
    for token,count in Counter(re.findall(r'[^\W_]+',text.casefold())).items():
        digest=hashlib.blake2b(token.encode(),digest_size=8).digest()
        position=int.from_bytes(digest,'big')%len(vector)
        vector[position]+=1+math.log(count)
    norm=math.sqrt(sum(value*value for value in vector))
    return [value/norm for value in vector] if norm else vector

class ChromaKnowledge:
    def __init__(self,path: str):
        try:
            import chromadb
            from chromadb.config import Settings
        except ImportError:
            raise DependencyUnavailable('Install requirements-ai.txt to enable Chroma retrieval') from None
        self.client=chromadb.PersistentClient(path=path,settings=Settings(anonymized_telemetry=False))
        self.mode=retrieval_mode()
        self.collection=self.client.get_or_create_collection('civiclens_minilm_v1' if self.mode=='semantic' else 'civiclens_lexical_v1',embedding_function=None,metadata={'hnsw:space':'cosine'})

    def embeddings(self,texts):
        return semantic_encoder()(texts) if self.mode=='semantic' else [lexical_embedding(text) for text in texts]

    def index(self,db,document):
        chunks=db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.document_id==document.id).order_by(KnowledgeChunk.start)).all()
        self.collection.upsert(ids=[chunk.id for chunk in chunks],embeddings=self.embeddings([chunk.text for chunk in chunks]),
                               metadatas=[{'document_id':document.id,'jurisdiction':document.jurisdiction} for chunk in chunks])

    def retrieve(self,db,query,jurisdiction,limit=5,category=None,source_ids=None):
        if not self.collection.count() or not any(lexical_embedding(query)):return []
        where={'jurisdiction':jurisdiction}
        if source_ids is not None:
            if not source_ids:return []
            where={'$and':[where,{'document_id':{'$in':sorted(source_ids)}}]}
        result=self.collection.query(query_embeddings=self.embeddings([query]),n_results=min(30,self.collection.count()),where=where,include=['distances'])
        ids=result.get('ids',[[]])[0]
        rows=db.execute(select(KnowledgeChunk,KnowledgeDocument).join(KnowledgeDocument,KnowledgeChunk.document_id==KnowledgeDocument.id).where(
            KnowledgeChunk.id.in_(ids),KnowledgeDocument.active.is_(True),KnowledgeDocument.index_status=='indexed',KnowledgeDocument.jurisdiction==jurisdiction)).all()
        by_id={chunk.id:{'id':chunk.id,'text':chunk.text,'start':chunk.start,'end':chunk.end,'source_id':document.id,
                         'title':document.title,'source_url':document.source_url,'revision':document.revision,'content_hash':document.content_hash,'publisher':document.publisher,'page':document.page,'category':document.category,'jurisdiction':document.jurisdiction} for chunk,document in rows}
        matches=[by_id[key] for key in ids if key in by_id]
        if category and category!='unclassified':
            # Preserve untagged legacy sources. Exclude explicitly unrelated guidance.
            matches=[item for item in matches if item['category'] in (None,category)]
            matches.sort(key=lambda item:item['category']!=category)
        return matches[:limit]
