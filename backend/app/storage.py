"""Private local storage port; files never receive a public static URL."""
from pathlib import Path
from uuid import UUID
from typing import Protocol

class EvidenceStorage(Protocol):
    def put(self,key: str,payload: bytes) -> None: ...
    def path(self,key: str) -> Path: ...
    def delete(self,key: str) -> None: ...

class LocalEvidenceStorage:
    def __init__(self,root: Path):
        self.root=root.resolve()

    def path(self,key: str) -> Path:
        if str(UUID(key))!=key:
            raise ValueError('Invalid storage key')
        target=self.root/key
        if target.is_symlink() or target.resolve().parent!=self.root:
            raise ValueError('Invalid storage target')
        return target

    def put(self,key: str,payload: bytes) -> None:
        target=self.path(key)
        try:
            with target.open('xb') as file:
                file.write(payload)
        except FileExistsError:
            raise
        except Exception:
            target.unlink(missing_ok=True)
            raise

    def delete(self,key: str) -> None:
        self.path(key).unlink(missing_ok=True)
