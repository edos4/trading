"""Normalize supported video and TradingView links without accepting arbitrary fetches."""
from __future__ import annotations

from dataclasses import dataclass, field
import ipaddress
import re
import socket
from typing import Any, Literal, Mapping
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


VIDEO_HOSTS = {"facebook.com", "fb.watch", "youtube.com", "youtu.be", "vimeo.com",
               "instagram.com", "tiktok.com", "x.com", "twitter.com"}
TRACKING = {"fbclid", "mibextid", "si", "feature", "share", "share_url", "rdid"}
# Only these exact TradingView hosts are accepted. Language hosts and lookalike
# domains are rejected rather than guessed at.
TRADINGVIEW_HOSTS = {"tradingview.com", "www.tradingview.com"}
TRADINGVIEW_SCRIPT = re.compile(r"^/script/(?P<id>[A-Za-z0-9]{6,24})(?:-(?P<slug>[^/]*))?/?$")
MAX_LINKS = 8
MAX_LINK_CHARS = 2048
MAX_FORM_CHARS = 64 * 1024
MAX_BATCHES = 4
LOCATOR_KEYS = {"t", "start"}
# A pasted list arrives with newlines, tabs or bullets as often as commas.
LIST_DELIMITERS = {",", ";", "\t", "\n"}
LIST_BULLET = re.compile(r"^(?:[-*•·‣–—]+|\d{1,3}[.)]|[a-zA-Z][.)])\s*")
LIST_WRAPPERS = "<>`'\"[]"
INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"))

SourceKind = Literal["video", "pine"]


class SourceEntryError(ValueError):
    """One invalid slot in a multi-link submission."""

    def __init__(self, slot: int, display: str, reason: str):
        super().__init__(reason)
        self.slot = slot
        self.display = display
        self.reason = reason

    def as_dict(self) -> dict:
        return {"slot": self.slot, "value": self.display, "reason": self.reason}


class SourceSubmissionError(ValueError):
    """A submission with one or more invalid slots and no accepted sources."""

    def __init__(self, errors: list[dict]):
        super().__init__("Some source links are invalid")
        self.errors = errors


@dataclass(frozen=True)
class SourceSpec:
    """One submitted source with its fetch, citation and identity forms kept apart."""

    slot: int
    kind: SourceKind
    submitted: str
    fetch_url: str
    canonical: str
    identity: str
    locators: dict[str, Any] = field(default_factory=dict)

    def item(self) -> dict:
        return {"slot": self.slot, "kind": self.kind, "submitted": self.submitted,
                "fetch_url": self.fetch_url, "canonical": self.canonical,
                "identity": self.identity, "locators": dict(self.locators)}


def _strip_host(host: str) -> str:
    for prefix in ("www.", "m.", "mobile."):
        if host.startswith(prefix):
            return host[len(prefix):]
    return host


def _seconds(value: str) -> int | None:
    """Parse a numeric or 1h2m3s style start locator."""
    value = value.strip()
    if value.isdigit():
        return int(value)
    match = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", value)
    if not match or not any(match.groups()):
        return None
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def _locators(query: list[tuple[str, str]], fragment: str) -> dict:
    found: dict = {}
    for key, value in query:
        if key.lower() in LOCATOR_KEYS:
            if (seconds := _seconds(value)) is not None:
                found["start"] = seconds
                break
    if "start" not in found and fragment:
        match = re.fullmatch(r"t=([0-9hms]+)", fragment)
        if match and (seconds := _seconds(match.group(1))) is not None:
            found["start"] = seconds
    return found


def _identity_name(host: str, path: str, query: list[tuple[str, str]]) -> str | None:
    pairs = dict(query)
    if host in {"youtube.com", "youtu.be"}:
        if host == "youtu.be":
            video = path.strip("/")
            return f"youtube:{video}" if video and "/" not in video else None
        if path == "/watch":
            return f"youtube:{pairs['v']}" if pairs.get("v") else None
        for prefix in ("/shorts/", "/live/", "/embed/"):
            if path.startswith(prefix):
                video = path[len(prefix):].strip("/")
                return f"youtube:{video}" if video and "/" not in video else None
        return None
    if host in {"facebook.com", "fb.watch"}:
        if host == "fb.watch":
            return f"facebook:{path.strip('/')}" if path.strip("/") else None
        if pairs.get("v"):
            return f"facebook:v:{pairs['v']}"
        return f"facebook:{path.rstrip('/')}"
    if host == "vimeo.com":
        match = re.match(r"^/(\d+)", path)
        return f"vimeo:{match.group(1)}" if match else None
    if host == "instagram.com":
        match = re.match(r"^/(?:reel|reels|p|tv)/([^/]+)", path)
        return f"instagram:{match.group(1)}" if match else None
    if host == "tiktok.com":
        match = re.match(r"^/@[^/]+/video/(\d+)", path)
        return f"tiktok:{match.group(1)}" if match else None
    if host in {"x.com", "twitter.com"}:
        match = re.match(r"^/[^/]+/status/(\d+)", path)
        return f"x:{match.group(1)}" if match else None
    return None


