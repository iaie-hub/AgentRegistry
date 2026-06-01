"""FastAPI application factory for Agent Registry REST API Gateway."""

import os
import time

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from agent_registry.auth.exceptions import AuthError
from agent_registry.models.config import ApiConfig
from agent_registry.user.exceptions import UserError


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

    # Initialize auth repository placeholders (populated on startup)
    app.state.user_repo = None
    app.state.active_token_repo = None
    app.state.audit_repo = None
    app.state.api_key_repo = None
    app.state.auth_cache = None
    app.state.clawhub_agent_repo = None
    app.state.clawhub_skill_repo = None

    # ─── Lifecycle events: initialize and tear down repositories ───

    @app.on_event("startup")
    async def _startup_repositories() -> None:
        """Initialize SQLite repositories on application startup.

        Two databases are used:
        - registry.db (REGISTRY_DB_PATH): business data (users, api_keys)
        - registry_log.db (REGISTRY_LOG_DB_PATH): logs and ephemeral data
          (login_attempts, token_blocklist, audit_logs)
        """
        from agent_registry.audit.sqlite_repository import SqliteAuditLogRepository
        from agent_registry.auth.sqlite_active_token import SqliteActiveTokenRepository
        from agent_registry.user.sqlite_repository import SqliteUserRepository
        from agent_registry.auth.api_key_repository import SqliteApiKeyRepository
        from agent_registry.auth.cache import AuthCache

        registry_db = os.environ.get("REGISTRY_DB_PATH", "data/registry.db")
        log_db = os.environ.get("REGISTRY_LOG_DB_PATH", "data/registry_log.db")

        # Ensure the data directory exists
        for db_path in (registry_db, log_db):
            db_dir = os.path.dirname(db_path)
            if db_dir:
                os.makedirs(db_dir, exist_ok=True)

        # Business data: users
        user_repo = SqliteUserRepository(registry_db, log_db_path=log_db)
        await user_repo.initialize()
        app.state.user_repo = user_repo

        # Log data: active tokens
        active_token_repo = SqliteActiveTokenRepository(log_db)
        await active_token_repo.initialize()
        app.state.active_token_repo = active_token_repo

        # Initialize unified AuthCache
        auth_cache = AuthCache()
        # Share token memory structure to keep background sync and sliding window clean
        auth_cache._memory_tokens = active_token_repo._memory_tokens
        app.state.auth_cache = auth_cache

        # Business data: api_keys
        api_key_repo = SqliteApiKeyRepository(registry_db)
        await api_key_repo.initialize()
        app.state.api_key_repo = api_key_repo

        # Load active API keys from DB into cache
        active_keys = await api_key_repo.get_all_active_keys()
        for key in active_keys:
            await auth_cache.add_api_key(key["key_value"], key["user_id"])

        import asyncio
        app.state.token_sync_task = asyncio.create_task(active_token_repo.run_periodic_tasks())

        # Log data: audit logs
        audit_repo = SqliteAuditLogRepository(log_db)
        await audit_repo.initialize()
        app.state.audit_repo = audit_repo

        # Business data: clawhub agents
        from agent_registry.core.clawhub_agent_repository import SqliteClawhubAgentRepository
        clawhub_agent_repo = SqliteClawhubAgentRepository(registry_db)
        await clawhub_agent_repo.initialize()
        app.state.clawhub_agent_repo = clawhub_agent_repo

        # Business data: clawhub skills
        from agent_registry.core.clawhub_skill_repository import SqliteClawhubSkillRepository
        clawhub_skill_repo = SqliteClawhubSkillRepository(registry_db)
        await clawhub_skill_repo.initialize()
        app.state.clawhub_skill_repo = clawhub_skill_repo

        api_logger = structlog.get_logger("registry.api")
        
        user_count = await user_repo.count()
        api_logger.info("startup_user_count", user_count=user_count)
        
        api_logger.info(
            "repositories_initialized",
            registry_db=registry_db,
            log_db=log_db,
        )

    @app.on_event("shutdown")
    async def _shutdown_repositories() -> None:
        """Close database connections and cleanup tasks on shutdown."""
        if getattr(app.state, "token_sync_task", None):
            app.state.token_sync_task.cancel()
            
        if getattr(app.state, "active_token_repo", None):
            await app.state.active_token_repo.sync_to_db()

        if getattr(app.state, "user_repo", None):
            await app.state.user_repo.close()

    # ─── API Request Logging Middleware ───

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

    # ─── Exception handlers ───

    @app.exception_handler(AuthError)
    async def auth_error_handler(request: Request, exc: AuthError):
        """Map authentication domain exceptions to unified JSON error responses."""
        return JSONResponse(
            status_code=exc.http_status,
            content={
                "success": False,
                "error": exc.message,
                "code": exc.error_code,
            },
        )

    @app.exception_handler(UserError)
    async def user_error_handler(request: Request, exc: UserError):
        """Map user domain exceptions to unified JSON error responses."""
        return JSONResponse(
            status_code=exc.http_status,
            content={
                "success": False,
                "error": exc.message,
                "code": exc.error_code,
            },
        )

    @app.exception_handler(ValidationError)
    async def validation_error_handler(request: Request, exc: ValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "success": False,
                "error": str(exc),
                "code": "VALIDATION_ERROR",
            },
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

    # ─── Include routes ───

    from agent_registry.api.routes import router
    from agent_registry.api.auth_routes import router as auth_router
    from agent_registry.api.user_routes import router as user_router
    from agent_registry.api.api_key_routes import router as api_key_router
    from agent_registry.api.clawhub_agent_routes import router as clawhub_agent_router
    from agent_registry.api.clawhub_skill_routes import router as clawhub_skill_router

    app.include_router(router, prefix=config.prefix)
    app.include_router(auth_router)
    app.include_router(user_router)
    app.include_router(api_key_router)
    app.include_router(clawhub_agent_router)
    app.include_router(clawhub_skill_router)

    # ─── Serve Vue frontend static files if ui/dist exists ───

    from fastapi.staticfiles import StaticFiles
    from starlette.exceptions import HTTPException as StarletteHTTPException

    ui_dist_path = os.path.abspath("ui/dist")
    if os.path.exists(ui_dist_path):
        class SPAStaticFiles(StaticFiles):
            async def get_response(self, path: str, scope):
                try:
                    response = await super().get_response(path, scope)
                    # Prevent caching for index.html to ensure the browser always gets the latest asset hashes.
                    if path == "" or path == "index.html" or path.endswith(".html"):
                        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
                        response.headers["Pragma"] = "no-cache"
                        response.headers["Expires"] = "0"
                    return response
                except StarletteHTTPException as ex:
                    if ex.status_code == 404:
                        index_file = os.path.join(ui_dist_path, "index.html")
                        if os.path.exists(index_file):
                            from fastapi.responses import FileResponse
                            return FileResponse(
                                index_file,
                                headers={
                                    "Cache-Control": "no-cache, no-store, must-revalidate",
                                    "Pragma": "no-cache",
                                    "Expires": "0",
                                }
                            )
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
