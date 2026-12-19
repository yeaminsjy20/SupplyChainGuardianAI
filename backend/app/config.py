from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DEV_JWT_SECRET = "guardian-dev-secret-change-in-production-2026"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "SupplyChain Guardian AI"
    api_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./guardian.db"
    jwt_secret: str = DEFAULT_DEV_JWT_SECRET
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 15
    demo_jwt_expire_minutes: int = 120
    demo_mode: bool = True
    demo_factory_id: str = "fac-gazipur-knit-001"
    k_anonymity_min: int = 5
    max_upload_bytes: int = 10 * 1024 * 1024  # 10 MB
    allowed_origins: str = "http://localhost:5173,http://localhost:3000,https://supplychainguardian.vercel.app"
    gemini_api_key: str = ""

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def effective_jwt_expire_minutes(self) -> int:
        return self.demo_jwt_expire_minutes if self.demo_mode else self.jwt_expire_minutes

    def validate_production_security(self) -> None:
        """Refuse to boot in non-demo production mode with the default or empty JWT secret."""
        if not self.demo_mode and (not self.jwt_secret or self.jwt_secret == DEFAULT_DEV_JWT_SECRET):
            raise RuntimeError(
                "Refusing to start with DEMO_MODE=false and default/empty JWT_SECRET. "
                "Set a strong JWT_SECRET environment variable."
            )


settings = Settings()
