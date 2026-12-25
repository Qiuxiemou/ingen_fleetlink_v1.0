from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = (
        "postgresql+psycopg://fleetlink:change_me@localhost:5432/fleetlink"
    )
    robot_dev_token: str = ""
    lab_probes: bool = False
    operator_tokens: dict[str, str] = {}
    fleet_store_enabled: bool = True
    link_predictor_enabled: bool = False
    batch_ingest: bool = True
    scheduler_prefilter: bool = True
    parallel_leases: bool = True
    heartbeat_read_ahead: bool = True
    cursor_secret: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )


settings = Settings()
