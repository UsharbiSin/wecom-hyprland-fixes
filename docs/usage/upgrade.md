# 升级与故障排查

[返回首页](../../README.md) · [使用说明目录](README.md)

## 从 v0.6.0 更新文档切换修复

若在 Arch Wine 11.23-1 上从共享表格切回消息时看到表格闪现，
按 [Wine 服务升级步骤](../features/wine-11.23.md#安装更新与回退)
更新 `wine-server`。只更新 `docs`、`docs-ime` 或 `clipboard` 不会更换运行中的服务。
使用已有私有启动器时，先核对[当前运行环境](runtime-recovery.md)。

## 从 v0.5.0 升级

1. 记录 `wine --version`、`pacman -Q wine libx11` 和实际启动方式。
   已有私有运行环境时先查[选择和恢复](runtime-recovery.md)，避免重复套用服务补丁。
2. 备份专用前缀及安装记录。按[安装手册](install.md)仅构建需要更新的模块，
   逐一执行 `install ... --dry-run`。系统、前缀或应用仍不匹配时保留原方案。
3. 统一管理器用户正常退出后，用原有入口移除同名旧模块，再安装、`doctor` 和 `launch`。
   `desktop` 已改用会话内转接，旧安装记录需要先移除。已有自定义启动器单独升级
   [GTK 附件选择][picker]，保留原启动器及其备份。
4. Wine 11.23-1 可选 [wine-server](../features/wine-11.23.md)。
   `clipboard` 改为源码构建 RichEdit。保留 11.18–11.22 的原件配对和校验。
5. 先试工作台中文上屏、取消附件选择后继续输入，再核对搜索、图片和正常退出。
   验收可用空白草稿，清空测试内容后退出。摄像头可按[本地预览](../features/camera.md)验证。

## 从 v0.4.0 升级

先确认启动企业微信用的是 `wecom-fix launch`，还是已经定制的启动器。
保留原入口、安装记录和前缀备份。更新源码不会替换正在运行的进程或已安装的副本。
没有下表中的问题时，可以保留现有配置。

| 遇到的问题 | v0.5.0 的对应改动 | 需要做的事 |
| --- | --- | --- |
| 工作台审批选字后没有上屏 | `docs-ime` v3 支持工作台窗口链 | 按[输入桥升级][ime]保留旧桥并换用 v3 |
| Fcitx5 重启后聊天或工作台没有中文候选 | `xim-reconnect` 修正并发注册 | 重新构建、安装并完整重开企业微信 |
| 搜索结果面板刚出现就消失 | `display` 增加专用焦点规则 | 更新 [Lua 片段][display]，重载后重开面板 |
| 需要诊断标准气泡接口 | 新增[通知诊断工具][notify] | 只在已核实的旧版布局中按需使用 |

### 先区分输入法连接和网页上屏

1. 点进可编辑的空白文字框，确认光标闪烁。新建的输入上下文可能默认为英文，
   请在光标进入输入框后用自己的快捷键切回中文。Rime 也要检查是否开启了 ASCII 模式。
2. 输入一段拼音，观察候选框。若 Fcitx5 重启后连候选都没有，
   查看 [XIM 重连][xim]，尤其要核对该窗口的输入上下文。
   工具栏显示 Rime 不足以证明企微已连上输入法。
3. 若候选能显示，只有工作台或共享文档选字无效，查 [`docs-ime`][ime]。
   如果页面本身空白，先查[文档显示][docs]。不要在真实审批单中提交测试数据。

有需要时，在终端运行下面的只读检查，并在 5 秒内将光标放回企微输入框。
示例适用于提供 `DebugInfo` 的 Fcitx5 和支持 JSON 输出的 `busctl`。
输出只保留是否存在获得焦点的 XIM 上下文。

```sh
sleep 5
busctl --user --json=short call org.fcitx.Fcitx5 /controller \
  org.fcitx.Fcitx.Controller1 DebugInfo |
python3 -c '
import json, sys
lines = json.load(sys.stdin)["data"][0].splitlines()
active = any("frontend:xim" in s and "focus:1" in s for s in lines)
print("XIM 焦点", "已检测到" if active else "未检测到")
'
```

结果反映采样时刻的会话状态。若中途切换窗口，可能测到其他程序。
命令失败或没有检测到焦点时，先复核环境和当前窗口，再决定是否升级。

### 升级 XIM 重连模块

当前支持 Arch libx11 `1.8.13-2` 和 `1.8.14-1`。
即使已安装较早的 1.8.14 私有补丁，也需要重建才能获得并发重连修复。
若使用统一管理器，先在仓库根目录设置 `WECOM_PREFIX` 并预检新版。

```sh
./wecom-fix build xim-reconnect --prefix "$WECOM_PREFIX"
./wecom-fix install xim-reconnect --prefix "$WECOM_PREFIX" --dry-run
```

确认预检通过，保存草稿并正常退出该前缀全部 Wine 进程。
仅在原来通过统一管理器安装过此模块时执行下面的移除命令。
移除针对已安装副本，仓库中的新版构建产物会保留。

```sh
./wecom-fix remove xim-reconnect --prefix "$WECOM_PREFIX"
```

然后安装预检过的版本，核对结果并重开企业微信。

```sh
./wecom-fix install xim-reconnect --prefix "$WECOM_PREFIX"
./wecom-fix doctor --prefix "$WECOM_PREFIX"
./wecom-fix launch --prefix "$WECOM_PREFIX"
```

若原来是启动器标记块接入，请使用[同一安装器更新][xim-existing]。
不要混用两种入口。发现系统库或产物哈希不符时，保留原件并重新核验，
不要直接改清单。详见[两个版本的验证记录][xim-test]。

### 升级工作台和文档输入桥

v0.4.0 使用 v2。v0.5.0 使用 `docs-ime-bridge-v3.dll` 和独立的通信对象。
使用统一入口时，先[构建并预检新版][ime]，确认通过后正常退出专用会话，
再移除旧模块并安装 v3。
手动附加时，旧版和新版需分别保存完整目录。构建到同一目录会替换旧产物，
请提前备份。先用旧版 `start.py --stop` 停止旧桥，确认成功后再启动新版。

`docs-ime` 接受已核验的 Arch Wine 11.18-1 至 11.23-1 组件组合。
系统和前缀 DLL 必须属于同一组。工作台审批输入已在 11.22 和 11.23 上实测。

## 系统或企业微信升级后

先记录 Wine、libX11、企业微信、会议组件版本及已安装模块。
使用统一入口时执行 `./wecom-fix doctor --prefix "$WECOM_PREFIX"`，
再按[验证矩阵](../validation.md)测试。若报告哈希变化，
核实上游修复情况和可用构建，备份并确认恢复路径后再移除受影响模块。

对于附加到已有入口的部署，见[完整运行环境选择](runtime-recovery.md)。
启动器所选运行环境与宿主机的 `wine --version` 可能不同。

Wine 11.18-1 的 qcap/ntdll 不匹配 11.17 摄像头模块的白名单。
构建和安装会拒绝这组组件。请勿用单个旧版文件拼接新运行环境。

## 常见情况

| 现象 | 先检查什么 |
| --- | --- |
| 提示目标哈希不同 | 是否升级组件、前缀是否正确、发行版构建是否一致 |
| 提示已有 Wine 进程 | 正常退出旧入口及子进程，避免与现有 wineserver 混用 |
| 构建缺依赖 | 查对应模块依赖，确认编译器架构和开发头文件 |
| 文档仍白屏 | CEF 哈希、WeMail DPI、是否从统一入口重启 |
| 文档容量已满 | 企业文档容量，属于独立问题 |
| 图片仍不能粘贴 | 两个方向分别测试，确认旧全局服务未被启动 |
| WPS 富格式异常 | 检查其他剪贴板管理器，按旧方案迁移说明排除全局接管 |
| 菜单外部项不响应 | 精确焦点规则、旧绑定冲突、当前窗口 class/title |
| 共享只有窗口或黑屏 | Portal 后端、PipeWire、授权对话框和对应会议宿主 |
| 无法过滤会议窗口 | 尚未实现会议窗口排除能力 |
| `desktop` 报目标组件缺少哈希限制 | 老版本的预检限制，升级并重新[构建转接器][desktop] |
| 原有 Thunar 转接不生效 | 桥接器、队列权限、路径形式和对应 Explorer 位数 |
| 附件仍打开原生 Wine 对话框 | [GTK 桥接][picker]的版本、打开方式和回退条件 |
| XIM 构建缺少来源记录 | 源码、补丁或原件已变化时重建，保留同目录的构建记录 |
| 回滚拒绝覆盖 | 对照备份判断后续变更，勿删除状态目录 |

## 缩小故障范围

排查时记录以下信息，方便区分版本问题、配置问题和操作差异：

- 发行版、Wine、企业微信、内置会议及桌面版本。
- 出错模块、执行的命令和完整错误提示。
- 图片或文件类型、操作方向、预期结果与实际结果。
- 问题是否在重启后仍出现，移除对应模块后是否恢复。

图片输入和输出应分别测试；构建成功与应用实际显示图片是不同检查。

[display]: ../features/display.md
[desktop]: ../features/desktop.md
[docs]: ../features/docs.md
[ime]: ../features/docs-ime.md
[xim]: ../../modules/xim-reconnect/README.md
[xim-existing]: ../../modules/xim-reconnect/README.md#接入已有启动器
[xim-test]: ../../modules/xim-reconnect/validation-workbench.md
[notify]: ../notification-diagnostic.md
[picker]: ../../modules/native-file-picker/README.md
