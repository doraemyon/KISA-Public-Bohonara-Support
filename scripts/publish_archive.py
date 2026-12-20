#!/usr/bin/env python3
"""Publish complete bilingual documents from this repository to Cloudflare D1."""

from base64 import urlsafe_b64decode
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import base64
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import image_notice

import process_notice
import notice_retention
import notice_source
import notice_versions

FILES = {
    "koHtml": "ko/index.html",
    "enHtml": "en/index.html",
    "koText": "ko/notice.txt",
    "enText": "en/notice.txt",
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_json(url: str, token: str, body: bytes | None = None, *, stage: str) -> dict:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (compatible; KISA-Notice-Publisher/1.0)",
    }
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=body, headers=headers)
    for attempt in range(3):
        try:
            with urllib.request.build_opener(NoRedirect()).open(request, timeout=15) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code != 429 and not 500 <= error.code <= 599:
                raise RuntimeError(f"{stage} returned HTTP {error.code}.") from None
            if attempt == 2:
                raise RuntimeError(f"{stage} returned HTTP {error.code}.") from None
        except (OSError, TimeoutError):
            if attempt == 2:
                raise RuntimeError(f"{stage} timed out or could not be reached.") from None
        time.sleep(2 ** attempt)
    raise RuntimeError("Archive request failed.")


MAX_PUBLICATION_BYTES = 1_800_000


def package(payload: dict) -> tuple[str, bytes]:
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if payload.get("kind") == "document" and len(encoded) + len(',"digest":""') + 64 > MAX_PUBLICATION_BYTES:
        # Keep the bilingual pair available even if optional workbooks push an
        # otherwise valid document past the Worker's publication limit.
        for key in ("koHtml", "enHtml"):
            page = payload.get(key, "")
            before, start, rest = page.partition('<section class="table-export" hidden ')
            _, end, after = rest.partition("</section>")
            if start and end:
                payload[key] = before + after
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        print(f"::warning::Omitting oversized table downloads for notice {payload['id']}.")
    digest = sha256(encoded).hexdigest()
    payload["digest"] = digest
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(body) > MAX_PUBLICATION_BYTES:
        raise RuntimeError(f"Archive {payload.get('id', 'index')} exceeds the publication limit.")
    return digest, body


def document(path: Path) -> tuple[str, bytes]:
    meta = json.loads((path / "metadata.json").read_text(encoding="utf-8"))
    if meta.get("notice_id") != path.name or meta.get("translation_status", "complete") != "complete" or meta.get("source_refresh_required"):
        raise RuntimeError(f"Notice {path.name} does not have a complete bilingual record.")
    files = {name: (path / relative).read_text(encoding="utf-8") for name, relative in FILES.items()}
    if not all(text.strip() for text in files.values()):
        raise RuntimeError(f"Notice {path.name} contains an empty page or download.")
    payload = {"kind": "document", "id": path.name, "publishedDate": meta.get("published_date", ""), **files}
    if meta.get("source_restored_at"):
        payload["restoreWithdrawnAt"] = meta["source_restored_at"]
    history = meta.get("revision_history", [])
    if isinstance(history, list):
        for event in reversed(history):
            if isinstance(event, dict) and event.get("published_at"):
                observed = event.get("observed_at", "")
                identity = json.dumps([path.name, observed, event.get("after_sha256", "")], ensure_ascii=False)
                payload["revision"] = {"id": sha256(identity.encode("utf-8")).hexdigest(),
                                       "observedAt": observed, "title": meta["title"],
                                       "notify": event.get("notify_eligible") is True and process_notice.notice_revisions.body_revision(event)
                                                 and not notice_retention.is_archived(meta)
                                                 and process_notice.notice_revisions.same_day_revision(meta.get("published_date"),observed,
                                                     datetime.now(timezone.utc).isoformat())
                                                 and os.environ.get("NOTICE_SILENT","").lower() != "true"}
                if event.get("before_body_sha256") and event.get("after_body_sha256"):
                    payload["revision"].update(beforeBodySha256=event["before_body_sha256"], afterBodySha256=event["after_body_sha256"])
                break
    return package(payload)


