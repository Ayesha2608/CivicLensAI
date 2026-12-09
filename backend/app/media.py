"""Content decoding is validation, not a malware scan or AI interpretation."""
import io
import math
import struct
from array import array
from sys import byteorder
import warnings
import wave
from PIL import Image, UnidentifiedImageError
from fastapi import HTTPException

MAX_BYTES=10*1024*1024
MAX_PIXELS=20_000_000
WAV_TYPES={'audio/wav','audio/x-wav'}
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
    if media_type in WAV_TYPES:
        canonical_wav(payload)
        return 'audio/wav'
    raise HTTPException(415,'Supported evidence: JPEG, PNG, WebP images and uncompressed WAV audio.')


def canonical_wav(payload: bytes) -> bytes:
    """Decode bounded RIFF audio and emit a standard PCM WAV for the speech provider."""
    try:
        if len(payload)>MAX_BYTES or len(payload)<12 or payload[:4]!=b'RIFF' or payload[8:12]!=b'WAVE':
            raise ValueError('Invalid WAV header')
        end=8+struct.unpack_from('<I',payload,4)[0]
        if end>len(payload):
            raise ValueError('Truncated WAV')
        fmt=data=None
        offset=12
        while offset+8<=end and (fmt is None or data is None):
            name,size=struct.unpack_from('<4sI',payload,offset)
            start=offset+8
            if start+size>end:
                raise ValueError('Truncated WAV chunk')
            if name==b'fmt ' and fmt is None:
                fmt=payload[start:start+size]
            elif name==b'data' and data is None:
                data=payload[start:start+size]
            offset=start+size+(size%2)
        if fmt is None or not data:
            raise ValueError('Missing WAV data')
        codec,channels,rate,_,align,bits=struct.unpack_from('<HHIIHH',fmt)
        if codec==0xfffe:
            if len(fmt)<40 or fmt[28:40]!=bytes.fromhex('00001000800000aa00389b71'):
                raise ValueError('Unsupported WAV subtype')
            codec=struct.unpack_from('<I',fmt,24)[0]
        width=bits//8
        if (channels not in (1,2) or not 8000<=rate<=192000 or bits not in (8,16,24,32,64)
                or align!=channels*width or len(data)%align or not 0<len(data)//align<=rate*300):
            raise ValueError('Invalid WAV parameters')
        if codec==3 and width in (4,8):
            samples=array('f' if width==4 else 'd')
            samples.frombytes(data)
            if byteorder!='little':
                samples.byteswap()
            pcm=array('h')
            for sample in samples:
                if not math.isfinite(sample):
                    raise ValueError('Invalid floating-point sample')
                pcm.append(round(max(-1.0,min(1.0,sample))*32767))
            if byteorder!='little':
                pcm.byteswap()
            data=pcm.tobytes()
            width=2
        elif codec!=1 or width not in (1,2,3,4):
            raise ValueError('Unsupported WAV encoding')
        output=io.BytesIO()
        with wave.open(output,'wb') as audio:
            audio.setparams((channels,width,rate,0,'NONE','not compressed'))
            audio.writeframes(data)
        return output.getvalue()
    except (ValueError,EOFError,struct.error,wave.Error):
        raise HTTPException(422,'Use a valid uncompressed PCM or floating-point WAV up to five minutes') from None
