from backend.app.config import Settings, get_settings
from backend.app.storage.base import StorageProvider, StoredObject
from backend.app.storage.postgres_bytea import PostgresByteaStorage
from backend.app.storage.s3_stub import S3StorageStub


def get_storage_provider(settings: Settings | None = None) -> StorageProvider:
    cfg = settings or get_settings()
    if cfg.upload_storage_backend == "s3":
        return S3StorageStub()
    return PostgresByteaStorage()


__all__ = ["PostgresByteaStorage", "S3StorageStub", "StorageProvider", "StoredObject", "get_storage_provider"]
