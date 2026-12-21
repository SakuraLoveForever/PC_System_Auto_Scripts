# PC System Auto Scripts

一个用于监控电源计划和管理启动项的 Windows 桌面工具。

## 快速开始

运行 [PC_System_Auto_Scripts.exe](dist/PC_System_Auto_Scripts.exe)。移动软件时，请一起复制整个 `dist` 目录。首次运行默认关闭自动监控，可在电源页开启。

也可以下载 [Windows 发行包](https://github.com/SakuraLoveForever/PC_System_Auto_Scripts/releases/latest)，完整解压后运行。升级前请退出旧版，保留已有配置和启动项备份。

## 界面预览

**电源**　查看和切换电源方案，按需开启自动监控。

自动监控开启时，成功手动切换方案后，会从操作完成时重新计算一个完整检查周期。例如检查间隔为 30 秒，手动选择平衡后，下一次定时纠正至少等待 30 秒。监控目标保持原设置，周期结束后继续按该目标纠正。“立即纠正”和更改监控目标会立即生效。手动切换失败不会延后检查。日志记录手动切换、手动纠正和定时纠正的来源，便于区分用户操作与自动动作。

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

## 架构

- `main.py`：入口、运行时检查与单实例装配；继续支持 `from main import App`。
- `application.py`：应用状态初始化、主线程结果队列、配置反馈与窗口生命周期。
- `desktop_ui/`：控件、导航壳及三页视图；只渲染与转发交互，不直接写系统设置。
- `power_controller.py` / `startup_controller.py`：组织异步读取和用户触发的操作。
- `app_dialogs.py` / `tray_controller.py`：模态工作流及 Windows 托盘适配。
- `view_models.py`：无 Tk 的目标 GUID 选项、搜索、来源筛选及中文排序。
- `config_store.py` / `windows_runtime.py`：便携配置、原子保存、迁移及 Windows DPI/单实例 IPC。
- `power_manager.py` / `startup_manager.py`：保留原有系统服务与备份语义。

模块边界和扩展规则见 [架构说明](docs/architecture.md)。配置与列表逻辑可以单独测试，不必启动 Tk：

```powershell
py -3.12 -m unittest tests.test_config tests.test_architecture -v
```

常规构建会在复制 EXE 后清除该文件的完整性标签，让应用沿用启动者的完整性级别；保留 `dist` 中的配置、备份与日志。

独立预览包或其他自定义 PyInstaller 输出也需要执行相同收尾。不要只执行 `build.CMD` 就交付；打包完成后调用 `build.finalize_executable(exe)`，或对已有包运行：

```powershell
py -3.12 build.py --finalize-only "build/motion-preview/PC_System_Auto_Scripts/PC_System_Auto_Scripts.exe"
```

此命令只处理指定 EXE 的完整性标签，不运行 PyInstaller、不清理或复制文件、不修改目录 ACL 或文件 DACL，也不改配置、备份和日志。Windows API 失败时抛出错误并以非零状态退出；应先解决报错，再交付。已启动的进程需要退出后重新启动，文件标签变化不会更新其现有令牌。

MIT 许可证
