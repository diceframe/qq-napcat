"""Regression tests for v1.7.0 roster, avatar authz, slash handling, and extension context."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.bots.bridge_core.store import JsonBridgeStore
from src.bots.qq.adapter import QQTRPGAdapter


@pytest.mark.asyncio
async def test_extension_context_hides_gm_uid_for_non_gm_and_exposes_bound_groups(tmp_path):
    store = JsonBridgeStore(tmp_path / "sessions.json")
    await store.bind_group(
        "g100",
        "web|g|1",
        "gm_qq",
        "secret_gm_uid",
        roster=[{"user_id": "p1", "character_name": "阿岚"}],
        language="zh-CN",
    )
    await store.bind_player("g100", "u1_qq", "p1")

    api = MagicMock()
    api.apply_bridge_extensions = AsyncMock(return_value={"handled": False, "payload": {}, "outputs": []})
    sender = MagicMock()
    sender.send_group_text = AsyncMock(return_value={"status": "ok"})
    sender.send_private_text = AsyncMock(return_value={"status": "ok"})
    adapter = QQTRPGAdapter(api, store, sender)

    await adapter._apply_message_extensions(
        message_type="group",
        stream_id="g100",
        platform_user_id="u1_qq",
        text="/shop",
        mentioned_bot=True,
    )
    player_payload = api.apply_bridge_extensions.await_args_list[-1].args[1]
    assert player_payload["is_gm"] is False
    assert player_payload["gm_uid"] == ""

    await adapter._apply_message_extensions(
        message_type="private",
        stream_id="gm_qq",
        platform_user_id="gm_qq",
        text="/shop manage",
        mentioned_bot=False,
    )
    private_payload = api.apply_bridge_extensions.await_args_list[-1].args[1]
    assert private_payload["bound_groups"][0]["game_key"] == "web|g|1"
    assert private_payload["bound_groups"][0]["is_gm"] is True


@pytest.mark.asyncio
async def test_slash_commands_and_avatar_authz(tmp_path):
    store = JsonBridgeStore(tmp_path / "sessions.json")
    await store.bind_group(
        "g100",
        "web|g|1",
        "gm_qq",
        "gm_uid",
        roster=[
            {"user_id": "p1", "character_name": "阿岚"},
            {"user_id": "p2", "character_name": "林风"},
        ],
        language="zh-CN",
    )
    await store.bind_player("g100", "u1_qq", "p1")

    api = MagicMock()
    api.action = AsyncMock(return_value={"narration": "ok"})
    api.game_detail = AsyncMock(return_value={"economy_proposals": [], "solo_mode": False, "multiplayer": {}})
    api.characters = AsyncMock(return_value={
        "players": [
            {"user_id": "p1", "character_name": "阿岚", "character_sheet": {"hp": 10, "max_hp": 10, "gold": 5}},
            {"user_id": "p2", "character_name": "林风", "character_sheet": {"hp": 10, "max_hp": 10, "gold": 5}},
        ],
    })
    api.generate_image = AsyncMock(return_value={"ok": True, "asset_id": "img_1"})
    api.update_character = AsyncMock(return_value={"ok": True})

    sender = MagicMock()
    sender.send_group_text = AsyncMock(return_value={"status": "ok"})
    sender.send_private_text = AsyncMock(return_value={"status": "ok"})
    sender.send_group_image = None
    sender.send_private_image = None
    adapter = QQTRPGAdapter(api, store, sender)

    # Unclaimed user cannot generate avatar for anyone
    await adapter._handle_command("g100", "stranger_qq", "/生成头像 阿岚")
    api.generate_image.assert_not_awaited()

    # Claimed player cannot generate avatar for someone else
    await adapter._handle_command("g100", "u1_qq", "/生成头像 林风")
    api.generate_image.assert_not_awaited()

    # Built-in slash command /状态 works without falling into unknown slash rejection
    await adapter._handle_command("g100", "u1_qq", "/状态")
    api.characters.assert_awaited()
    assert "未识别该斜杠指令" not in sender.send_group_text.await_args_list[-1].args[1]

    # /me RP passes through to action
    await adapter._handle_command("g100", "u1_qq", "/me 推开旅馆木门")
    api.action.assert_awaited_once()
