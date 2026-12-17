# 企业微信 GTK 文件选择桥接

[返回首页](../../README.md) · [已有启动器的运行环境][runtime]

点击企业微信的文件选择入口后，显示系统 GTK 文件选择窗口。
选择结果通过原窗口交回 Wine/企业微信，保留原应用的附件校验与回调。
GTK 窗口中的“使用原窗口”可以对当前请求恢复原选择器。

## 适用范围

- 仅企业微信专用前缀内的 `WXWork.exe`、`WXWorkWeb.exe`。
- Arch Wine 11.22-1、11.23-1。启动时校验同组双架构 `comdlg32.dll` 的哈希。
- Win32 经典打开框与 `IFileOpenDialog`；保存框与纯文件夹框不接管。
- 中文、空格、单选及同目录多选；文件类型筛选不区分大小写。
- 带额外自定义控件、不兼容布局或过长路径会保留或恢复原窗口。
- 歧义路径会在 GTK 中提示，可重新选择或点击“使用原窗口”。

Thunar 是文件管理器，不提供这里需要的 Win32 文件选择返回协议。
本模块使用 GTK 3，可使用系统主题、目录侧栏和书签。
不修改 Wine DLL、企业微信程序文件或其他 Wine 前缀。

## 构建与现有启动器安装

依赖 Python 3、PyGObject、GTK 3、Wine、Bubblewrap 和 MinGW x64 GCC。
取消后恢复键盘输入还需 Hyprland 的 `hyprctl` 和 `python-xlib`。
运行桥接需要已有企业微信的 `wine-runtime-compat` 已验证运行时配置。
本模块有独立安装器，`wecom-fix list` 不列出此模块。
运行环境来源与边界见[已有启动器运行环境说明][runtime]。

安装前先确认四项条件。

1. `~/.local/share/wecom-hyprland/wine-runtime-compat/` 下已经有
   `launch-existing.py` 和 `installed.json`。传入的前缀须与清单一致。
2. 桥接运行时选中的配置为 `wine-11.22-1` 或 `wine-11.23-1`，两个架构的
   `comdlg32.dll` 都通过核验。其他版本会保留原窗口。
3. 已有启动器只含一处 `app_dir="$WINEPREFIX/drive_c/Program Files (x86)/WXWork"`，
   首次安装时没有文件选择桥接标记块。目标目录的父目录应已存在，目标目录本身须尚未创建。
4. 返回选择结果时会检查前缀中的 `Z:` 盘是否映射到 `/`。映射不同请使用原窗口，
   无需为了本模块扩大已有前缀能访问的目录范围。

```sh
bash modules/native-file-picker/build.sh
python3 modules/native-file-picker/install-existing.py \
  --launcher /absolute/path/to/wecom-launcher \
  --prefix /absolute/path/to/wecom-prefix \
  --destination /absolute/path/to/native-picker \
  --build build/native-file-picker
```

初次安装创建启动器备份，只添加自己的标记区块。旧的单版本记录只接受 11.22。
已有标记区块时，在上面命令末尾加 `--update` 并换一个尚不存在的 `--destination`。
安装器核对唯一标记块和前缀，原位更新区块，保留旧目录与本次启动器备份。
旧桥接实例正常退出后再用新入口启动。
以后从此启动器打开企业微信时，辅助程序自动启动，不需单独执行命令。
这不是桌面登录自启动；直接绕过该启动器运行 `WXWork.exe` 不会自动加载。
已启动的企业微信可独立运行安装目录中的 `bridge.py --prefix ...`，
无需重启应用。同一前缀的文件锁防止重复实例。

恢复默认行为时，先结束本模块的 `bridge.py` 进程，
再从启动器删除 `BEGIN/END WECOM NATIVE FILE PICKER` 区块。
不要覆盖启动器的其他新改动。

## 故障恢复与边界

原窗口在 GTK 窗口显示后才隐藏；关闭桥接进程或管道断开会恢复原窗口。
原应用拒绝所选文件、控件回填失败或布局变化时，恢复原窗口继续处理。
企业微信全部退出后辅助进程自动结束。
提交前重新核对对象、窗口、原接口选项及结果缓冲区，避免使用过期数据。
生产日志仅记录事件类型，不记录选择的文件路径。

当前只保证选择器接管与路径返回，不以自动测试代替实际附件发送验收。
实机检查仅打开与取消选择器，不发送消息、不上传附件、不提交审批。

## 验证

2026-12-17 在 11.23-1 上，32/64 位的经典 ANSI、Unicode 和 COM 选择器共
20 项隔离测试通过。真实审批表打开并取消 GTK 对话框后，XWayland 有时仍把
键盘焦点留在 `PointerRoot`。现在只在原窗口关闭、没有新请求、Hyprland 与 X11
均指向同一前缀的企微主窗时，恢复这个空缺的焦点。已有其他输入焦点时不会改动。
实测连续取消两次后，Rime 仍能在请假事由中显示候选并上屏。

2026-11-17 在企业微信 5.0.11.6018、Wine 11.22、Hyprland 0.57
中实测聊天发送文件和审批添加附件的 GTK 打开、取消及返回界面。
另在实际运行时视图中验证启动校验与 GTK 初始化，包括继承现有输入法环境。
未退出生产应用重测完整冷启动，也未发送或上传实际附件。

```sh
python3 tools/check.py
python3 -m unittest tests.test_native_file_picker -v
```

`tests/native-file-picker-probe.c` 为无网络的独立 API 验证器，
可编译为 x86/x64，覆盖 `classic-w`、`classic-a`、`com`，
以及 `--multi`、`--hook`、`--hook-veto`。
自动选择参数只允许用于独立测试前缀和精确匹配的测试进程。

[runtime]: ../../docs/usage/runtime-recovery.md
