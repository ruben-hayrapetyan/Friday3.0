"""The AI Friday reads with (DESIGN §22.5), chosen in Settings → Integrations → AI (`llm.provider`):

- None: no AI is asked anything, whatever is installed or saved here (24 Dec, the user's answer). `client` is the one
  place an AI is reached from, so with None it doesn't even look for a command, a key or Ollama.
- Claude: the `claude` command first, signed in as you, the way personal's Mac app used it, so no key is needed while
  the server runs on your Mac: PDFs and images too, handed to it as files it may only read (`CliClient`); the Anthropic
  API when a key is set and the command fails, and wherever it isn't installed.
- OpenAI: the `codex` command when it's installed, signed in with ChatGPT (`CodexClient`); else its API key (28 Oct:
  "check whether friday only works with claude or whether it is compatible with OpenAI, or any other agent").
- Gemini: Google's command when it's installed, signed in with your Google account: Antigravity's `agy`, where
  Google moved a Google account's own use in 2026, or the older `gemini` command (`GeminiCliClient`); else its key.
  A mail is never handed to `agy` (`on_show`): only the key behind it reads one.

29 Oct: "friday should use the cli whenever it can to not use the API... pasting in the api key seems pointless for
some things". A provider with a command uses it first, its key only behind it (`Routed`). Grok, Meta's Muse, another
service and a model on this Mac have no command of their own: a key or an address, as before.
- Any other service that speaks OpenAI's chat API at an address of its own (`llm.base_url`): OpenRouter, Ollama, LM
  Studio, Groq, Gemini's OpenAI endpoint…; a key only if it asks for one.

Every caller asks the same way, Anthropic's messages API (a system prompt, text, PDFs and images, an answer held to a
JSON schema), and gets the same back; `OpenAIClient` speaks it to the others.

A key comes from its section of `secrets.toml` beside `friday.toml` (`[anthropic]`, `[openai]` or `[compatible]`
`api_key`), else its variable (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `FRIDAY_AI_KEY`); it is never stored in settings,
exported or logged. The file wins: it is the one written for Friday, while the variable may be left over in a shell
for something else."""

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx

from friday.api.nearby import on_this_computer
from friday.core import linux_app
from friday.core.integrations import KNOWN_DEFAULTS, PROVIDERS
from friday.core.paths import secrets_path
from friday.ingest import local_models

# Where a command line tool installs itself, for a server started without your shell's PATH (the Mac app's).
FOLDERS = (Path.home() / ".local/bin", Path("/opt/homebrew/bin"), Path("/usr/local/bin"))
CANDIDATES = tuple(folder / "claude" for folder in FOLDERS)
TIMEOUT_S = 180
# What's yours in the instructions, at their end: your areas, then your notes (ingest/extract.py)
AREAS = "The person's areas and courses:"
TOLD = "The person has told Friday these things about how they work."
OPENAI_URL = PROVIDERS["openai"].address
# Each provider's section of secrets.toml and its variable (core/integrations.PROVIDERS).
SECRETS = {p: (info.section, info.variable) for p, info in PROVIDERS.items()}
# What the app calls the AI it asks ("Ask Claude", "Ask GPT", "Ask Gemini", "Ask AI").
NAMES = {p: info.name for p, info in PROVIDERS.items()}


def provider_of(settings: Any) -> str:
    """The provider the AI's settings choose; "none" where nothing says one."""
    return getattr(settings, "provider", "none")


def spoken(settings: Any = None) -> str:
    """The AI you chose as said in a sentence: "Gemini", or "the AI" for one Friday has no name for (3 Nov: "for
    non-claude systems, does it still say ask claude?"). The web app's lib/aiName.ts says it the same way."""
    name = NAMES.get(provider_of(settings), "AI")
    return "the AI" if name == "AI" else name


def api_key(provider: str = "claude") -> str | None:
    return key_source(provider)[0]


def key_source(provider: str = "claude") -> tuple[str | None, str]:
    """The provider's key and where it came from, for saying which one a refusal was about."""
    if provider == "none":
        return None, ""  # a key kept from the AI before is left where it is, unread
    section, variable = SECRETS[provider]
    path = secrets_path()
    found = tomllib.loads(path.read_text()).get(section, {}).get("api_key") if path.exists() else None
    if found:
        return str(found).strip(), "secrets.toml"
    return (os.environ.get(variable) or None) if variable else None, variable or "secrets.toml"