def _parse_video(value: str, slot: int) -> SourceSpec:
    try:
        url = urlsplit(value)
        host = _strip_host((url.hostname or "").lower())
        port = url.port
    except ValueError:
        raise SourceEntryError(slot, value, "Enter one valid public video URL") from None
    if url.scheme not in {"http", "https"} or url.username or url.password or port not in {None, 80, 443}:
        raise SourceEntryError(slot, value, "Use a public HTTP(S) link without credentials or a custom port")
    if host not in VIDEO_HOSTS:
        raise SourceEntryError(slot, value, "Supported sources: public video sites and TradingView scripts")
    query = [(k, v) for k, v in parse_qsl(url.query, keep_blank_values=True)
             if k.lower() not in TRACKING and not k.lower().startswith("utm_")
             and k.lower() not in LOCATOR_KEYS]
    path = url.path.rstrip("/") or "/"
    if host == "youtube.com":
        if path == "/watch":
            query = [(k, v) for k, v in query if k == "v"]
            if not query:
                raise SourceEntryError(slot, value, "Use a video link, not a channel or playlist")
        elif not path.startswith(("/shorts/", "/live/", "/embed/")):
            raise SourceEntryError(slot, value, "Use a video link, not a channel or playlist")
    if path == "/" and not query and host != "fb.watch":
        raise SourceEntryError(slot, value, "Use a specific video URL")
    identity = _identity_name(host, url.path.rstrip("/") or "/", query)
    if identity is None:
        identity = f"video:{host}:{path}"
        if query:
            identity += "?" + urlencode(sorted(query))
    canonical = urlunsplit(("https", host, path, urlencode(sorted(query)), ""))
    locators = _locators(parse_qsl(url.query, keep_blank_values=True), url.fragment)
    return SourceSpec(slot=slot, kind="video", submitted=value, fetch_url=canonical,
                      canonical=canonical, identity=identity, locators=locators)


def _parse_tradingview(value: str, slot: int) -> SourceSpec:
    try:
        url = urlsplit(value)
        host = (url.hostname or "").lower()
        port = url.port
    except ValueError:
        raise SourceEntryError(slot, value, "Enter a valid TradingView script URL") from None
    if url.scheme not in {"http", "https"} or url.username or url.password or port not in {None, 80, 443}:
        raise SourceEntryError(slot, value, "Use a public HTTPS TradingView link without credentials or a custom port")
    if host not in TRADINGVIEW_HOSTS:
        raise SourceEntryError(slot, value, "Only exact tradingview.com script links are supported")
    path = url.path.rstrip("/") or "/"
    match = TRADINGVIEW_SCRIPT.match(path + "/")
    if not match:
        raise SourceEntryError(slot, value, "Use a TradingView /script/<id> publication, not a chart page")
    publication = match.group("id")
    locators: dict = {}
    version_query = []
    for key, val in parse_qsl(url.query, keep_blank_values=True):
        if key.lower() in {"version", "revision"} and val.strip():
            locators["revision"] = val.strip()
            version_query.append((key, val))
    canonical = urlunsplit(("https", "www.tradingview.com", path, urlencode(version_query), ""))
    return SourceSpec(slot=slot, kind="pine", submitted=value, fetch_url=canonical,
                      canonical=canonical, identity=f"pine:{publication}", locators=locators)


def parse_source(value: str, slot: int = 1) -> SourceSpec:
    """Classify one trimmed link as a video or a TradingView publication."""
    if not isinstance(value, str):
        raise SourceEntryError(slot, "", "Enter a source link")
    value = clean_link(value)
    if len(value) > MAX_LINK_CHARS:
        raise SourceEntryError(slot, value[:200], f"Links must be {MAX_LINK_CHARS} characters or fewer")
    if any(ord(char) < 33 for char in value):
        raise SourceEntryError(slot, value[:200], "Remove whitespace or control characters inside the link")
    try:
        host = (urlsplit(value).hostname or "").lower()
    except ValueError:
        raise SourceEntryError(slot, value[:200], "Enter a valid source URL") from None
    if host == "tradingview.com" or host.endswith(".tradingview.com"):
        return _parse_tradingview(value, slot)
    return _parse_video(value, slot)


def clean_link(value: str) -> str:
    """Strip paste decoration (bullets, numbering, wrappers, invisible characters)."""
    text = str(value).translate(INVISIBLE).replace("\u00a0", " ").strip()
    text = LIST_BULLET.sub("", text)
    while text and text[0] in LIST_WRAPPERS:
        text = text[1:].lstrip()
    while text and text[-1] in LIST_WRAPPERS:
        text = text[:-1].rstrip()
    return text.strip()


