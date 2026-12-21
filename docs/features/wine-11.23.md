# Arch Wine 11.23-1 适配与验收

[返回首页](../../README.md) · [升级步骤](../usage/upgrade.md) · [发版检查](../releasing.md)

本次验证使用 Arch Extra x86_64 的 `wine 11.23-1`、企业微信 `5.0.11.6018`、
Hyprland、XWayland 和 libX11 1.8.14-1。其他发行版编译的同版本 Wine 仍需单独核验。
请按症状选择模块。工作台输入问题通常从 [XIM 重连][xim] 和[输入桥][ime]查起。

## 哪些组件发生了变化

| 组件 | 适用范围和处理方式 |
| --- | --- |
| `docs-ime` | v3 新增 11.23-1 的系统及前缀组件组合，保留原三项企微宿主校验 |
| [GTK 选择器][gtk] | 同时验证两个架构的 `comdlg32.dll`，关闭后按前台身份恢复焦点 |
| [剪贴板][clip] | 11.23 的粘贴路径用源码重建，保留旧版本的偏移校验 |
| `wine-server` | 文档切回消息时停止隐藏窗口的绘制，保留作业关闭时的退出保护 |
| [桌面转接][desktop] | 记录系统及前缀 Explorer 指纹，为原件创建只读使用的私有副本 |
| [摄像头][camera] | 用同一系统包的头文件和后端重建，检查源码、库和 32 位媒体结构 |

### 输入桥

[源码核验][abi]记录了十个相关文件。`ntuser.h` 中新增的消息位于已有 IME 消息之后，
`win32u/message.c` 的窗口激活等变更保留输入队列路径。11.23 的 DPI 参数使用标量，
每显示器坐标路径的值为 0。`NtUserImeDriverCall` 仍为 `0x0305`，
`SetIMECompositionRect` 为 6，`WINE_IME_TO_ASCII_EX` 为 0。
[二进制记录][binary]列出五个系统文件。实际加载还会检查两份前缀 DLL 和三个应用宿主。

```sh
python3 modules/docs-ime/audit-source.py \
  --source /path/to/wine-11.23 --wine-version 11.23
```

### 文档切回消息

从共享表格切回“消息”后，聊天内容已经出现，鼠标在正文中移动时表格又盖回来。
在 Wine 11.23 中，子窗口即使保留 `WS_VISIBLE`，也要按父窗口状态裁剪绘制范围。
该版本漏掉了对父窗口的检查，导致隐藏面板里的网页仍能画到主窗口上。

`wine-server` 合入[上游三项修复][visibility]，恢复父窗口可见性判断，
同时修正窗口对象传递和到达桌面窗口时的返回值。此改动影响专用会话内所有窗口。
若遇到文档白屏或中文输入问题，分别检查 `docs` 和 `docs-ime`。

### 进程退出与图片输入

某些进程持有的最后一个作业句柄关闭时，作业中的请求线程也会退出。
服务端的 `current` 可能已经为空。上游 [MR !12645][job] 中的保护逻辑
只在请求线程仍存在时读取它的状态。文档切换修复仍保留这项保护。

`wine-server` 与 `clipboard` 共用[构建脚本][build]。首次构建任一模块时，
脚本获取 [Wine 11.23][upstream] 的已审查提交，核对归档与三份补丁，构建并核对产物。
管理器分别安装，只有选择对应模块才会在企微会话内映射该文件。
若已有启动器提供同版服务修复，请沿用原服务入口，避免重复包装。

| 项目 | 取值 |
| --- | --- |
| 提交 | `6a4bd25bb98dd0a840bef4a5ee8e8f4e07f3a987` |
| 工具链 | Arch GCC 16.2.1、MinGW GCC 16.2.0-2、binutils 2.47 |
| 缓存 | `$XDG_CACHE_HOME/wecom-fixes/11.23`，默认从 `~/.cache` 开始 |
| 离线源码 | `WECOM_WINE_ARCHIVE` 指向同一提交、同一 SHA-256 的 tar.gz |
| 其他缓存目录 | `WECOM_WINE_BUILD_CACHE` 指向当前用户独占写入的绝对路径 |

服务缓存位于构建缓存目录的 `<服务产物 SHA-256>/wineserver`。
首次构建新服务时保留 v0.6.0 的旧文件及原归档。RichEdit 的产物哈希不变。

依赖包括 GCC、make、flex、bison、patch、curl、binutils、i686 MinGW GCC 和
对应的 strip。`clipboard` 还要用 x86_64 MinGW G++。源码归档约 76 MB，
请预留编译空间。更换工具链可能使结果哈希变化，应重新核对构建和验收记录。

## 安装、更新与回退

使用统一管理器时，先确认系统包和专用前缀，完成构建和预检。

```sh
./wecom-fix build wine-server --prefix "$WECOM_PREFIX"
./wecom-fix install wine-server --prefix "$WECOM_PREFIX" --dry-run
```

保存工作，从托盘选择“退出”并等同一前缀的所有 Wine 进程结束。
已用统一管理器安装旧版服务时，先在原安装目录按原记录移除旧模块。
首次安装请跳过这一步。

```sh
./wecom-fix remove wine-server --prefix "$WECOM_PREFIX"
```

在新版源码目录安装、检查并启动。

```sh
./wecom-fix install wine-server --prefix "$WECOM_PREFIX"
./wecom-fix doctor --prefix "$WECOM_PREFIX"
./wecom-fix launch --prefix "$WECOM_PREFIX"
```

