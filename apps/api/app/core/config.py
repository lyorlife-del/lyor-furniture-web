from typing import Literal, Self

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LYOR_", hide_input_in_errors=True)

    environment: Literal["development", "test", "staging", "production"] = "development"
    demo_mode: bool = False
    database_url: SecretStr
    quote_secret: SecretStr = Field(min_length=32)
    serviceability_mode: Literal["disabled", "demo", "reference"] = "disabled"
    serviceability_company_id: str = Field(default="lyor-demo", min_length=1, max_length=80)
    delivery_checkout_enabled: bool = False
    odoo_webhook_secret: SecretStr | None = Field(default=None, min_length=32)
    odoo_api_key: SecretStr | None = None
    odoo_database: str = "lyor-life"
    rental_enquiry_email: str | None = Field(default=None, min_length=3)
    rental_enquiry_from: str | None = Field(default=None, min_length=3)
    rental_enquiry_resend_key: SecretStr | None = Field(default=None, min_length=1)
    staging_rental_enquiries_enabled: bool = False
    odoo_incremental_enabled: bool = False
    odoo_sync_audience: str | None = None
    odoo_sync_scheduler_email: str | None = None
    odoo_sync_task_email: str | None = None
    odoo_sync_queue: str | None = None
    staging_proxy_secret: SecretStr | None = Field(default=None, min_length=32)
    serviceability_admin_enabled: bool = False
    expansion_interest_enabled: bool = False
    expansion_interest_secret: SecretStr | None = Field(default=None, min_length=32)
    geocoding_provider: Literal["disabled", "mock", "google"] = "disabled"
    geocoding_live_enabled: bool = False
    google_geocoding_api_key: SecretStr | None = None
    geocoding_redis_url: SecretStr | None = None
    geocoding_daily_limit: int = Field(default=100, ge=1)
    geocoding_minute_limit: int = Field(default=5, ge=1)

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
        except (ArgumentError, ValueError):
            raise ValueError("use a PostgreSQL connection URL") from None
        if url.drivername not in {"postgresql", "postgresql+psycopg"} or not url.database:
            raise ValueError("use a PostgreSQL URL with an explicit database name")
        if "schema" in url.query:
            raise ValueError("remove the Prisma-only schema query parameter")
        return value

    @model_validator(mode="after")
    def require_local_demo(self) -> Self:
        if self.environment == "staging":
            from app.db.local import catalogue_database_url

            if (self.demo_mode or self.staging_proxy_secret is None or self.odoo_webhook_secret is None
                    or self.staging_proxy_secret == self.odoo_webhook_secret):
                raise ValueError("staging requires separate proxy and webhook credentials and disables demo identities")
            catalogue_database_url(self)
            if self.odoo_incremental_enabled and not (
                self.odoo_api_key and self.odoo_sync_audience and self.odoo_sync_queue
                and self.odoo_sync_scheduler_email and self.odoo_sync_task_email
                and self.odoo_sync_scheduler_email != self.odoo_sync_task_email
            ):
                raise ValueError("Odoo sync requires a queue, API audience and separate caller identities")
            return self
        if not self.demo_mode or self.environment not in {"development", "test"}:
            raise ValueError("the foundation permits local and test demo mode only")
        return self

    def psycopg_url(self) -> URL:
        return make_url(self.database_url.get_secret_value()).set(
            drivername="postgresql+psycopg",
        )


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        # ASGI startup logs should show field names and reasons without inputs.
        problems = error.errors(include_input=False, include_context=False, include_url=False)
        summary = "; ".join(
            f"{'.'.join(str(part) for part in item['loc']) or 'settings'}: {item['msg']}"
            for item in problems
        )
        raise RuntimeError(f"Invalid LYOR settings: {summary}") from None
