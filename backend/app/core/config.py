from decimal import Decimal
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "VeriLedger (قَيد)"
    api_prefix: str = "/api/v1"

    database_url: str = "postgresql+psycopg://veriledger:change_me_local_dev_password@localhost:5432/veriledger"
    jwt_secret_key: str = "change_me_jwt_secret_key_min_32_chars"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480
    n8n_service_key: str = "change_me_n8n_service_key_min_32_chars"
    n8n_allowed_resume_hosts: str = "n8n,localhost,127.0.0.1,host.docker.internal"
    n8n_resume_host_override: str = ""
    n8n_callback_timeout_sec: float = 5.0

    upload_dir: str = "./data/uploads"
    max_pdf_size_mb: int = 10
    max_pdf_pages: int = 10

    ollama_base_url: str = "http://localhost:11434"
    reader_a_model: str = "qwen3.5:4b"
    reader_b_engine: str = "tesseract"

    default_country: str = "EG"
    cap_egp: Decimal = Decimal("50000.00")
    cap_sar: Decimal = Decimal("4000.00")
    cap_aed: Decimal = Decimal("4000.00")
    price_tolerance_pct: Decimal = Decimal("2.0")
    math_tolerance: Decimal = Decimal("0.05")


@lru_cache
def get_settings() -> Settings:
    return Settings()
