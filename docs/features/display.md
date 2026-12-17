# 窗口、菜单与 96 DPI

[返回首页](../../README.md) · [使用说明](../usage/README.md)

## 只修复搜索结果窗

如果输入搜索词后结果面板一闪就消失，先看
[Hyprland 片段](../../modules/display/hyprland.lua)里的
`wecom-fixes-search`。该规则与 96 DPI 设置、阴影辅助程序相互独立。

1. 备份现有配置。用 `dofile` 引用仓库片段的用户，确认引用指向新版文件。
   若此前手动复制过规则，只同步 `wecom-fixes-search` 对应的整个
   `hl.window_rule` 块，避免重复加载或覆盖其他应用的配置。
2. 按下文检查 Lua 语法并重载。关闭已经显示的搜索面板，再输入搜索词。
3. 确认结果持续显示，悬停时能继续改词，按 Esc 可以关闭。

只调整这条规则无需执行 `wecom-fix install display`。
若消失的是中文输入法候选，请另查[输入法重连](../../modules/xim-reconnect/README.md)。

## 解决的问题

企业微信以 Wine/XWayland 运行时，装饰阴影可能成为黑框，
会议共享的边框可能遮住画面，右键菜单超出主窗口后可能无法点击。
模块按普通窗口、装饰层、真实菜单分别设置显示和输入行为。

左侧搜索结果窗 `SearchResultWindow2` 也需要单独的焦点规则。
它是由主窗处理键盘输入的非激活工具窗。现场对照发现，弹出时合成器
将它设为活动窗口，而 X11 键盘焦点仍留在主窗，随后搜索面板立即消失。
规则禁止它初次显示和悬停时自动取得焦点，保留鼠标输入，
以便继续选择搜索结果。规则同时限定 `wxwork.exe` 和完整窗口标题，
不改变空标题装饰层、其他应用或输入法候选窗。

另一个问题是较高 Wine DPI 下的内嵌会议布局与共享控件异常。
模块将专用前缀设为 96 DPI；聊天文字大小通过企业微信自己的设置调节。
这会影响同一 Wine 前缀内的其他程序，因此必须使用专用前缀。

## 模块由什么组成

| 文件 | 作用 |
| --- | --- |
| `shadow-guard.c` | 识别并隐藏特定装饰层 |
| `hyprland.lua` | 按窗口角色设置焦点、透明度和点击转交 |
| `module.json` | 记录两处 96 DPI 注册表设置及辅助进程 |
| `build.sh` | 从源码构建 32 位辅助程序 |

辅助程序仅处理满足条件的窗口：

- `PerryShadowWnd`：进程必须为 `WXWork.exe`，且所有者属于同一进程。
- `screen_share_tracker`：窗口类必须为 `Qt5158QWindowIcon`，
  具有分层、鼠标穿透和工具窗口样式；进程必须为
  `WXWork/WeMeet` 路径下的 `wwmapp.exe`。

会议功能工具栏不符合这些条件，不会被隐藏。
辅助程序监听窗口显示事件；找到企业微信后跟随其进程寿命退出。
若 60 秒内没有找到目标装饰层，则自行退出，不无限保留 Wine 会话。

```mermaid
flowchart LR
    A[企业微信窗口] --> B{窗口角色}
    B --> C[普通窗口：保持完整显示]
    B --> D[特定装饰层：隐藏损坏阴影]
    B --> E[真实菜单：允许输入]
    E --> F[动态标签限定左键转交]
    B --> G[搜索结果窗保留主窗键盘焦点]
```

Hyprland 片段给精确匹配企业微信 class 和 `menu` 标题的窗口打标签，
再把左键转交给该标签，避免匹配其他应用中同名的菜单窗口。
动态标签和规则语义参见 [Hyprland 官方窗口规则][rules]。

[rules]: https://wiki.hypr.land/configuring/core/rules/window-rules/

## 依赖与构建

需要 Wine、`i686-w64-mingw32-gcc`；配置片段面向
Hyprland 0.56.2 的 Lua 接口。旧式 `.conf` 配置不能直接加载该文件。

在仓库根目录执行，路径替换为自己的专用前缀：

```bash
PREFIX="$HOME/.local/share/wecom/prefix"
./wecom-fix build display --prefix "$PREFIX"
```

构建只向仓库 `build/display/` 写入产物，
不接触正在运行的企业微信，也不改变当前桌面配置。

## 安装完整模块与加载窗口规则

先正常退出这个前缀内的企业微信及其他 Wine 程序，再安装：

```bash
./wecom-fix install display --prefix "$PREFIX"
./wecom-fix doctor --prefix "$PREFIX"
```

安装器保存原值后写入：

- `HKCU\Control Panel\Desktop` 下的 `LogPixels=96`。
- `HKCC\Software\Fonts` 下的 `LogPixels=96`。

安装不会自动改写你的 Hyprland 主配置。将本仓库片段的绝对路径
加入 `~/.config/hypr/hyprland.lua`，例如：

