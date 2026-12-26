"""Provider API keys and the broker login, kept only in Windows Credential Manager."""

from dataclasses import dataclass

import keyring
import keyring.errors


@dataclass(frozen=True)
class Field:
    id: str
    label: str
    secret: bool = True


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    purpose: str
    signup_url: str
    fields: tuple[Field, ...]
    enabled: bool = True
    broker: bool = False  # a login for MetaTrader 5 instead of a key


API_KEY = Field("api_key", "API key")

PROVIDERS = {
    p.id: p
    for p in (
        Provider(
            "fred",
            "FRED",
            "US macro data: CPI, PCE, claims, NFP, yields",
            "https://fredaccount.stlouisfed.org/apikeys",
            (API_KEY,),
        ),
        Provider(
            "marketaux",
            "Marketaux",
            "News with entity tags and sentiment",
            "https://www.marketaux.com/account/dashboard",
            (API_KEY,),
        ),
        Provider(
            "finnhub",
            "Finnhub",
            "Forex and general news",
            "https://finnhub.io/dashboard",
            (API_KEY,),
        ),
        Provider(
            "opencode_zen",
            "OpenCode Zen",
            "Sentiment of the news while Google AI Studio is not available",
            "https://opencode.ai/auth",
            (API_KEY,),
        ),
        Provider(
            "google_ai",
            "Google AI Studio",
            "Sentiment of the news and comments on it, by free Gemini models",
            "https://aistudio.google.com/apikey",
            (API_KEY,),
        ),
        Provider(
            "unsplash",
            "Unsplash",
            "Photos behind the start screen. Free: register an application, copy its Access Key",
            "https://unsplash.com/oauth/applications",
            (Field("api_key", "Access Key"),),
        ),
        Provider(
            "x",
            "X API",
            "Posts and threads. Planned for a later phase",
            "https://developer.x.com",
            (API_KEY,),
            enabled=False,
        ),
        Provider(
            "icmarkets",
            "IC Markets login",
            "Only used when its MetaTrader 5 is not logged in by itself",
            "https://secure.icmarkets.com",
            (
                Field("login", "Account number", secret=False),
                Field("password", "Investor password (read only)"),
                Field("server", "Server, as in the MetaTrader 5 title bar", secret=False),
            ),
            broker=True,
        ),
    )
}


def _service(provider: Provider, field: Field) -> str:
    # One Windows entry per value. Values that share a service name make keyring
    # rename existing entries on every save.
    return f"MacroTerminal:{provider.id}.{field.id}"


def read(provider: Provider) -> dict[str, str] | None:
    """All of a provider's fields, or None unless every one is stored."""
    values = {f.id: keyring.get_password(_service(provider, f), f.id) for f in provider.fields}
    return None if None in values.values() else values


def write(provider: Provider, values: dict[str, str]) -> None:
    for field in provider.fields:
        if field.id in values:
            keyring.set_password(_service(provider, field), field.id, values[field.id])


def delete(provider: Provider) -> None:
    for field in provider.fields:
        try:
            keyring.delete_password(_service(provider, field), field.id)
        except keyring.errors.PasswordDeleteError:
            pass  # was not stored
