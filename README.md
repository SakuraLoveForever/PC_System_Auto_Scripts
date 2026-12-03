# PC System Auto Scripts

一个用于监控电源计划和管理启动项的 Windows 桌面工具。

## 快速开始

运行 [PC_System_Auto_Scripts.exe](dist/PC_System_Auto_Scripts.exe)。移动软件时，请一起复制整个 `dist` 目录。首次运行默认关闭自动监控，可在电源页开启。

## 界面预览

**电源**　查看和切换电源方案，按需开启自动监控。

![电源页面](docs/images/power-page.png)

**启动项**　搜索、添加或删除启动项，删除前自动备份。

![启动项页面](docs/images/startup-page.png)

**设置**　切换主题，管理托盘和本程序的开机自启。

![设置页面](docs/images/settings-page.png)

## 开发

在 Windows 上使用 Python 3.12。

```powershell
py -3.12 -m pip install -r requirements.txt
py -3.12 main.py
py -3.12 tests/run_tests.py
py -3.12 build.py
```

常规构建会在复制 EXE 后清除该文件的完整性标签，让应用沿用启动者的完整性级别；保留 `dist` 中的配置、备份与日志。

独立预览包或其他自定义 PyInstaller 输出也需要执行相同收尾。不要只执行 `build.CMD` 就交付；打包完成后调用 `build.finalize_executable(exe)`，或对已有包运行：

```powershell
py -3.12 build.py --finalize-only "build/motion-preview/PC_System_Auto_Scripts/PC_System_Auto_Scripts.exe"
```

此命令只处理指定 EXE 的完整性标签，不运行 PyInstaller、不清理或复制文件、不修改目录 ACL 或文件 DACL，也不改配置、备份和日志。Windows API 失败时抛出错误并以非零状态退出；应先解决报错，再交付。已启动的进程需要退出后重新启动，文件标签变化不会更新其现有令牌。

MIT 许可证
