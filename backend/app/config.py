from pydantic_settings import BaseSettings

# The only Anthropic API host a request may ever go to. Kept as a named
# constant (not just a field default) so main.py can refuse to start when the
# configured base URL differs. The Anthropic SDK would otherwise fall back to
# the ANTHROPIC_BASE_URL environment variable -- an ambient variable that has
# nothing to do with this application's own configuration -- and send the
# API key there.
DEFAULT_ANTHROPIC_BASE_URL = "https://api.anthropic.com"


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://vendocasa:vendocasa@localhost:5432/vendocasa"
    data_dir: str = "./data"
    google_geocoding_api_key: str = ""
    cors_origins: str = "http://localhost:5173"
    anthropic_api_key: str = ""

    # Sign-in with an emailed link (app/api/auth.py). PUBLIC_URL is the site's
    # origin, which the link opens. Without PUBLIC_URL, SMTP_HOST and
    # SMTP_SENDER nobody can ask for a link.
    public_url: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_security: str = "starttls"  # starttls, tls, or none (local mail catcher)
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_sender: str = ""
    # The owner is the account with this address: it may write transaction
    # records and read spending. Empty means no account is the owner.
    owner_email: str = ""

    sign_in_link_minutes: int = 60
    # A session ends after this many days without use, and after the second
    # number of days from sign-in in any case.
    session_idle_days: int = 30
    session_max_days: int = 180
    # Sign-in emails (app/services/accounts.py): in total, and per address.
    # Twenty an hour stay within the daily limit of a consumer mail account.
    sign_in_emails_per_hour: int = 20
    sign_in_emails_per_address_per_hour: int = 5
    sign_in_email_interval_seconds: int = 60
    # Per client address (app/services/rate_limit.py): link requests an hour,
    # and link verifications every five minutes.
    sign_in_requests_per_ip_per_hour: int = 5
    sign_in_attempts_per_ip: int = 30

    # The model is server-side configuration only -- nothing in a client
    # request can select or influence it.
    anthropic_model: str = "claude-sonnet-5-5"
    anthropic_base_url: str = DEFAULT_ANTHROPIC_BASE_URL

    # /docs and /openapi.json publish exactly which routes spend money on
    # the paid Anthropic model. Off unless explicitly enabled.
    enable_api_docs: bool = False

    # Rate limiting (backend/app/services/rate_limit.py). Identity = the
    # verified account AND the client IP, checked independently.
    rate_limit_per_minute: int = 5
    rate_limit_per_day: int = 50
    rate_limit_global_daily_model_calls: int = 2000

    # Bounded cost per chat request (backend/app/services/agent.py).
    agent_max_tool_rounds: int = 3
    # Bounded by the monthly spending caps; at the limit the UI offers a new conversation.
    agent_max_history_messages: int = 50
    agent_max_message_chars: int = 4000
    agent_max_tokens: int = 4096
    # Per provider call, in seconds; well below the 15-minute window after
    # which app/services/spending.py settles a reservation left open.
    agent_call_timeout_seconds: float = 120.0
    # Total bytes of PDF/image attachments a single chat request may carry,
    # summed across every message and document_id (backend/app/api/chat.py).
    # AGENT_MAX_MESSAGE_CHARS bounds text only; without this, a request can
    # still attach AGENT_MAX_HISTORY_MESSAGES x 4 files x 5 MB and re-bill
    # that near the model's context window on every tool-calling round.
    agent_max_attachment_bytes: int = 15 * 1024 * 1024  # 15 MB

    # Monthly spending caps in US dollars (app/services/spending.py): per
    # account and in total across all accounts, per calendar month in UTC.
    account_monthly_cap_usd: float = 1.0
    global_monthly_cap_usd: float = 100.0

    # Requests per minute per account on routes that cost no provider money.
    route_requests_per_minute: int = 60

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


settings = Settings()
