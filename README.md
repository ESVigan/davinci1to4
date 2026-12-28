# davinci1to4 · 达芬奇片段上色

Windows / DaVinci Resolve Studio 21.1 原生面板。支持批量导出三个视频版本和独立 SRT、片段标签上色、英文字幕整理与剧本对稿。

从 Releases 下载正式版单文件 EXE，退出 Resolve 后双击安装。重新启动，在「工作区 → 流程整合 → 达芬奇片段上色」打开。外部脚本访问需要设置为 Local。

面板打开时后台查询 GitHub Releases，点击版本号也可手动检查。发现新版后自动下载官方 EXE，校验 SHA-256 与 EXE 内部版本号；按钮变为「立即更新」后点击确认，插件会保存工程、关闭 Resolve、安装并重启，保留用户配置。正在渲染时不会更新；安装时 Windows 可能请求一次管理员权限。更新器只接受官方仓库的正式版资产，不执行任意下载内容；不会上传工程或素材。

## 发布

修改 `plugin/达芬奇片段上色.py` 的 `PLUGIN_VERSION`、`Setup.cs` 的标题和 `AssemblyVersion` 与使用说明，提交后推送对应的 `vX.Y.Z` 标签。GitHub Actions 核对版本、检查语法、打包并发布 `davinci1to4-vX.Y.Z.zip` 与 `davinci1to4-Setup-vX.Y.Z.exe`。更新器使用 EXE 资产并要求 GitHub 返回 SHA-256 摘要。
