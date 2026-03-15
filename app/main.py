from fastapi import FastAPI
from app.api.routes import router
from app.core.database import engine, Base

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Payment Retry System",
    description="Event-driven payment processing service with automated retry workflows",
    version="1.0.0"
)

app.include_router(router, prefix="/api/v1")


@app.get("/health")
def health_check():
    return {"status": "ok"}
