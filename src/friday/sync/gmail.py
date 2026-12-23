"""Gmail (DESIGN §22.4) through the API client, read-only: the newest messages matching your query, each as its
headers, plain-text body (HTML stripped) and the PDFs attached to it. Deciding which go to the AI is
`commands/mail.py`'s job."""

import base64
from dataclasses import dataclass, field
from email.utils import parseaddr
from html.parser import HTMLParser
from typing import Any

MAX_BODY_CHARS = 20_000  # a long thread's quoted history adds tokens, not tasks
MAX_PDF_BYTES = 5_000_000
PAGE = 500  # the most Gmail lists at once


@dataclass
class Pdf:
    attachment_id: str
    name: str


@dataclass
class Mail:
    id: str
    sender: str  # the address alone
    subject: str
    text: str  # headers and body, as the AI sees it
    pdfs: list[Pdf] = field(default_factory=list)
    bulk: bool = False  # a mailing list or newsletter: it has an unsubscribe link or says it is bulk
    left_out: list[str] = field(default_factory=list)  # its PDFs too big to read, by name


def is_pdf(kind: str | None, name: str | None) -> bool:
    """A PDF, also when it's sent as a plain file (23 Dec, the audit: some school systems do, and it wasn't read)."""
    named = (name or "").lower().endswith(".pdf")
    return kind == "application/pdf" or (kind == "application/octet-stream" and named)


def message_ids(service: Any, query: str, limit: int) -> list[tuple[str, str]]:
    """(message, thread) ids of the newest `limit` found, newest first, however many pages they come in."""
    if getattr(service, "by_imap", False):  # an app password's (sync/imap_mail.py)
        return service.message_ids(query, limit)  # type: ignore[no-any-return]
    out: list[tuple[str, str]] = []
    more: dict[str, str] = {}
    while len(out) < limit:
        size = min(limit - len(out), PAGE)
        found = service.users().messages().list(userId="me", q=query, maxResults=size, **more).execute()
        out += [(m["id"], m.get("threadId") or m["id"]) for m in found.get("messages", [])]
        if not found.get("messages") or not found.get("nextPageToken"):
            break
        more = {"pageToken": found["nextPageToken"]}
    return out[:limit]


def read(service: Any, message_id: str) -> Mail:
    if getattr(service, "by_imap", False):
        return service.read(message_id)  # type: ignore[no-any-return]
    message = service.users().messages().get(userId="me", id=message_id, format="full").execute()
    payload = message.get("payload", {})
    headers = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
    parts = list(walk(payload))
    plain = [decode(p) for p in parts if p.get("mimeType") == "text/plain" and not p.get("filename")]
    html = [decode(p) for p in parts if p.get("mimeType") == "text/html" and not p.get("filename")]
    body = "\n".join(plain) if plain else "\n".join(strip_html(h) for h in html)
    names = [p["filename"] for p in parts if p.get("filename")]
    files = [p for p in parts if is_pdf(p.get("mimeType"), p.get("filename")) and p.get("body", {}).get("attachmentId")]
    small = [p for p in files if p["body"].get("size", 0) <= MAX_PDF_BYTES]
    pdfs = [Pdf(p["body"]["attachmentId"], p["filename"]) for p in small]
    left_out = [p["filename"] for p in files if p not in small]
    text = (
        f"From: {headers.get('from', '')}\nTo: {headers.get('to', '')}\nDate: {headers.get('date', '')}\n"
        f"Subject: {headers.get('subject', '')}\n"
        + (f"Attachments: {', '.join(names)}\n" if names else "")
        + f"\n{body.strip()[:MAX_BODY_CHARS]}"
    )
    bulk = "list-unsubscribe" in headers or headers.get("precedence", "").lower() in ("bulk", "list", "junk")
    sender = parseaddr(headers.get("from", ""))[1].lower()
    return Mail(message_id, sender, headers.get("subject", ""), text, pdfs, bulk, left_out)


def attachment(service: Any, message_id: str, attachment_id: str) -> str:
    """The file as standard base64, as documents are stored."""
    if getattr(service, "by_imap", False):
        return service.attachment(message_id, attachment_id)  # type: ignore[no-any-return]
    found = service.users().messages().attachments().get(userId="me", messageId=message_id, id=attachment_id).execute()
    return base64.b64encode(base64.urlsafe_b64decode(found["data"])).decode()


def walk(part: dict[str, Any]) -> Any:
    yield part
    for child in part.get("parts", []):
        yield from walk(child)


def decode(part: dict[str, Any]) -> str:
    data = part.get("body", {}).get("data", "")
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")


class TextOnly(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.out: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        self.hidden += tag in ("style", "script")
        if tag in ("br", "p", "div", "tr", "li"):
            self.out.append("\n")

    def handle_endtag(self, tag: str) -> None:
        # never below zero: a stray </style> hid every word after it
        self.hidden = max(0, self.hidden - (tag in ("style", "script")))

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.out.append(data)


def strip_html(html: str) -> str:
    parser = TextOnly()
    parser.feed(html)
    lines = (" ".join(line.split()) for line in "".join(parser.out).splitlines())
    return "\n".join(line for line in lines if line)
