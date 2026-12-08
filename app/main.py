from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import router
from app.core.database import Base, engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Creating tables at startup, not at import, so importing the app (as the tests do) needs no database.
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title="Payment Retry System",
    description="Event-driven payment processing service with automated retry workflows",
    version="1.1.0",
    lifespan=lifespan,
)

app.include_router(router, prefix="/api/v1")


@app.get("/health")
def health_check():
    return {"status": "ok"}
