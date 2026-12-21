# 构建、安装与日常使用

[返回首页](../../README.md) · [使用说明目录](README.md)

## 1. 确认适用范围

本工具为 Windows 企业微信在 Arch Linux、Wine、Hyprland/XWayland
环境中提供分项兼容修复，需要已有企业微信安装及匹配的组件版本。

先准备已安装企业微信的专用前缀。不要直接把日常共享的 `~/.wine`
当成试验环境：DPI、DLL 覆盖和注册表关联会影响前缀内其他程序。
复制已有前缀前要正常退出全部进程，保留原副本，并自行处理登录数据。
工具只管理修复模块，企业微信前缀需自行准备。

```sh
wine --version
hyprctl version
export WECOM_PREFIX="$HOME/.local/share/wecom/prefix"
./wecom-fix list
```

已验证的应用基线为企业微信 `5.0.11.6018`、内置会议 `3.26.511.637`。
`WECOM_PREFIX` 是下文示例使用的变量，命令需要显式传入 `--prefix`。
`list` 只列出管理器认识的模块，不会检查当前机器能否安装。

| 需求 | 选择与限制 |
| --- | --- |
| 搜索结果窗闪退 | 先检查 [Hyprland 规则][display]，只更新搜索规则时不必改 DPI |
| 工作台或文档能选字，文字却没进输入框 | [docs-ime][ime] v3，Wine 11.18-1 至 11.23-1 |
| 重启输入法后没有候选 | [xim-reconnect][xim]，Arch libx11 1.8.13-2 或 1.8.14-1 |
| 图片双向粘贴 | [clipboard][clipboard]，Wine 11.18-1 至 11.23-1，按原件与补丁哈希配对 |
| 摄像头枚举崩溃 | [camera][camera] 核对 Wine 11.17 和 11.20–11.23 的组件组合 |
| 打开所在文件夹 | [desktop][desktop] 校验三个前缀入口和两份 Wine Explorer 原件 |
| 文档覆盖聊天区、特定作业关闭时进程退出 | [wine-server](../features/wine-11.23.md)，仅 11.23-1 |

`docs-ime` 会核对系统 Wine、前缀 DLL 和企业微信程序，拒绝混用不同版本的组件。
`xim-reconnect` 校验 libX11。Wine 11.23 下的[重连验证][xim-test]
不扩展其他模块的 Wine 版本范围。更多界面验证见[验证矩阵](../validation.md)。

## 2. 准备依赖

| 范围 | 构建或运行依赖 |
| --- | --- |
| 前缀模块 | Python 3.11 及以上、Wine、wineserver、bubblewrap |
| display | i686 MinGW GCC；Hyprland Lua 配置接口 |
| desktop | i686/x86_64 MinGW GCC、Python、Thunar、GIO |
| docs | Python、对应企业微信原版 CEF DLL |
| docs-ime | Python 3.11 及以上、i686 MinGW GCC、Wine、Fcitx5 |
| xim-reconnect | C 编译器、make、pkg-config、curl、tar、patch、sha256sum、X11 构建依赖 |
| meeting | i686 MinGW GCC；按需准备微软官方 x86 VC++ 安装包 |
| camera | 匹配的 Wine 库和头文件、pacman 包记录、GCC、V4L2 |
| screencast | G++、pkg-config、libportal、PipeWire、X11 开发文件 |
| clipboard | Python、binutils、GCC/G++、x86_64 MinGW G++ |
| wine-server | curl、make、flex、bison、patch、i686 MinGW GCC，11.23 的图片模块也需这些工具 |
| copyq | Python 3.11 及以上、正在运行的 CopyQ，无需编译或 Wine 会话 |

原生桌面共享还需要工作的 PipeWire、xdg-desktop-portal 和对应桌面后端。
系统依赖需自行安装，无需为了使用其他模块降级整个系统的 Wine。
摄像头旧模块在 `11.18` 下预期拒绝构建，见[版本升级](upgrade.md)。