def cli_path() -> Path | None:
    """The `claude` command, if it is installed, or the one `FRIDAY_CLAUDE` names (`named_cli`)."""
    chosen = os.environ.get("FRIDAY_CLAUDE")
    if chosen is not None:
        return named_cli(chosen)
    for path in CANDIDATES:
        if path.exists() and os.access(path, os.X_OK):
            return path
    found = shutil.which("claude")
    return Path(found) if found else None


def command(names: tuple[str, ...], variable: str) -> Path | None:
    """The first of a provider's commands installed here, or the one `variable` names ("none": as if none were)."""
    chosen = os.environ.get(variable)
    if chosen is not None:
        return named_cli(chosen)
    for name in names:
        for path in (folder / name for folder in FOLDERS):
            if path.exists() and os.access(path, os.X_OK):
                return path
        found = shutil.which(name)
        if found:
            return Path(found)
    return None


def codex_path() -> Path | None:
    """OpenAI's `codex` command, or the one `FRIDAY_CODEX` names."""
    return command(("codex",), "FRIDAY_CODEX")


def gemini_path() -> Path | None:
    """Google's command: Antigravity's `agy` first, else `gemini`; or the one `FRIDAY_GEMINI` names."""
    return command(("agy", "gemini"), "FRIDAY_GEMINI")


def command_for(provider: str) -> Path | None:
    """The command a provider is asked through when it's installed; None for one without a command."""
    if provider == "claude":
        return cli_path()
    if provider == "openai":
        return codex_path()
    if provider == "gemini":
        return gemini_path()
    return None


def named_cli(chosen: str) -> Path | None:
    """`FRIDAY_CLAUDE`: another `claude` command, or "none" for a Friday that acts as if there were none (a fresh
    user without Claude, scripts/fresh_user.sh --no-claude)."""
    named = Path(chosen).expanduser()
    return named if chosen not in ("", "none") and named.exists() and os.access(named, os.X_OK) else None


def client(settings: Any = None, mail: bool = False) -> Any | None:
    """The AI `settings` (`llm`) choose; None when you chose none, or it can't be asked yet (`missing` says why).
    Claude, OpenAI and Gemini: their command when installed (the API behind it when there's a key), else the API. The
    others speak OpenAI's chat API: Grok, Muse, a service at an address you give, or an open model Ollama runs on this
    Mac. For a `mail`, never Google's `agy` (24 Dec, the user's answer: "don't offer it for mail"; `on_show` says why):
    only the key behind it."""
    provider = provider_of(settings)
    if provider == "none":
        return None
    if provider == "local":
        model = getattr(settings, "model", "")
        installed = local_models.Ollama().models() if model else None
        if not model or installed is None or local_models.full(model) not in installed:
            return None
        return OpenAIClient(local_models.chat_url(), None, "compatible", timeout=local_models.LOCAL_TIMEOUT_S)
    if provider != "claude":
        info, key = PROVIDERS[provider], api_key(provider)
        address = address_of(settings)
        api = None
        if not (info.needs_key and not key) and address and getattr(settings, "model", ""):
            api = OpenAIClient(address, key, "openai" if provider == "openai" else "compatible")
        path = command_for(provider)
        if path is None or by_key(settings) or (mail and on_show(settings)):
            return api
        return Routed(CodexClient(path) if provider == "openai" else GeminiCliClient(path), api)
    key = api_key()
    api = anthropic.Anthropic(api_key=key) if key else None
    path = cli_path()
    if path is None or by_key(settings):
        return api
    return Routed(CliClient(path), api)


def by_key(settings: Any) -> bool:
    """You chose to ask through the API key, not the command (C95): then only the key is used, as you chose."""
    return getattr(settings, "via", "command") == "key"


def is_agy(path: Path) -> bool:
    """Whether a command of Google's is `agy`, which takes what it's asked on its command line; `gemini` has a stdin."""
    return path.name.startswith("agy")


def on_show(settings: Any) -> bool:
    """Whether what the AI is asked can be seen on this computer: any program here can list `agy`'s command line,
    whoever's account it runs in; every other command has it on its stdin."""
    path = None if by_key(settings) else command_for(provider_of(settings))
    return path is not None and is_agy(path)


def no_mail(settings: Any) -> str | None:
    """Why the AI you chose reads everything but mail, in words to act on; None when it isn't so."""
    if not on_show(settings) or client(settings, mail=True) is not None:
        return None
    return (
        "Google's agy command isn't given your mail, because other programs on this computer could see its text: "
        "ask Gemini through “An API key”, or choose another AI, in Settings → Integrations → AI"
    )


