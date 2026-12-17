# Fcitx 重启后的 XIM 重连修复

[返回首页](../../README.md) · [输入问题排查](../../docs/usage/upgrade.md) ·
[重连验证](validation-workbench.md)

企业微信运行期间重启 Fcitx5 后，工作台审批页或聊天框可能只显示英文字母，
切换到 Rime 也没有候选。先点进文字框，确认输入法处于中文模式。
如果能看到候选，选字后文字却没有进入网页，请检查
[工作台与文档输入桥](../../docs/features/docs-ime.md)。

## 原因与修复

Wine 可以为同一进程里的不同窗口线程分别打开 X11 连接（`Display`）。
输入法服务退出后，Wine 通过 `XRegisterIMInstantiateCallback`
注册回调，等待服务重新出现。

libX11 的 `imInsClbk.c` 原来在进程内共享回调链表和分派标记。
旧补丁已经按连接安装、移除过滤器并筛选回调。但连接 A 正在分派回调时，
连接 B 仍可能因共享标记而注册失败，之后再次公告也无法触发 B 的回调。

[修订补丁](xim-instantiate-per-display.patch) 做了三项调整。

1. 把回调列表和分派标记放在各自的 `Display` 上，关闭连接时清理。
   同一连接仍允许回调注销自身，最后一个回调退出后再移除过滤器。
2. 先订阅根窗口属性变更，再尝试打开输入法，减少错过服务公告的机会。
3. 在 `imInt.c` 中保护进程共享的输入法对象表。销毁时先取走对应记录，
   避免回调返回后误清其他线程刚复用的位置。访问 X 服务器和执行外部回调时不持有表锁。

补丁只涉及 libX11 的 XIM 连接管理。它不改变按键、文字、Rime 方案或 Wine 私有接口。
[工作台故障与回归记录](validation-workbench.md)列出了复现条件和实测范围。

## 版本与部署范围

| Arch Linux 系统库（64 位） | 构建源码 | 绑定目标 |
| --- | --- | --- |
| libx11 1.8.13-2 | libX11 1.8.13 | `/usr/lib/libX11.so.6.4.0` |
| libx11 1.8.14-1 | libX11 1.8.14 | `/usr/lib/libX11.so.6.4.0` |

[模块清单](module.json)记录两组系统库和源码包的 SHA-256。
脚本按本机系统库哈希选择对应源码。未知构建会停止，需重新验证后再增加配置。

补丁库通过 `bwrap --ro-bind` 进入启动器及其子进程的文件视图，
磁盘上的系统 libX11 保持原样。已从其他入口运行的程序不受该绑定影响。
启动器发起的其他子进程也会继承这个文件视图。

## 构建

需要 Python 3.11 或以上版本、C 编译器、make、pkg-config、curl、tar、patch、
sha256sum 以及 libxcb、X11 协议头文件等 libX11 构建依赖。
缺少 xtrans 时，脚本把它下载并安装到私有构建目录。

