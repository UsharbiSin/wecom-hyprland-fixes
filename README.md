# 企业微信 Wine / Hyprland 修复工具集

为在 Linux 上使用 Wine 运行 Windows 版企业微信的用户提供分项修复。
可以按问题选择窗口、中文输入、文档、会议或剪贴板模块。
仓库提供源码和操作说明，需要已有可运行的企业微信专用前缀。

**v0.6.0** 适配 Arch Wine 11.23-1，修复桌面转接、进程退出和关闭附件窗口后的中文输入。
已有部署请先看[升级说明][upgrade]、[11.23 验证记录][wine23]和[变更记录][changes]。

## 目录

- [支持的环境](#支持的环境)
- [功能说明](#功能说明)
- [开始使用](#开始使用)
- [使用手册](#使用手册)
- [验证与限制](#验证与限制)

## 支持的环境

| 项目 | 验证范围 |
| --- | --- |
| 系统 | Arch Linux |
| 桌面 | Hyprland 0.56.2 和 0.57 系列，按功能分别在 XWayland 下验证 |
| 企业微信 | Windows 版 5.0.11.6018 |
| 内置会议 | 3.26.511.637 |
| Wine | `clipboard`、`docs-ime` 支持 11.18–11.23 的核验版本，其他模块见下表 |
| XIM 重连 | Arch libx11 1.8.13-2、1.8.14-1，按系统库哈希选择源码 |
| 前缀 | 已安装企业微信的独立 Wine 前缀 |

各模块独立核对所需组件。`camera` 核对 11.17 和 11.20–11.23 的后端组合。
`wine-server` 只支持 Arch Wine 11.23-1，`xim-reconnect` 另需核对系统 libX11。
剪贴板的有限元数据兼容范围见[图片剪贴板说明][clipboard]。

## 功能说明

**工作台输入异常时，先看候选框。** 只出现字母、没有候选，先确认文字框有焦点，
切到中文模式。若问题出现在 Fcitx5 重启后，查 [XIM 重连][xim-reconnect]。
候选正常但选中的字没有进入网页，查[输入桥][docs-ime]。
如果消失的是企业微信搜索结果面板，查[窗口规则][display]。

| 模块 | 解决的问题 | 详细说明 |
| --- | --- | --- |
| `display` | 搜索结果闪退、装饰黑框、菜单输入、96 DPI 会议控件 | [窗口与 DPI][display] |
| `desktop` | Thunar、办公文件和链接转接 | [桌面集成][desktop] |
| `docs` | 共享文档白屏、文档宿主 DPI 不一致 | [文档修复][documents] |
| `docs-ime` | 工作台审批备注、共享文档中文输入及文档候选定位 | [中文输入][docs-ime] |
| `xim-reconnect` | Fcitx 重启后工作台、聊天只出字母，无中文候选 | [输入法重连][xim-reconnect] |
| `meeting` | 内置会议入口缺失及并发运行库加载 | [会议依赖][meeting] |
| `camera` | 摄像头格式枚举崩溃 | [摄像头修复][camera] |
| `screencast` | 内置会议读取不到完整 Wayland 桌面 | [屏幕共享][screencast] |
| `clipboard` | 双向图片粘贴、避免干扰 WPS 富格式 | [图片剪贴板][clipboard] |
| `wine-server` | 切回消息后共享文档覆盖聊天区、特定作业关闭时进程异常退出 | [Wine 11.23][wine23] |
| `copyq` | 企业微信新图片历史缺少缩略图 | [CopyQ 历史预览][copyq] |

`./wecom-fix list` 列出上表 11 个模块。10 个按前缀安装，`copyq` 是用户桌面规则。
使用已有启动器时，先核对私有 Wine 环境是否已经包含相同修复。

### 已有启动器与独立工具

| 需求 | 使用入口 | 适用条件 |
| --- | --- | --- |
| 使用 GTK 3 选择附件 | [native-file-picker][picker] | 受管启动器及 Wine 11.22 或 11.23 |
| 系统升级后继续使用成套的 Wine 环境 | [运行环境选择][runtime] | 已有完整运行环境和部署记录 |
| 排查标准气泡通知是否到达 | [通知诊断][notify] | 旧版固定 Explorer 路径，需自备诊断组件 |

这三项不通过 `wecom-fix install` 安装。通知诊断按需运行，不会随企微自动启用。

## 开始使用

先阅读[安装手册][install]并准备对应依赖。源码归档解压后可直接进入仓库目录。
下面以文档白屏修复为例，前缀路径请换成自己的实际路径。

```sh
git clone https://github.com/UsharbiSin/wecom-hyprland-fixes.git
cd wecom-hyprland-fixes
export WECOM_PREFIX="$HOME/.local/share/wecom/prefix"
./wecom-fix list
./wecom-fix build docs --prefix "$WECOM_PREFIX"
./wecom-fix install docs --prefix "$WECOM_PREFIX" --dry-run
```

确认计划后，正常退出该前缀内的全部 Wine 进程，再安装并启动：

```sh
./wecom-fix install docs --prefix "$WECOM_PREFIX"
./wecom-fix doctor --prefix "$WECOM_PREFIX"
./wecom-fix launch --prefix "$WECOM_PREFIX"
```

卸载单个模块时，同样先退出企业微信：

```sh
./wecom-fix remove docs --prefix "$WECOM_PREFIX"
```

统一管理器保留原有启动器。通过管理器安装的文件绑定需用 `wecom-fix launch` 加载。
Hyprland 规则、MIME 默认程序和微软运行库有独立的操作步骤。
`copyq` 是用户桌面配置，无需构建或退出 Wine，
直接运行 `./wecom-fix install copyq --dry-run` 查看安装计划。

## 使用手册

- [依赖、构建、安装与日常使用][install]
- [回滚与旧方案迁移][rollback]
- [版本升级与故障排查][upgrade]
- [Wine 升级后的运行环境选择][runtime]
- [功能验证矩阵](docs/validation.md)
- [模块工作方式](docs/architecture.md)
- [使用说明目录](docs/usage/README.md)
- [版本与发版流程](docs/releasing.md)

```mermaid
flowchart LR
    A[选择功能] --> B{使用哪个入口}
    B -->|前缀模块| C[构建并预检]
    C --> D[退出专用会话再安装]
    D --> E[检查并从统一入口启动]
    B -->|CopyQ| F[预览并安装桌面规则]
    B -->|已有启动器| G[按功能页核对版本并接入]
    B -->|通知诊断| H[核实旧版布局和回退条件]
```

## 验证与限制

文档白屏、窗口显示、96 DPI、Thunar、摄像头、共享和双向图片粘贴
均有对应环境的实际使用记录；各模块文档列出版本、检查方法及未验证范围。
安装后请按功能说明完成界面检查；自动检查不能替代实际使用验证。

`docs-ime` 已在 Wine `11.18-1`、Fcitx5/Rime 环境的真实评论草稿中
验证中文输入、候选随光标和窗口移动、聊天切换及启停。
范围为单显示器、Wine 96 DPI 和桌面 125% 缩放；
正文保存、其他输入法和多显示器等场景仍待验证。
2026-10-10 新增 Wine `11.19-1` 适配，本地用户复测确认文档输入恢复；
保留 `11.18-1` 白名单，构建和启动都要求整组组件属于同一已核验版本。
接口对比与本次验证边界见[文档输入升级核验](docs/features/docs-ime-wine19.md)。

共享文档输入桥另已核验 Arch Wine `11.20-1` 和 `11.21-1`，
保留上述旧配置；源码与完整组件检查及现场验收范围见
[Wine 11.21 记录](docs/features/docs-ime-wine21.md)。

Arch Wine `11.22-1` 的源码、包与构建核验见
[Wine 11.22 记录](docs/features/docs-ime-wine22.md)。
2026-12-07 已在该运行环境的企业微信工作台审批备注中验证 Rime 中文输入。
2026-12-17 在 Wine `11.23-1` 的真实企微工作台中验证了 Rime 候选、选字上屏及
取消附件选择后的再次输入。另用[双进程测试窗口][xim-test]验证 Fcitx5 重启后的重连。
其余实测和隔离测试见[验证矩阵](docs/validation.md)。

Wine 11.18 不匹配旧摄像头补丁，脚本会拒绝混用内部 ABI。
屏幕共享不能自动排除会议自己的窗口，多显示器和不同缩放需单独测试。
使用旧全局图片转换服务的用户，请先阅读[剪贴板迁移说明][legacy]。

[wine23]: docs/features/wine-11.23.md
[display]: docs/features/display.md
[desktop]: docs/features/desktop.md
[documents]: docs/features/docs.md
[docs-ime]: docs/features/docs-ime.md
[meeting]: docs/features/meeting.md
[camera]: docs/features/camera.md
[screencast]: docs/features/screencast.md
[clipboard]: docs/features/clipboard.md
[copyq]: docs/features/copyq.md
[legacy]: docs/features/clipboard-legacy.md
[install]: docs/usage/install.md
[rollback]: docs/usage/rollback.md
[upgrade]: docs/usage/upgrade.md
[runtime]: docs/usage/runtime-recovery.md
[notify]: docs/notification-diagnostic.md
[changes]: CHANGELOG.md
[xim-test]: modules/xim-reconnect/validation-workbench.md
[xim-reconnect]: modules/xim-reconnect/README.md
[picker]: modules/native-file-picker/README.md
