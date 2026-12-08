from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    DATABASE_URL: str = "postgresql+psycopg://user:password@db:5432/payments"
    REDIS_URL: str = "redis://redis:6379/0"

    # Wait before each retry, in seconds: 10 min, 1 hr, 24 hr. One retry per entry,
    # so a payment gets len(RETRY_DELAYS) + 1 attempts before it is dead-lettered.
    RETRY_DELAYS: list[int] = [600, 3600, 86400]

    # Which gateway processes payments (see app/gateways).
    GATEWAY: str = "simulated"
    # Share of simulated attempts that succeed, from 0 to 1.
    SIMULATED_SUCCESS_RATE: float = 0.6


settings = Settings()
