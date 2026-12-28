"""NapCat / SnowCatQQ / SnowLuma / Lagrange OneBot v11/v12 WebSocket 传输适配。"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from src.bots.onebot.models import OneBotTransportConfig
from src.bots.onebot.transport import OneBotTransport
from src.bots.qq.config import QQBotConfig


class OneBotActionNotDelivered(RuntimeError):
    """The action was rejected or could not be sent."""


class NapCatTransport(OneBotTransport):
    """兼容既有 ``NapCatTransport(QQBotConfig, on_payload)`` 契约的通用 OneBot v11/v12 驱动。"""

    def __init__(
        self,
        config: QQBotConfig | OneBotTransportConfig,
        on_payload: Callable[[dict[str, Any]], Awaitable[None]],
    ) -> None:
        self.qq_config = config if isinstance(config, QQBotConfig) else None
        transport_config = (
            config.to_onebot_config()
            if isinstance(config, QQBotConfig)
            else config
        )
        super().__init__(
            transport_config,
            on_payload,
            logger=logging.getLogger("trpg.qq.transport"),
        )

    async def call(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if not self.connected:
            raise OneBotActionNotDelivered("OneBot WebSocket is not connected")
        return await super().call(action, params)

    @staticmethod
    def _raise_if_failed(action: str, payload: dict[str, Any]) -> None:
        try:
            OneBotTransport._raise_if_failed(action, payload)
        except RuntimeError as exc:
            if payload.get("status") == "async":
                raise
            raise OneBotActionNotDelivered(str(exc)) from exc
