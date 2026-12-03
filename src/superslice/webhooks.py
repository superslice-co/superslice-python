from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any, Dict, List, Optional, Union

from .errors import SignatureVerificationError


class Webhooks:
    """Callback signature check. Needs no API key: `Webhooks.verify(...)` works without a client."""

    @staticmethod
    def verify(
        secret: str,
        signature_header: Optional[str],
        raw_body: Union[bytes, str],
        *,
        tolerance_seconds: int = 300,
        now: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Check the Superslice-Signature header against the raw request bytes.

        Returns the parsed event, or raises SignatureVerificationError.
        Pass the body exactly as received, before any JSON parsing.
        """
        body = raw_body.encode("utf-8") if isinstance(raw_body, str) else raw_body
        t: Optional[int] = None
        signatures: List[str] = []
        for part in (signature_header or "").split(","):
            key, _, value = part.strip().partition("=")
            if key == "t" and value.isascii() and value.isdigit():
                t = int(value)
            elif key == "v1" and value:
                signatures.append(value)
        if t is None or not signatures:
            raise SignatureVerificationError("malformed Superslice-Signature header")
        if abs((time.time() if now is None else now) - t) > tolerance_seconds:
            raise SignatureVerificationError("timestamp outside the tolerance")
        expected = hmac.new(secret.encode("utf-8"), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
        if not any(hmac.compare_digest(s.encode(), expected.encode()) for s in signatures):
            raise SignatureVerificationError("no signature matches")
        event: Dict[str, Any] = json.loads(body.decode("utf-8"))
        return event

    unwrap = verify
