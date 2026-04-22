from __future__ import annotations

import httpx
from fastapi import HTTPException, status

from app.core.config import Settings
from app.models.domain import CurrentUser


class SupabaseAuthService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def authenticate(
        self,
        access_token: str | None,
        dev_user_id: str | None = None,
    ) -> CurrentUser:
        if self.settings.api_allow_dev_auth_bypass and dev_user_id:
            return CurrentUser(id=dev_user_id, email=f"{dev_user_id}@local.dev")

        if not access_token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token"
            )

        if not self.settings.has_supabase_auth_config:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Supabase auth is not configured",
            )

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{self.settings.supabase_url}/auth/v1/user",
                headers={
                    "apikey": self.settings.supabase_anon_key,
                    "Authorization": f"Bearer {access_token}",
                },
            )
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token"
            )
        payload = response.json()
        return CurrentUser(id=payload["id"], email=payload.get("email"))
