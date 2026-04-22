from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import HTTPException, status
from starlette.concurrency import run_in_threadpool
from supabase import Client, create_client

from app.core.config import Settings
from app.models.domain import MediaAssetRecord


class MediaStorageService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.client: Client | None = None
        if settings.has_supabase_service_config:
            self.client = create_client(settings.supabase_url, settings.supabase_service_role_key)

    async def download(self, media_asset: MediaAssetRecord, destination: Path) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)
        if media_asset.storage_bucket == "local":
            source = Path(media_asset.storage_path)
            if not source.exists():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Local fixture missing at {source}",
                )
            await run_in_threadpool(shutil.copyfile, source, destination)
            return destination

        if not self.client:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Supabase storage is not configured",
            )

        data = await run_in_threadpool(
            self.client.storage.from_(media_asset.storage_bucket).download,
            media_asset.storage_path,
        )
        destination.write_bytes(data)
        return destination
