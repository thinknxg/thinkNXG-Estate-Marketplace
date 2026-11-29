"""HMAC request signing shared by the marketplace hub and thinkNXG Estate (thinknxg_estate/marketplace/signing.py).

    canonical = METHOD \\n PATH \\n TIMESTAMP \\n NONCE \\n SHA256_HEX(BODY)
    signature = HEX(HMAC_SHA256(secret, canonical))

Headers sent with every signed request:

    X-TNXG-Key            API key (hub requests) or installation ID (webhooks to the ERP)
    X-TNXG-Timestamp      Unix seconds; requests outside the tolerance window are refused
    X-TNXG-Nonce          Idempotency key; a repeated key returns the first response
    X-TNXG-Signature      as above

thinkNXG Estate keeps a copy of this module; both apps test the same signature vector.
"""

import hashlib
import hmac
import time
from urllib.parse import urlparse

VERSION = "1"


def body_hash(body):
	if isinstance(body, str):
		body = body.encode()
	return hashlib.sha256(body or b"").hexdigest()


def canonical(method, path, timestamp, nonce, body):
	return "\n".join([method.upper(), path, str(timestamp), nonce or "", body_hash(body)])


def sign(secret, method, path, timestamp, nonce, body):
	return hmac.new(secret.encode(), canonical(method, path, timestamp, nonce, body).encode(),
	                hashlib.sha256).hexdigest()


def verify(secret, signature, method, path, timestamp, nonce, body, tolerance=300, now=None):
	"""True when the signature matches and the timestamp is fresh. Constant-time comparison."""
	try:
		ts = int(timestamp)
	except (TypeError, ValueError):
		return False
	now = int(now if now is not None else time.time())
	if abs(now - ts) > tolerance:
		return False
	expected = sign(secret, method, path, ts, nonce, body)
	return hmac.compare_digest(expected, str(signature or ""))


def signed_headers(key, secret, method, url, body, nonce=None, now=None):
	ts = int(now if now is not None else time.time())
	path = urlparse(url).path
	return {
		"X-TNXG-Key": key, "X-TNXG-Timestamp": str(ts), "X-TNXG-Nonce": nonce or "",
		"X-TNXG-Signature": sign(secret, method, path, ts, nonce, body), "X-TNXG-Signing-Version": VERSION,
		"Content-Type": "application/json",
	}
