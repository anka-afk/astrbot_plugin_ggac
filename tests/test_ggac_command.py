"""/ggac 随机作品命令发送路径的回归测试。

对应 issue #1 的两类报错：

1. retcode=1200 "请指定 group_id 或 user_id"：旧实现绕过 AstrBot 消息
   管线，手工拼 OneBot payload 并硬编码 send_group_msg + 私聊时为 None
   的 event.message_obj.group_id；
2. copyfile ENOENT：旧实现把本地图片以 file:// 裸路径塞给 NapCat，
   NapCat 所在进程/容器访问不到 AstrBot 容器内的路径。

被测行为（修复后）：
- 命令通过 event.chain_result 走框架管线发送（框架按会话自动路由
  群聊/私聊，并把本地图片转 base64）；
- 不再直接调用任何 OneBot send_* API；
- 卡片图片与作品链接都在发出的消息链里。
"""

import types

from conftest import plugin_module

CARD_PATH = "/tmp/ggac_test_cards/card_1.png"
WORK_URL = "https://example.com/work/1"


class FakeOneBotApi:
    """记录裸 call_action 调用的桩，修复后不应有任何调用。"""

    def __init__(self):
        self.calls = []

    async def call_action(self, action, **payload):
        self.calls.append((action, payload))


class FakeEvent:
    def __init__(self, group_id=None):
        self.message_obj = types.SimpleNamespace(group_id=group_id)
        self.chains = []
        self.plains = []
        self.stopped = False

    def chain_result(self, chain):
        self.chains.append(chain)
        return chain

    def plain_result(self, text):
        self.plains.append(text)
        return text

    def stop_event(self):
        self.stopped = True


def make_plugin(event):
    plugin = plugin_module.GGACPlugin(
        context=None,
        config={
            "check_interval": 3600,
            "target_groups": [],
            "account": "",
            "password": "",
            "cover_type": "default",
        },
    )
    plugin.client = types.SimpleNamespace(api=FakeOneBotApi())

    async def fake_get_works(**kwargs):
        return [{"id": "w1", "title": "示例作品"}]

    async def fake_generate_card(work, cover_type):
        return CARD_PATH, WORK_URL

    plugin.monitor = types.SimpleNamespace(
        api=types.SimpleNamespace(get_works=fake_get_works),
        card_generator=types.SimpleNamespace(generate_card=fake_generate_card),
    )
    return plugin


async def collect_results(plugin, event, *args):
    results = []
    async for item in plugin.get_random_work(event, *args):
        results.append(item)
    return results


async def test_private_chat_sends_via_event_chain_without_raw_api():
    """私聊下（group_id=None）不再触发 retcode 1200，走框架消息链。"""
    event = FakeEvent(group_id=None)
    plugin = make_plugin(event)

    results = await collect_results(plugin, event, "anime", "2d")

    assert plugin.client.api.calls == [], (
        f"不应直接调用 OneBot API，实际调用: {plugin.client.api.calls}"
    )
    assert len(event.chains) == 1, f"应通过 event.chain_result 发送一条消息链: {event.chains}"
    assert len(results) == 1
    chain = event.chains[0]
    images = [c for c in chain if getattr(c, "file", None) is not None]
    plains = [c for c in chain if getattr(c, "text", None) is not None]
    assert len(images) == 1 and images[0].file == CARD_PATH, (
        f"消息链应包含本地卡片图片: {chain}"
    )
    assert len(plains) == 1 and WORK_URL in plains[0].text, (
        f"消息链应包含作品链接: {chain}"
    )
    assert event.plains == [], "不应有额外的错误文本"


async def test_group_chat_sends_via_event_chain_without_raw_api():
    """群聊下也不再手工拼 send_group_msg，统一走框架消息链。"""
    event = FakeEvent(group_id="12345")
    plugin = make_plugin(event)

    results = await collect_results(plugin, event, "anime", "2d")

    assert plugin.client.api.calls == [], (
        f"不应手工调用 send_group_msg，实际调用: {plugin.client.api.calls}"
    )
    assert len(event.chains) == 1
    assert event.stopped, "命令处理完应 stop_event 防止重复发送"


async def test_generate_failure_still_reports_via_event():
    """生成失败时错误提示仍通过 event 返回，不依赖裸 API。"""
    event = FakeEvent(group_id=None)
    plugin = make_plugin(event)

    async def broken_generate_card(work, cover_type):
        raise RuntimeError("boom")

    plugin.monitor.card_generator.generate_card = broken_generate_card

    results = await collect_results(plugin, event, "anime", "2d")

    assert plugin.client.api.calls == []
    assert any("获取作品失败" in t for t in event.plains), (
        f"应向用户报告失败原因: {event.plains}"
    )
