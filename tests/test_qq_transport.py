import pytest

from src.bots.onebot.models import OneBotTransportConfig
from src.bots.qq.transport import NapCatTransport, OneBotActionNotDelivered


def test_napcat_transport_raises_on_failed_action_response():
    with pytest.raises(OneBotActionNotDelivered, match="发送失败") as exc_info:
        NapCatTransport._raise_if_failed(
            "send_private_msg",
            {
                "status": "failed",
                "retcode": 1200,
                "message": "发送失败，请先添加对方为好友",
            },
        )
    assert exc_info.value.rejected is True


def test_napcat_transport_does_not_mark_async_status_as_not_delivered():
    with pytest.raises(RuntimeError) as exc_info:
        NapCatTransport._raise_if_failed(
            "send_group_msg",
            {"status": "ASYNC", "retcode": 1},
        )
    assert not isinstance(exc_info.value, OneBotActionNotDelivered)


@pytest.mark.asyncio
async def test_napcat_transport_call_raises_not_delivered_when_disconnected():
    async def noop(_payload):
        return None

    transport = NapCatTransport(OneBotTransportConfig(), noop)
    with pytest.raises(OneBotActionNotDelivered, match="not connected") as exc_info:
        await transport.call("send_group_msg", {"group_id": 100, "message": []})
    assert exc_info.value.rejected is False


def test_napcat_transport_accepts_success_action_response():
    NapCatTransport._raise_if_failed(
        "send_private_msg",
        {"status": "ok", "retcode": 0, "data": {"message_id": 1}},
    )
