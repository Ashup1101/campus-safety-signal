"""POST /api/hooks/{source}: signed alerts from a campus alert system (no account needed; the
signature is the credential). Responses carry a status word only, never alert text or secrets."""

from collections.abc import Mapping

from fastapi import Depends, FastAPI, HTTPException, Request

from campus_safety.official import webhook
from demo_server import limits


def register(app: FastAPI, sources: Mapping[str, webhook.WebhookSource]) -> None:
    @app.post("/api/hooks/{source}", status_code=202, dependencies=[Depends(limits.by_ip("hooks"))])
    async def receive(source: str, request: Request) -> dict[str, str]:
        hook = sources.get(source)
        if hook is None:  # unknown or disabled: disabled sources are never registered
            raise HTTPException(404, "unknown source")
        length = request.headers.get("content-length", "")
        if length.isdigit() and int(length) > webhook.MAX_BODY_BYTES:
            raise HTTPException(413, "too large")
        body = b""
        async for chunk in request.stream():
            body += chunk
            if len(body) > webhook.MAX_BODY_BYTES:
                raise HTTPException(413, "too large")
        try:
            outcome = hook.receive(
                request.headers.get(webhook.TIMESTAMP_HEADER),
                request.headers.get(webhook.SIGNATURE_HEADER),
                body,
            )
        except webhook.Rejected as e:
            raise HTTPException(e.status, e.reason) from None
        return {"status": outcome}