def address_of(settings: Any) -> str | None:
    """Where a provider's chat API is: the address you gave, else its own."""
    provider = provider_of(settings)
    return getattr(settings, "base_url", None) or PROVIDERS[provider].address


def missing(settings: Any = None, mail: bool = False) -> str:
    """Why there's no AI to ask, in words to act on; for a `mail`, without `agy`, which isn't given one."""
    provider = provider_of(settings)
    where = "in Settings → Integrations → AI"
    if provider == "none":
        return f"No AI is chosen: choose one {where}"
    if provider == "local":
        model = getattr(settings, "model", "")
        if not model:
            return linux_app.computer_words(f"Choose an open model to run on this Mac {where}")
        if local_models.Ollama().models() is None:
            return linux_app.computer_words(
                "Ollama isn't running: open it (or install it from ollama.com) to use the model on this Mac"
            )
        job = local_models.DOWNLOADS.now()
        if job is not None and job.status == "downloading" and job.name == local_models.full(model):
            share = f" ({round(100 * job.completed / job.total)}%)" if job.total else ""
            return f"{model} is still downloading{share}"
        return linux_app.computer_words(f"{model} isn't on this Mac yet: download it {where}")
    if provider == "compatible":
        if not getattr(settings, "base_url", None):
            return f"No address for the AI service: add it {where}"
        return f"Name the model the service runs {where}"
    if by_key(settings) and provider in ("claude", "openai", "gemini") and not api_key(provider):
        name = {"openai": "OpenAI", "claude": "Anthropic"}.get(provider, PROVIDERS[provider].name)
        return f"No {name} API key: add one {where}"  # you chose the key; the command is a click away there
    if provider != "claude":
        name = {"openai": "OpenAI"}.get(provider, PROVIDERS[provider].name)
        tool = {"openai": ", or install the codex command and sign in with ChatGPT",
                "gemini": ", or install Google's agy command and sign in"}.get(provider, "")  # fmt: skip
        if not api_key(provider):
            return f"No {name} API key: add one {where}{'' if mail and provider == 'gemini' else tool}"
        return f"Choose a {name} model {where}"
    return (
        "No AI: install Claude Code (the claude command), add an Anthropic API key, or choose another AI in"
        " Settings → Integrations → AI"
    )


def describe(settings: Any = None) -> dict[str, Any]:
    """What the app shows of the AI: which, what it's called, and whether it can be asked."""
    provider = provider_of(settings)
    has_key = (api_key() if provider == "claude" else api_key(provider)) is not None
    path = command_for(provider)
    asked = None if by_key(settings) else path  # the command as you'll be asked through it; installed is `command`
    ready = asked is not None or (has_key if provider == "claude" else client(settings) is not None)
    return {"provider": provider, "name": NAMES[provider], "key": has_key, "cli": path is not None,
            "command": path.name if path else None, "via": "key" if by_key(settings) else "command", "ready": ready,
            "base_url": getattr(settings, "base_url", None), "note": PROVIDERS[provider].note or None,
            "why": None if ready else missing(settings), "mail": no_mail(settings)}  # fmt: skip


def models_of(settings: Any, transport: Any = None) -> list[str]:
    """The models the provider offers, for choosing one: the service's list (its /models), or what Ollama has here.
    Raises what the service said when it won't list them (a bad key)."""
    provider = provider_of(settings)
    if provider == "local":
        ollama = local_models.Ollama() if transport is None else local_models.Ollama(transport=transport)
        return sorted(ollama.models() or {})
    if provider in ("none", "claude"):
        return list(PROVIDERS[provider].models or ())
    address = address_of(settings)
    if not address:
        return []
    key = api_key(provider)
    headers = {"authorization": f"Bearer {key}"} if key else {}
    try:
        http = httpx.Client(timeout=20, transport=transport, trust_env=not on_this_computer(address))
        answer = http.get(address.rstrip("/") + "/models", headers=headers)
    except httpx.HTTPError as error:
        raise APIConnectionError(f"Couldn't reach {address}: {error}") from error
    if answer.status_code >= 400:
        raise AIError(answer.status_code, error_text(answer))
    try:
        found = answer.json().get("data", [])
    except (ValueError, AttributeError):
        found = []
    return sorted({str(m.get("id", "")).removeprefix("models/") for m in found if isinstance(m, dict) and m.get("id")})


class AISaid(RuntimeError):
    """What a service or its command said when it couldn't answer, or why it can't be asked: words for you, said as they
    are (core/plain.py). 23 Dec, the audit: "Claude usage limit reached. Your limit will reset at 3pm" was a bare
    RuntimeError, and Ask Claude said only that something went wrong inside Friday."""


