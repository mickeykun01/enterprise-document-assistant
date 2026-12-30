from collections.abc import Callable

from fastapi import Request
from fastapi.routing import APIRoute
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from enterprise_document_assistant.api.dependencies import (
    bearer_scheme,
    get_current_principal,
)


class AuthenticatedAPIRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Response]:
        route_handler = super().get_route_handler()

        async def authenticated_handler(request: Request) -> Response:
            credentials = await bearer_scheme(request)
            principal = await run_in_threadpool(
                get_current_principal,
                request,
                credentials,
            )
            request.state.authenticated_principal = principal
            return await route_handler(request)

        return authenticated_handler
