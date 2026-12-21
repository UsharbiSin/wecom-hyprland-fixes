# 版本与发版

版本号使用 `vMAJOR.MINOR.PATCH`，当前自动流程只发布正式版本。
`0.x` 阶段仍保留每个模块的版本与组件校验门禁。
缺陷修复增加 PATCH，新增模块或新增兼容能力增加 MINOR；
不兼容的安装或配置变更须明确记录，稳定版之后增加 MAJOR。

## 已建立的版本

- `v0.1.0`：新增 Wine 11.19 与 CopyQ 修复前的历史基线，
  对应提交 `74223165f1665430277acec902d4977512f98fd1`。
  图片剪贴板使用 Wine 11.18 组件。
- `v0.2.0`：图片剪贴板与文档输入桥增加 Wine 11.19 支持，
  并增加 CopyQ 历史缩略图。
- `v0.3.0`：图片剪贴板与文档输入桥增加 Wine 11.20/11.21 支持，
  增加有限元数据兼容、旧入口首次升级处理和 Fcitx 重启后的 XIM 重连修复。
- `v0.4.0`：新增现有受管启动器的 GTK 文件选择桥接与完整 Wine 运行环境
  选择，图片剪贴板和文档输入桥增加 Wine 11.22 配置。
- `v0.5.0` 增加工作台输入桥 v3、XIM 并发重连与 libx11 1.8.14-1 支持，
  修复搜索结果窗焦点，并加入限时通知诊断工具。
  新的兼容范围和工具按次版本发布，详见[变更记录](../CHANGELOG.md)。

- `v0.6.0` 增加 [Wine 11.23-1 兼容](features/wine-11.23.md)和
  `wine-server`，恢复桌面转接预检，并把最新 Wine 验收纳入发布流程。

版本支持按模块判断。`docs-ime` 和 `clipboard` 接受已核验的 11.18–11.23，
`camera` 另核对匹配的后端和头文件，GTK 选择器还依赖已有受管启动器。
XIM 版本范围见[重连模块](../modules/xim-reconnect/README.md)。

## 最新 Wine 验收

每次发正式版前都查 [Arch Extra x86_64 的 wine 包][arch]。本项目的运行基线为
该仓库当前可安装的正式包，WineHQ 开发分支、RC、staging 或旧私有环境另行验证。
`pkgrel` 改变、相同版本重新构建、上游查询失败时都要停下来核对。

1. 在功能分支同步适配，更新 `CHANGELOG.md` 和文档，提交所有待测文件。
   确认最新 Arch Wine 已安装，缓存留有原始包和同名 `.sig`。新版本要先审核签名、
   源码和二进制差异，更新受影响的模块及 `tools/wine_release.py` 中的包 SHA-256，
   复核隔离测试的运行版本和预期行为。不要只修改版本字符串。
2. 按[验证矩阵](validation.md)实测该版本的桌面功能。先取得设备和窗口的使用许可。
   逐项核对正常启动与退出、工作台中文上屏、搜索、取消附件后继续输入、
   企微与桌面双向剪贴板、真实设备枚举和本地摄像头预览。
   测试结束后清空草稿并复原剪贴板。各项都通过后才能用 `--accept` 记录结果。
3. 在干净的本机 Git 检出中运行 `record`。需要 Arch Python 3.14 的 zstd 支持、
   Git、curl、pacman-key、[各模块依赖](usage/install.md)、Xvfb、python-xlib、
   GTK 3、PyGObject、D-Bus、CopyQ、Node.js、xcb-imdkit 和 xcb-util。
   缓存不在默认位置时加 `--package-cache`，私有 Xvfb 可用 `--xvfb` 指定。
   已有匹配的 Wine 标签源码可用 `--wine-source` 指定给摄像头构建。

```sh
set -eu
: "${TAG:?请先设置待发正式版标签}"
: "${WECOM_PREFIX:?请先设置专用前缀}"
python3 tools/wine_release.py record --tag="$TAG" --prefix="$WECOM_PREFIX" \
  --accept launch-exit workbench-rime search picker-refocus \
  clipboard-in-out camera-preview
git add "validation/wine-$TAG.json"
git commit -S -m "test(release): 记录 $TAG 最新 Wine 验收"
python3 tools/wine_release.py verify --tag="$TAG"
```