class AIError(AISaid):
    """A service's refusal, with its HTTP status (a bad key is 401, a model it doesn't have 404, too many asks 429)."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


class CommandFailed(AISaid):
    """A provider's command gave no answer: signed out, its limit reached, offline, too slow, or gone. Like a service
    that's down, what waits to be read waits for it (commands/fetching.py provider_down)."""


class CantBeHanded(AISaid):
    """Something this AI can't be given (a scan, a photo): that input's own trouble, in words to act
    on."""


class APIConnectionError(AISaid):
    """The service couldn't be reached (named as Anthropic's are, so an outage reads the same: `provider_down`)."""


class APITimeoutError(APIConnectionError):
    """The service took too long to answer."""


class OpenAIClient:
    """OpenAI's chat API, or another service's that speaks it, standing in for `anthropic.Anthropic().messages`: the
    system prompt first, text, images as data URLs and PDFs as files (OpenAI) or their text (others, which mostly
    can't take files), and the answer held to the JSON schema asked for. A service that can't hold an answer to a
    schema is asked for JSON in words instead, and the JSON is taken out of what it says."""

    def __init__(self, base_url: str, key: str | None, flavor: str, transport: Any = None,
                 timeout: float = TIMEOUT_S):  # fmt: skip
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.key, self.flavor = key, flavor
        self.http = httpx.Client(timeout=timeout, transport=transport, trust_env=not on_this_computer(base_url))
        self.messages = self

    def create(self, *, model: str, system: str, messages: list[dict[str, Any]], output_config: dict | None = None,
               max_tokens: int = 4096, **_: Any) -> Any:  # fmt: skip
        schema = (output_config or {}).get("format", {}).get("schema")
        chat = [{"role": m.get("role", "user"), "content": self.parts(m.get("content"))} for m in messages]
        limit = "max_completion_tokens" if self.flavor == "openai" else "max_tokens"
        asks: list[tuple[str, dict[str, Any] | None]] = [(system, None)]
        if schema is not None:
            said = f"{system}\n\nAnswer with one JSON object only, matching this JSON Schema:\n{json.dumps(schema)}"
            asks = [(system, {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}),
                    (said, {"type": "json_object"}), (said, None)]  # fmt: skip
        for n, (prompt, form) in enumerate(asks):
            first = [{"role": "system", "content": prompt}] if prompt else []
            body: dict[str, Any] = {"model": model, limit: max_tokens, "messages": first + chat}
            if form is not None:
                body["response_format"] = form
            try:
                answer = self.post(body)
                break
            except AIError as error:
                if n == len(asks) - 1 or error.status_code not in (400, 422) or not about_format(str(error)):
                    raise
        return reply_of(answer, schema is not None)

    def parts(self, content: Any) -> Any:
        """A message's content as the chat API takes it: one string when it's only text."""
        if isinstance(content, str):
            return content
        out: list[dict[str, Any]] = []
        for block in content or []:
            kind = block.get("type") if isinstance(block, dict) else None
            source = block.get("source", {}) if isinstance(block, dict) else {}
            if kind == "text":
                out.append({"type": "text", "text": block.get("text", "")})
            elif kind == "image":
                url = f"data:{source.get('media_type', 'image/png')};base64,{source.get('data', '')}"
                out.append({"type": "image_url", "image_url": {"url": url}})
            elif kind == "document" and self.flavor == "openai":
                data = f"data:{source.get('media_type', 'application/pdf')};base64,{source.get('data', '')}"
                out.append({"type": "file", "file": {"filename": "document.pdf", "file_data": data}})
            elif kind == "document":
                text = pdf_text(base64.b64decode(source.get("data", "")))
                if not text:
                    scan = "This AI service can't be handed a PDF, and this one has no text to read out"
                    raise CantBeHanded(scan)
                out.append({"type": "text", "text": f"The attached PDF, as text:\n\n{text}"})
        if all(p["type"] == "text" for p in out):
            return "\n\n".join(p["text"] for p in out)
        return out

    def post(self, body: dict[str, Any]) -> dict[str, Any]:
        headers = {"content-type": "application/json"}
        if self.key:
            headers["authorization"] = f"Bearer {self.key}"
        try:
            answer = self.http.post(self.url, json=body, headers=headers)
        except httpx.TimeoutException as error:
            raise APITimeoutError(f"{self.url} didn't answer in time") from error
        except httpx.HTTPError as error:
            raise APIConnectionError(f"Couldn't reach {self.url}: {error}") from error
        if answer.status_code >= 400:
            raise AIError(answer.status_code, error_text(answer))
        try:
            return answer.json()
        except ValueError as error:
            raise AIError(answer.status_code, "The service's answer wasn't JSON") from error


