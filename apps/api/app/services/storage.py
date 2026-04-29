from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import HTTPException, status
from PIL import Image, ImageOps
from starlette.concurrency import run_in_threadpool
from supabase import Client, create_client
from storage3.exceptions import StorageApiError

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

    async def store_ingested_media(
        self,
        *,
        user_id: str,
        source_path: Path,
        extension: str,
        mime_type: str,
        sha256: str,
        media_kind: str,
    ) -> tuple[str, str, str | None]:
        original_rel_path = f"{user_id}/{sha256}.{extension}"
        preview_rel_path = f"{user_id}/previews/{sha256}.{extension}"
        preview_source = self._build_preview_file(
            source_path=source_path,
            extension=extension,
            media_kind=media_kind,
            sha256=sha256,
        )

        try:
            if self.client:
                bucket = self.settings.supabase_storage_bucket
                await self._upload_supabase_file(bucket, original_rel_path, source_path, mime_type)
                if preview_source is not None:
                    await self._upload_supabase_file(bucket, preview_rel_path, preview_source, mime_type)
                    return bucket, original_rel_path, preview_rel_path
                return bucket, original_rel_path, None

            storage_root = self.settings.local_media_upload_root
            storage_root.mkdir(parents=True, exist_ok=True)
            original_destination = storage_root / original_rel_path
            preview_destination = storage_root / preview_rel_path
            await run_in_threadpool(self._copy_if_missing, source_path, original_destination)
            if preview_source is not None:
                await run_in_threadpool(self._copy_if_missing, preview_source, preview_destination)
                return "local", str(original_destination.resolve()), str(preview_destination.resolve())
            return "local", str(original_destination.resolve()), None
        finally:
            if preview_source is not None:
                preview_source.unlink(missing_ok=True)

    def _build_preview_file(
        self,
        *,
        source_path: Path,
        extension: str,
        media_kind: str,
        sha256: str,
    ) -> Path | None:
        if media_kind != "image" or extension not in {"jpg", "jpeg", "png", "webp"}:
            return None

        destination = source_path.parent / f"{sha256}-preview.{extension}"
        format_name = {
            "jpg": "JPEG",
            "jpeg": "JPEG",
            "png": "PNG",
            "webp": "WEBP",
        }[extension]
        save_options: dict[str, int | bool] = {"optimize": True}
        if format_name == "JPEG":
            save_options.update({"quality": 82})
        if format_name == "WEBP":
            save_options.update({"quality": 80, "method": 4})

        try:
            with Image.open(source_path) as image:
                preview = ImageOps.exif_transpose(image).convert("RGB")
                preview.thumbnail((1600, 1600))
                preview.save(destination, format=format_name, **save_options)
        except OSError:
            destination.unlink(missing_ok=True)
            return None

        if destination.stat().st_size >= source_path.stat().st_size:
            destination.unlink(missing_ok=True)
            return None
        return destination

    async def _upload_supabase_file(
        self,
        bucket: str,
        path: str,
        source_path: Path,
        mime_type: str,
    ) -> None:
        assert self.client is not None
        try:
            await run_in_threadpool(
                self.client.storage.from_(bucket).upload,
                path,
                source_path,
                {"content-type": mime_type, "x-upsert": "false"},
            )
        except StorageApiError as exc:
            status_code = int(exc.status) if str(exc.status).isdigit() else 0
            if status_code == status.HTTP_409_CONFLICT or "exists" in exc.message.lower():
                return
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Supabase storage upload failed: {exc.message}",
            ) from exc

    def _copy_if_missing(self, source: Path, destination: Path) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            return
        shutil.copyfile(source, destination)
