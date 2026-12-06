import json
from hashlib import sha256


def normalize_content(content_type: str, content: str | None) -> str | None:
    if content is None:
        return None

    if content_type.strip().lower() == "json":
        parsed = json.loads(content)
        return json.dumps(parsed, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)

    return content.replace("\r\n", "\n").replace("\r", "\n")


def content_sha256(content: str | None) -> str | None:
    if content is None:
        return None
    return sha256(content.encode("utf-8")).hexdigest()