def about_format(said: str) -> bool:
    """Whether a refusal is about the answer's format (a service without JSON schemas, or without JSON mode)."""
    said = said.lower()
    return any(word in said for word in ("response_format", "json_schema", "json_object", "json schema", "structured"))


def error_text(answer: httpx.Response) -> str:
    try:
        found = answer.json()
    except ValueError:
        return answer.text[:300] or f"HTTP {answer.status_code}"
    error = found.get("error") if isinstance(found, dict) else None
    said = error.get("message") if isinstance(error, dict) else error if isinstance(error, str) else None
    return str(said or found)[:300]


def reply_of(answer: dict[str, Any], wants_json: bool) -> Any:
    """The chat API's answer as Anthropic's: its text (the JSON alone, when JSON was asked for) and the tokens."""
    choices = answer.get("choices") or []
    if not choices:
        raise AISaid(f"The AI service answered with nothing: {str(answer)[:200]}")
    message = choices[0].get("message") or {}
    if message.get("refusal"):
        raise AISaid(f"The AI declined: {message['refusal']}"[:300])
    content = message.get("content")
    text = content if isinstance(content, str) else "".join(
        p.get("text", "") for p in content or [] if isinstance(p, dict)
    )  # fmt: skip
    if not text.strip() and choices[0].get("finish_reason") == "length":
        raise AISaid("The AI ran out of room before answering (its token limit)")
    cut = choices[0].get("finish_reason") == "length"
    if wants_json and not cut:  # a cut one is handed on as it is, said to be cut: there's no whole object in it
        text = json_in(text)
    usage = answer.get("usage") or {}
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)],
        stop_reason="max_tokens" if cut else "end_turn",  # as Anthropic's says
        usage=SimpleNamespace(
            input_tokens=int(usage.get("prompt_tokens", 0) or 0),
            output_tokens=int(usage.get("completion_tokens", 0) or 0),
        ),
    )


def json_in(text: str) -> str:
    """The JSON object in an answer, from a fenced block or the text around it ("Here it is: {...}")."""
    stripped = text.strip()
    fenced = stripped.split("```")
    if len(fenced) >= 3:
        stripped = fenced[1].removeprefix("json").strip()
    try:
        json.loads(stripped)
        return stripped
    except ValueError:
        start, end = stripped.find("{"), stripped.rfind("}")
        if start >= 0 and end > start:
            inner = stripped[start : end + 1]
            json.loads(inner)  # a ValueError here says the answer had no JSON in it
            return inner
        raise json.JSONDecodeError(f"The AI's answer wasn't JSON: {text[:200]}", text, 0) from None


class Routed:
    """A provider's command first, for everything it can be handed; its API behind it (when there's a key), should the
    command fail: not signed in, a file it can't take, a model it doesn't know."""

    def __init__(self, cli: Any, api: Any | None):
        self.cli, self.api = cli, api
        self.messages = self

    def create(self, **request: Any) -> Any:
        try:
            return self.cli.messages.create(**request)
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError):
            if self.api is None:
                raise
            return self.api.messages.create(**request)


def has_files(messages: list[dict[str, Any]]) -> bool:
    return any(
        isinstance(block, dict) and block.get("type") in ("document", "image")
        for m in messages
        for block in (m.get("content") if isinstance(m.get("content"), list) else [])
    )


EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp",
              "application/pdf": ".pdf"}  # fmt: skip


def as_files(messages: list[dict[str, Any]], folder: Path) -> tuple[list[dict[str, Any]], list[Path]]:
    """The messages with each image and PDF written into `folder` and named in the text where it was, for a command
    that reads files rather than taking them inline; and the files."""
    files: list[Path] = []
    out = []
    for m in messages:
        content = m.get("content")
        if not isinstance(content, list):
            out.append(m)
            continue
        blocks = []
        for block in content:
            kind = block.get("type") if isinstance(block, dict) else None
            if kind not in ("image", "document"):
                blocks.append(block)
                continue
            source = block.get("source", {})
            media = source.get("media_type") or ("application/pdf" if kind == "document" else "image/png")
            path = folder / f"{'image' if kind == 'image' else 'document'}-{len(files) + 1}{EXTENSIONS.get(media, '')}"
            path.write_bytes(base64.b64decode(source.get("data", "")))
            files.append(path)
            blocks.append({"type": "text", "text": f"The attached {'image' if kind == 'image' else 'PDF'}: {path}"})
        out.append(m | {"content": blocks})
    return out, files


