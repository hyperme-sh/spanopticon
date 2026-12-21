"""Stage private startup nightly fixtures under $TMPDIR/startup-owner-fixture."""
from __future__ import annotations

import base64
import gzip
import io
import json
import os
import stat
import tarfile
from pathlib import Path
from typing import Any

_PRIVATE_MODE = stat.S_IRUSR | stat.S_IWUSR
_DIR_MODE = stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR
_FIXTURE_PATH_KEYS = (
    "broker_token_file",
    "same_email_token_file",
    "consumer_key_file",
    "state_dir",
)
_BUNDLE_SUBDIRS = {"identity": "identity", "consumers": "consumers"}
_ENV_PATH_KEYS = frozenset({
    "STARTUP_IDENTITY_CONFIG_FILE",
    "STARTUP_USER_TOKEN_FILE",
    "STARTUP_AUTH_TOKEN_FILE",
    "STARTUP_ACL_TOKEN_FILE",
    "STARTUP_KEYCLOAK_ADMIN_TOKEN_FILE",
    "STARTUP_ENTRA_CLIENT_SECRET_FILE",
})


def _safe_relative_path(relative: str) -> str:
    value = relative.strip().replace("\\", "/")
    if not value or value.startswith("/") or ".." in Path(value).parts:
        raise ValueError(f"path refused: {relative}")
    return value


def _decode_file_entry(value: Any) -> bytes:
    if isinstance(value, str):
        return value.encode()
    if isinstance(value, dict) and isinstance(value.get("base64"), str):
        return base64.b64decode(value["base64"], validate=True)
    raise ValueError("file entry refused")


def _parse_json_bundle(raw: bytes, *, consumers: bool) -> tuple[dict, dict[str, bytes]]:
    data = json.loads(raw)
    if isinstance(data, dict) and ("fixture" in data or "consumers" in data or "files" in data):
        document_key = "consumers" if consumers else "fixture"
        if document_key not in data:
            raise ValueError(f"bundle missing {document_key}")
        document = data[document_key]
        files = {k: _decode_file_entry(v) for k, v in (data.get("files") or {}).items()}
        return document, files
    if not isinstance(data, dict):
        raise ValueError("bundle document must be a JSON object")
    return data, {}


def _extract_tar_gz(raw: bytes) -> dict[str, bytes]:
    extracted: dict[str, bytes] = {}
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as gzipped:
        with tarfile.open(fileobj=gzipped, mode="r:") as archive:
            for member in archive.getmembers():
                if not member.isfile():
                    continue
                name = member.name.replace("\\", "/").lstrip("./")
                _safe_relative_path(name)
                payload = archive.extractfile(member)
                if payload is None:
                    raise ValueError(f"archive member unreadable: {name}")
                content = payload.read(2_000_000)
                if len(content) >= 2_000_000:
                    raise ValueError(f"archive member too large: {name}")
                extracted[name] = content
    return extracted


def decode_bundle(payload: str, *, consumers: bool) -> tuple[dict, dict[str, bytes]]:
    raw = base64.b64decode(payload.strip(), validate=True)
    if raw[:2] == b"\x1f\x8b":
        files = _extract_tar_gz(raw)
        manifest = "consumers.json" if consumers else "fixture.json"
        if manifest not in files:
            raise ValueError(f"{manifest} missing from bundle archive")
        document = json.loads(files.pop(manifest))
        return document, files
    return _parse_json_bundle(raw, consumers=consumers)


def materialize_files(root: Path, files: dict[str, bytes]) -> None:
    for relative, content in files.items():
        safe = _safe_relative_path(relative)
        target = root / safe
        target.parent.mkdir(mode=_DIR_MODE, parents=True, exist_ok=True)
        target.write_bytes(content)
        target.chmod(_PRIVATE_MODE)


def _resolve_under_root(root: Path, value: str) -> Path:
    path = Path(value)
    root_resolved = root.resolve()
    if path.is_absolute():
        resolved = path.resolve(strict=False)
        if resolved != root_resolved and root_resolved not in resolved.parents:
            raise ValueError(f"path outside staging root: {value}")
        return resolved
    return (root_resolved / _safe_relative_path(value)).resolve()


