"""Internal helpers for the web panel."""

import random
import string
import hashlib

def randomStr(length: int=8):
    """Returns a random alphanumeric string of `length` characters (not cryptographically secure)."""
    return ''.join(random.choices(string.ascii_letters + string.digits, k=length))

def hashStr(text: str) -> str:
    """Returns the SHA-256 hex digest of `text`."""
    return hashlib.sha256(text.encode()).hexdigest()