def asked(run: Any, path: Path, args: list[str], **how: Any) -> Any:
    """A provider's command run, `CommandFailed` when it doesn't end: too slow, or not there any more."""
    try:
        return run(args, capture_output=True, text=True, timeout=TIMEOUT_S, **how)
    except subprocess.TimeoutExpired as error:
        minutes = TIMEOUT_S // 60
        raise CommandFailed(f"The {path.name} command didn't answer within {minutes} minutes") from error
    except OSError as error:
        raise CommandFailed(f"The {path.name} command couldn't be run ({error.strerror or error})") from error


def with_notes(system: str) -> tuple[str, str]:
    """The system prompt without what's the person's own (their areas, what they told Friday), and those words: a
    command's arguments can be seen by every account on the computer (`ps`), so they go in on stdin with the text (23
    Dec, the audit; 24 Dec, their areas too)."""
    at = min((i for i in (system.find(AREAS), system.find(TOLD)) if i >= 0), default=len(system))
    return system[:at], system[at:].strip()


def usage_of(found: Any) -> SimpleNamespace:
    """Tokens as a command reports them, where it does; nothing counted where it doesn't."""
    found = found if isinstance(found, dict) else {}
    take = lambda *keys: next((int(found[k]) for k in keys if isinstance(found.get(k), int | float)), 0)  # noqa: E731
    return SimpleNamespace(input_tokens=take("input_tokens", "prompt_tokens"),
                           output_tokens=take("output_tokens", "completion_tokens", "candidates_tokens"))  # fmt: skip


def answered(text: str, usage: Any = None) -> SimpleNamespace:
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], usage=usage_of(usage))


def asked_for_json(system: str, schema: dict[str, Any] | None) -> str:
    """The system prompt, with the JSON Schema spelled out for a command that can't be held to one."""
    if schema is None:
        return system
    return f"{system}\n\nAnswer with one JSON object only, matching this JSON Schema:\n{json.dumps(schema)}"


def explicit(model: str | None) -> str | None:
    """A model you named: one of Friday's own defaults (the API's names) is left to the command, which knows its own."""
    return model if model and model not in KNOWN_DEFAULTS else None


class CliClient:
    """The `claude` command in print mode, standing in for `anthropic.Anthropic().messages`: no tools, no MCP servers
    and no saved session, the answer held to the JSON schema asked for (personal's parse.py did the same).

    An image, or a PDF with no text in it (a scan), goes over as a file in a folder of its own, the command given only
    its Read tool and only that folder to read in (`--restricted`), so it needs no key either (29 Oct: "friday should
    use the cli whenever it can to not use the API")."""

    def __init__(self, path: Path, run: Any = subprocess.run):
        self.path, self.run = path, run
        self.messages = self

    def create(self, *, model: str, system: str, messages: list[dict[str, Any]], output_config: dict | None = None,
               **_: Any) -> Any:  # fmt: skip
        messages = [pdfs_as_text(m) for m in messages]  # a PDF with text in it goes over as its text
        with tempfile.TemporaryDirectory(prefix="friday-claude-") as here:
            messages, files = as_files(messages, Path(here))
            system, notes = with_notes(system)
            said = [text_of(m.get("content")) for m in messages if m.get("role") == "user"]
            prompt = "\n\n".join([*([notes] if notes else []), *said])
            if files:
                prompt += "\n\nRead each attached file named above with the Read tool before answering."
            # The prompt goes in on stdin: as an argument, one starting with "-" (a list of event titles, "- Poker
            # night") was read as an option and every call failed, and a long syllabus could pass the argument limit.
            tools = ["--restricted", "--tools", "Read", "--allowedTools", "Read"] if files else ["--tools", ""]
            args = [str(self.path), "-p", "--model", model, "--output-format", "json", "--system-prompt", system,
                    *tools, "--strict-mcp-config", "--no-session-persistence"]  # fmt: skip
            schema = (output_config or {}).get("format", {}).get("schema")
            if schema is not None:
                args += ["--json-schema", json.dumps(schema)]
            out = asked(self.run, self.path, args, input=prompt, cwd=here)
        if out.returncode != 0:
            raise CommandFailed(f"claude exited {out.returncode}: {reason_given(out.stdout, out.stderr)[:300]}")
        envelope = json.loads(out.stdout)
        if not isinstance(envelope, dict) or envelope.get("is_error"):  # ended well, but said it failed
            said = envelope.get("result") if isinstance(envelope, dict) else envelope
            raise CommandFailed(f"claude didn't answer: {str(said).strip()[:300]}")
        structured = envelope.get("structured_output")
        text = json.dumps(structured) if structured is not None else str(envelope.get("result", ""))
        return answered(text, envelope.get("usage"))


