"""An error as you'd want to read it on the spot (8 Nov: "make all errors and warnings very user friendly so that they
can debug it on the spot"): what happened in words, and what to do, or that Friday tries again by itself. What a
programmer wants (the exception, its text, the address) goes to the log, never in front of you: a feed's link in an
error was its private token on screen, and "HttpError: <HttpError 404 when requesting https://…>" said nothing.

Errors are told apart by their type's name and the status they carry, so this needs none of the libraries that
raise them (httpx, Google's client, the AI providers' SDKs)."""

import logging
import re
import subprocess
from http import HTTPStatus

log = logging.getLogger("friday.sources")

# Google's word for a sign-in it no longer takes (expired, or taken back in your Google account); the same test as
# the web app's `wantsSignIn`, which keeps the raw error to offer "Connect again".
SIGN_IN_GONE = re.compile(r"RefreshError|invalid_grant|insufficient authentication", re.IGNORECASE)


# No way to the internet (8 Nov: Wi-Fi off, the banner read "TransportError: HTTPSConnectionPool(host=
# 'oauth2.googleapis.com', …) Failed to resolve …" for each of four sources): a name that can't be looked up, or no
# network at all. The same test as the web app's `offline`. A slow or refusing server isn't this: it keeps its words.
# The connectors (Slack, GitHub…) say it in their own words (30 Nov, a tester: three sources, one line each).
OFFLINE = re.compile(
    r"NameResolutionError|nodename nor servname|name resolution|Name or service not known|getaddrinfo failed|"
    r"Network is unreachable|No route to host|Errno (?:8|51|65|101)\b|couldn't reach .+: check the internet connection|"
    r"Unable to find the server",
    re.IGNORECASE,
)

# Nobody answered: the names libraries give that besides Python's own (httplib2's, Google's sign-in's, httpx's).
NO_ANSWER = ("ServerNotFoundError", "TransportError", "ConnectError", "ReadError", "RemoteProtocolError",
             "APIConnectionError", "IncompleteRead", "BadStatusLine")  # fmt: skip
ON_THIS_COMPUTER = (FileNotFoundError, PermissionError, FileExistsError, IsADirectoryError, NotADirectoryError)
# Google says "too many requests" with a 403 as often as a 429, and a calendar you can only read with a 403 too: neither
# is an access taken back.
TOO_FAST = re.compile(r"rate.?limit|quota|usage ?limits", re.IGNORECASE)
READ_ONLY = re.compile(r"writer access", re.IGNORECASE)


# An account with nothing left to pay with: Anthropic says it with a 400, others with a 402 (23 Dec, the audit: "choose
# another model", which fails the same way).
OUT_OF_CREDIT = re.compile(
    r"credit balance|insufficient (?:credits?|funds|balance)|out of credits?|billing", re.IGNORECASE
)
NOT_SIGNED_IN = re.compile(r"\bclaude\b.*(?:not logged in|run /login)", re.IGNORECASE | re.DOTALL)

DETAILS = "the details are in Settings → Advanced → Diagnose"


def status_of(error: BaseException) -> int | None:
    """The HTTP status an error carries, however its library keeps it."""
    for holder in (error, getattr(error, "response", None), getattr(error, "resp", None)):
        for name in ("status_code", "status"):
            value = getattr(holder, name, None) if holder is not None else None
            if isinstance(value, int) and 100 <= value < 600:
                return value
            if isinstance(value, str) and value.isdecimal():
                return int(value)
    return None


def passing(error: BaseException) -> bool:
    """Whether what failed may well work later just as it is: nobody answered (no internet, a timeout), the service was
    down or asked to slow down, or it waits for you to sign in again. Anything else is an answer, and asking the same
    again gets the same one (23 Dec, the audit: five minutes offline counted as five refusals, and changes to Google's
    events were given up)."""
    status, said = status_of(error), f"{type(error).__name__}: {error}"
    if SIGN_IN_GONE.search(said):
        return True
    if status is not None:
        return status in (401, 408, 429) or status >= 500 or (status == 403 and TOO_FAST.search(said) is not None)
    if isinstance(error, OSError) and not isinstance(error, ON_THIS_COMPUTER):
        return True
    kind = type(error).__name__
    return "Timeout" in kind or kind in NO_ANSWER or OFFLINE.search(said) is not None


