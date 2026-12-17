# 使用说明目录

[返回首页](../../README.md)

1. [构建、安装与日常使用](install.md)
2. [回滚与旧部署迁移](rollback.md)
3. [升级与故障排查](upgrade.md)
4. [系统 Wine 升级后的启动接续](runtime-recovery.md)
5. [验证矩阵及手工验收边界](../validation.md)
6. [Wine 11.23 的进程退出、源码构建与实际验收](../features/wine-11.23.md)

## 按现象查找

| 现象 | 对应说明 |
| --- | --- |
| 打开文档后页面空白 | [文档显示与 DPI](../features/docs.md) |
| 重启 Fcitx5 后，工作台或聊天只出字母 | [XIM 重连][xim] |
| 网页有中文候选，按空格后文字丢失 | [共享文档与工作台输入桥][ime] |
| 输入搜索词后结果窗消失 | [搜索与菜单焦点](../features/display.md) |
| 输入图片失败或复制的图片没有预览 | [双向图片](../features/clipboard.md)和 [CopyQ][copyq] |
| 发送文件或添加审批附件时想用系统选择器 | [GTK 文件选择桥接][picker] |
| 想确认 Wine 标准气泡接口有无收到通知 | [通知诊断的前提与限制][notify] |

先阅读适用条件，选择当前版本确实需要的模块。
本仓库没有默认安装全部功能的命令，各模块的版本约束和影响范围不同。

[xim]: ../../modules/xim-reconnect/README.md
[ime]: ../features/docs-ime.md
[copyq]: ../features/copyq.md
[picker]: ../../modules/native-file-picker/README.md
[notify]: ../notification-diagnostic.md