def reason_given(stdout: str, stderr: str) -> str:
    """Why the command failed: the `result` of the JSON it prints whole, else what it wrote (23 Dec, the audit: the
    JSON itself was shown, cut off before its reason: "Not logged in")."""
    try:
        envelope = json.loads(stdout)
    except ValueError:
        envelope = None
    said = envelope.get("result") if isinstance(envelope, dict) else None
    return str(said or stderr.strip() or stdout).strip()


class CodexClient:
    """OpenAI's `codex` command (signed in with ChatGPT, or its own key) standing in for the messages API: `codex exec`
    with the prompt on stdin, in a folder of its own with a read-only sandbox, no saved session and none of your
    Codex config or rules (MCP servers, instructions), and the last message read from a file (`-o`). Images go with
    `--image`; a PDF with text goes over as its text, one without (a scan) it can't be handed. The answer is held to
    the schema with `--output-schema`; should Codex refuse the schema (its strict mode wants every field required),
    it's asked once more for JSON in words.

    Flags as documented for `codex exec` (developers.openai.com/codex/noninteractive; openai/codex
    codex-rs/exec/src/cli.rs, Oct 2026)."""

    def __init__(self, path: Path, run: Any = subprocess.run):
        self.path, self.run = path, run
        self.messages = self

    def create(self, *, model: str, system: str, messages: list[dict[str, Any]], output_config: dict | None = None,
               **_: Any) -> Any:  # fmt: skip
        messages = [pdfs_as_text(m) for m in messages]
        schema = (output_config or {}).get("format", {}).get("schema")
        with tempfile.TemporaryDirectory(prefix="friday-codex-") as here:
            folder = Path(here)
            messages, files = as_files(messages, folder)
            if any(f.suffix == ".pdf" for f in files):
                scan = "The codex command can't be handed a scanned PDF (no text in it): it needs a key"
                raise CantBeHanded(scan)
            text = "\n\n".join(text_of(m.get("content")) for m in messages if m.get("role") == "user")
            said = self.ask(folder, f"{system}\n\n{text}", explicit(model), schema, files)
            if said is None:  # the schema turned down: once more, the JSON asked for in words
                said = self.ask(folder, f"{asked_for_json(system, schema)}\n\n{text}", explicit(model), None, files)
        return answered(json_in(said or "") if schema is not None else (said or "").strip())

    def ask(self, folder: Path, prompt: str, model: str | None, schema: dict | None, images: list[Path]) -> str | None:
        """One `codex exec`; None when it turned the schema down (to ask again without it)."""
        last = folder / "answer.txt"
        args = [str(self.path), "exec", "--skip-git-repo-check", "--ephemeral", "--ignore-user-config",
                "--ignore-rules", "--sandbox", "read-only", "--color", "never", "-o", str(last)]  # fmt: skip
        if model:
            args += ["--model", model]
        if schema is not None:
            (folder / "schema.json").write_text(json.dumps(schema))
            args += ["--output-schema", str(folder / "schema.json")]
        for image in images:
            args += ["--image", str(image)]
        out = asked(self.run, self.path, [*args, "-"], input=prompt, cwd=folder)
        if out.returncode != 0:
            said = (out.stderr or out.stdout).strip()
            if schema is not None and "schema" in said.lower():
                return None
            raise CommandFailed(f"codex exited {out.returncode}: {said[-300:]}")
        return last.read_text() if last.exists() else out.stdout


