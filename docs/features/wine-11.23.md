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
| `wine-server` | 为 11.23-1 新增独立的进程退出兼容模块 |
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

### 进程退出与图片输入

某些进程持有的最后一个作业句柄关闭时，作业中的请求线程也会退出。
服务端的 `current` 可能已经为空。上游 [MR !12645][job] 中的保护逻辑
只在请求线程仍存在时读取它的状态。这里仅取这一处修改，保留其余服务行为。

`wine-server` 与 `clipboard` 共用[构建脚本][build]。首次构建任一模块时，
脚本获取 [Wine 11.23][upstream] 的已审查提交，核对归档与两份补丁，构建并核对产物。
管理器分别安装，只有选择对应模块才会在企微会话内映射该文件。
若已有启动器提供同版服务修复，请沿用原服务入口，避免重复包装。

| 项目 | 取值 |
| --- | --- |
| 提交 | `6a4bd25bb98dd0a840bef4a5ee8e8f4e07f3a987` |
| 工具链 | Arch GCC 16.2.1、MinGW GCC 16.2.0-2、binutils 2.47 |
| 缓存 | `$XDG_CACHE_HOME/wecom-fixes/11.23`，默认从 `~/.cache` 开始 |
| 离线源码 | `WECOM_WINE_ARCHIVE` 指向同一提交、同一 SHA-256 的 tar.gz |
| 其他缓存目录 | `WECOM_WINE_BUILD_CACHE` 指向当前用户独占写入的绝对路径 |

依赖包括 GCC、make、flex、bison、patch、curl、binutils、i686 MinGW GCC 和
对应的 strip。`clipboard` 还要用 x86_64 MinGW G++。源码归档约 76 MB，
请预留编译空间。更换工具链可能使结果哈希变化，应重新核对构建和验收记录。

如需使用独立服务修复，先确认系统包和专用前缀，构建和预检后完整退出企业微信。

```sh
./wecom-fix build wine-server --prefix "$WECOM_PREFIX"
./wecom-fix install wine-server --prefix "$WECOM_PREFIX" --dry-run
```

确认没有同前缀的 Wine 进程后执行首次安装。

```sh
./wecom-fix install wine-server --prefix "$WECOM_PREFIX"
./wecom-fix doctor --prefix "$WECOM_PREFIX"
./wecom-fix launch --prefix "$WECOM_PREFIX"
```

回滚时先正常关闭该前缀的所有程序，再执行以下命令。系统原服务文件保持原样。

```sh
./wecom-fix remove wine-server --prefix "$WECOM_PREFIX"
```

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
[upstream]: https://github.com/wine-mirror/wine/tree/wine-11.23
[job]: https://gitlab.winehq.org/wine/wine/-/merge_requests/12645
