from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    database_url: str = "sqlite:///./app.db"
    # Empty means no Redis: cache, rate limiting and the click queue are switched off.
    redis_url: str = ""

    link_ttl_hours: int = 24
    cache_ttl_seconds: int = 300
    base_url: str = ""  # public origin used in returned short links; empty = request origin
    cors_origins: str = "*"

    create_rate_per_minute: int = 10
    redirect_rate_per_minute: int = 300
    trust_proxy: bool = False

    run_worker: bool = False  # run the click worker as a thread inside the API process
    stream_name: str = "clicks"
    stream_group: str = "aggregators"


settings = Settings()