class GeminiCliClient:
    """Google's command standing in for the messages API, signed in with your Google account. Antigravity's `agy`
    (where Google moved a Google account's own use of its CLI in 2026; antigravity.google/docs/cli/headless): `-p`
    with the prompt, `--output-format json`, the answer held to `--json-schema`. The older `gemini` command
    (google-gemini/gemini-cli docs/cli/headless.md, cli-reference.md): the text on stdin with `-p` appended,
    `--output-format json`, read-only (`--approval-mode plan`), the schema spelled out in words. Both run in a folder of
    their own; neither can be handed an image or a scanned PDF here (no flag for it in headless mode)."""

    def __init__(self, path: Path, run: Any = subprocess.run):
        self.path, self.run = path, run
        self.messages = self

    def create(self, *, model: str, system: str, messages: list[dict[str, Any]], output_config: dict | None = None,
               **_: Any) -> Any:  # fmt: skip
        messages = [pdfs_as_text(m) for m in messages]
        if has_files(messages):
            raise CantBeHanded(f"The {self.path.name} command can't be handed images or scanned PDFs: it needs a key")
        schema = (output_config or {}).get("format", {}).get("schema")
        text = "\n\n".join(text_of(m.get("content")) for m in messages if m.get("role") == "user")
        agy = is_agy(self.path)
        args = [str(self.path), "--output-format", "json"]
        if explicit(model):
            args += ["--model", str(explicit(model))]
        if agy:
            prompt = f"{system}\n\n{text}"
            if schema is not None:
                args += ["--json-schema", json.dumps(schema)]
            args.append(f"--prompt={prompt}")  # one value, whatever it starts with
            stdin = None
        else:
            # The text goes in on stdin and the instruction after it (-p is appended to what comes in on stdin).
            system, notes = with_notes(system)
            args += ["--approval-mode=plan", f"--prompt={asked_for_json(system, schema)}"]
            stdin = f"{notes}\n\n{text}" if notes else text
        with tempfile.TemporaryDirectory(prefix="friday-gemini-") as here:
            out = asked(self.run, self.path, args, input=stdin, cwd=here)
        try:
            envelope = json.loads(out.stdout)
        except ValueError:
            envelope = None
        if not isinstance(envelope, dict):
            said = (out.stderr or out.stdout).strip()[-300:]
            raise CommandFailed(f"{self.path.name} exited {out.returncode}: {said}")
        error = envelope.get("error")
        if out.returncode != 0 or error or envelope.get("status") not in (None, "SUCCESS"):
            said = error.get("message") if isinstance(error, dict) else error or out.stderr or envelope.get("status")
            raise CommandFailed(f"{self.path.name} didn't answer: {str(said).strip()[:300]}")
        structured = envelope.get("structured_output")
        found = json.dumps(structured) if structured is not None else str(envelope.get("response", ""))
        return answered(json_in(found) if schema is not None else found.strip(), envelope.get("usage"))


PDFTOTEXT = (Path("/opt/homebrew/bin/pdftotext"), Path("/usr/local/bin/pdftotext"))
PDF_TIMEOUT_S = 180  # a textbook of a thousand pages takes a while


def pdftotext_path() -> Path | None:
    """Poppler's `pdftotext`, if it's installed (Homebrew puts it in one of these)."""
    found = shutil.which("pdftotext")
    return Path(found) if found else next((p for p in PDFTOTEXT if p.exists()), None)


def pdfs_as_text(message: dict[str, Any]) -> dict[str, Any]:
    """A message with each PDF it carries replaced by the PDF's text, for the `claude` command, which is handed text
    only; one with no text in it (a scan) stays a PDF, for the API."""
    content = message.get("content")
    if not isinstance(content, list):
        return message
    out = []
    for block in content:
        source = block.get("source", {}) if isinstance(block, dict) else {}
        if (
            isinstance(block, dict)
            and block.get("type") == "document"
            and source.get("media_type") == "application/pdf"
        ):
            text = pdf_text(base64.b64decode(source.get("data", "")))
            if text:
                out.append({"type": "text", "text": f"The attached PDF, as text:\n\n{text}"})
                continue
        out.append(block)
    return message | {"content": out}


def pdf_readers(path: str) -> list[list[str]]:
    """What prints the words of the PDF at `path`, the best first: `pdftotext` where it's installed, then Friday's own
    (pdf_reader.py; the user's answer 22, 24 Dec: no Mac comes with pdftotext)."""
    tool = pdftotext_path()
    own = [sys.executable, "-I", "-m", "friday.ingest.pdf_reader", path]
    return [[str(tool), "-layout", "-enc", "UTF-8", path, "-"], own] if tool else [own]


def pdf_text(data: bytes, run: Any = subprocess.run) -> str | None:
    """A PDF's text, its layout kept (tables of due dates stay in rows); None when there's none to read in it (a scan)
    or nothing here can open it."""
    if not data:
        return None
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(data)
        f.flush()
        for reader in pdf_readers(f.name):
            try:
                out = run(reader, capture_output=True, timeout=PDF_TIMEOUT_S)
            except (OSError, subprocess.TimeoutExpired):
                continue
            text = out.stdout.decode("utf-8", "replace").strip() if out.returncode == 0 else ""
            if text:
                return text
    return None


def text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")