def absolutize_document_paths(root: Path, document: dict) -> dict:
    staged = json.loads(json.dumps(document))
    for key in _FIXTURE_PATH_KEYS:
        if key not in staged:
            continue
        staged[key] = str(_resolve_under_root(root, str(staged[key])))
    environment = staged.get("environment")
    if isinstance(environment, dict):
        for key in _ENV_PATH_KEYS:
            value = environment.get(key)
            if isinstance(value, str) and value.strip():
                environment[key] = str(_resolve_under_root(root, value))
    return staged


def collect_manifest_paths(document: dict) -> list[str]:
    paths: list[str] = []
    for key in _FIXTURE_PATH_KEYS:
        if key in document:
            paths.append(str(document[key]))
    environment = document.get("environment") or {}
    for key in _ENV_PATH_KEYS:
        value = environment.get(key)
        if isinstance(value, str) and value.strip():
            paths.append(value)
    return paths


def required_file_paths(kind: str, document: dict) -> list[str]:
    environment = document.get("environment") or {}
    paths: list[str] = []
    config_file = environment.get("STARTUP_IDENTITY_CONFIG_FILE")
    if config_file:
        paths.append(str(config_file))
    if kind == "identity":
        paths.append(str(document["broker_token_file"]))
    else:
        paths.extend([
            str(document["broker_token_file"]),
            str(document["same_email_token_file"]),
            str(document["consumer_key_file"]),
        ])
    return paths


def ensure_referenced_files(root: Path, kind: str, document: dict) -> None:
    for reference in required_file_paths(kind, document):
        target = _resolve_under_root(root, reference)
        if not target.is_file():
            raise ValueError(f"missing staged file: {reference}")
    state_dir = document.get("state_dir")
    if state_dir:
        path = _resolve_under_root(root, str(state_dir))
        path.mkdir(mode=_DIR_MODE, parents=True, exist_ok=True)


def _write_manifest(root: Path, name: str, document: dict) -> None:
    target = root / name
    target.write_bytes(json.dumps(document, sort_keys=True).encode())
    target.chmod(_PRIVATE_MODE)


def bundle_files_root(staging_root: Path, kind: str) -> Path:
    if kind not in _BUNDLE_SUBDIRS:
        raise ValueError("unknown bundle kind")
    return staging_root / _BUNDLE_SUBDIRS[kind]


def stage_bundle(
    root: Path,
    payload: str,
    *,
    manifest_name: str,
    kind: str,
) -> None:
    bundle_root = bundle_files_root(root, kind)
    bundle_root.mkdir(mode=_DIR_MODE, parents=True, exist_ok=True)
    document, files = decode_bundle(payload, consumers=(kind == "consumers"))
    if manifest_name == "fixture.json":
        files.pop("fixture.json", None)
    else:
        files.pop("consumers.json", None)
    materialize_files(bundle_root, files)
    ensure_referenced_files(bundle_root, kind, document)
    document = absolutize_document_paths(bundle_root, document)
    ensure_referenced_files(bundle_root, kind, document)
    _write_manifest(root, manifest_name, document)


def stage(env: dict | None = None) -> Path:
    environment = os.environ if env is None else env
    tmp = (environment.get("TMPDIR") or "").strip()
    if not tmp:
        raise ValueError("TMPDIR required for startup fixture staging")
    identity_payload = environment.get("STARTUP_IDENTITY_FIXTURE_BUNDLE", "").strip()
    consumers_payload = environment.get("STARTUP_CONSUMERS_FIXTURE_BUNDLE", "").strip()
    if not identity_payload or not consumers_payload:
        raise ValueError(
            "Startup nightly refused: STARTUP_IDENTITY_FIXTURE_BUNDLE and "
            "STARTUP_CONSUMERS_FIXTURE_BUNDLE must be provisioned on the "
            "test GitHub Environment (Key Vault sync)."
        )
    root = Path(tmp).resolve(strict=True) / "startup-owner-fixture"
    root.mkdir(mode=_DIR_MODE, parents=True, exist_ok=True)
    stage_bundle(root, identity_payload, manifest_name="fixture.json", kind="identity")
    stage_bundle(root, consumers_payload, manifest_name="consumers.json", kind="consumers")
    return root


def main() -> int:
    stage()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())