## 3. 只构建需要的模块

没有默认安装全部模块的命令。以下步骤以 `docs` 和 `clipboard` 为例，
请只执行适合自己环境的模块命令。

```sh
./wecom-fix build docs --prefix "$WECOM_PREFIX"
./wecom-fix build clipboard --prefix "$WECOM_PREFIX"
```

构建产物在仓库 `build/<模块>/`；模块之间互不覆盖。
输出产物哈希、适用前缀、应用版本和模块定义进入本地构建清单。
构建不会启用模块；安装后需要从统一入口启动才会加载修复。
`copyq` 桌面规则无需构建，通过 `install copyq` 单独启用，
不依赖 `launch`。详情见 [CopyQ 历史预览](../features/copyq.md)。
依赖不足或哈希不符会立即报错；不要删除检查来“继续安装”。

`xim-reconnect` 会按系统库哈希选用源码，下载缺失的源码包并核对哈希。
请保留同一次构建的 `libX11.so.6.4.0`、`build-profile.json` 和管理器生成的
`build.json`。已有启动器的直接构建方式只生成前两项，详见[重连模块][xim]。

在 Arch Wine 11.23-1 上，`clipboard` 和 `wine-server` 共用一次源码构建。
首次构建会下载按提交固定的 Wine 归档，核对源码、补丁和产物的 SHA-256。
可用 `WECOM_WINE_ARCHIVE` 指定相同归档的绝对路径。缓存和依赖见
[Wine 11.23](../features/wine-11.23.md)。选择其中一个模块不会自动安装另一个。

## 4. 查看计划并安装

```sh
./wecom-fix install docs --prefix "$WECOM_PREFIX" --dry-run
./wecom-fix install clipboard --prefix "$WECOM_PREFIX" --dry-run
```

预检核对构建清单、产物和目标组件，并显示计划。前缀占用和重复安装在正式安装时检查。
已有同名模块时先按[回滚说明](rollback.md)处理旧版。安装前正常退出
该前缀内的企业微信、文档和会议进程。

`desktop` 需要三个前缀入口都在前缀内，且 PE 架构符合预期。
v0.5.0 及更早的转接器请先核对[迁移和回滚方式][desktop]。

```sh
./wecom-fix install docs --prefix "$WECOM_PREFIX"
./wecom-fix install clipboard --prefix "$WECOM_PREFIX"
./wecom-fix doctor --prefix "$WECOM_PREFIX"
```

管理器保存原注册表值。原版 DLL 通过启动时只读绑定使用私有副本，
不会写回系统 Wine。会议入口模块是明确例外：它可能在缺失位置新增
`SLWGA.dll`，已知旧兼容库先备份，未知文件拒绝覆盖。

## 5. 从统一入口启动

```sh
./wecom-fix launch --prefix "$WECOM_PREFIX"
```

统一入口逐项校验该前缀的安装记录。任何一项校验失败都会阻止这次启动。
`doctor` 不会启动企业微信，也不会确认用户手动配置的 Hyprland 规则。
未指定 `--prefix` 时，`doctor` 只检查用户级 CopyQ 规则。
入口仅对当前进程树使用 XWayland，并保留输入法所需环境变量。
Wine 辅助进程和企业微信使用同一个文件视图，辅助进程随本次会话管理。

先完成目标模块文档中的真实界面验收，再决定是否将桌面快捷方式的
`Exec` 改为本仓库入口及绝对前缀路径。修改前备份原 `.desktop` 文件。
无需覆盖当前的 `wecom-hyprland` 启动器；保留它便于回退对照。

不要同时使用旧入口和新入口打开同一前缀。
已有外部 Wine 会话可能复用视图之外的 wineserver，故工具会拒绝混用。

### 已有会话中的工作台与文档输入桥

`docs-ime` 可附加到已有企业微信会话。先确认会话与构建使用同一套 Wine 环境，
并且没有正在运行的旧桥。若正在使用 v2，先看[切换步骤][ime]，保留旧版目录。
`--verify-only` 只做组件校验，去掉它才会运行辅助程序。

