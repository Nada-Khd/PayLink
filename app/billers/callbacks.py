import hmac
import inspect
import logging
import os

from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool

logger = logging.getLogger(__name__)


def create_topupnet_callback_router(callback_handler):

    router = APIRouter()

    @router.post("/callbacks/topupnet")
    async def topupnet_callback(request: Request):

        secret = os.getenv("TOPUPNET_CALLBACK_SECRET", "")
        supplied = request.headers.get("X-TopUpNet-Secret", "")
        if not secret:
            raise HTTPException(503, "Callback authentication is not configured.")
        if not hmac.compare_digest(secret.encode(), supplied.encode()):
            raise HTTPException(401, "Invalid callback credentials.")

        # Read and validate the JSON request.

        try:
            payload = await request.json()

        except Exception as error:
            raise HTTPException(
                status_code=400,
                detail="Invalid JSON callback."
            ) from error

        if not isinstance(payload, dict):
            raise HTTPException(
                status_code=400,
                detail="Callback must be a JSON object."
            )

        # Extract the callback information.

        external_reference = payload.get(
            "externalReference"
        )

        client_reference = payload.get(
            "clientReference"
        )

        status = str(
            payload.get("status", "")
        ).strip().upper()

        # Validate references.

        if (
            not isinstance(external_reference, str)
            or not external_reference.strip()
            or not isinstance(client_reference, str)
            or not client_reference.strip()
        ):
            raise HTTPException(
                status_code=400,
                detail="Missing or invalid callback reference."
            )

        # Validate the callback status.

        if status not in ("SUCCESS", "FAILED"):
            raise HTTPException(
                status_code=400,
                detail="Invalid callback status."
            )

        # Execute the callback handler.

        try:
            result = await run_in_threadpool(
                callback_handler,
                external_reference=external_reference,
                client_reference=client_reference,
                status=status,
                payload=payload
            )

            if inspect.isawaitable(result):
                result = await result

            if not isinstance(result, dict) or not result.get("success"):
                raise RuntimeError(
                    "Callback processing was unsuccessful."
                )

            return {
                "received": True,
                "result": result
            }

        except ValueError as error:
            raise HTTPException(
                status_code=400,
                detail=str(error)
            ) from error

        except Exception as error:

            logger.exception(
                "TopUpNet callback processing failed."
            )

            raise HTTPException(
                status_code=500,
                detail="Callback processing failed. Retry is required."
            ) from error

    return router