"""Curated and live guidance inputs for automatic assessment retrieval."""
import json
import logging
import os
import re
from hashlib import sha256
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlsplit

import httpx
from fastapi import HTTPException
from sqlalchemy import select

from ..models import User
from .guidance import (
    MAX_DOWNLOAD, PUBLISHERS, TOPICS, clean_text, download_guidance, official_link,
)
from .providers import ProviderError
from .routes import store_knowledge
from .schemas import KnowledgeCreate

PDF_SOURCES = (
    ('nha-code.pdf', 'NHA bridge inspection, Annexure C', 'National Highway Authority', 'roads', 'Pakistan',
     'https://nha.gov.pk/uploads/topics/16389470316461.pdf#page=161'),
    ('nha-code.pdf', 'NHA pavement maintenance standards', 'National Highway Authority', 'roads', 'Pakistan',
     'https://nha.gov.pk/uploads/topics/16389470316461.pdf#page=40'),
    ('ndma-floods.pdf', 'NDMA urban flooding guidance', 'National Disaster Management Authority', 'drainage', 'Pakistan',
     'https://www.ndma.gov.pk/storage/guidelines/July2025/ygvZTOakClezx1kiydxN.pdf#page=8'),
    ('cda-waste.pdf', 'Islamabad solid waste collection and segregation', 'Capital Development Authority', 'waste', 'Islamabad',
     'https://ftp.cda.gov.pk/Assets/pdf/solid_waste_act_2023.pdf#page=14'),
    ('neeca-lighting.pdf', 'NEECA registered LED street lighting models', 'National Energy Efficiency and Conservation Authority',
     'lighting', 'Pakistan', 'https://www.neeca.gov.pk/SiteImage/Downloads/LED%20Models.pdf#page=4'),
)


def live_documents(provider, area, topics):
    if provider.settings.provider != 'groq':
        return
    query = f'Find official inspection or maintenance guidance in {area}, Pakistan, about {", ".join(topics)}.'
    try:
        links = provider.search_guidance(query, list(PUBLISHERS)).content['links']
    except ProviderError:
        return
    urls = dict.fromkeys(
        url for token in re.findall(r'https://[^\s<>]+', links)
        if (url := official_link(token.rstrip(".,;)]"))))
    with httpx.Client(timeout=httpx.Timeout(6, connect=3), follow_redirects=False, trust_env=False) as client:
        for url in list(urls)[:2]:
            for category in topics:
                try:
                    document = download_guidance(client, url, category)
                except (httpx.HTTPError, ValueError, ImportError, OSError):
                    continue
                if document:
                    yield document
                    break


def pdf_cache():
    return Path(os.environ.get('GUIDANCE_PDF_DIR', '/data/guidance-pdfs'))


class PDFUnavailable(Exception):
    """Public-source download status, safe to show in cache diagnostics."""


def load_pdf(cache, filename, url):
    path = cache / filename
    max_bytes = 32 * 1024 * 1024
    if path.is_file():
        if path.stat().st_size > max_bytes:
            raise PDFUnavailable('cached file exceeds 32 MiB')
        return path.read_bytes()

    # Allow redirects among known official hosts only, checking every hop.
    domains = {urlsplit(source[-1]).hostname.removeprefix('www.') for source in PDF_SOURCES}
    target = urldefrag(url)[0]
    with httpx.Client(timeout=httpx.Timeout(20, connect=5), follow_redirects=False, trust_env=False) as client:
        for _ in range(4):
            parts = urlsplit(target)
            if (parts.scheme != 'https' or parts.username or parts.password
                    or parts.port not in (None,443) or not parts.hostname
                    or parts.hostname.removeprefix('www.') not in domains):
                raise PDFUnavailable('redirect outside approved PDF hosts')
            with client.stream('GET', target) as response:
                if response.is_redirect:
                    target = urljoin(target, response.headers.get('location', ''))
                    continue
                if response.status_code != 200:
                    raise PDFUnavailable(f'HTTP {response.status_code}')
                data = bytearray()
                for part in response.iter_bytes():
                    data.extend(part)
                    if len(data) > max_bytes:
                        raise PDFUnavailable('download exceeds 32 MiB')
                break
        else:
            raise PDFUnavailable('too many redirects')
    if not data.startswith(b'%PDF-'):
        raise PDFUnavailable('server did not return a PDF')
    cache.mkdir(parents=True, exist_ok=True)
    from tempfile import NamedTemporaryFile
    with NamedTemporaryFile(dir=cache, delete=False) as temp:
        temp.write(data)
    Path(temp.name).replace(path)
    return bytes(data)


