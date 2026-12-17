# Thunar、办公文档与桌面打开入口

[返回首页](../../README.md) · [使用说明](../usage/README.md)

## 当前安装限制

**请先保留已能使用的桌面转接。** 在 v0.4.0 和 v0.5.0 中，
`./wecom-fix list` 列出 `desktop`，转接器也可以编译。
但[模块清单](../../modules/desktop/module.json)中三个 Explorer 目标均缺少
[管理器](../../tools/manager.py)要求的哈希限制，安装和预检会在写入前停止，
提示“目标组件缺少哈希限制”。重新编译或改用另一个前缀无法补齐清单。

本文保留转接设计、历史验证和手动设置说明。请勿通过删改校验来安装。
单独设置 MIME 默认程序不依赖转接器，也无法代替 Explorer 请求转接。

## 解决的问题

企业微信“打开文件夹”通常调用 Wine 的
`explorer.exe /select, C:\...\文件名`，不直接使用 Linux 目录默认程序。
因此，仅将 `inode/directory` 改成 Thunar，不能覆盖这个入口。

Wine 的 `winebrowser` 在 Hyprland 环境中可能走入终端浏览器分支，
或者传出 `file://home\用户\目录` 这样的异常 URI。
模块通过私有 `xdg-open` 将请求交给 GIO 和已有桌面默认程序。

## 工作流程

```mermaid
flowchart LR
    A[企业微信：打开文件夹] --> B[私有 Explorer 转接器]
    B --> C[当前用户的目录请求队列]
    C --> D[宿主 Python 桥接器]
    D --> E[Thunar 打开所在目录]
    B --> F[其他 Explorer 参数：原始 Wine Explorer]
    G[文档或链接] --> H[winebrowser]
    H --> I[私有 xdg-open]
    I --> J[GIO 与已有桌面默认程序]
```

`/select,` 的文件路径转为所在目录；不会执行文件，也不会自动选中文件。
本地盘符的目录支持中文和空格。网络共享及其他 Explorer 参数回退原程序。

设计上，Bubblewrap 会把转接器只读绑定到以下三个前缀入口。
原始前缀文件保持原样。

- `drive_c/windows/explorer.exe`
- `drive_c/windows/system32/explorer.exe`
- `drive_c/windows/syswow64/explorer.exe`

当前管理器要求在安装前核对目标文件，不能只记录安装当时的哈希。
以下构建和预检步骤可用于确认现状。

## 依赖与构建

需要 Python 3、Thunar、GIO、Bubblewrap、Wine，以及
`i686-w64-mingw32-gcc` 和 `x86_64-w64-mingw32-gcc`。

模块按 Arch Linux 的 Wine 布局寻找原始程序：

- `/usr/lib/wine/i386-windows/explorer.exe`
- `/usr/lib/wine/x86_64-windows/explorer.exe`

其他发行版需修改模块中的路径并重新验证，不要盲目创建兼容符号链接。

```bash
PREFIX="$HOME/.local/share/wecom/prefix"
./wecom-fix build desktop --prefix "$PREFIX"
```

## 安装预检

在构建成功后运行下面的命令。当前版本预期返回非零退出码，
并显示上文所述的哈希限制提示。此时不要移除旧模块或执行正式安装。

```bash
./wecom-fix install desktop --prefix "$PREFIX" --dry-run
```

### 转接器设计

设计中通过前缀的 `explorer.exe=native` DLL 覆盖、宿主桥接器和私有
`bin` 目录处理请求。模块本身不改 Linux 全局或用户的 MIME 默认程序。

队列位于当前前缀对应的私有安装状态目录，目录权限为 `0700`，
队列为当前用户所有的 `0600` 常规文件；拒绝符号链接和硬链接。
请求只作为绝对目录传给 `thunar`，不通过 shell 执行。

每条记录限制 32 KiB，队列约 8 MiB 后停止接收并回退原 Explorer。
遇到队列损坏或过大，先退出企业微信和桥接器，再删除状态目录中的
`thunar-queue`；下次启动会重新创建。不要删除整个状态目录，
其中保存模块卸载所需的备份。

