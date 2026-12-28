"""Opt-in delivery of the public opening to a bound QQ group."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from src.bots.bridge_core.projection_sync import sync_stream_key
from src.bots.onebot.codec import is_action_failure
from src.bots.qq.transport import OneBotActionNotDelivered


class QQOpeningDelivery:
    def __init__(self, store, api, send_text, reply_delay, logger) -> None:
        self._store = store
        self._api = api
        self._send_text = send_text
        self._reply_delay = reply_delay
        self._logger = logger
        self._wake = asyncio.Event()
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

    def request(self, group_id: str, game_key: str, version: str) -> None:
        if self._records is None:
            raise OSError("QQ opening delivery history is unavailable")
        key = sync_stream_key(group_id, game_key)
        state = self._records.get(key, {}).get("state", "pending")
        if state == "sent":
            return
        self._save(key, state, version)
        self._wake.set()

    def _save(self, key: str, state: str, version: str) -> None:
        records = self._records.copy()
        if state:
            records[key] = {"state": state, "version": version}
        else:
            records.pop(key, None)
        temp = self._path.with_suffix(".tmp")
        temp.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
        temp.replace(self._path)
        self._records = records

    async def run(self, interval: float) -> None:
        while True:
            self._wake.clear()
            await self.sync()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=interval)
            except asyncio.TimeoutError:
                pass

    async def sync(self) -> None:
        if not self._records:
            return
        for group_id, group in list(self._store.groups.items()):
            game_key = group.get("game_key")
            version = group.get("binding_version", "")
            if not game_key or not version or not group.get("gm_uid"):
                continue
            key = sync_stream_key(group_id, game_key)
            pending = {"state": "pending", "version": version}
            if self._records.get(key) != pending:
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
        if not isinstance(round_number, int):
            return
        version = pending["version"]
        if round_number > 1:
            self._save(key, "", version)
            return

        # Use only public round-zero narration. The GM-scoped response can
        # contain private fields elsewhere, even for the same round.
        rounds = (detail.get("recap") or {}).get("recent_rounds") or []
        opening = next(
            (entry.get("gm_response") for entry in rounds if entry.get("round") == 0), "",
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
        except OneBotActionNotDelivered:
            self._save(key, "pending", self._records[key]["version"])
            raise
        if result.get("status") == "async":
            self._logger.warning("Unconfirmed QQ opening delivery: group=%s", group_id)
        elif is_action_failure(result)[0]:
            self._save(key, "pending", self._records[key]["version"])
            self._logger.warning("QQ opening rejected by OneBot: group=%s", group_id)
        elif result.get("status") == "ok" or result.get("retcode") in (0, "0"):
            self._save(key, "sent", self._records[key]["version"])
        else:
            self._logger.warning("Unconfirmed QQ opening delivery: group=%s", group_id)
