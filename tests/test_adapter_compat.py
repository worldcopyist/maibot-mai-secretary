from __future__ import annotations

import asyncio
import importlib
import types

import pytest
from test_secretary import make_plugin

adapter_compat = importlib.import_module("mai_secretary.adapter_compat")


def snowluma_api(*, calls=None, available=None, result=None):
    """Build a fake ctx.api with SnowLuma (or selected) APIs visible."""
    if available is None:
        available = lambda name: name.startswith("adapter.snowluma.") or ".adapter.snowluma." in name

    async def get(name):
        return {"success": True, "api": {"name": name}} if available(name) else {"success": True, "api": None}

    async def call(name, **kwargs):
        if calls is not None:
            calls.append((name, kwargs))
        return {"success": True, "result": result or {"status": "ok", "retcode": 0, "data": {}}}

    return types.SimpleNamespace(get=get, call=call)


@pytest.mark.asyncio
async def test_resolve_prefers_snowluma_then_falls_back_to_napcat_and_honors_plugin_id(tmp_path):
    plugin, _ = make_plugin(tmp_path)
    plugin.ctx.api = snowluma_api()
    assert await adapter_compat.resolve_adapter_api(plugin, "message.send_poke") == "adapter.snowluma.message.send_poke"
    assert await adapter_compat.resolve_adapter_api(plugin, "group.set_group_ban") == "adapter.snowluma.group.set_group_ban"

    plugin.ctx.api = snowluma_api(available=lambda _name: False)
    assert await adapter_compat.resolve_adapter_api(plugin, "message.send_poke") == "adapter.napcat.message.send_poke"

    plugin.ctx.api = snowluma_api()
    qualified = await adapter_compat.resolve_adapter_api(
        plugin, "message.send_poke", adapter_plugin_id="maibot-team.snowluma-adapter",
    )
    assert qualified == "maibot-team.snowluma-adapter.adapter.snowluma.message.send_poke"

    plugin.ctx.api = types.SimpleNamespace(call=snowluma_api().call)
    assert await adapter_compat.resolve_adapter_api(plugin, "message.send_poke") == "adapter.napcat.message.send_poke"


@pytest.mark.asyncio
async def test_call_adapter_api_executes_once_with_snowluma_name(tmp_path):
    plugin, _ = make_plugin(tmp_path)
    calls = []
    plugin.ctx.api = snowluma_api(calls=calls)
    await adapter_compat.call_adapter_api(plugin, "action.call", action_name="send_msg", params={"x": 1})
    assert calls == [("adapter.snowluma.action.call", {"action_name": "send_msg", "params": {"x": 1}})]


def test_notice_helpers_accept_all_adapter_prefixes():
    assert adapter_compat.notice_type(
        {"snowluma_notice_type": "notify", "napcat_notice_type": "group_increase"},
    ) == "notify"
    assert adapter_compat.notice_type({"napcat_notice_type": "group_increase"}) == "group_increase"
    assert adapter_compat.notice_type({"onebot_notice_type": "notify"}) == "notify"
    assert adapter_compat.notice_sub_type({"snowluma_notice_sub_type": "poke"}) == "poke"
    assert adapter_compat.notice_payload({"snowluma_notice_payload": {"a": 1}}) == {"a": 1}
    assert adapter_compat.notice_payload({"napcat_notice_payload": {"b": 2}}) == {"b": 2}
    assert adapter_compat.notice_payload(None) == {}


@pytest.mark.asyncio
async def test_poke_notice_accepts_snowluma_fields(tmp_path):
    plugin, _ = make_plugin(tmp_path, {"poke": {"reaction_probability": 0}})
    events = []

    async def append(**kwargs):
        events.append(kwargs["visible_text"])

    plugin.ctx.maisaka.context = types.SimpleNamespace(append=append)
    message = {
        "message_id": "poke-1", "session_id": "group-stream", "platform": "qq",
        "account_id": "2966970067", "is_notify": True,
        "message_info": {
            "user_info": {"user_id": "123456789", "user_nickname": "小鱼"},
            "additional_config": {
                "snowluma_notice_type": "notify", "snowluma_notice_sub_type": "poke",
                "snowluma_notice_payload": {
                    "self_id": "2966970067", "user_id": "123456789", "target_id": "2966970067",
                    "group_id": "765926623",
                },
            },
        },
    }
    assert await plugin.handle_poke_notice(message) == {"action": "abort"}
    await asyncio.gather(*plugin.poke.jobs)
    assert len(events) == 1 and '昵称 "小鱼" 的 QQ 123456789' in events[0]


