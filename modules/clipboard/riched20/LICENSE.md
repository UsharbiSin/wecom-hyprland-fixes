# RichEdit 和 Wine 服务补丁许可

`editor-callback.patch` 包含 Wine 11.18 `dlls/riched20/editor.c` 的少量上下文。
该源码及其派生修改遵循 `LGPL-2.1-or-later`；版权归原 Wine 贡献者所有。

原文件保留的版权声明：

```text
Copyright 2004 by Krzysztof Foltman
Copyright 2005 by Cihan Altinay
Copyright 2005 by Phil Krylov
Copyright 2008 Eric Pouech
```

- [Wine 11.18 官方源码][source]
- [上游许可证][license]
- [LGPL 许可证全文](../../../licenses/LGPL-2.1-or-later.txt)

Wine 11.23 的 `source_build.py` 使用 [Wine 11.23 源码][source23]。
`editor-callback.patch` 修改 `dlls/riched20/editor.c`。
`server-guard.patch` 仅采用 Fabien Romano 的 [Wine MR !12645][job]
中 `server/process.c` 的 `current` 空指针保护。
上游提交为 `205d5dcecf07856148263d90929f1133f1184046`。
该文件原版权声明为 `Copyright (C) 1998 Alexandre Julliard`。
源码、补丁及本地生成的 Wine 派生文件遵循 `LGPL-2.1-or-later`。
如另行分发派生 DLL，应同时满足上游许可证的源码提供等要求。

[source]: https://github.com/wine-mirror/wine/blob/wine-11.18/dlls/riched20
[license]: https://github.com/wine-mirror/wine/blob/wine-11.18/COPYING.LIB
[source23]: https://github.com/wine-mirror/wine/tree/wine-11.23
[job]: https://gitlab.winehq.org/wine/wine/-/merge_requests/12645
