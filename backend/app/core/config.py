"""Gyan Sathi application configuration (env-driven)."""
from functools import lru_cache
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # App
    app_name: str = "Gyan Sathi"
    environment: str = "development"
    log_level: str = "INFO"

    # Database (Supabase Postgres + pgvector)
    database_url: str = ""
    database_schema: str = "public"

    # Supabase
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_secret: str = ""
    admin_emails: str = "admin@gyansathi.in"

    # Redis
    redis_url: str = ""

    # AI provider
    ai_provider: str = "nvidia"  # nvidia | groq
    nvidia_api_key: str = ""
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    ai_model: str = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"
    ai_model_advanced: str = "nvidia/nemotron-3-ultra-550b-a55b"
    # Tried in order when the configured model is refused (rejected request
    # body, 404 "not found for account", empty stream). A model id can stop
    # being served, so the tutor degrades to the next one instead of failing.
    ai_model_fallbacks: str = (
        "nvidia/nemotron-3-ultra-550b-a55b,nvidia/nemotron-3.5-super-vl-120b-a12b"
    )
    # Groq model ids are provider-specific; its endpoint rejects an NVIDIA id
    # outright (HTTP 404 model_not_found), so it needs its own defaults.
    groq_model: str = "llama-3.3-70b-versatile"
    groq_model_advanced: str = "llama-3.3-70b-versatile"
    # nvidia/nemotron-3-embed-1b reached end of life (HTTP 410 Gone) and
    # retrieval fell back to keyword search; 3.5-embed-1b is its 2048-dim
    # successor, which is the dimension the stored vectors use.
    ai_embedding_model: str = "nvidia/nemotron-3.5-embed-1b"
    ai_embedding_fallbacks: str = "nvidia/nemotron-3.5-embed-1b"
    ai_embedding_dim: int = 2048
    ai_request_timeout: int = 120

    # Security
    jwt_secret: str = "dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 30
    cors_origins: str = "http://localhost:5173"

    # Uploads
    upload_dir: str = "./uploads"
    upload_max_size: int = 10 * 1024 * 1024
    allowed_upload_types: str = "pdf,png,jpg,jpeg,txt,md,docx"

    # Plans
    free_upload_limit: int = 10
    premium_upload_limit: int = 500
    premium_price_inr: int = 10
    premium_duration_days: int = 365

    # Streak reward — free Premium after N credited quiz days.
    # OFF until the owner approves the launch rules. While false, no day is
    # credited and no reward is granted, so the feature cannot start early.
    streak_reward_enabled: bool = False
    streak_required_days: int = 30
    streak_min_questions: int = 10
    streak_reward_days: int = 30        # exactly 30 days, approved rule
    streak_timezone: str = "Asia/Kolkata"
    streak_restart_after_reward: bool = True

    # Payments — UPI QR manual flow (phone number readable from the QR itself)
    upi_qr_payment_enabled: bool = True
    upi_payee_name: str = "Gyan Sathi"
    upi_payment_window_min: int = 2  # minutes a QR order stays payable

    # Razorpay (optional alternative gateway; unused in UPI QR mode)
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    payment_mode: str = "upi_qr"  # upi_qr | sandbox | live

    # Direct email OTP (optional — enables auth without Supabase).
    # Two delivery paths: Brevo HTTPS API (BREVO_API_KEY, preferred on serverless —
    # no IP restrictions, no SMTP ports) or classic SMTP (Brevo/Gmail/any provider).
    brevo_api_key: str = ""
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    smtp_from_name: str = "Gyan Sathi"
    otp_expire_minutes: int = 5
    otp_max_attempts: int = 5

    # Cache
    ai_cache_ttl: int = 60 * 60 * 24 * 7  # 7 days for reusable educational answers
    rate_limit_chat_per_min: int = 20
    rate_limit_auth_per_min: int = 10

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"

    @property
    def ai_model_fallback_list(self) -> list[str]:
        return [m.strip() for m in self.ai_model_fallbacks.split(",") if m.strip()]

    @property
    def ai_embedding_fallback_list(self) -> list[str]:
        return [m.strip() for m in self.ai_embedding_fallbacks.split(",") if m.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def admin_email_list(self) -> list[str]:
        return [e.strip().lower() for e in self.admin_emails.split(",") if e.strip()]

    @property
    def allowed_types_list(self) -> list[str]:
        return [t.strip().lower() for t in self.allowed_upload_types.split(",") if t.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