@pytest.mark.asyncio
async def test_poke_tool_uses_snowluma_apis(tmp_path):
    plugin, _ = make_plugin(tmp_path)
    plugin.ctx.chat.streams = [{
        "stream_id": "group-stream", "platform": "qq", "chat_type": "group",
        "group_id": "765926623", "account_id": "2966970067",
    }]
    events = []

    async def append(**kwargs):
        events.append(kwargs["visible_text"])

    plugin.ctx.maisaka.context = types.SimpleNamespace(append=append)
    calls = []

    async def call(name, **kwargs):
        calls.append((name, kwargs))
        if name.endswith("get_group_member_list"):
            return {"success": True, "result": [
                {"user_id": 123456789, "card": "小鱼", "nickname": "鱼鱼"},
            ]}
        if name.endswith("get_group_member_info"):
            return {"success": True, "result": {"user_id": kwargs["user_id"]}}
        return {"success": True, "result": {"status": "ok", "retcode": 0}}

    plugin.ctx.api = snowluma_api(calls=calls)
    plugin.ctx.api.call = call
    sent = await plugin.secretary_poke("小鱼", stream_id="group-stream", chat_id="group-stream")
    assert sent["success"] is True
    names = [name for name, _ in calls]
    assert "adapter.snowluma.group.get_group_member_list" in names
    assert "adapter.snowluma.message.send_poke" in names
    assert not any(name.startswith("adapter.napcat.") for name in names)
    assert len(events) == 1


@pytest.mark.asyncio
async def test_group_welcome_accepts_snowluma_notice_fields(tmp_path):
    plugin, _ = make_plugin(tmp_path, {
        "plugin": {"admin_accounts": ["qq:123456789"]},
        "group_admin": {
            "enabled": True, "managed_group_ids": ["765926623"],
            "welcome_enabled": True, "welcome_template": "欢迎 {name}（{qq}）",
        },
    })
    calls = []
    plugin.ctx.api = snowluma_api(calls=calls)
    message = {
        "platform": "qq", "account_id": "2966970067", "is_notify": True, "message_id": "join-1",
        "message_info": {
            "user_info": {"user_nickname": "小鱼"},
            "additional_config": {
                "snowluma_notice_type": "group_increase",
                "snowluma_notice_payload": {
                    "group_id": 765926623, "user_id": 345678901, "self_id": 2966970067,
                },
            },
        },
    }
    await plugin.handle_group_join_notice(message)
    assert calls == [(
        "adapter.snowluma.group.send_group_msg",
        {"params": {"group_id": 765926623, "message": "欢迎 小鱼（345678901）"}},
    )]


@pytest.mark.asyncio
async def test_qzone_publish_uses_snowluma_action_call(tmp_path):
    plugin, _ = make_plugin(tmp_path, {"qzone": {"enabled": True}})
    calls = []
    plugin.ctx.api = snowluma_api(
        calls=calls, result={"status": "ok", "retcode": 0, "data": {"tid": "321"}},
    )
    result = await plugin.qzone._adapter_publish("今天终于把小房子拼好了。", None)
    assert result == {"tid": "321"}
    assert calls[0][0] == "adapter.snowluma.action.call"
    assert calls[0][1]["action_name"] == "send_qzone_msg"
    assert calls[0][1]["params"]["content"] == "今天终于把小房子拼好了。"


@pytest.mark.asyncio
async def test_group_moderation_recall_and_mute_use_snowluma_apis(tmp_path):
    from test_group_moderation import inbound, setup_moderation

    plugin, calls, _ = await setup_moderation(
        tmp_path, verdict={"violation": True, "benign": False, "risk": 0.95, "reason": "针对成员辱骂"},
    )

    async def get(name):
        visible = name.startswith("adapter.snowluma.") or ".adapter.snowluma." in name
        return {"success": True, "api": {"name": name} if visible else None}

    plugin.ctx.api.get = get
    await plugin.group_moderation.on_inbound(inbound("你妈滚开", 99881))
    await plugin.group_moderation._process(plugin.group_moderation.queue.get_nowait())
    names = [name for name, _ in calls]
    assert "adapter.snowluma.message.delete_msg" in names
    assert "adapter.snowluma.group.set_group_ban" in names
    assert not any(name.startswith("adapter.napcat.") for name in names)
    await plugin.knowledge_base.stop()