def main() -> None:
    origin = urllib.parse.urlsplit(process_notice.required_env("PUBLIC_BASE_URL"))
    if origin.scheme != "https" or not origin.hostname or origin.username or origin.password or origin.path not in ("", "/") or origin.query or origin.fragment:
        raise RuntimeError("PUBLIC_BASE_URL must be the HTTPS origin of the Worker.")
    url = urllib.parse.urlunsplit((origin.scheme, origin.netloc, "/internal/notice-publication", "", ""))
    oidc_url = process_notice.required_env("ACTIONS_ID_TOKEN_REQUEST_URL")
    separator = "&" if "?" in oidc_url else "?"
    jwt = request_json(
        oidc_url + separator + urllib.parse.urlencode({"audience": url}),
        process_notice.required_env("ACTIONS_ID_TOKEN_REQUEST_TOKEN"),
        stage="GitHub OIDC token request",
    )["value"]
    try:
        manifest = request_json(url, jwt, stage="D1 archive manifest")
    except RuntimeError:
        # Only report which fields differ; never log the token or claim values.
        header, encoded, _signature = jwt.split(".")
        claims = json.loads(urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        repository = process_notice.required_env("GITHUB_REPOSITORY")
        expects = {
            "iss": "https://token.actions.githubusercontent.com",
            "aud": url,
            "repository": repository,
            "ref": "refs/heads/main",
            "workflow_ref": repository + "/.github/workflows/publish-notices.yml@refs/heads/main",
            "event_name": process_notice.required_env("GITHUB_EVENT_NAME"),
        }
        checks = [key for key, expected in expects.items() if claims.get(key) != expected]
        now = time.time()
        if not isinstance(claims.get("exp"), int) or claims["exp"] <= now:
            checks.append("exp")
        if not isinstance(claims.get("nbf"), int) or claims["nbf"] > now + 15:
            checks.append("nbf")
        if checks:
            print("::error::Unexpected GitHub OIDC fields: " + ", ".join(checks), flush=True)
        raise
    site = process_notice.SITE_ROOT
    pending: list[bytes] = []
    images: list[bytes] = []
    known_images = set(manifest.get("images", []))
    deferred = set()
    versions: list[bytes] = []
    known_versions = set(manifest.get("versions", []))
    total = 0
    expired = []
    withdrawn = []
    updating = []
    archived_waiting = 0
    for path in sorted((site / "notices").iterdir()):
        if not path.is_dir() or not re.fullmatch(r"[0-9]{1,20}", path.name):
            continue
        metadata = notice_retention.metadata_for(site, path.name)
        if notice_source.withdrawn(metadata):
            withdrawn.append({"id": path.name, "at": metadata["source_withdrawn_at"],
                              "replacementId": metadata.get("replacement_notice_id")})
            continue
        if notice_retention.is_expired(metadata):
            expired.append({"id": path.name, "publishedDate": metadata["published_date"]})
            continue
        if metadata.get("source_refresh_required"):
            if notice_retention.is_archived(metadata):
                archived_waiting += 1
                total += int(path.name in manifest["documents"])
            else:
                updating.append({"id": path.name, "at": metadata["source_hold_at"]})
            continue
        digest, body = document(path)
        total += 1
        notice_images = []
        try:
            for image in image_notice.local_image_paths(path, metadata.get("source_images", [])):
                if f"{path.name}:{image.stem}" in known_images:
                    continue
                raw = image_notice.read_original_image(image)
                extension = image.suffix.removeprefix(".")
                notice_images.append(package({
                    "kind": "image",
                    "id": path.name,
                    "sha256": image.stem,
                    "publishedDate": metadata.get("published_date", ""),
                    "contentType": "image/" + ("jpeg" if extension == "jpg" else extension),
                    "base64": base64.b64encode(raw).decode("ascii"),
                })[1])
        except (OSError, ValueError) as error:
            deferred.add(path.name)
            print(f"::warning::Notice {path.name} is waiting for an original image: {error}", flush=True)
            continue
        images.extend(notice_images)
        if manifest["documents"].get(path.name) != digest:
            pending.append(body)
        for event in metadata.get("revision_history", []) or []:
            if not process_notice.notice_revisions.body_revision(event) or not event.get("published_at") or f"{path.name}:{event.get('observed_at', '')}" in known_versions:
                continue
            saved = notice_versions.previous_version(path, event)
            if saved:
                versions.append(package(saved)[1])
            else:
                print(f"Previous version unavailable for {path.name}: no matching bilingual Git record.", flush=True)

    if not total and not expired and not withdrawn and not updating and not archived_waiting:
        raise RuntimeError("There are no notice records to publish safely.")

    # Never advance the public index until every listed document has been stored.
    for body in images:
        if request_json(url,jwt,body,stage="Original notice image upload").get("ok") is not True:
            raise RuntimeError("Worker did not acknowledge the original image.")
    with ThreadPoolExecutor(max_workers=3) as pool:
        for result in pool.map(lambda body: request_json(url, jwt, body, stage="D1 document upload"), pending):
            if result.get("ok") is not True:
                raise RuntimeError("Worker did not acknowledge the document.")
        for result in pool.map(lambda body: request_json(url, jwt, body, stage="Previous notice version upload"), versions):
            if result.get("ok") is not True:
                raise RuntimeError("Worker did not acknowledge the previous version.")
    # Rebuild from retained records, even if a stale checkout still contains expired files.
    unpublished = deferred.difference(manifest["documents"])
    entries = [entry for entry in process_notice.stored_notice_entries()
               if entry["notice_id"] not in unpublished]
    index = process_notice.render_notice_index(entries)
    digest, body = package({"kind": "index", "html": index})
    unseen_expiry = any(item["id"] not in manifest.get("expired", []) for item in expired)
    cleanup = manifest.get("retentionDay") != notice_retention.today().isoformat() or unseen_expiry
    source_changes = any(manifest.get("withdrawn", {}).get(item["id"]) != item["at"] for item in withdrawn)
    refresh_changes = any(manifest.get("updating", {}).get(item["id"]) != item["at"] for item in updating)
    if cleanup or source_changes or refresh_changes:
        payload = json.loads(body)
        if cleanup:
            payload["expired"] = expired
        if source_changes:
            payload["withdrawn"] = withdrawn
        if refresh_changes:
            payload["updating"] = updating
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(body) > MAX_PUBLICATION_BYTES:
            raise RuntimeError("The retained index and expiry batch exceed the publication limit.")
    if (manifest["index"] != digest or cleanup or source_changes or refresh_changes) and request_json(url, jwt, body, stage="D1 index and retention publication").get("ok") is not True:
        raise RuntimeError("Worker did not acknowledge the index and retention cleanup.")
    print(f"Published {len(pending)} changed bilingual notices; {len(versions)} previous versions; "
          f"{total - len(unpublished)} ready in D1; {len(deferred)} waiting for images.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, KeyError) as error:
        print(f"::error::{error}", flush=True)
        raise SystemExit(1) from None
