# 组件来源

[返回首页](../README.md)

- Wine 摄像头源转换与 RichEdit 源码补丁保留 LGPL-2.1-or-later。
  构建输入保留上游版权；完整许可位于 `licenses/`。
- 文档中文输入桥及其 Wine 私有接口声明采用 LGPL-2.1-or-later，
  私有结构声明取自 Wine 的 `immdev.h` 与 `ntuser.h`，保留版权。
  11.18 至 11.22 的版本边界见[桥接头文件](../modules/docs-ime/bridge-abi.h)
  和[最新一组源码核验](features/docs-ime-wine22.md)。
  [功能说明](features/docs-ime.md)列出源端 XIM 与目标兼容层的上游链接。
- XIM 重连模块基于官方 libX11 1.8.13 和 1.8.14，保留各源文件版权和许可。
  完整上游许可位于 `licenses/libX11.txt`；
  [模块说明](../modules/xim-reconnect/README.md)列出源码地址、哈希与补丁范围。
- CEF/V8/企业微信 DLL 使用本地已安装版本作为补丁输入。
- 微软 VC++ 运行库由用户从官方渠道取得，遵循微软的许可和安装流程。
- libportal、PipeWire、X11 等是系统动态依赖，遵循各自文件的许可证；
  其中当前 libportal 的许可为 LGPL-3.0-only。

功能页面记录具体上游链接、版本和适用哈希。