def plain(error: BaseException, who: str = "It", again: bool = True) -> str:
    """`who` is what failed, as the sentence should start: "Google", "The AI", "The calendar link". `again`: whether
    Friday tries again by itself; what you asked for yourself, only you do (23 Dec, the audit: Ask Claude)."""
    kind = type(error).__name__
    said = str(error)
    status = status_of(error)
    if kind == "AIError" and status is not None:  # a service's refusal: in words as Anthropic's is, with its reason
        reason = without_links(said).strip().rstrip(".")
        return by_status(status, who, said, again) + (f" It said: {reason[:160]}." if tells(reason, status) else "")
    if NOT_SIGNED_IN.search(said):
        then = "Friday tries again by itself" if again else "then ask again"
        return f"Claude Code isn't signed in. Run `claude` in a terminal and sign in; {then}."
    then = "Friday tries again by itself" if again else "Try again in a moment"
    # Friday's own words (raised as LookupError, or one of Friday's own errors): just the words
    # and not an AI that couldn't be reached, whose address isn't yours to read (24 Dec, the audit)
    own = kind == "LookupError" or type(error).__module__.startswith("friday.")
    if said and own and kind not in ("APITimeoutError", "APIConnectionError"):
        slow = isinstance(error.__cause__, subprocess.TimeoutExpired)  # Claude's command, given its three minutes
        return said[0].upper() + said[1:] + (f". {then}." if slow else "")
    if status is not None:
        return by_status(status, who, said, again)
    if "Timeout" in kind or isinstance(error, TimeoutError):
        return f"{who} didn't answer in time. {then}."
    unreached = kind in ("ConnectError", "ConnectionError", "RemoteProtocolError", "APIConnectionError")
    if unreached or isinstance(error, ConnectionError):
        ours = f"Couldn't reach {who[0].lower()}{who[1:]}"  # as the AI's own errors say it (ingest/llm.py)
        reached = ours if own else f"{who} couldn't be reached"
        return f"{reached}. {then}; if it lasts, check the address in Settings."
    if kind == "JSONDecodeError" or "Expecting value" in said:
        return f"{who} answered with something Friday couldn't read. {then}; {DETAILS}."
    # What it said is kept, short and without links: a model's refusal ("tool_choice is not supported") is the reason.
    reason = f"{kind}: {without_links(said)[:160]}" if said else kind
    after = f"Friday tries again by itself; {DETAILS}" if again else DETAILS[0].upper() + DETAILS[1:]
    return f"{who} failed in a way Friday didn't expect ({reason}). {after}."


def tells(reason: str, status: int) -> bool:
    """Whether a refusal's words add to its number: not a page of HTML, "HTTP 500" or "Unauthorized"."""
    bare = {f"http {status}", HTTPStatus(status).phrase.lower() if status in set(HTTPStatus) else ""}
    return bool(reason) and "<" not in reason and reason.lower() not in bare


def out_of_credit(status: int | None, said: str) -> bool:
    return status == 402 or (status in (400, 403) and OUT_OF_CREDIT.search(said) is not None)


def by_status(status: int, who: str, said: str, again: bool = True) -> str:
    if who == "The AI" and out_of_credit(status, said):
        then = "Friday tries again by itself" if again else "then ask again"
        return f"Your AI account is out of credit ({status}). Add some on the AI company's billing page; {then}."
    if status == 429 or (status == 403 and who != "The AI" and TOO_FAST.search(said)):
        then = "Friday waits and tries again by itself" if again else "Try again in a few minutes"
        return f"{who} asked Friday to slow down ({status}: too many requests). {then}."
    if status == 403 and READ_ONLY.search(said):
        return (
            "This calendar can only be read (403), so Friday can't write to it. Pick another calendar in Settings → "
            "Integrations."
        )
    if status in (401, 403):
        if who == "The AI":
            return f"The AI refused the key ({status}). Check or replace it in Settings → Integrations → AI."
        return f"{who} refused Friday's access ({status}). Connect it again in Settings → Integrations."
    if status == 400 and who == "The AI":
        return "The AI model won't take Friday's request (400). Choose another model in Settings → Integrations → AI."
    if status == 404:
        if who == "The AI" and "model" in said.lower():
            return "That AI model isn't offered any more (404). Choose another in Settings → Integrations → AI."
        gone = "it may have moved or been deleted. Check it in Settings → Integrations."
        return f"{who} isn't there any more (404): {gone}"
    if status >= 500:
        later = "Friday tries again by itself; nothing to do unless it lasts." if again else "Try again in a moment."
        return f"{who} had a problem on its side ({status}). {later}"
    return f"{who} said no ({status}); {DETAILS}."


def once(said: str) -> str:
    """`plain`'s words for what Friday won't try again by itself (23 Dec, the audit: a syllabus it had given up on
    said it would)."""
    said = re.sub(r" Friday (?:waits and )?tries again by itself; (\w)", lambda m: f" {m[1].upper()}", said)
    return re.sub(r" Friday (?:waits and )?tries again by itself\.?", "", said)


def without_links(text: str) -> str:
    """Words with any address taken out: a feed's link holds its private token."""
    # any scheme (webcal:// too), up to the quote it's in; and a bare path with a query ("url: /feed.ics?token=…")
    return re.sub(r"\b[a-z][a-z0-9+.-]*://[^\s\"]+|(?<=url: )/\S*\?\S+", "(link)", text, flags=re.IGNORECASE)


def kept(error: BaseException, who: str = "It", again: bool = True) -> str:
    """What's kept as a source's error, shown in Settings and the banner: in words (`plain`), except an expired
    sign-in and no internet, kept as Google and the system said them, which "Connect again" and the offline line look
    for. The exception itself goes to the log, without its links."""
    raw = f"{type(error).__name__}: {error}"
    log.warning("%s: %s", who, without_links(raw)[:500])
    if SIGN_IN_GONE.search(raw) or OFFLINE.search(raw):
        return without_links(raw)[:300]
    return plain(error, who, again)[:300]
