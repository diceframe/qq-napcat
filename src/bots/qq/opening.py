"""Opt-in delivery of the public opening to a bound QQ group."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from src.bots.bridge_core.projection_sync import sync_stream_key
from src.bots.onebot.codec import is_action_failure
from src.bots.qq.transport import OneBotActionNotDelivered

_DEFAULT_MAX_REJECTIONS = 3
_DEFAULT_REJECTION_BACKOFF_BASE_SEC = 5.0
_DEFAULT_REJECTION_BACKOFF_MAX_SEC = 60.0


class QQOpeningDelivery:
    def __init__(
        self,
        store,
        api,
        send_text,
        reply_delay,
        logger,
        *,
        max_rejections: int = _DEFAULT_MAX_REJECTIONS,
        rejection_backoff_base_sec: float = _DEFAULT_REJECTION_BACKOFF_BASE_SEC,
        monotonic=time.monotonic,
    ) -> None:
        self._store = store
        self._api = api
        self._send_text = send_text
        self._reply_delay = reply_delay
        self._logger = logger
        self._max_rejections = max(1, int(max_rejections))
        self._rejection_backoff_base_sec = max(0.0, float(rejection_backoff_base_sec))
        self._monotonic = monotonic
        self._wake = asyncio.Event()
        self._rejection_counts: dict[tuple[str, str], int] = {}
        self._retry_after: dict[tuple[str, str], float] = {}
        self._deferred: set[tuple[str, str]] = set()
        # Keep delivery history outside the shared bridge store, which drops
        # per-binding data on unbind and is also used by other adapters.
        self._path = store.path.with_suffix(store.path.suffix + ".openings.json")
        try:
            self._records = self._load()
        except (OSError, ValueError):
            self._logger.exception("Could not read QQ opening delivery history")
            self._records = None

    def _load(self) -> dict[str, dict[str, str]]:
        try:
            records = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        if not isinstance(records, dict) or any(
            not isinstance(record, dict)
            or record.get("state") not in ("pending", "sending", "sent")
            or not isinstance(record.get("version"), str)
            for record in records.values()
        ):
            raise ValueError("Invalid QQ opening delivery history")
        return records

    def request(
        self, group_id: str, game_key: str, version: str, *, wake: bool = True,
    ) -> None:
        if self._records is None:
            raise OSError("QQ opening delivery history is unavailable")
        key = sync_stream_key(group_id, game_key)
        state = self._records.get(key, {}).get("state", "pending")
        if state == "sent":
            return
        self._clear_retry_state(key)
        self._save(key, state, version)
        if wake:
            self._deferred.discard((key, version))
            self._wake.set()
        else:
            self._deferred.add((key, version))

    def release_and_wake(self, group_id: str, game_key: str, version: str) -> None:
        """Allow a deferred binding to sync and wake the background worker."""
        key = sync_stream_key(group_id, game_key)
        self._deferred.discard((key, version))
        self._wake.set()

    def _clear_retry_state(self, key: str) -> None:
        for state_map in (self._rejection_counts, self._retry_after):
            for entry_key in [item for item in state_map if item[0] == key]:
                state_map.pop(entry_key, None)

    def _record_rejection(self, group_id: str, key: str, version: str) -> None:
        attempt_key = (key, version)
        count = self._rejection_counts.get(attempt_key, 0) + 1
        current_version = self._records[key]["version"]
        if current_version != version:
            self._clear_retry_state(key)
            self._save(key, "pending", current_version)
            return
        if count >= self._max_rejections:
            self._clear_retry_state(key)
            self._save(key, "", current_version)
            self._logger.warning(
                "Giving up QQ opening delivery after %d OneBot rejections: group=%s",
                count, group_id,
            )
            return
        self._rejection_counts[attempt_key] = count
        if self._rejection_backoff_base_sec > 0:
            delay = min(
                _DEFAULT_REJECTION_BACKOFF_MAX_SEC,
                self._rejection_backoff_base_sec * (2 ** (count - 1)),
            )
            self._retry_after[attempt_key] = self._monotonic() + delay
        self._save(key, "pending", current_version)

    def _save(self, key: str, state: str, version: str) -> None:
        records = self._records.copy()
        if state:
            records[key] = {"state": state, "version": version}
        else:
            records.pop(key, None)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temp = self._path.with_suffix(self._path.suffix + ".tmp")
        temp.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
        temp.replace(self._path)
        self._records = records

    def _next_wait_timeout(self, interval: float) -> float:
        timeout = interval
        if not self._retry_after:
            return timeout
        now = self._monotonic()
        for deadline in self._retry_after.values():
            remaining = max(0.05, deadline - now)
            if remaining < timeout:
                timeout = remaining
        return timeout

    async def run(self, interval: float) -> None:
        while True:
            self._wake.clear()
            await self.sync()
            try:
                await asyncio.wait_for(
                    self._wake.wait(),
                    timeout=self._next_wait_timeout(interval),
                )
            except asyncio.TimeoutError:
                pass

    async def sync(self) -> None:
        if not self._records:
            return
        now = self._monotonic()
        for group_id, group in list(self._store.groups.items()):
            game_key = group.get("game_key")
            version = group.get("binding_version", "")
            if not game_key or not version or not group.get("gm_uid"):
                continue
            key = sync_stream_key(group_id, game_key)
            pending = {"state": "pending", "version": version}
            if self._records.get(key) != pending:
                continue
            if (key, version) in self._deferred:
                continue
            deadline = self._retry_after.get((key, version))
            if deadline is not None and now < deadline:
                continue
            try:
                await self._sync_group(group_id, group, key, pending)
            except Exception:
                self._logger.warning("QQ opening sync failed: group=%s", group_id, exc_info=True)

    async def _sync_group(
        self, group_id: str, group: dict[str, Any], key: str, pending: dict[str, str],
    ) -> None:
        detail = await self._api.game_detail(group["game_key"], group["gm_uid"])
        if self._store.group(group_id) is not group or self._records.get(key) != pending:
            return
        round_number = detail.get("round_number")
        if not isinstance(round_number, int) or isinstance(round_number, bool):
            return
        version = pending["version"]
        if round_number > 1:
            self._clear_retry_state(key)
            self._save(key, "", version)
            return

        # Use only public round-zero narration. The GM-scoped response can
        # contain private fields elsewhere, even for the same round.
        recap = detail.get("recap")
        rounds = recap.get("recent_rounds") if isinstance(recap, dict) else None
        if not isinstance(rounds, list):
            return
        opening = next(
            (
                entry.get("gm_response")
                for entry in rounds
                if isinstance(entry, dict) and entry.get("round") == 0
            ),
            "",
        )
        if not isinstance(opening, str) or not opening.strip():
            return
        await self._reply_delay()
        if self._store.group(group_id) is not group or self._records.get(key) != pending:
            return

        # Reserve before sending. OneBot cannot safely replay an action whose
        # acknowledgement was lost, so only a definite failure clears this.
        self._save(key, "sending", version)
        try:
            result = await self._send_text(group_id, opening.strip())
        except OneBotActionNotDelivered as exc:
            if exc.rejected:
                self._record_rejection(group_id, key, version)
            else:
                self._save(key, "pending", self._records[key]["version"])
            raise
        if not isinstance(result, dict):
            self._logger.warning("Unconfirmed QQ opening delivery: group=%s", group_id)
            return
        status = str(result.get("status") or "").strip().lower()
        if status == "async":
            self._logger.warning("Unconfirmed QQ opening delivery: group=%s", group_id)
        elif is_action_failure(result)[0]:
            self._record_rejection(group_id, key, version)
            self._logger.warning("QQ opening rejected by OneBot: group=%s", group_id)
        elif status == "ok" or result.get("retcode") in (0, "0"):
            self._clear_retry_state(key)
            self._save(key, "sent", self._records[key]["version"])
        else:
            self._logger.warning("Unconfirmed QQ opening delivery: group=%s", group_id)
