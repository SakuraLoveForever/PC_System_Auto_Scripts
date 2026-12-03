# 2026-12-03 重启与真实托盘核验

此文件补充 `2026-12-03-package-integrity.md` 的实现交接快照，不更改其历史记录。以下为协调者在用户批准“现在重启并验证托盘”之后执行的现场检查。

## 重启与权限

- 核对旧 PID 32420 的完整路径后停止该实例；通过 Explorer 请求重启同一 preview EXE。新 PID 为 31436，日志启动时间为 2026-12-03 16:23:17。
- 当前 EXE：`E:\dev\my_projects\Vibe Coding\PC_System_Auto_Scripts\build\motion-preview\PC_System_Auto_Scripts\PC_System_Auto_Scripts.exe`。
- 通过 `OpenProcessToken` / `GetTokenInformation(TokenIntegrityLevel)` 实测：新进程与现有 Explorer（PID 14052）均为 `0x3000`；旧进程为 `0x1000`。没有使用 runas 或修改系统设置，新进程继承本机原有启动环境的权限级别。

## 真实托盘

- 枚举属于 PID 31436 的窗口，TkTopLevel `0xdd1314` 的 `IsWindowVisible` 为 false。
- pystray 图标窗口 `0x9b0db4`、uID 0 的 `Shell_NotifyIconGetRect` 返回 `HRESULT 0`，矩形为 `[2214, 1438, 2246, 1486]`。这验证了 Windows 真实托盘注册，而不只是存在 pystray 对象或 HWND。
- 重启后日志没有新增 tray WinError 5；此前错误记录保留。
- 本轮未进行截图、托盘菜单点击或自动化点击关闭。原生读取确认检查时主窗口已隐藏、进程仍存活、托盘图标已注册，不将这些结果扩大为完整 GUI 操作测试。

## 启动项权限

- 使用新进程令牌 `ImpersonateLoggedOnUser`，成功以 `KEY_SET_VALUE | KEY_QUERY_VALUE` 打开 HKCU Run；检查后 `RevertToSelf` 并关闭句柄。
- 现有 `PC_System_Auto_Scripts` 值仍为 `"E:\dev\my_projects\Vibe Coding\PC_System_Auto_Scripts\dist\PC_System_Auto_Scripts.exe" --startup`。
- 此检查证明新进程令牌获得所需写权限；没有实际删除用户启动项，也没有模拟成 UI 删除端到端通过。开机入口仍指向原 dist，此次没有替换 dist。

## 真实 CLI 与数据保留

独立代码验收 PASS 后执行：

```powershell
py -3.12 build.py --finalize-only "E:\dev\my_projects\Vibe Coding\PC_System_Auto_Scripts\build\motion-preview\PC_System_Auto_Scripts\PC_System_Auto_Scripts.exe"
```

退出 0，输出 `Finalized executable`；`icacls` 复核没有 Low Mandatory Label。此前已通过原有 API 修正标签，本次为新 CLI 的真实幂等调用，不冒充第一次清除。进程 PID 31436 保持运行。

修复、重启和 CLI 调用后复查，以下 SHA-256 与操作前一致：

- EXE：`D13C4CE3EC7E7F27F1F1D8C4D95FB6846D9884F338DFF611D0DE18F1A4968414`
- config.json：`4661DF0DA152D76E83E04C08AEF76B3C7900FB7390A9F042078325F014282D60`

## 独立验收

`review_package_integrity_v1` 对四文件冻结候选给出 **PASS**。独立执行构建单测 4/4、全套回归 161/161（59.464 秒），compileall、diff-check、CLI help 均退出 0；补测原生错误的子进程 CLI 退出 1、stdout 为空。审核没有代替此处的现场检查。

冻结实现未再修改。本轮没有 commit 或 push。
