# PC System Auto Scripts — Motion Design System

## Intent and scope

2026-12-03: 用户已选择“直接按推荐方案实现，细节由你决定”。保留现有 CustomTkinter Windows 桌面界面、紧凑布局、中文文案、所有主题以及雷姆蓝调角色素材。增强导航、页面、按钮、添加表单与状态反馈的连续性；电源计划、注册表、托盘和启动项业务语义不变。

## Visual system

沿用 `styles.py::DesignStyle` 的语义颜色、字号、圆角和间距，不另外引入一套调色板。选中态用 accent，普通边框用 border，焦点用 accent，禁用态保留既有对比度。新增装饰不使用 emoji。默认窗口与最小尺寸不变，表格可用空间不被装饰占用。

## Motion vocabulary

- 导航：细 accent 指示条连续滑向选中项，约 180–220 ms；选中语义即时更新。
- 页面：新页面约 10–14 个逻辑像素的短距离入场，约 180–220 ms，减速落定，不做整窗透明度变化。
- 按钮：悬停颜色平滑过渡约 100–140 ms；按压强调更快，约 70–100 ms；布局和点击目标固定，键盘触发保持一致。
- 表单：添加表单展开/收起约 160–200 ms；只动画独立容器，最终收起不占表格空间，连续反向操作以最后意图为准。
- 状态：文本即时可读，有限次数的轻量强调色过渡，约 180–260 ms；错误不闪烁，消息完整内容仍可查看。
- 使用单调时钟与 Tk `after` 驱动有限时长补间；不使用 sleep、忙等、update 嵌套或每帧生成 Pillow 图像。
- 新操作替换同一目标的旧补间；页面快速切换不堆队列。隐藏到托盘、销毁和主题切换取消或完成旧补间，不遗留回调或旧主题颜色。
- 设置增加“界面动效”三态选择：开启 / 关闭 / 跟随系统。用户在得知 Windows 关闭动画后明确要求“仅在本应用启用动效，不改 Windows 设置”，故本版本默认开启；这是本应用的显式偏好，不更改 Windows 设置。“关闭”立即落定，“跟随系统”遵循 Windows 客户区动画偏好。不开启常驻粒子、循环呼吸、光标追逐或持续重绘。

以上时长为本产品初始调校值，不是跨平台通用阈值；以实测事件循环响应和观感为准。

## Approaches and reuse

1. **采用：已有 CustomTkinter 5.2.2 + Tk 原生 after。** 不增加运行依赖，少量可取消补间和局部组件适配。现有主题、打包和键盘交互可沿用。
2. **不采用：迁移到 Web/Motion 或其他桌面 UI 框架。** 会扩大产品改动范围，重新实现现有布局与交互，不适合局部动效增强。
3. **不采用：全屏粒子、持续流光和大幅弹跳。** 增加空闲负载，干扰系统工具的状态阅读。

参考方法而非移植 Web 代码：
- UI UX Pro Max 官方设计系统与动效指南：https://github.com/nextlevelbuilder/ui-ux-pro-max-skill
- Tk 官方事件调度与取消：https://www.tcl-lang.org/man/tcl8.6/TclCmd/after.htm
- CustomTkinter 控件原生实现：https://github.com/TomSchimansky/CustomTkinter
- Windows 客户区动画偏好：https://learn.microsoft.com/en-us/windows/win32/winauto/client-area-animation

2026-12-03 复用核验：本机已安装 CustomTkinter 5.2.2、Tk 8.6。CustomTkinter 的 [v5.2.2 MIT 许可](https://raw.githubusercontent.com/TomSchimansky/CustomTkinter/v5.2.2/LICENSE) 和 [Tk 许可](https://raw.githubusercontent.com/tcltk/tk/main/license.terms) 均已读取；继续使用原依赖，不复制外部组件实现，分发仍须保留相应许可。Tk 提供事件调度与取消，但不直接提供本次所有控件的补间编排，因此仅补齐该部分。未发现值得为本任务新增的第三个依赖，不凑候选数量。GitHub API 本次返回速率限制，当前精确 Star 数、维护日期与最新 Release 未核实；不据此宣称依赖为最新版，也不进行版本升级。

## Acceptance

保留全部现有回归；新增测试覆盖可取消补间、快速切页、反向展开、主题切换、禁用按钮、键盘焦点、减少动态效果以及销毁清理。用隔离桌面的真实 Tk 实例和 mock 系统操作验证，不改变本机电源方案、开机启动或用户配置。记录相同工作负载的前后事件循环间隔和动画结束后的空闲调度数量，不把目标帧率写成实测结论。查看新版本实际渲染，覆盖三页、两种主主题、最小尺寸及涉及的加载/空/错误/禁用/悬停/焦点状态。
