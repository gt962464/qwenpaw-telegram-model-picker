# qwenpaw Telegram「换模型」按钮（两级内联 picker）

把 qwenpaw Telegram 机器人里 `🔄 换模型 → /model list` 的**文字清单**，改成**按钮点选**：

`🔄 换模型` → Provider 按钮 → 模型按钮 → 点一下就切。

> 实测环境：qwenpaw `2.3.0.post1`，telegram 频道以插件方式运行（`process_mode: runner_process`）。
> 改后 `platform.py` md5：`3d08f0a238faeb2f2d2212e808f60096`

## 效果

1. 点「🔄 换模型」直接回一张卡片：

   ```
   ⚙️ 模型配置

   当前模型：deepseek-v4.1-flash
   Provider：Cxuan

   选一个 Provider：
   [ agnes (3)          ][ ✓ Cxuan (2) ]
   [ Kilo Code (7)      ][ OpenCode (2) ]
   [ ✕ 取消 ]
   ```

2. 点某个 Provider，同一条消息原地变成该家的模型按钮（当前模型带 ✓，支持看图/看视频的带 🖼️ / 🎥），底部 `◀️ Providers` 返回、`✕ 取消` 退出。
3. 点模型即切换：内部走官方 `/model <provider>:<model>` 那条校验 + 落盘链路，成功后回一条 `Model Switched`，失败回原因。
4. 菜单过期（比如重启后点旧消息上的按钮）会弹「菜单已过期，重新点 🔄 换模型」，不会静默不响应。

## 目标文件

qwenpaw 的 telegram 频道插件：

```
<workspace>/plugins/telegram/qwenpaw_channel_telegram/platform.py
```

容器部署里常见还有一份同样的副本（本机是 `/app/plugins/channel/telegram/qwenpaw_channel_telegram/platform.py`）。**两份都要改，md5 必须一致**，运行时用的是插件目录那份。

## 安装

```bash
cd <workspace>/plugins/telegram/qwenpaw_channel_telegram
cp platform.py platform.py.bak-$(date +%Y%m%d%H%M)
patch -p1 < /path/to/qwenpaw-telegram-model-picker/patch/platform.patch
python -m py_compile platform.py           # 编译过

# 同步另一份副本（路径按实际改）
cp platform.py /app/plugins/channel/telegram/qwenpaw_channel_telegram/platform.py
md5sum platform.py /app/plugins/channel/telegram/qwenpaw_channel_telegram/platform.py
```

然后**整机重启** qwenpaw app：

```bash
supervisorctl -c /etc/supervisor/conf.d/supervisord.conf restart app
```

> ⚠️ 不要用 `POST /api/config/channels/telegram/restart` 验证改过代码的插件。
> 进程启动时会拿「记录里的代码签名」和「磁盘上的代码」比对，改过文件后通道级重启会报
> `SOURCE_REVISION_MISMATCH`，通道直接起不来（机器人整个静默）。整机重启会重新计算签名，才安全。
>
> 重启会中断服务 20~40 秒；如果在聊天里让 agent 自己重启，记得用 detached 脚本延迟执行。

## 实现要点（照着改也容易）

1. **按钮只能在频道插件侧造。** qwenpaw 的上行文本通路不带 `reply_markup`，只有审批卡片能把键盘发出去。所以菜单必须由频道插件自己 `send_message(..., reply_markup=InlineKeyboardMarkup(...))`。
2. **拦截点放在消息入口**：`_handle_message` 里先做标签归一化（去掉 emoji/零宽字符），命中「换模型」就本地处理，不改写成 `/model list`、不进 LLM —— 和「用量 / 帮助」同一条非 LLM 快路径。
3. **两级用 callback data 编码层级**，不建服务端会话状态：
   - `mdl:p:<provider_index>` → 出该 provider 的模型列表
   - `mdl:m:<provider_index>:<model_index>` → 执行切换
   - `mdl:b` 返回 provider 层、`mdl:x` 取消
   - 索引编码后最长 `mdl:m:12:23`，远小于 Telegram 的 64 字节上限。
4. **菜单快照存内存**：`OrderedDict[(chat_id, message_id)] -> {catalog, active}`，上限 64 条，取不到就提示过期。这样编辑同一条消息不需要服务端状态。
5. **provider/模型清单在 runner 进程里读盘**：`SECRET_DIR/providers/{custom,plugin,builtin}/*.json`。runner 进程不保证继承 `QWENPAW_SECRET_DIR`，所以按顺序探测：`QWENPAW_SECRET_DIR` → `QWENPAW_WORKING_DIR + ".secret"` → `qwenpaw.constant.SECRET_DIR` → `/app/working.secret`。
6. **口径必须和 `/model list` 对齐**：`models + extra_models`、`model_type == "chat"`、去掉 `removed_model_ids`。`discovered_models` 里未配置的模型**不要列**——`Provider.has_model()` 不认，点了必然切失败。
7. **切换不自己写配置**：把 `/model <provider>:<model>` 当成一条普通用户事件喂回 `on_event(...)`，复用官方的 `ProviderManager` 校验 + `update_agent_config_async` 落盘 + 结果回执。少写一份逻辑，也不会绕过权限。
8. **回调按前缀分流**：`_native_callback` 里 `mdl:` 前缀走菜单，其余交给审批卡片，别互相吃掉。

## 换到别的 qwenpaw 版本怎么重做

给另一个 AI / 另一套部署看的话，按这 4 步搬（patch 里的代码可以直接抄）：

1. 找到频道插件里处理**文字消息**的入口。
2. 找到常驻菜单的标签映射，把「换模型」从 `/model list` 挪到本地分支。
3. 抄模块级函数：`_secret_provider_dirs` / `_read_json` / `_snapshot_models` / `load_provider_catalog` / `active_model_pair` / `_short_label` / `_provider_menu` / `_model_menu`；
   抄平台方法：`_send_menu` / `_edit_menu` / `_model_menu_reply` / `_model_callback` / `_dispatch_model_switch` / `_answer_callback` / `_remember_menu`。
4. 回调入口加 `mdl:` 分流，切换用事件回灌。

## 已知坑

- **通道级重启 ≠ 能加载改过的插件代码**（见上面的 `SOURCE_REVISION_MISMATCH`）。
- **群聊默认不挂常驻键盘**，菜单按钮同样只在私聊触发，别在群里刷屏。
- **升级会覆盖插件目录**：qwenpaw 升级/重装后补丁要重打。
- **`active_model` 可能为空**：agent 若继承全局默认模型，卡片上「当前模型」显示 `—`，切换后写的是 agent 自己的 `active_model`，符合官方 `/model` 语义。
- 读不到 provider 快照时会退化成文字提示（`先用 /model list 看文字版`），不会白屏。

## 测试

`test/test_model_menu.py` 用假 platform 跑全流程：菜单渲染、back、provider→模型、执行切换、过期提示、取消，并断言所有 `callback_data` ≤ 64 字节。

```bash
PYTHONPATH=/path/to/plugins/telegram python test/test_model_menu.py
```

> 脚本里写死了一条 workspace 路径用于验证，换成你们自己的。

## 文件

```
patch/platform.patch     # 对 qwenpaw 2.3.0.post1 telegram 插件 platform.py 的完整改动（-p1 可打）
test/test_model_menu.py  # 无网络的自测脚本
```

## License

本仓库的补丁与文档用 MIT；qwenpaw 本体版权归其作者。