```lua
dofile(os.getenv("HOME") .. "/src/wecom-fixes/modules/display/hyprland.lua")
```

这个例子假定你将仓库放在 `~/src/wecom-fixes`，请按实际位置改写。
先移除旧的企业微信规则和只按标题匹配的左键绑定，避免规则互相覆盖。
只删除企业微信对应段落，保留自己的其他桌面规则。

```bash
luac -p modules/display/hyprland.lua
luac -p "$HOME/.config/hypr/hyprland.lua"
hyprctl reload config-only
hyprctl configerrors
```

已安装完整模块时，再从统一入口启动，使阴影辅助程序随会话运行。

```bash
./wecom-fix launch --prefix "$PREFIX"
```

聊天字体可在企业微信“设置 → 通用 → 字体大小”中调大。
建议保留 96 DPI；整体提高 Wine DPI 可能使会议布局问题再次出现。

## 怎么确认生效

1. 主窗口可正常点击、输入和移动；没有额外黑框。
2. 在会话列表和消息上分别打开菜单，等待、悬停后菜单仍在。
3. 移动主窗口，让菜单超出主窗口边缘，点击“另存为”后取消。
4. 点击菜单外部，确认关闭菜单且普通左键行为正常。
5. 实际进入内嵌会议，检查控件位置和共享工具栏；共享边框不遮挡画面。
6. 企业微信退出后，确认对应 `shadow-guard.exe` 随后退出。
7. 关闭并重新打开搜索面板，输入和连续修改中英文查询，确认结果稳定。
   将鼠标移入结果区，检查悬停、上下键选择、点击结果及 Esc 关闭。
   `no_initial_focus` 在窗口显示时生效，重载后须重新打开搜索面板。

## 已验证环境与限制

2026-09-21，在 Arch Linux、Hyprland 0.56.2、Wine 11.17、
企业微信 5.0.11.6018 环境中，菜单超出主窗口后的“另存为”操作
有实际界面验证记录；96 DPI 下的会议控件与共享表现有使用确认记录。
这些记录对应 `wxwork-menu-input` 焦点规则和装饰层辅助程序。

2026-09-28，Arch Linux、Wine 11.18 环境下的 C 编译和 Lua 语法检查通过。
本模块的动态标签点击转交规则尚未完成实际菜单交互验证。
会议装饰层识别依据企业微信 5.0.11.6018 的窗口类名和进程路径，
升级企业微信后需要重新检查。

2026-11-13，Hyprland 0.57.1、Wine 11.21、企业微信 5.0.11.6018：
确认搜索结果窗的 X11 标题为 `SearchResultWindow2`，类为 `wxwork.exe`，
且关联主窗口。新增搜索规则通过 Lua 语法检查和本机配置重载。
临时移除该规则并输入 `sun`，搜索结果窗显示约 56 毫秒后消失：
显示期间 `_NET_ACTIVE_WINDOW` 指向搜索窗，X11 键盘焦点仍在主窗，
两者不一致，随后搜索框失去蓝色焦点边框。恢复规则后使用相同查询，
结果窗持续显示超过 20 秒，活动窗口与 X11 键盘焦点均保持在主窗。
这组对照确认了搜索窗自动激活导致的焦点状态错位。
实际界面还完成以下检查：

- 英文 `sun` 的搜索结果在悬停、连续向下两次再向上选择时保持显示。
- 输入 `ceshi` 时中文输入法候选保持可见，空格确认“测试”后搜索结果稳定。
- 输入 `sun` 并确认“孙”后，结果悬停正常，点击首个联系人成功打开对应会话。
- 连续三轮将查询从 `sun` 改为 `sunn` 再改回 `sun`，结果持续显示，
  活动窗口与 X11 键盘焦点均保持主窗；每轮 Esc 均关闭面板并清空查询。
- 重新输入查询后点击面板外部，搜索结果正常关闭。
- 会话右键菜单静置超过 2 秒仍显示，移入菜单项后高亮且再等 2 秒仍显示，
  Esc 正常关闭；检查期间未点击菜单操作。

本轮未检查搜索结果窗超出主窗口后的点击。

使用时还应注意：

- 本模块不需要旧的 `menu-zorder-guard` 轮询程序，请勿同时启用。
- 不要将真实菜单统一设为 `no_focus=true`，否则窗口外的菜单项可能无法点击。
- 搜索结果窗同样保留 `no_focus=false`；不要把它加入菜单点击转交标签。
  旧版配置若手工复制过规则，需同步新增 `wecom-fixes-search` 规则。
- 不要启用 `opaque` 或 `force_rgbx`，它们会破坏装饰层自己的透明通道。
- 单击偶发打开独立窗口的原因尚未确定；重启后恢复不代表根因已消除。

## 回滚

正常退出企业微信后执行：

```bash
./wecom-fix remove display --prefix "$PREFIX"
```

管理器按安装记录恢复 DPI 原值。再移除自己加入的 `dofile(...)`，
恢复安装前的企业微信窗口规则并重新加载 Hyprland。
卸载模块不会擅自修改用户的 Hyprland 文件。