def split_list_text(text: str) -> list[tuple[int, str]]:
    """Split a pasted list on commas, semicolons, tabs or newlines outside quotes."""
    pieces: list[str] = []
    current: list[str] = []
    quoted = False
    for char in str(text).replace("\r\n", "\n").replace("\r", "\n"):
        if char == '"':
            quoted = not quoted
            continue
        if char in LIST_DELIMITERS and not quoted:
            pieces.append("".join(current))
            current = []
            continue
        current.append(char)
    if quoted:
        raise ValueError("Close the quoted link before submitting")
    pieces.append("".join(current))
    # Slot numbers follow the user's paste, counting only real entries.
    return list(enumerate((piece for piece in pieces if clean_link(piece)), start=1))


def split_batch_text(text: str) -> list[str]:
    """Split a paste into folders on blank lines; one group is the default."""
    if not isinstance(text, str):
        raise ValueError('"batches" must be text')
    if len(text) > MAX_FORM_CHARS:
        raise ValueError("The source list is too long")
    groups = [group.strip() for group in re.split(r"\n\s*\n", text.replace("\r\n", "\n"))]
    return [group for group in groups if group]


def parse_source_submission(payload: Mapping[str, Any]) -> list[SourceSpec]:
    """Accept exactly one of {"url"}, {"urls": text} or {"urls": [..]}."""
    if not isinstance(payload, Mapping):
        raise ValueError("Expected a JSON object")
    keys = set(payload)
    if len(keys) != 1 or keys - {"url", "urls"}:
        raise ValueError('Provide exactly one of "url" or "urls"')
    name, value = next(iter(payload.items()))
    if name == "url":
        if not isinstance(value, str):
            raise ValueError('"url" must be a string')
        slots = [(1, value)]
    elif isinstance(value, str):
        if len(value) > MAX_FORM_CHARS:
            raise ValueError("The source list is too long")
        slots = split_list_text(value)
    elif isinstance(value, list):
        if not value or len(value) > MAX_LINKS * 4:
            raise ValueError("Provide at least one and at most 32 source entries")
        if not all(isinstance(entry, str) for entry in value):
            raise ValueError("Every entry in \"urls\" must be a string")
        slots = [(index + 1, entry) for index, entry in enumerate(value)]
    else:
        raise ValueError('"urls" must be text or a list of links')
    specs: list[SourceSpec] = []
    errors: list[dict] = []
    for slot, raw in slots:
        value = clean_link(raw)
        if not value:
            continue
        try:
            specs.append(parse_source(value, slot))
        except SourceEntryError as exc:
            errors.append(exc.as_dict())
    if errors:
        raise SourceSubmissionError(errors)
    if not specs:
        raise ValueError("Enter at least one source link")
    unique: list[SourceSpec] = []
    seen: set[str] = set()
    for spec in specs:
        if spec.identity not in seen:
            seen.add(spec.identity)
            unique.append(spec)
    if len(unique) > MAX_LINKS:
        raise ValueError(f"A submission may contain at most {MAX_LINKS} unique sources")
    return unique


def canonical_video_url(value: str) -> str:
    """Keep content-identifying query fields; remove fragments and tracking."""
    if not isinstance(value, str) or len(value) > 2048 or any(ord(c) < 33 for c in value):
        raise ValueError("Enter one valid public video URL")
    try:
        url = urlsplit(value)
        host = (url.hostname or "").lower()
        port = url.port
    except ValueError:
        raise ValueError("Enter one valid public video URL") from None
    if url.scheme not in {"http", "https"} or url.username or url.password or port not in {None, 80, 443}:
        raise ValueError("Use a public HTTP(S) video link without credentials or a custom port")
    for prefix in ("www.", "m.", "mobile."):
        if host.startswith(prefix):
            host = host[len(prefix):]
            break
    if host not in VIDEO_HOSTS:
        raise ValueError("Supported video sites: Facebook, YouTube, Vimeo, Instagram, TikTok and X")
    query = [(k, v) for k, v in parse_qsl(url.query, keep_blank_values=True)
             if k.lower() not in TRACKING and not k.lower().startswith("utm_")]
    path = url.path.rstrip("/") or "/"
    if host == "youtube.com":
        if path == "/watch":
            query = [(k, v) for k, v in query if k == "v"]
            if not query:
                raise ValueError("Use a video link, not a channel or playlist")
        elif not path.startswith(("/shorts/", "/live/", "/embed/")):
            raise ValueError("Use a video link, not a channel or playlist")
    if path == "/" and not query:
        raise ValueError("Use a specific video URL")
    return urlunsplit(("https", host, path, urlencode(sorted(query)), ""))


def check_public_fetch(value: str) -> None:
    """Apply to extractor requests/redirects too, not just the submitted URL."""
    url = urlsplit(value)
    if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password:
        raise ValueError("Media request must use public HTTP(S)")
    if url.port not in {None, 80, 443}:
        raise ValueError("Media request uses an unsupported port")
    addresses = socket.getaddrinfo(url.hostname, url.port or (443 if url.scheme == "https" else 80),
                                   type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(row[4][0]).is_global for row in addresses):
        raise ValueError("Media request did not resolve to public addresses")