def pdf_documents(area, topics, *, reference_only=False):
    from io import BytesIO
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError
    for filename, title, publisher, category, scope, url in PDF_SOURCES:
        locally_applicable = scope.casefold() in {'pakistan', area.casefold()}
        if category not in topics or locally_applicable == reference_only:
            continue
        try:
            data = load_pdf(pdf_cache(), filename, url)
            if not data:
                continue
            page = int(url.rsplit('=', 1)[-1])
            reader = PdfReader(BytesIO(data))
            if page > len(reader.pages):
                continue
            content = clean_text(reader.pages[page - 1].extract_text() or '')
            if len(content) < 100:
                continue
            yield KnowledgeCreate(title=title, publisher=publisher, category=category, jurisdiction=scope,
                                  source_url=f'{urldefrag(url)[0]}#page={page}', page=page, text=content[:40000],
                                  revision='PDF '+sha256(data).hexdigest()[:24])
        except (httpx.HTTPError, ValueError, OSError, PyPdfError, PDFUnavailable):
            continue


def index_documents(db, index, documents):
    # Use the installation's existing admin as steward for automated imports.
    steward = db.scalar(select(User).where(User.role == 'admin').order_by(User.id).limit(1))
    if steward is None:
        return set()
    identifiers = set()
    for details in documents:
        try:
            document = store_knowledge(details, db, steward, automated=True)
        except HTTPException as error:
            if error.status_code != 409:
                raise
            continue
        if not document.active:
            continue
        if document.index_status != 'indexed':
            try:
                index.index(db, document)
            except Exception as error:
                # Network/model-cache or vector-store failures should not block
                # subsequent sources or an inspection-only assessment.
                document.index_status = 'failed'
                db.commit()
                logging.getLogger(__name__).warning('Automatic guidance indexing failed (%s)', type(error).__name__)
                continue
            document.index_status = 'indexed'
            db.commit()
        identifiers.add(document.id)
    return identifiers


def assessment_topics(observation, category):
    if category in TOPICS:
        return [category]
    try:
        report = json.loads(observation)
        text = ' '.join(str(report.get(key, '')) for key in ('title','description')).casefold()
    except (AttributeError, ValueError):
        text = observation.casefold()
    hints = {
        'roads': ('road', 'bridge', 'flyover', 'asphalt', 'pothole', 'pavement'),
        'drainage': TOPICS['drainage'] + ('flood', 'standing water'),
        'lighting': TOPICS['lighting'] + ('lamp',),
        'waste': TOPICS['waste'] + ('litter', 'trash', 'dump'),
    }
    ranked = sorted(hints, key=lambda name: -sum(word in text for word in hints[name]))
    return [name for name in ranked if any(word in text for word in hints[name])][:2] or list(TOPICS)


def prewarm_pdf_cache():
    """Fetch curated originals on a connected host before a deployment."""
    missing = []
    sources = {entry[0]: entry[-1] for entry in PDF_SOURCES}
    for filename,url in sources.items():
        reason = 'invalid PDF file'
        try:
            data = load_pdf(pdf_cache(), filename, url)
        except PDFUnavailable as error:
            data,reason = None,str(error)
        except (httpx.HTTPError, OSError) as error:
            data,reason = None,type(error).__name__
        if data and data.startswith(b'%PDF-'):
            print(f'Cached: {filename}')
        else:
            missing.append(filename)
            print(f'Unavailable: {filename} ({reason})')
    return 1 if missing else 0


if __name__ == '__main__':
    raise SystemExit(prewarm_pdf_cache())
