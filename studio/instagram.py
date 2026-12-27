"""Publish approved Reels through Meta. Only read-only requests may retry."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import closing
import hashlib
from http.client import HTTPException, HTTPSConnection
from ipaddress import ip_address
import json
import os
from pathlib import Path
import re
import socket
import ssl
import time
from urllib.parse import urlencode, urlsplit


def _username():
    value = os.getenv("VOIDCLIPS_IG_USERNAME", "").strip().lower()
    return value if re.fullmatch(r"[a-z0-9_][a-z0-9_.]{0,29}", value) else ""


USERNAME = _username()
_RECEIPTS = Path(__file__).resolve().parent.parent / ".studio" / "publish-receipts"
_HOSTS = {"instagram": "graph.instagram.com", "facebook": "graph.facebook.com"}
_NETWORK_ERRORS = (HTTPException, OSError, ValueError, RecursionError)


def _valid_link(link):
    owner = rf"(?:{re.escape(USERNAME)}/)?" if USERNAME else ""
    return re.fullmatch(
        rf"https://(?:www\.)?instagram\.com/{owner}(?:reel|p)/[A-Za-z0-9_-]{{1,64}}/?", link
    )


class PublishError(RuntimeError):
    """Safe for the UI. Do not expose upstream responses, URLs or authentication data."""


class UncertainPublishError(PublishError):
    """A Reel may already be live. Block further submissions pending review."""


class DuplicateCaptionError(UncertainPublishError):
    """The target account already has a recent post with this caption."""


class _TransientError(PublishError):
    """Temporary failure. Never retry a write, even after a connection failure."""


def _config():
    if not USERNAME:
        raise PublishError("Set VOIDCLIPS_IG_USERNAME to your Instagram username without @ and restart Studio.")
    mode = os.getenv("VOIDCLIPS_IG_MODE", "instagram").strip().lower()
    uid = os.getenv("VOIDCLIPS_IG_USER_ID", "").strip()
    token = os.getenv("VOIDCLIPS_IG_TOKEN", "").strip()
    version = os.getenv("VOIDCLIPS_IG_VERSION", "v27.0").strip()
    if mode not in _HOSTS or not re.fullmatch(r"v[0-9]{1,2}\.0", version):
        raise PublishError("Check VOIDCLIPS_IG_MODE and VOIDCLIPS_IG_VERSION.")
    if not re.fullmatch("[0-9]+", uid) or not re.fullmatch("[!-~]+", token):
        raise PublishError("Set VOIDCLIPS_IG_USER_ID and VOIDCLIPS_IG_TOKEN to enable publishing.")
    return mode, uid, token, version


def status() -> dict:
    """Read local settings only. The account is verified at publish time."""
    mode = os.getenv("VOIDCLIPS_IG_MODE", "instagram").strip().lower()
    result = dict(username=USERNAME, mode=mode if mode in _HOSTS else "",
                  requires_video_url=mode != "facebook")
    try:
        mode, _, _, _ = _config()
    except PublishError as error:
        return dict(result, configured=False, detail=str(error))
    result.update(mode=mode,requires_video_url=mode!="facebook")
    method = "Hosted HTTPS video" if mode == "instagram" else "Local MP4 upload"
    return dict(result, configured=True, detail=f"{method}. Account checked before upload.")


def _request(host, path, token, *, fields=None, limit=None, form=None, video=None):
    """One non-redirecting HTTPS request. Credentials never appear in URLs or errors."""
    headers = {"Authorization": "Bearer " + token}
    body = None
    if fields:
        query = {"fields": fields}
        if limit is not None:
            query["limit"] = limit
        path += "?" + urlencode(query)
    elif form:
        body = urlencode(form).encode("ascii")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif video is not None:
        body = video
        size = str(os.fstat(video.fileno()).st_size)
        headers = {"Authorization": "OAuth " + token, "offset": "0", "file_size": size,
                   "Content-Type": "application/octet-stream", "Content-Length": size}
    try:
        with closing(HTTPSConnection(host, timeout=180 if video else 30)) as connection:
            connection.request("POST" if body is not None else "GET", path, body, headers)
            response = connection.getresponse()
            if response.status == 429:
                raise PublishError("Meta has limited requests. Check the connection again later.")
            if response.status in (408, 500, 502, 503, 504):
                raise _TransientError("Meta is temporarily unavailable.")
            # A page of captions can include thousands of JSON-escaped characters.
            payload = json.loads(response.read(1048576))
            if isinstance(payload, dict):
                if 200 <= response.status < 300 and "error" not in payload:
                    return payload
                error = payload.get("error")
                code = error.get("code") if isinstance(error, dict) else None
                if code == 190:
                    raise PublishError("Meta rejected the access token. Renew it and restart Studio.")
                if isinstance(error, dict) and error.get("is_transient") is True:
                    raise _TransientError("Meta is temporarily unavailable.")
                if type(code) is int:
                    raise PublishError(f"Meta rejected the request (code {code}). Check the app and permissions.")
            raise PublishError("Unexpected response from Meta. Check the configured account and app.")
    except _NETWORK_ERRORS:
        raise _TransientError("Could not confirm the request with Meta. Check connectivity.") from None


def _graph(mode, version, token):
    """Keep one configuration for the entire attempt. Never retry a POST."""
    def graph(resource, **kwargs):
        delays = iter((1, 3) if kwargs.get("fields") else ())
        while True:
            try:
                return _request(_HOSTS[mode], f"/{version}/{resource}", token, **kwargs)
            except _TransientError:
                delay = next(delays, None)
                if delay is None:
                    raise
                time.sleep(delay)
    return graph


class _PublicHTTPS(HTTPSConnection):
    """Pin a public IP for this transfer while authenticating the original TLS hostname."""

    def connect(self):
        addresses = socket.getaddrinfo(self.host, 443, socket.AF_INET, socket.SOCK_STREAM)
        if not addresses or not all(ip_address(a[4][0]).is_global and
                                    not ip_address(a[4][0]).is_multicast for a in addresses):
            raise PublishError("The MP4 must be on a publicly reachable HTTPS host.")
        with socket.create_connection(addresses[0][4], timeout=self.timeout) as sock:
            self.sock = ssl.create_default_context().wrap_socket(sock, server_hostname=self.host)


def _verify_url(url: str, size: int, approved: str) -> None:
    """Compare the hosted MP4 to the reviewed file. Never proxy the access token."""
    try:
        loc = urlsplit(url)
        if (loc.scheme != "https" or not loc.hostname or loc.port not in (None, 443)
                or loc.username is not None or loc.fragment or not url.isascii()
                or re.search(r"[\s\\\x00-\x1f\x7f]", url)):
            raise PublishError("Enter a direct HTTPS URL for the reviewed MP4.")
        with closing(_PublicHTTPS(loc.hostname, timeout=30)) as connection:
            connection.request("GET", (loc.path or "/") + ("?" + loc.query if loc.query else ""))
            response = connection.getresponse()
            if response.status != 200:
                raise PublishError("The file must load directly without a redirect or login.")
            total = 0
            digest = hashlib.sha256()
            while chunk := response.read(262144):
                total += len(chunk)
                if total > size:
                    break
                digest.update(chunk)
            if total != size or digest.hexdigest() != approved:
                raise PublishError("The hosted video differs from the approved MP4.")
    except _NETWORK_ERRORS:
        raise PublishError("Could not verify the hosted MP4. Check the public HTTPS URL.") from None


def _id(data):
    value = str(data.get("id", ""))
    if not re.fullmatch("[0-9]+", value):
        raise PublishError("Meta did not return a media ID.")
    return value


def _check_recent(graph, uid, caption):
    items = graph(f"{uid}/media", fields="id,caption", limit=25).get("data")
    if not isinstance(items, list):
        raise PublishError("Could not check recent Instagram posts. Upload canceled.")
    for item in items:
        if not isinstance(item, dict) or not re.fullmatch("[0-9]+", str(item.get("id", ""))):
            raise PublishError("Could not check recent Instagram posts. Upload canceled.")
        previous = item.get("caption")
        if previous is None:
            continue
        if not isinstance(previous, str):
            raise PublishError("Could not check recent Instagram posts. Upload canceled.")
        if " ".join(previous.split()).casefold() == " ".join(caption.split()).casefold():
            raise DuplicateCaptionError(
                f"A recent post on @{USERNAME} already has this caption. Check the profile before posting."
            )


def _permalink(graph, media_id):
    media = graph(media_id, fields="id,username,permalink")
    link = media.get("permalink")
    if (str(media.get("id")) == media_id and str(media.get("username", "")).lower() == USERNAME
            and isinstance(link, str) and _valid_link(link)):
        return link
    return ""


def resolve_permalink(media_id: str) -> str:
    """Read only. Never create a replacement post when a permalink is missing."""
    media_id = _id({"id": media_id})
    mode, _, token, version = _config()
    return _permalink(_graph(mode, version, token), media_id)


def _marker(digest):
    if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
        raise PublishError("Invalid approved MP4 digest.")
    return _RECEIPTS / f"{digest}.json"


def receipt_for(digest: str) -> dict | None:
    """Offline restart recovery. A torn or unreadable receipt still blocks a repost."""
    pending = dict(state="unconfirmed", container="", id="", permalink="")
    try:
        record = json.loads(_marker(digest).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError):
        return pending
    if (not isinstance(record, dict) or record.get("username") != USERNAME
            or record.get("digest", digest) != digest):
        return pending
    try:
        pending["container"] = _id({"id": record.get("container")})
        if record.get("state") != "published":
            return pending
        media_id = _id(record)
    except PublishError:
        return pending
    link = record.get("permalink")
    # Legacy receipts predate verification of the media ID and owner.
    if record.get("verified") is not True or not isinstance(link, str) or not _valid_link(link):
        link = ""
    return dict(pending, state="published", id=media_id, permalink=link)


def _write_receipt(path, mode, receipt):
    with path.open(mode, encoding="utf-8") as out:
        json.dump(receipt, out)
        out.flush()
        os.fsync(out.fileno())


def _reserve(marker, receipt):
    """Only the process that creates and flushes this file may submit the Reel."""
    try:
        _write_receipt(marker, "x", receipt)
    except FileExistsError:
        raise UncertainPublishError("Another publication attempt already exists. Check the profile.") from None
    except OSError:
        raise PublishError("Could not save the attempt record. No publish request was sent.") from None


def _save_published(marker, receipt, result):
    """The Graph acknowledgment is authoritative even if local storage fails."""
    try:
        temp = marker.with_suffix(".tmp")
        _write_receipt(temp, "w", dict(receipt, **result, state="published", verified=bool(result["permalink"])))
        temp.replace(marker)
    except OSError:
        # Preserve the original reservation. Let the caller save the confirmed ID.
        pass


def publish(video: Path, caption: str, progress: Callable[[float], None],
            on_container: Callable[[str], None], video_url: str = "",
            *, ai_generated: bool = False, expected_digest: str | None = None,
            before_publish: Callable[[], None] | None = None) -> dict:
    """Caller must gate this action on explicit approval of this video and caption.

    The optional before_publish callback must raise if approval is no longer valid.
    """
    mode, uid, token, version = _config()
    if not isinstance(caption, str) or not caption.strip():
        raise PublishError("Add a caption before publishing.")
    if len(caption) > 2200:
        raise PublishError("Shorten the caption to at most 2,200 characters.")
    if mode == "instagram" and not video_url:
        raise PublishError("Instagram Login needs a public HTTPS URL for the approved MP4.")
    if mode == "facebook" and video_url:
        raise PublishError("Local upload mode takes only the approved MP4. Clear the URL.")
    if not video.is_file() or video.suffix.lower() != ".mp4" or not video.stat().st_size:
        raise PublishError("The reviewed MP4 is missing or empty.")

    graph = _graph(mode, version, token)

    with video.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        if expected_digest is not None and digest != expected_digest:
            raise PublishError("The MP4 changed after approval. Review the new file before publishing.")
        try:
            _RECEIPTS.mkdir(exist_ok=True, parents=True)
        except OSError:
            raise PublishError("Could not open the publication records. Upload canceled.") from None
        marker = _marker(digest)
        if receipt_for(digest) is not None:
            raise UncertainPublishError("This MP4 already has a publication attempt. Check the profile.")
        if mode == "instagram":
            account = graph("me", fields="user_id,username")
            account_id = account.get("user_id")
        else:
            account = graph(uid, fields="id,username")
            account_id = account.get("id")
        if str(account_id) != uid or str(account.get("username", "")).lower() != USERNAME:
            raise PublishError(f"The configured account does not match @{USERNAME}. Upload canceled.")
        _check_recent(graph, uid, caption)
        checked_at = time.monotonic()
        progress(.1)
        form = dict(media_type="REELS", caption=caption, share_to_feed="true")
        if ai_generated:
            form["is_ai_generated"] = "true"
        if video_url:
            _verify_url(video_url, os.fstat(stream.fileno()).st_size, digest)
            form["video_url"] = video_url
        else:
            form["upload_type"] = "resumable"
        container = _id(graph(f"{uid}/media", form=form))
        on_container(container)
        progress(.25)
        if not video_url:
            # Do not forward credentials to a response-supplied URI.
            result = _request("rupload.facebook.com", f"/ig-api-upload/{version}/{container}",
                              token, video=stream)
            if result.get("success") is not True:
                raise PublishError("Meta did not accept the video upload.")

    receipt = dict(username=USERNAME, container=container, digest=digest, state="unconfirmed")
    for attempt in range(6):
        if attempt:
            time.sleep(60)
        progress(.5 + .06 * attempt)
        state = graph(container, fields="status_code").get("status_code")
        if state == "FINISHED":
            break
        if state == "PUBLISHED":
            _reserve(marker, receipt)
            raise UncertainPublishError("Meta says this container is already published. Check the profile.")
        if state != "IN_PROGRESS":
            raise PublishError("Meta could not process this Reel. Check the video and permissions.")
    else:
        raise PublishError("Processing is still pending after five minutes. No publish request was sent.")

    # Approval can change while Meta processes the upload. Do all interruptible
    # validation before reserving the final request, never between reserve and POST.
    progress(.86)
    if time.monotonic() - checked_at >= 60:
        _check_recent(graph, uid, caption)
    if before_publish is not None:
        before_publish()
    _reserve(marker, receipt)
    try:
        media_id = _id(graph(f"{uid}/media_publish", form={"creation_id": container}))
    except PublishError:
        raise UncertainPublishError("Publication unconfirmed. Check Instagram before taking further action.") from None

    # Persist the ID immediately. A crash during permalink lookup must never
    # turn a confirmed post back into a candidate for publishing.
    result = {"id": media_id, "permalink": ""}
    _save_published(marker, receipt, result)
    try:
        result["permalink"] = _permalink(graph, media_id)
    except PublishError:
        pass
    if result["permalink"]:
        _save_published(marker, receipt, result)
    return result
