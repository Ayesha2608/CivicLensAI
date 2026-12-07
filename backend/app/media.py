"""Content decoding is validation, not a malware scan or AI interpretation."""
import io
import warnings
import wave
from PIL import Image, UnidentifiedImageError
from fastapi import HTTPException

MAX_BYTES=10*1024*1024
MAX_PIXELS=20_000_000
IMAGE_TYPES={'image/png':'PNG','image/jpeg':'JPEG','image/webp':'WEBP'}

def validate_media(payload: bytes, media_type: str) -> str:
    if len(payload)>MAX_BYTES:
        raise HTTPException(413,'Maximum evidence size is 10 MiB')
    if not payload:
        raise HTTPException(422,'Evidence file is empty')
    if media_type in IMAGE_TYPES:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('error',Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(payload)) as image:
                    if image.format!=IMAGE_TYPES[media_type]:
                        raise ValueError('Content does not match declared image type')
                    if image.width*image.height>MAX_PIXELS or getattr(image,'n_frames',1)!=1:
                        raise ValueError('Use one image of at most 20 megapixels')
                    image.verify()
                with Image.open(io.BytesIO(payload)) as image:
                    image.load()  # Reject truncated content, not just bad signatures.
            return media_type
        except (ValueError,OSError,SyntaxError,UnidentifiedImageError,Image.DecompressionBombError,Image.DecompressionBombWarning):
            raise HTTPException(422,'Invalid, truncated, animated, or oversized image')
    if media_type in ('audio/wav','audio/x-wav'):
        try:
            with wave.open(io.BytesIO(payload),'rb') as audio:
                channels,width,rate,frames,compression,_=audio.getparams()
                if compression!='NONE' or channels not in (1,2) or width not in (1,2,3,4) or not 8000<=rate<=192000 or not 0<frames<=rate*300:
                    raise ValueError('Invalid WAV parameters')
                if len(audio.readframes(frames))!=frames*channels*width:
                    raise ValueError('Truncated WAV')
            return 'audio/wav'
        except (ValueError,EOFError,wave.Error):
            raise HTTPException(422,'Use valid uncompressed PCM WAV audio up to five minutes')
    raise HTTPException(415,'Supported evidence: JPEG, PNG, WebP images and PCM WAV audio. Other audio decoders are not yet configured.')