## 可选：设置 Thunar、WPS 和原生腾讯会议为默认程序

该操作影响其他应用，故提供单独的显式命令；默认只打印计划：

```bash
python3 modules/desktop/mime-defaults.py
```

确认计划中列出的程序已安装后，显式应用并保留备份：

```bash
BACKUP="$HOME/.local/state/wecom-mime-backup"
python3 modules/desktop/mime-defaults.py \
  --apply --backup-dir "$BACKUP"
```

默认设置目录、Word、Excel、PowerPoint 和 PDF 的 8 项常见 MIME。
脚本保留其他 MIME 关联，包括网页浏览器默认程序。
如需将 `wemeet:` 链接交给原生腾讯会议，在计划和应用时加 `--meeting`。
前提是 `wemeetapp.desktop` 已存在。

恢复命令为：

```bash
python3 modules/desktop/mime-defaults.py \
  --restore --backup-dir "$BACKUP"
```

恢复前检查当前配置与应用后哈希一致。如果你后来又修改了默认程序，
脚本会拒绝整体覆盖，需要对照备份手动合并。

## 可选：让 Wine 办公文档关联进入桌面处理器

现有前缀已经有正常的办公文件关联时，无需重复做这一节。
`office.reg` 和 `async_open.vbs` 提供以下关联：
七类办公扩展名交给 `wscript`，异步调用 `winebrowser`，再交给 GIO。

这一步修改专用前缀的用户注册表，模板采用
`HKCU\Software\Classes`，不会写宿主机的注册表或 MIME 文件。
先退出企业微信并保存完整前缀快照，再进行下列显式操作：

```bash
cp modules/desktop/async_open.vbs "$PREFIX/drive_c/windows/"
WINEPREFIX="$PREFIX" wine reg import modules/desktop/office.reg
```

若目标已有 `async_open.vbs`，先比较并备份，勿直接覆盖未知脚本。
导入前保存的前缀快照是这一可选手动步骤的恢复依据；
`wecom-fix remove desktop` 不会撤销你手动导入的关联。

`wemeet:` 需要同样通过 Wine `winebrowser.exe "%1"` 转接，
再由宿主的 `x-scheme-handler/wemeet` 选择原生会议程序。
是否应转接到原生会议取决于你的工作流，不会自动替代内嵌会议。

## 验证方法与边界

1. 在临时目录内创建带中文和空格的测试文件。
2. 在企业微信的文件菜单使用“打开文件夹”，检查 Thunar 地址栏。
3. 对另一位置的文件再试一次，确认没有重放旧请求。
4. 打开一份自己创建的 Word 或 PDF，确认交给预期的 WPS 应用。
5. 打开普通网页，确认仍遵循已有浏览器默认程序。
6. 正常退出企业微信，确认桥接器被管理器结束。

2026-09-21，在 Arch Linux、Hyprland 0.56.2、Wine 11.17、
企业微信 5.0.11.6018 环境中，直接安装到 Wine 前缀的 Explorer 转接器
已有实际文件菜单验证：Thunar 打开正确目录，Word、PDF 仍使用 WPS。
这一验证结果不覆盖本模块的 Bubblewrap 文件绑定方式。

2026-09-28，Arch Linux、Wine 11.18 环境下的 32/64 位编译通过；
中文空格路径解析、不完整请求重试、异常队列拒绝和 URI 规范化测试通过。
Bubblewrap 文件绑定及原始 Explorer 回退尚未完成端到端桌面验证。

## 回滚已有模块

仅在此前由统一管理器安装且保留安装记录时使用。当前版本无法重新安装此模块，
回滚前请确认已有其他可用方案。先正常退出企业微信。

```bash
./wecom-fix remove desktop --prefix "$PREFIX"
```

管理器按记录撤销本模块安装状态并恢复原 DLL 覆盖值。
由于文件绑定只存在于启动进程视图，不需要往前缀复制回旧 Explorer。
可选的 MIME 默认程序另按本页恢复命令回滚。
