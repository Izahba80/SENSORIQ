"""Gestion du cycle de vie des sessions locales en mémoire."""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass


@dataclass
class _Session:
    """Métadonnées d'une session sans conserver son jeton en clair."""

    created_at: float
    last_activity_at: float
    session_id: str


@dataclass(frozen=True)
class SessionStatus:
    """Échéances partageables avec les clients sans exposer le jeton."""

    session_id: str
    idle_remaining_seconds: float
    absolute_remaining_seconds: float


class LocalSessionManager:
    """Échange un jeton de lancement unique contre une session révocable."""

    def __init__(
        self,
        launch_token: str | None,
        *,
        idle_timeout_seconds: int = 1800,
        absolute_timeout_seconds: int = 43200,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if idle_timeout_seconds <= 0 or absolute_timeout_seconds <= 0:
            raise ValueError("Les durées de session doivent être positives.")
        self.idle_timeout_seconds = idle_timeout_seconds
        self.absolute_timeout_seconds = absolute_timeout_seconds
        self._clock = clock
        self._launch_token_digest = self._digest(launch_token) if launch_token else None
        self._launch_token_consumed = False
        self._sessions: dict[str, _Session] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _digest(token: str) -> str:
        return hashlib.sha256(token.encode("ascii")).hexdigest()

    def exchange(self, launch_token: str) -> str | None:
        """Consomme le jeton de lancement une seule fois et émet une session."""
        if not launch_token.isascii():
            return None
        provided_digest = self._digest(launch_token)
        with self._lock:
            expected_digest = self._launch_token_digest
            if (
                expected_digest is None
                or self._launch_token_consumed
                or not secrets.compare_digest(provided_digest, expected_digest)
            ):
                return None
            self._launch_token_consumed = True
            session_token = secrets.token_urlsafe(32)
            now = self._clock()
            self._sessions[self._digest(session_token)] = _Session(
                now,
                now,
                secrets.token_urlsafe(16),
            )
            return session_token

    def authenticate(self, session_token: str) -> bool:
        """Valide et renouvelle l'inactivité d'une session non expirée."""
        if not session_token.isascii():
            return False
        token_digest = self._digest(session_token)
        with self._lock:
            session = self._sessions.get(token_digest)
            if session is None:
                return False
            now = self._clock()
            if (
                now - session.last_activity_at >= self.idle_timeout_seconds
                or now - session.created_at >= self.absolute_timeout_seconds
            ):
                del self._sessions[token_digest]
                return False
            session.last_activity_at = now
            return True

    def status(self, session_token: str) -> SessionStatus | None:
        """Retourne les échéances d'une session valide sans renouveler son inactivité."""
        if not session_token.isascii():
            return None
        token_digest = self._digest(session_token)
        with self._lock:
            session = self._sessions.get(token_digest)
            if session is None:
                return None
            now = self._clock()
            idle_remaining = self.idle_timeout_seconds - (now - session.last_activity_at)
            absolute_remaining = self.absolute_timeout_seconds - (now - session.created_at)
            if idle_remaining <= 0 or absolute_remaining <= 0:
                del self._sessions[token_digest]
                return None
            return SessionStatus(
                session_id=session.session_id,
                idle_remaining_seconds=idle_remaining,
                absolute_remaining_seconds=absolute_remaining,
            )

    def revoke(self, session_token: str) -> None:
        """Révoque une session si elle existe, sans révéler son état."""
        if not session_token.isascii():
            return
        with self._lock:
            self._sessions.pop(self._digest(session_token), None)
