"""User — an account that can authenticate.

Users are immutable in this API (one row per user, never updated), so a plain
dataclass over an append-only `users` table.
"""

from dataclasses import dataclass
from datetime import datetime


@dataclass
class User:
    id: str
    email: str
    password_hash: str  # never serialized; kept for authentication
    full_name: str
    created_at: datetime
