# 2026-12-03 独立包完整性标签修复

## 范围与根因

基线：`main@7d44f12`。本次只改构建入口、构建测试和说明，不改启动项或托盘业务逻辑，不增加依赖。

协调者提供的本次现场证据：

- 用户实际运行 `build/motion-preview/PC_System_Auto_Scripts/PC_System_Auto_Scripts.exe`，PID 32420；文件带继承的 Low Mandatory Label，进程完整性 RID 为 `0x1000`，非 AppContainer。
- 日志中 `pystray._win32._create_window` 调用 `ChangeWindowMessageFilterEx` 返回 WinError 5；HKCU Run 中本程序启动项实际存在，HKLM 无同名项。
- 独立预览构建只执行了调整输出路径后的 `build.CMD`，漏掉原 `build.main()` 末尾已有的完整性标签清理。

因此修复遗漏的打包收尾，不以捕获权限错误掩盖根因。

## 复用与实现

复用原有 Windows 原生 `SetNamedSecurityInfoW` 调用，提取为 `finalize_executable(exe: Path)`。常规构建复制最终 EXE 后调用它，成功输出保留在收尾之后。

新增 `--finalize-only EXE`：参数解析后直接调用同一 helper 并返回，在创建 dist、清理产物、运行 PyInstaller 或复制文件之前分支。只传入 `LABEL_SECURITY_INFORMATION = 0x10`，不设置 DACL，不调整目录 ACL。原生 API 返回非零时继续抛出 `ctypes.WinError(error)`，不输出成功。

已有依赖和标准库已覆盖需求，无需新库。核对的官方资料：

- [SetNamedSecurityInfoW](https://learn.microsoft.com/en-us/windows/win32/api/aclapi/nf-aclapi-setnamedsecurityinfow)：支持按 SecurityInfo 指定修改对象安全信息；失败返回非零错误码。
- [Mandatory Integrity Control](https://learn.microsoft.com/en-us/windows/win32/secauthz/mandatory-integrity-control)：可执行文件标签影响新进程完整性级别。
- [ChangeWindowMessageFilterEx](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-changewindowmessagefilterex)：低完整性进程调用受到限制。

独立包收尾命令：

```powershell
py -3.12 build.py --finalize-only "build/motion-preview/PC_System_Auto_Scripts/PC_System_Auto_Scripts.exe"
```

## 自动验证

实现者执行，Windows / Python 3.12：

1. **RED** `py -3.12 -m unittest tests.test_build -v`：退出 1，4 个测试中 1 failure + 3 errors。普通构建未调用 helper；helper 缺失触发 AttributeError；两条 CLI 测试因缺少 `--finalize-only` 触发 argparse SystemExit 2。均为本次缺失功能。
2. **GREEN** 同一命令：退出 0，4/4 通过。随后增强默认构建路径测试，再运行仍为 4/4 通过。
3. `py -3.12 tests/run_tests.py`：161 个测试，52.401 秒，`OK`。该命令位于后续 compileall/diff-check 同一 PowerShell 命令序列中；以 unittest 的最终 `OK` 确认全套结果。
4. `py -3.12 -m compileall -q build.py`：单独复核退出 0。
5. `git diff --check`：单独复核退出 0；Git 提示 LF 将转 CRLF，无空白错误。
6. `py -3.12 build.py --help`：退出 0，包含 `--finalize-only EXE`。

覆盖行为：默认构建清理旧 EXE/工作产物并复制新 EXE/运行库，收尾调用一次，原配置、待恢复备份和日志保留；仅收尾路径只向指定 EXE 发出一次标签 API 调用，不调用 PyInstaller、清理或复制函数，且邻接文件字节与目录状态保持不变；原生错误 5 从 helper 和 CLI 入口传播，CLI 无成功输出。

测试将原生标签 API 与 PyInstaller 替换为受控 mock，因此不声称上述自动测试完成真实打包或修改真实文件标签。新增打包测试的临时文件全部位于项目目录内；既有全套回归仍使用其原有系统 TEMP 测试夹具，未更改其他测试或其行为。全套中配置、监控、启动项与托盘故障注入测试会打印预期异常日志，最终没有失败测试。

## 真实文件处理与待验项目

以下由协调者现场执行并反馈，不是实现者执行：

- 对当前 preview EXE 使用原有同一 `SetNamedSecurityInfoW` 调用，返回 0；`icacls` 复查已无 Low Mandatory Label。
- EXE 前后 SHA-256 均为 `D13C4CE3EC7E7F27F1F1D8C4D95FB6846D9884F338DFF611D0DE18F1A4968414`。
- config 前后 SHA-256 均为 `4661DF0DA152D76E83E04C08AEF76B3C7900FB7390A9F042078325F014282D60`。
- 未改 DACL、目录 ACL 或用户启动项。此操作发生在新增 CLI 交付之前，不冒充新增 CLI 的现场验收。

截至实现交接，PID 32420 的令牌仍为启动时的 Low；父进程 PID 14052 为 Explorer。文件标签变化不更新既有进程令牌。协调者已询问用户是否重启，仍待回复。

实现者未停止用户进程、未更改真实 EXE/标签/注册表/配置，也未执行完整 PyInstaller 构建。重启后的进程完整性、真实 Shell 托盘注册、关闭后行为和注册表实际写权限验证，交协调者继续执行。独立验收由协调者另行安排，此文档不是审核通过结论。