脚本以当前提交的源码归档重新构建所有前缀模块，对现有前缀只做安装预检。
它在单独的临时目录和 D-Bus 中启用三组原生测试，要求完整通过且无跳过。
独立 Xvfb 再跑 XIM 对照、RichEdit 回调、两种架构的作业关闭、Thunar、
桌面退出和文件选择验证。还要在独立前缀分别检查原版和修复版 Wine 服务的
[隐藏子窗口绘制](features/wine-11.23.md#文档切换回归)，四组结果均须完整。
`record` 不操作登录窗口或摄像头，桌面项由验收人确认。

脚本在测试前后两次校验官方包、签名和本机文件，生成的 JSON 不含个人路径、
原始日志、图片或聊天内容。摘要覆盖当前 Git 树中除本次记录以外的所有跟踪文件，
包括文件名、模式、源码、测试、发布工作流和文档。普通合并只改变提交号时仍然有效。
若合并引入其他变更，先在新树上重新验收并通过 PR 更新记录。

## 准备标签

1. 完成上述最新 Wine 验收，从本机提交包含验证记录的 PR，检查通过后合并进 `main`。
2. 在 `CHANGELOG.md` 添加 `## v版本号 (YYYY-MM-DD)` 章节，
   写明变化、验证范围、升级限制，并在发版前随 PR 合并。
3. 确认目标 PR 已合并，且目标主线提交的质量检查成功。
   选择未使用的新标签，确认本地和远端均无同名标签，再对该提交创建 GPG 签名注释标签。

下面的命令从远端主线取出待发布提交。运行前请保存本地工作，
把环境变量 `TAG` 设为与变更章节对应的新版本号。最后一条命令会触发正式发布。

```sh
set -eu
: "${TAG:?请先设置待发布的新版本号}"
git fetch origin main
git switch --detach origin/main
python3 tools/check.py
python3 tools/wine_release.py verify --tag="$TAG"
python3 tools/release-notes.py --tag="$TAG" --output=/tmp/release-notes.md
git tag -s "$TAG" HEAD -m "$TAG"
git verify-tag "$TAG"
git push origin "refs/tags/$TAG"
```

发布后不移动、不删除、不复用标签；需要修正代码时发布下一个版本。
不要一次推送所有本地标签。

### 历史例外：维护者指定的 v0.2.0 重发

2026-10-10，维护者明确要求将文档输入修复纳入 `v0.2.0`，替换旧发布。
旧标签指向 `c7f46db7906602238ea856c95425e5e29a9aeed3`；
先保留其注释标签对象、目标提交和 Release 说明，再将本次修复经 PR 合入主线。
新标签必须指向通过检查的主线提交，并保持 GPG 签名和正常发布检查。
此例外不改变上述日常发版规则，也不能作为失败时反复移动标签的理由。

已有克隆不会自动覆盖同名标签。确认接受这次替换后，精确更新这个标签：

```sh
git fetch origin tag v0.2.0 --force
git verify-tag v0.2.0
```

也可重新获取该版本源码归档。不要强制更新其他标签或主分支。

## 自动发布

`.github/workflows/release.yml` 在推送 `v*` 标签后运行，检查规范版本号、
对应的非空变更章节、标签提交是否已进入 `main`，再执行离线质量检查。
PR 新增或更新发版记录时，质量检查复核最新包和当前源码。标签触发后，
发布工作流无条件重新查询上游，核对版本、包哈希、测试总数、模块、源码摘要及验收项。
格式错误、缺少记录、版本已变化、未合并或缺少说明时都会在创建 Release 前失败。
网络临时故障可重跑。若需要修改代码或验证记录，改用下一个未占用版本。

发布步骤再读取 GitHub 原生 Git ref/tag API，要求使用注释标签，
其签名状态必须为 `verified: true` 且 `reason: valid`。
标签名必须与触发版本一致，标签对象必须直接指向当前检出的 commit。
轻量标签、未签名、签名未验证或目标不一致时拒绝创建 Release。
`gh release create --verify-tag` 本身只确认远端标签存在，不验证签名。

GitHub 分支规则中的签名要求约束提交，不替代发版标签验证。
自动发布工作流使用 GitHub 返回的验证结果。推送前可在本机用 GPG 核实签名。

工作流使用 GitHub 内置令牌和 `contents: write` 权限创建 Release，
无需额外 `RELEASE_TOKEN`。只使用固定提交的官方 checkout action。
没有依赖安装、应用打包或附件上传步骤；只提供 GitHub 的源码归档。
离线测试可能编译临时测试程序，不构建可分发的安装包。
已有同名 Release 时保留原内容；失败后在 Actions 中重跑原任务即可，
不要通过删除并重推标签触发重试。

发布说明先放入当前版本的变更章节，再附 GitHub 按 PR 标签生成的分类记录。
分类沿用其他项目的中文模板，并加入 `*` 兜底，避免遗漏未分类的 PR。
发布完成后，核对版本、标签提交、说明和 ZIP / tar.gz 源码链接。
在仍检出该标签对应提交的目录中，可复用仓库脚本检查远端签名和目标。

```sh
python3 tools/verify-release-tag.py \
  --repo UsharbiSin/wecom-hyprland-fixes --tag "$TAG"
gh release view "$TAG" --repo UsharbiSin/wecom-hyprland-fixes
```

`v0.1.0` 是自动工作流加入前的历史提交，补建 Release 时由维护者明确
指定已有标签并提供历史版本说明；从包含工作流的 `v0.2.0` 起自动发布。

## 模板来源

- 中文分类：[tongyan_reports 的 release.yml][categories]。
- tag 触发与自动说明：[tongyan_reports 的发版工作流][workflow]。

[categories]:
  https://github.com/UsharbiSin/tongyan_reports/blob/main/.github/release.yml
[workflow]:
  https://github.com/UsharbiSin/tongyan_reports/tree/main/.github/workflows

[arch]: https://archlinux.org/packages/extra/x86_64/wine/
