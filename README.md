# davinci1to4 · 达芬奇片段上色

Windows / DaVinci Resolve Studio 21.1 原生面板。支持批量导出三个视频版本和独立 SRT、片段标签上色、英文字幕整理与剧本对稿。

从 Releases 下载正式版 ZIP，完整解压，退出 Resolve 后运行 `安装.bat`。重新启动，在「工作区 → 流程整合 → 达芬奇片段上色」打开。外部脚本访问需要设置为 Local。

面板打开时后台查询 GitHub Releases，点击版本号也可手动检查。发现新版后点击下载，校验通过后打开下载目录。关闭 Resolve 后解压并运行新版安装程序，保留用户配置。不会自动执行远端代码。检查更新会连接 GitHub，不上传工程或素材。

## 发布

修改 `plugin/达芬奇片段上色.py` 的 `PLUGIN_VERSION` 和使用说明，提交后推送对应的 `vX.Y.Z` 标签。GitHub Actions 核对版本、检查语法、打包并发布 `davinci1to4-vX.Y.Z.zip`。更新器只接受正式版且需要 GitHub 返回资产 SHA-256 摘要。
