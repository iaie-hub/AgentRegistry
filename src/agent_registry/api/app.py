"""FastAPI application factory for Agent Registry REST API Gateway."""

import logging
import time

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from agent_registry.models.config import ApiConfig


def create_app(config: ApiConfig, **kwargs) -> FastAPI:
    """Create and configure the FastAPI application.

    Args:
        config: API configuration with prefix, CORS origins, etc.
        **kwargs: Additional dependencies to inject (mq, storage, etc.)

    Returns:
        Configured FastAPI application instance.
    """
    app = FastAPI(
        title="Agent Registry API",
        description="REST API Gateway for Agent Registry",
        version="0.1.0",
    )

    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Store dependencies in app state for routes to access
    app.state.mq = kwargs.get("mq")
    app.state.storage = kwargs.get("storage")
    app.state.topics = kwargs.get("topics")
    app.state.collaboration = kwargs.get("collaboration")

    # API Request Logging Middleware
    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        api_logger = structlog.get_logger("registry.api")
        start_time = time.time()
        
        api_logger.info("api_request", method=request.method, path=request.url.path)
        
        response = await call_next(request)
        
        process_time = round((time.time() - start_time) * 1000, 2)
        api_logger.info(
            "api_response",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            duration_ms=process_time
        )
        return response

    # Exception handlers
    @app.exception_handler(ValidationError)
    async def validation_error_handler(request: Request, exc: ValidationError):
        return JSONResponse(
            status_code=400,
            content={"success": False, "error": str(exc), "code": "INVALID_PAYLOAD"},
        )

    @app.exception_handler(Exception)
    async def generic_error_handler(request: Request, exc: Exception):
        return JSONResponse(
            status_code=500,
            content={
                "success": False,
                "error": "Internal server error",
                "code": "INTERNAL_ERROR",
            },
        )

    # Include routes
    from agent_registry.api.routes import router

    app.include_router(router, prefix=config.prefix)

    # Serve Vue frontend static files if ui/dist exists (Single-process Deployment)
    import os
    from fastapi.staticfiles import StaticFiles
    from fastapi.responses import FileResponse
    from starlette.exceptions import HTTPException as StarletteHTTPException

    ui_dist_path = os.path.abspath("ui/dist")
    if os.path.exists(ui_dist_path):
        class SPAStaticFiles(StaticFiles):
            async def get_response(self, path: str, scope):
                try:
                    return await super().get_response(path, scope)
                except StarletteHTTPException as ex:
                    if ex.status_code == 404:
                        index_file = os.path.join(ui_dist_path, "index.html")
                        if os.path.exists(index_file):
                            return FileResponse(index_file)
                    raise ex

        app.mount("/", SPAStaticFiles(directory=ui_dist_path, html=True), name="ui")
    else:
        api_logger = structlog.get_logger("registry.api")
        api_logger.warning(
            "frontend_ui_dist_not_found",
            path=ui_dist_path,
            msg="Frontend static files directory not found. Please run 'cd ui && pnpm build' to build the frontend."
        )

    return app
