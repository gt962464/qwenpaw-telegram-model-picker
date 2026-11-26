"""换模型按钮自测：不联网、不发 Telegram，只跑菜单渲染 + 回调分发。

用法：
    PYTHONPATH=/path/to/plugins/telegram python test_model_menu.py [workspace_dir]

- PYTHONPATH 指向包含 qwenpaw_channel_telegram 包的那层目录。
- workspace_dir 可选，用来验证卡片上「当前模型」能否读到；不传就跳过 ✓ 标记的断言。
"""
import asyncio
import os
import sys

import qwenpaw_channel_telegram.platform as P  # noqa: E402

WS = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("WORKSPACE_DIR", "")


def show(title, text, markup):
    print("==", title)
    print(text)
    for row in markup.inline_keyboard:
        print("   ", [(b.text, b.callback_data) for b in row])


print("provider dirs:", P._secret_provider_dirs())
catalog = P.load_provider_catalog()
print("catalog:", [(c["id"], c["name"], len(c["models"])) for c in catalog])
assert catalog, "读不到 provider 快照：先确认平台的 providers 目录"

active_pid, active_mid = P.active_model_pair(WS) if WS else ("", "")
print("active:", active_pid, active_mid)

text, markup = P._provider_menu(catalog, active_pid, active_mid)
show("provider menu", text, markup)

text, markup = P._model_menu(catalog, 0, active_pid, active_mid)
show("model menu " + catalog[0]["id"], text, markup)

for row in P._provider_menu(catalog, active_pid, active_mid)[1].inline_keyboard:
    for button in row:
        assert len(button.callback_data.encode()) <= 64, button.callback_data
for index in range(len(catalog)):
    for row in P._model_menu(catalog, index, active_pid, active_mid)[1].inline_keyboard:
        for button in row:
            assert len(button.callback_data.encode()) <= 64, button.callback_data
print("callback data all <= 64B OK")


class FakeQuery:
    def __init__(self, data, chat_id="123", message_id=99):
        self.data = data
        self.message = type("M", (), {})()
        self.message.message_id = message_id
        self.message.message_thread_id = None
        self.message.chat = type("Chat", (), {"id": int(chat_id), "type": "private"})()
        self.from_user = type(
            "U",
            (),
            {"id": 42, "username": "tester", "first_name": "T"},
        )()
        self.answers = []

    async def answer(self, text=None, show_alert=False):
        self.answers.append(text)


class FakePlatform:
    _model_callback = P.TelegramPlatform._model_callback
    _answer_callback = staticmethod(P.TelegramPlatform._answer_callback)
    _remember_menu = P.TelegramPlatform._remember_menu
    _model_menus = P.OrderedDict()
    config = {"workspace_dir": WS}
    edits = []
    sent = []

    async def _edit_menu(self, chat_id, message_id, text, markup):
        self.edits.append((text, None if markup is None else len(markup.inline_keyboard)))

    async def _dispatch_model_switch(self, query, spec):
        self.sent.append(spec)


async def main():
    fp = FakePlatform()
    fp._remember_menu("123", 99, catalog, active_pid, active_mid)

    q = FakeQuery("mdl:b")
    await fp._model_callback(q)
    print("back ->", fp.edits[-1][0].splitlines()[0])

    q = FakeQuery("mdl:p:0")
    await fp._model_callback(q)
    print("provider ->", fp.edits[-1][0].splitlines()[0], "rows", fp.edits[-1][1])

    q = FakeQuery("mdl:m:0:0")
    await fp._model_callback(q)
    expect = f"{catalog[0]['id']}:{catalog[0]['models'][0]['id']}"
    assert fp.sent == [expect], (fp.sent, expect)
    print("switch ->", fp.sent, "| toast", q.answers)

    q = FakeQuery("mdl:p:0", message_id=1234567)
    await fp._model_callback(q)
    print("expired ->", q.answers)
    assert q.answers and "过期" in q.answers[0]

    fp._remember_menu("123", 99, catalog, active_pid, active_mid)
    q = FakeQuery("mdl:x")
    await fp._model_callback(q)
    print("cancel ->", fp.edits[-1], q.answers)

    print("ALL OK")


asyncio.run(main())
