# 企业微信标准气泡通知诊断

[返回首页](../README.md) · [使用说明目录](usage/README.md) · [回退说明](usage/rollback.md)

此诊断用于确认企业微信是否把通知交给 Wine 标准气泡接口。
只记录调用是否到达、是否带 `NIF_INFO`、正文是否为空等元数据。
不记录正文、标题、凭据或数据库内容，不使用截图、OCR 或像素变化。
接口调用或本地通知不能证明助手已被唤醒，也不能代表完整聊天记录。

## 范围与准备

仓库提供文件事务工具和限时监督脚本。记录事件的 Wine 诊断组件需另行准备。
先核实已有启动器实际加载下述固定路径。如果启动器改用按哈希命名的
`wine-shell-*.exe`，即使旧文件仍存在，也应停止此流程。不要改名或绕过路径检查。

- 使用与实际 Wine 版本匹配、已通过隔离合成测试的私有组件。
- 只替换明确指定前缀内的
  `drive_c/windows/system32/wecom-explorer-original.exe`。
- 保留既有启动器及 Explorer/Thunar、输入法、剪贴板兼容链。
  不直接启动企业微信主程序来跳过启动器，不替换系统 Wine。
- 部署前验证原件和候选件哈希、隔离加载、正常退出及回退。
  原文件若有 ACL/xattrs，应把元数据恢复也纳入验收。
- 操作者须排除目标文件及父目录的并发修改；工具锁仅保护同一事务。

事务工具要求绝对路径、固定相对目标和本人拥有的 `0700` 状态目录。
它拒绝符号链接和未知哈希，保留 `0600` 备份及事务 JSON。
替换使用新 inode 和原子重命名，不改写其他硬链接指向的原 inode。
恢复保留原内容、mode、uid/gid 和 ACL/xattrs。

`prepare`、`apply`、`restore` 必须在同一宿主身份命名空间执行。
不能在沙箱读取宿主 ACL，再在宿主执行部署；未映射的具名用户或组
可能被读成 `UINT32_MAX`，失去原始身份。工具在准备及加载事务时
拒绝这种 ACL。遇到此错误应保留原记录，在正确宿主环境创建新事务，
不能猜测身份或直接修改已有备份记录。

## 有界执行

诊断组件的记录窗口最多为 300 秒。外层主机监督须在部署前启动，
采用不超过 330 秒的有界期限，到期恢复磁盘原件并报告结果。
不得建立常驻监听或开机自启。事务工具本身不提供定时监督，
不检查或终止进程，也不保证候选组件已经退出。

先正常退出受影响的企微进程和专用辅助进程，再切换组件。
若出现未保存内容、退出警告或无法证明安全退出，暂停切换。
禁止强杀整个 Wine 前缀或借此绕过退出问题。

用既有启动器启动后，核实实际进程与映射对应候选组件。
仅在加载和有界观察均就绪后报告准确起止时间，协调一次真实消息。
取得所需证据后立即结束诊断并恢复；无需等待整个窗口结束。
未观察到事件不能单独证明消息未送达，也不能排除其他通知路径。

## 文件事务示例

以下均为占位符。先取得实际版本对应的已核验哈希，不能直接复制运行。

```sh
PREFIX=/path/to/wecom-prefix
STATE=/path/to/private-transaction
CANDIDATE=/path/to/verified-explorer.exe
ORIGINAL_SHA256='<verified-original-sha256>'
CANDIDATE_SHA256='<verified-candidate-sha256>'

mkdir -m 700 "$STATE"
python3 tools/notification_files.py prepare \
  --prefix "$PREFIX" \
  --target drive_c/windows/system32/wecom-explorer-original.exe \
  --candidate "$CANDIDATE" \
  --original-sha256 "$ORIGINAL_SHA256" \
  --candidate-sha256 "$CANDIDATE_SHA256" \
  --state "$STATE"
python3 tools/notification_files.py status --state "$STATE"
```

## 监督一次诊断

完成上述准备、确认受影响的进程已经正常退出后，再运行以下示例。
由监督脚本执行切换及回退，避免在监督开始前单独运行 `apply`。
`--confirm-processes-stopped` 代表调用者已经核实退出状态。

`LAUNCHER` 指向已有的专用启动器。`LOG` 是本人所有、权限为
`0600`、无其他硬链接的空白普通文件。`WINDOWS_LOG` 必须是同一个文件
在该 Wine 前缀中的 Windows 路径。请在项目根目录设置这三个变量后运行。

```sh
APPLY_ARGV=$(python3 - "$STATE" <<'PY'
import json
import sys
print(json.dumps([
    sys.executable, "tools/notification_files.py", "apply",
    "--state", sys.argv[1], "--confirm-processes-stopped",
]))
PY
)
python3 tools/notification_supervisor.py \
  --prefix "$PREFIX" --launcher "$LAUNCHER" \
  --log "$LOG" --windows-log "$WINDOWS_LOG" \
  --apply-command-json "$APPLY_ARGV" \
  --restore-command python3 tools/notification_files.py restore --state "$STATE"
```

两个回调都按参数列表执行。`--restore-command` 必须放在最后，
会接收后续所有参数。提供切换命令时，预检失败不会调用切换或回退。
一旦尝试切换，即使切换失败、启动器异常退出或输出中断，脚本仍尝试回退。
省略切换命令表示外部调用者已负责切换，此时预检失败也会尝试回退。

| 退出码 | 含义 |
| --- | --- |
| 0 | 观察到就绪，监督结束，磁盘回退成功。仍需核实进程状态。 |
| 1 | 预检、切换或观察失败，或结束时仍未收到就绪记录。 |
| 2 | 命令行参数无效，或回退未成功。若已切换，请立即检查事务状态。 |

监督只识别约定格式的 `READY`、`ARRIVED` 和 `EXPIRED` 记录。
启动器启动不等于应用加载成功，`READY` 也不证明记录来自预期进程。
单次回调超时为 15 秒，观察结束后的回退和失败重试可能另需时间。

## 手动恢复与状态复核

需要单独恢复时运行以下命令。恢复磁盘文件无需确认进程已停止。

```sh
python3 tools/notification_files.py restore --state "$STATE"
python3 tools/notification_files.py status --state "$STATE"
```

## 回退验收

`restore` 只接受原件或本事务候选件哈希，未知修改会被拒绝。
遇到冲突应保留备份和记录并报告，不能强制覆盖第三方版本。
重复恢复是幂等的，恢复也不依赖候选文件仍然存在。

磁盘恢复不代表运行时回退。已映射的候选组件可能继续运行，
即使其记录期限已到，也不能宣称已恢复普通运行状态。
须核实诊断记录停止，再正常退出相关进程，使用既有启动器重新启动，
确认新进程及映射对应原组件，验证兼容辅助链和无临时观察进程残留。
如果仍需用户协助正常退出，应报告具体进程与时点，不使用强杀代替。

分别记录构建、合成验证、真实加载、通知元数据和最终回退的证据。
若尚未完成运行时回退，应明确报告这一限制并保留可恢复的事务材料。
