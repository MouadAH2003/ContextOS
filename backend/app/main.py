from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.routes import chunks, documents, health, projects, retrieval, sources, validation
from .core.config import get_settings
from .core.database import Base, engine
from .services.embeddings import get_embedding_provider

settings = get_settings()

app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    description="ContextOS backend foundation",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup_event() -> None:
    # Load the embedding model now, so a wrong setting stops the server at once.
    get_embedding_provider()
    try:
        Base.metadata.create_all(bind=engine)
    except Exception:  # pragma: no cover - allow local boot without a DB during early setup
        pass


app.include_router(health.router, prefix=settings.API_V1_PREFIX)
app.include_router(projects.router, prefix=settings.API_V1_PREFIX)
app.include_router(sources.router, prefix=settings.API_V1_PREFIX)
app.include_router(documents.router, prefix=settings.API_V1_PREFIX)
app.include_router(chunks.router, prefix=settings.API_V1_PREFIX)
app.include_router(retrieval.router, prefix=settings.API_V1_PREFIX)
app.include_router(validation.router, prefix=settings.API_V1_PREFIX)


@app.get("/")
def read_root() -> dict[str, str]:
    return {"app": settings.APP_NAME, "status": "ok"}