```sh
./wecom-fix build docs-ime --prefix "$WECOM_PREFIX"
python3 build/docs-ime/start.py --prefix "$WECOM_PREFIX" --verify-only
python3 build/docs-ime/start.py --prefix "$WECOM_PREFIX"
```

另开终端，重新设置 `WECOM_PREFIX`，再用上一条命令追加 `--stop` 可停止转交。
此方式只附加辅助程序，管理器的正式安装和移除仍要求先退出 Wine 会话。
替换桥接 DLL 后必须退出整个企业微信会话再启动，
仅停止并再次启动辅助程序不能保证卸载旧 DLL。
详细验收及限制见[文档中文输入](../features/docs-ime.md)。

### 已有启动器和独立诊断

- [XIM 重连][xim]也能单独接入已有启动器。两种方式选一种，升级后完整退出并重开企微。
- [GTK 文件选择器][picker]另需 GTK 3、PyGObject、x64 MinGW GCC
  及已核验的 Wine 11.22 或 11.23 运行环境，使用该模块的独立安装器。
- [完整 Wine 运行环境选择](runtime-recovery.md)依赖部署时生成的清单和配套文件。
- [标准气泡通知诊断][notify]仅适用于明确加载固定 Explorer 路径的旧版布局。
  需另备已验证的诊断组件。请勿用它测试按哈希命名的启动器副本。

最后三项不在 `wecom-fix list` 中，`doctor` 也不检查这些独立工具。

## 6. 可选的桌面配置

以下操作与模块安装分开，按文档显式执行：

- [Hyprland 窗口规则和菜单点击](../features/display.md)。
- [Thunar/WPS 默认程序与 Wine 文件关联](../features/desktop.md)。
- [微软运行库安装](../features/meeting.md)。
- [停用旧剪贴板转换服务](../features/clipboard-legacy.md)。
- [CopyQ 企业微信图片历史预览](../features/copyq.md)。

这些操作有独立的影响范围和恢复方法，不要把它们等同于 DLL 模块回滚。

## 7. 安装文件与恢复数据

| 位置 | 内容 |
| --- | --- |
| 仓库 `modules/<模块>/` | 模块源码、构建脚本及配置 |
| 仓库 `build/<模块>/` | 当前构建产物与适用前缀清单 |
| XDG 数据目录 `wecom-fixes/<摘要>/modules/` | 安装副本与回滚状态 |
| XDG 数据目录 `wecom-fixes/<摘要>/` | 会话锁、启动描述及私有请求队列 |
| XDG 数据目录 `wecom-fixes/copyq/` | CopyQ 原生命令备份与专用规则状态 |

XDG 数据目录默认是 `~/.local/share`；摘要来自完整前缀路径。
安装状态目录只允许当前用户访问，保存卸载所需的原值和备份。
不要手动删除安装状态以跳过错误，否则可能丢失注册表和兼容库备份。

## 特殊安装路径

共享库通过 `LD_PRELOAD` 加载，该变量以空白或冒号分隔路径。
安装状态目录包含这些字符时，屏幕共享模块会明确拒绝安装或启动。
桌面模块的私有 `PATH` 同样不能使用含冒号的目录。
中文及普通前缀目录中的空格不受此限制；状态目录来自 `XDG_DATA_HOME`。
需要时将 XDG 数据目录设置为没有这些分隔符的独立路径，并保持启动时一致。

[display]: ../features/display.md
[desktop]: ../features/desktop.md
[ime]: ../features/docs-ime.md
[clipboard]: ../features/clipboard.md
[camera]: ../features/camera.md
[xim]: ../../modules/xim-reconnect/README.md
[xim-test]: ../../modules/xim-reconnect/validation-workbench.md
[picker]: ../../modules/native-file-picker/README.md
[notify]: ../notification-diagnostic.md