两种安装入口选用一种。下面的直接构建适合[接入已有启动器](#接入已有启动器)。
如果使用 `wecom-fix install`，请跳到[统一管理入口](#统一管理入口)。
先在仓库根目录运行以下命令。

```sh
bash modules/xim-reconnect/build.sh "$PWD/build/xim-reconnect"
```

产物目录包含 `libX11.so.6.4.0` 和 `build-profile.json`。
请保留两份文件。下载和构建时会核对源码包与补丁哈希。
安装时会比对源码版本和哈希记录，并复核系统库、补丁文件和实际产物。
即使旧补丁的系统版本一致，缺少 `patch_sha256` 的来源记录仍需重建。

`WECOM_XIM_BUILD_DIR` 可指定下载缓存目录，默认为
`build/xim-source`。脚本在对应版本的临时目录中解包、构建和清理，
`WECOM_BUILD_JOBS` 控制并行构建数量。脚本不会替换系统库。

## 统一管理入口

请把 `WECOM_PREFIX` 设为企业微信专用前缀的绝对路径。
统一构建还会生成管理器所需的 `build.json`，单独运行 `build.sh` 无法代替这一步。

```sh
./wecom-fix build xim-reconnect --prefix "$WECOM_PREFIX"
./wecom-fix install xim-reconnect --prefix "$WECOM_PREFIX" --dry-run
```

正常退出该专用前缀的企业微信及子进程后再安装。若已用统一入口安装旧版，
请先按下文回滚步骤移除旧模块，保留构建目录中的新产物。

```sh
./wecom-fix install xim-reconnect --prefix "$WECOM_PREFIX"
./wecom-fix doctor --prefix "$WECOM_PREFIX"
./wecom-fix launch --prefix "$WECOM_PREFIX"
```

## 隔离回归

测试依赖 Xvfb、libX11 开发文件、xcb-imdkit 和 xcb-util 开发文件。
测试程序使用多条 X11 连接和自建的
`wecom_reconnect_test` XIM 服务模拟输入法公告。
它不需要重启真实 Fcitx，也不需要操作企业微信。

```sh
python3 modules/xim-reconnect/run_tests.py \
  --library "$PWD/build/xim-reconnect/libX11.so.6.4.0" \
  --output /tmp/xim-reconnect-results.json
```

原库对照可能显示 `FAIL`。请以整条命令退出码和结果文件为准。
两个对照组应复现已知缺陷，修订库的七项检查必须全部通过。

系统未安装 Xvfb 时，可通过 `--xvfb /path/to/Xvfb` 使用私有副本。
运行器固定使用 `:177`，不再自动选择显示号。启动前检查当前
`DISPLAY`、锁文件、文件系统 socket 和抽象 socket；
同号显示已被占用或无法核实时直接停止。启动后还核对锁文件 PID
属于本次 Xvfb 子进程。脚本不会清理现有 X11 socket 或锁文件。
所有 C 样本都拒绝任何非精确 `:177` 的 `DISPLAY`，
应始终由运行器启动。

当前运行器执行 19 项检查，包括跨线程并发注册和 5 条连接上的 30 轮服务重启。
结果说明见[新版验证记录](validation-workbench.md)。

### 初版验证记录

2026-10-23 已完成原库 → 补丁库 → 原库的 15 次对照，
记录见 [test-results.json](test-results.json)。
表中“失败”是原库未达到正确行为，属于预期复现结果。

| 场景 | 原库 | 补丁库 | 再切回原库 |
| --- | --- | --- | --- |
| 仅处理第一个连接的事件，不应触发第二个连接回调 | 失败 | 通过 | 失败 |
| 仅处理第二个连接的事件，仍应收到其回调 | 失败 | 通过 | 失败 |
| 移除第一个连接回调后，第二个连接仍能被通知 | 失败 | 通过 | 失败 |
| 同一连接移除首个回调后，保留的回调仍能被通知 | 失败 | 通过 | 失败 |
| 回调执行过程中注销自身 | 通过 | 通过 | 通过 |

两个 C 测试程序使用 `-Wall -Wextra -Werror` 构建。
这些结果验证 libX11 回调路由和生命周期，不等于企业微信真实输入验收。

首次开发测试曾因 Xvfb 自动选择 `:0` 影响桌面 socket；
该次未执行回归用例，不能算作隔离测试。上述 15 次结果来自随后使用
独立 `:177` 的测试。运行器的启动前保护用于避免再次触碰现有显示服务。
新增保护经过 7 项模拟检查及语法检查；没有为验证保护而再次启动 Xvfb。

## 接入已有启动器

已有启动器的本地定制需要保留时，可使用
[install-existing.py](install-existing.py)。首次安装在唯一的
`set -eu` 后插入启动块，更新时保留启动块原有位置。结构不匹配时停止。
以下路径需替换为本机实际启动器和私有产物目录：

```sh
launcher="$HOME/.local/bin/wecom"
fix_dir="$HOME/.local/share/wecom/xim-reconnect"

python3 modules/xim-reconnect/install-existing.py \
  --launcher "$launcher" \
  --directory "$fix_dir" \
  --library "$PWD/build/xim-reconnect/libX11.so.6.4.0"
```

安装器验证构建来源及 bwrap 可用性，分开写入并复核新文件，最后更新加载配置。
需要修改启动器时先保存带哈希的备份。每次启动核对系统库和补丁库哈希。
检查失败时，`launch-existing.py` 输出原因并回到原启动器运行，
不会继续加载校验失败的补丁。

修改启动器不会替换现存进程中已经加载的库。
正常退出企业微信及该前缀子进程后，从刚配置的入口重新启动，
才能应用新的文件视图。

## 回滚

统一管理器安装的模块，在退出相关 Wine 进程后移除：

```sh
./wecom-fix remove xim-reconnect --prefix "$WECOM_PREFIX"
```

通过已有启动器安装的模块，移除同一启动器中的标记块：

```sh
python3 modules/xim-reconnect/install-existing.py \
  --launcher "$launcher" --directory "$fix_dir" --remove
```

`--remove` 只移除本模块标记块，保留启动器其他内容，并保存修改前副本。
它不需要当前系统库继续匹配旧哈希。私有产物和备份保留在指定目录。
随后退出并重新启动该前缀的应用，恢复使用系统库。
不要直接把早期启动器备份整体覆盖回去，以免丢掉后续其他功能修改。

## 验收边界

2026-10-23 已在 Wine 11.19 的实际企业微信聊天窗口验证：中文候选、
“测试”提交、英文和数字输入正常；Fcitx 重启并重新切到中文后，
企业微信保持同一进程而恢复候选和中文提交。测试文字均未发送并已清空。
新建的输入上下文会先处于英文状态，须在上下文建立后切回中文；
这与 XIM 连接丢失不同。详见[现场验收](live-validation-20261023.md)。

共享文档和其他既有修复未在本次重新做完整回归。

模拟服务回归只覆盖连接与输入上下文生命周期，不覆盖完整中文组合协议、
输入法引擎、候选位置或应用跨进程文字转交。
共享文档有候选但中文未提交的问题另见
[docs-ime](../../docs/features/docs-ime.md)。

## 来源与许可

- [官方 libX11 1.8.13 源码包][libx11-source]
  SHA-256：
  `69606f485c2c07c14ef64f75b7bb326d48587af33795d9ab3e607c0b5f94f11c`。
- [官方 libX11 1.8.14 源码包][libx11-14]
  SHA-256 记录见[模块清单](module.json)。
- [官方 xtrans 1.6.0 源码包][xtrans-source]
  SHA-256：
  `faafea166bf2451a173d9d593352940ec6404145c5d1da5c213423ce4d359e92`。
- libX11 的版权及许可保留于 [libX11 许可](../../licenses/libX11.txt)。

[libx11-source]: https://www.x.org/releases/individual/lib/libX11-1.8.13.tar.xz
[libx11-14]: https://www.x.org/releases/individual/lib/libX11-1.8.14.tar.xz
[xtrans-source]: https://www.x.org/releases/individual/lib/xtrans-1.6.0.tar.xz
