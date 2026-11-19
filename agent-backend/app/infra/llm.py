import os
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

SUPPORTED_PROVIDERS = {"gemini", "openrouter", "openai"}
DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


def _provider_for(role: str) -> str:
    role_env = f"{role.upper()}_PROVIDER"
    raw = os.getenv(role_env) or os.getenv("LLM_PROVIDER") or "gemini"
    provider = raw.strip().lower()
    if provider not in SUPPORTED_PROVIDERS:
        raise ValueError(
            f"Unsupported provider '{provider}' (from {role_env}/LLM_PROVIDER). "
            f"Supported providers: {sorted(SUPPORTED_PROVIDERS)}."
        )
    return provider


def _model_id_for(role: str) -> str:
    env_var = f"{role.upper()}_MODEL_ID"
    model_id = (os.getenv(env_var) or "").strip()
    if not model_id:
        raise ValueError(f"Missing required env var: {env_var}")
    return model_id


def _api_key_for(provider: str) -> str:
    if provider == "gemini":
        candidates = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "LLM_API_KEY")
    elif provider == "openrouter":
        candidates = ("OPENROUTER_API_KEY", "LLM_API_KEY")
    else:
        candidates = ("OPENAI_API_KEY", "LLM_API_KEY")

    for env_var in candidates:
        val = (os.getenv(env_var) or "").strip()
        if val:
            return val

    raise ValueError(
        f"Missing API key for provider '{provider}'. Set one of: {', '.join(candidates)}."
    )


def _base_url_for(provider: str) -> Optional[str]:
    explicit = (os.getenv("LLM_BASE_URL") or "").strip()
    if explicit:
        return explicit
    if provider == "openrouter":
        return DEFAULT_OPENROUTER_BASE_URL
    return None


def _build_model(role: str, temperature: float):
    provider = _provider_for(role)
    model_id = _model_id_for(role)
    api_key = _api_key_for(provider)

    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=model_id,
            google_api_key=api_key,
            temperature=temperature,
            max_retries=3,
        )

    from langchain_openai import ChatOpenAI

    kwargs = {
        "model": model_id,
        "api_key": api_key,
        "temperature": temperature,
        "max_retries": 3,
    }
    base_url = _base_url_for(provider)
    if base_url:
        kwargs["base_url"] = base_url
    if provider == "openrouter":
        kwargs["default_headers"] = {"X-Title": "KubeCheck"}

    return ChatOpenAI(**kwargs)


def check_llm_ready() -> None:
    """Validate LLM provider, model IDs, and API keys for both roles."""
    for role in ("diagnostics", "remediation"):
        provider = _provider_for(role)
        _model_id_for(role)
        _api_key_for(provider)


def get_diagnostics_model():
    return _build_model("diagnostics", temperature=0.0)


def get_remediation_model():
    return _build_model("remediation", temperature=0.2)
