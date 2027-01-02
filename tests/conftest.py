"""pytest 配置：在导入 main.py 前注入最小的 fake astrbot 模块。

本插件依赖 AstrBot 运行时，但 /ggac 命令的发送路径可以在不启动
AstrBot 的情况下独立测试。这里用轻量桩模块模拟 main.py 实际用到的
astrbot.api 接口（register/filter/Star/Image/Plain 等），并替换掉
依赖外部 HTTP 的 GGACMonitor。
"""

import importlib
import logging
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _identity_decorator_factory(*_args, **_kwargs):
    """支持 register(...)、filter.command(...)、on_astrbot_loaded 的调用形式。"""

    def decorator(fn):
        return fn

    return decorator


def _install_fake_astrbot():
    if "astrbot" in sys.modules:
        return

    astrbot = types.ModuleType("astrbot")
    api = types.ModuleType("astrbot.api")
    event = types.ModuleType("astrbot.api.event")
    filter_mod = types.ModuleType("astrbot.api.event.filter")
    star = types.ModuleType("astrbot.api.star")
    all_mod = types.ModuleType("astrbot.api.all")
    components = types.ModuleType("astrbot.api.message_components")
    core_message = types.ModuleType("astrbot.core.message")
    message_event_result = types.ModuleType(
        "astrbot.core.message.message_event_result"
    )

    class MessageChain:
        def __init__(self, chain=None):
            self.chain = chain or []

    class Plain:
        def __init__(self, text=""):
            self.text = text

    class Image:
        def __init__(self, file=None, url=None):
            self.file = file
            self.url = url

        @classmethod
        def fromFileSystem(cls, path, **_):
            return cls(file=path)

    filter_mod.command = staticmethod(_identity_decorator_factory)
    filter_mod.on_astrbot_loaded = staticmethod(_identity_decorator_factory)
    filter_mod.EventMessageType = types.SimpleNamespace(ALL="all")

    event.filter = filter_mod
    event.AstrMessageEvent = type("AstrMessageEvent", (), {})
    event.MessageEventResult = type("MessageEventResult", (), {})
    event.MessageChain = MessageChain
    star.Context = type("Context", (), {})
    star.Star = type("Star", (), {
    "__init__": lambda self, context=None: setattr(self, "context", context),
})
    star.register = staticmethod(_identity_decorator_factory)
    all_mod.llm_tool = staticmethod(_identity_decorator_factory)
    components.Plain = Plain
    components.Image = Image
    message_event_result.MessageChain = MessageChain
    core_message.message_event_result = message_event_result

    api.event = event
    api.star = star
    api.all = all_mod
    api.message_components = components
    api.logger = logging.getLogger("astrbot")

    astrbot.api = api
    astrbot.core = types.ModuleType("astrbot.core")
    astrbot.core.message = core_message

    sys.modules["astrbot"] = astrbot
    sys.modules["astrbot.api"] = api
    sys.modules["astrbot.api.event"] = event
    sys.modules["astrbot.api.event.filter"] = filter_mod
    sys.modules["astrbot.api.star"] = star
    sys.modules["astrbot.api.all"] = all_mod
    sys.modules["astrbot.api.message_components"] = components
    sys.modules["astrbot.core"] = astrbot.core
    sys.modules["astrbot.core.message"] = core_message
    sys.modules["astrbot.core.message.message_event_result"] = message_event_result


def _install_fake_monitor():
    """替换依赖外部 HTTP 的 GGACMonitor，避免测试发起真实网络请求。"""
    pkg = types.ModuleType("astrbot_plugin_ggac")
    pkg.__path__ = [str(ROOT)]
    sys.modules["astrbot_plugin_ggac"] = pkg

    scraper_pkg = types.ModuleType("astrbot_plugin_ggac.GGAC_Scraper")
    scraper_pkg.__path__ = [str(ROOT / "GGAC_Scraper")]
    sys.modules["astrbot_plugin_ggac.GGAC_Scraper"] = scraper_pkg

    monitor_mod = types.ModuleType(
        "astrbot_plugin_ggac.GGAC_Scraper.ggac_monitor"
    )

    class GGACMonitor:
        def __init__(self, cache_dir="cache", cards_dir="cards"):
            self.cache_dir = cache_dir
            self.cards_dir = cards_dir
            self.card_generator = None
            self.api = None

        def set_credentials(self, account, password):
            self.account = account
            self.password = password

    monitor_mod.GGACMonitor = GGACMonitor
    sys.modules["astrbot_plugin_ggac.GGAC_Scraper.ggac_monitor"] = monitor_mod


_install_fake_astrbot()
_install_fake_monitor()


def load_plugin_module():
    name = "astrbot_plugin_ggac.main"
    if name in sys.modules:
        return sys.modules[name]
    return importlib.import_module(name)


plugin_module = load_plugin_module()
