from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql://user:password@db:5432/payments"
    REDIS_URL: str = "redis://redis:6379/0"

    # Retry schedule in seconds
    RETRY_DELAYS: list[int] = [600, 3600, 86400]  # 10 min, 1 hr, 24 hr
    MAX_RETRIES: int = 3

    class Config:
        env_file = ".env"


settings = Settings()
