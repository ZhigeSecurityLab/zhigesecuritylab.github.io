# Faculty Editor v1.6.1

完整解压对应系统的 ZIP，双击 Start-Faculty-Editor.bat 或 Start-Faculty-Editor.command。旧版不带更新器，首次换用 v1.6 请单独解压。若旧版有未发布内容，先复制草稿，打开新版本读取最新资料后再合并。不要用旧 site.json 覆盖新版。正式入口限 garrisongys，保存只生成本地预览，推送更新 main。用“重新读取正式网站资料”前先保存，本地备份位于当前版本的 .local/backups。

## 后续发布

1. 从此编辑器分支开发，合入网站最新渲染代码、静态资源和公开资料，保留编辑器接口。运行 python3 -m unittest discover -s scripts。打包前确认 assets、content、scripts、faculty_editor 无本地草稿和私有文件。
2. 在此工作树运行 python3 scripts/package_faculty.py 1.6.2 .local/inputs（按实际递增版本号）。输入目录包含 Windows、macOS-Apple-Silicon、macOS-Intel 三个子目录，各有 runtime 和对应 gh.exe 或 gh。Windows 用 v1.5.1 的 Python 3.12 嵌入运行时，含 ../scripts 路径及依赖。Mac 用 uv 下载的对应架构可迁移 CPython 3.12，依赖取自 Windows 中的纯 Python 库。可从已验证、未启动的 v1.6.1 ZIP 还原输入目录，Mac 需先移除 site-packages 下的 certifi、markdown_it、mdurl，以便重新复制。
3. 检查生成的同级 Faculty-v1.6.2 目录，在各平台解压验证后，在 ZhigeSecurityLab/zhigesecuritylab.github.io 创建 GitHub Release，标签必须为 faculty-editor-v1.6.2。上传三个原名 ZIP 和 SHA256SUMS.txt。不要重用已发布的版本号。草稿和预发布不会触发更新。无需合入网站 main。
4. 程序启动和手动检查会读取 GitHub Releases，按当前平台匹配更高的正式版本。用户点击安装后校验 GitHub API 的 SHA-256，再解压到 pending。关闭终端后双击原入口，启动器迁移配置、网站草稿和自定义头像，通过预览构建后切换 active.txt。旧版目录保留，检查失败继续运行原版本。若需回退，关闭终端，保存最新草稿和整个目录备份，将 active.txt 改为之前的 app-版本号，或移走该文件回到最初版本。回退不会自动合并新版本中编辑的草稿。