回退时先正常关闭该前缀的所有程序，再执行以下命令。系统原服务文件保持原样。
如需保留原版作业退出保护，随后从 v0.6.0 源码重新构建并安装旧版服务。

```sh
./wecom-fix remove wine-server --prefix "$WECOM_PREFIX"
```

已有[成套私有运行环境][runtime]时，继续使用原入口。原服务保留在旧配置中，
新配置应同时核对服务文件、运行环境清单和依赖该服务指纹的其他组件。
不要只替换运行中的文件、跳过指纹检查或与统一管理器重复安装。

## 文档切换回归

仅运行此项时使用下面的命令。需要 Xvfb、Bubblewrap、D-Bus 和两种架构的 MinGW。
可加 `--xvfb /absolute/path/to/Xvfb` 指定可执行文件。全套测试也包含这一项。

```sh
python3 tools/wine_smoke.py --visibility-only
```

[测试程序][probe]只创建合成窗口。原版和修复版使用各自独立的临时前缀和 X 显示，
不需要企微账号。子进程在两层父窗口交替隐藏后，分别用普通和重新计算裁剪范围的
绘图上下文绘制位图，父进程核对裁剪区域和测试屏幕上的像素。随后重新显示父窗口，
并检查最小化和还原。每种架构各做 10 轮，程序异常退出或对照结果不符均报错。

| 2026-12-21 检查 | 原版 11.23-1 | 修复版 |
| --- | --- | --- |
| 32 位和 64 位合计，隐藏后覆盖底图 | 40 / 40 次 | 0 / 40 次 |
| 父窗口重新显示后成功绘制 | 20 / 20 次 | 20 / 20 次 |

在同一份临时前缀中用统一管理器依次安装、启动和移除 v0.6.0、新版、v0.6.0。
三轮共用构建缓存。32 位测试程序分别测得 20、0、20 次覆盖，
每轮 `doctor` 通过，系统服务和旧版缓存文件的哈希均未变化。

登录企微后的手动验收步骤如下。

1. 在“文档”中打开一份可查看的共享表格，等正文显示。
2. 切回“消息”，在现有聊天正文中来回移动鼠标，停留几秒。
3. 核对聊天区始终可见，切回文档时表格能正常显示。

实机使用与仓库产物逐字节相同的专用服务。修复前，隐藏的 16 个窗口中有 6 个
仍有可绘制范围。修复后对同一共享表格复测三轮，每次切回消息时，16 个窗口的
可绘制范围均为空。聊天区未再出现表格，切回文档后表格仍能正常显示。
未编辑表格或发送消息。此次服务产物 SHA-256 为
`e4460ec3cbb2eef7dcc1e8687e9990fc0210a03ecde96cad1bea4e1d952b968b`。

## 2026-12-17 验收

- 已登录企微的临时启动视图使用分支产物。请假事由中键入 `ceshi`，Rime 显示候选，
  空格选中“测试”后文字进入网页。两次打开并取消附件选择后，仍能继续输入。
  搜索框连续选词后可选中结果，输入法保持连接。
- 实际草稿接收 PNG、BMP 和内部回贴。已存在的单张聊天图片复制后，
  原格式和所有者保留，Wayland 读到同尺寸 PNG。测试文字和图片已清空。
- 真实摄像头的 32 位 DirectShow 格式枚举和本地预览通过，退出后释放设备。
  没有入会、保存画面、发送消息、上传附件或提交审批。
- 隔离前缀内验证全部前缀模块的安装、统一入口冷启动、正常退出、卸载和 `doctor`。
  另在 Wine 11.22 及 11.23 各验证 5 轮桌面启动和退出。
- 隔离 Xvfb 的 RichEdit 原版对照没有触发图片回调，修复版执行检查和粘贴回调。
  x86 与 x64 的作业关闭、服务继续响应、20 项文件对话框检查均通过。
  另在隔离的双进程输入框中，Fcitx5 重启前后都能通过 Rime 选字上屏。

附加检查可在已安装 Xvfb 的本机运行。需要 python-xlib、PyGObject、GTK 3、
Thunar、D-Bus、Bubblewrap、两个架构的 MinGW 和上述构建依赖。
默认使用无网络的临时前缀和独立 X 显示，不访问摄像头。设备验证须单独[启用][camera]。

```sh
python3 tools/wine_smoke.py
python3 tools/wine_smoke.py --desktop-only
```

`--desktop-only` 只验证系统 Wine 上的桌面代理、真实开关窗和 Thunar 定位。
其他功能及尚未覆盖的场景见[验证矩阵](../validation.md)。

[xim]: ../../modules/xim-reconnect/README.md
[ime]: docs-ime.md
[gtk]: ../../modules/native-file-picker/README.md
[clip]: clipboard.md
[desktop]: desktop.md
[camera]: camera.md
[abi]: ../../modules/docs-ime/abi-evidence-wine23.json
[binary]: ../../modules/docs-ime/binary-evidence-wine23.json
[build]: ../../modules/clipboard/riched20/source_build.py
[visibility]: ../../modules/clipboard/riched20/LICENSE.md
[runtime]: ../usage/runtime-recovery.md
[probe]: ../../tests/wine-visibility.c
[upstream]: https://github.com/wine-mirror/wine/tree/wine-11.23
[job]: https://gitlab.winehq.org/wine/wine/-/merge_requests/12645
