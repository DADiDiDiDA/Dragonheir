# 龙息：神寂 · 日常挂机

[![Release](https://img.shields.io/github/v/release/DADiDiDiDA/Dragonheir?label=release)](https://github.com/DADiDiDiDA/Dragonheir/releases/latest)
[![License](https://img.shields.io/github/license/DADiDiDiDA/Dragonheir?label=license)](LICENSE)
[![MaaFramework](https://img.shields.io/badge/framework-MaaFramework-blueviolet)](https://github.com/MaaXYZ/MaaFramework)
![Platform](https://img.shields.io/badge/platform-Android%20(ADB)%20%7C%20Windows%20(PC)-3ddc84)

> 个人自用存档：基于 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 把《龙息：神寂》的日常任务自动化。
> 任务逻辑都写在 `assets/` 里，欢迎直接 copy 改造，无需询问，也无需另行告知。
> 仅在 MuMu 模拟器上测试过。

## 它能做什么

基于 `assets/interface.json` 共提供 **12 项任务**。除海岛资源相关的 3 项外**默认全部勾选**；在 MAA 启动器（MFAAvalonia）的任务列表中勾选 / 取消对应项，即可自定义要运行的任务。

| 任务 | 说明 | 默认勾选 | 相关选项 |
| --- | --- | --- | --- |
| **🎮 启动游戏** | 启动游戏并进入主界面（PC 端由 pretask 启动，默认不在此处启动） | 是 | 选择是否启动游戏 |
| **📧 领取邮箱奖励** | 一键领取邮箱中的所有奖励 | 是 | — |
| **⚔️ 第一次刷体力** | 按选项刷取指定副本；需先选好副本与战斗方式，打不过请改用扫荡 | 是 | 副本选择、战斗方式 |
| **🏛️ 工会签到** | 进入工会并完成金币捐赠签到 | 是 | — |
| **🏝️ 收取海岛矿场资源** | 领取海岛矿场产出的资源 | 否 | — |
| **🐾 收取海岛宠物资源** | 领取海岛宠物孵化资源，并开始新的孵化 | 否 | — |
| **📤 收取海岛派遣资源** | 领取海岛派遣任务的奖励 | 否 | — |
| **🎲 召唤界面购买骰子** | 在召唤界面购买一个骰子以完成每日任务（每次执行都会购买一次） | 是 | — |
| **🌀 刷取时空涡流** | 自动挑战时空涡流并领取奖励（不挑战狂暴时空涡流） | 是 | — |
| **⚔️ 使用剩余体力** | 按选项消耗剩余体力刷取指定副本；需先选好副本与战斗方式 | 是 | 副本选择、战斗方式 |
| **📋 领取任务奖励** | 领取每日任务奖励 | 是 | — |
| **🎫 领取游踪奖励** | 领取游踪奖励 | 是 | — |

> 海岛相关 3 项（矿场 / 宠物 / 派遣）默认不勾选，需要时请手动勾选。

## 任务选项

| 适用任务 | 选项 | 可选值 | 默认 |
| --- | --- | --- | --- |
| 🎮 启动游戏 | 选择是否启动游戏 | 启动游戏 / 不启动游戏（游戏已在后台） | 不启动游戏（游戏已在后台） |
| ⚔️ 第一次刷体力、⚔️ 使用剩余体力 | 副本选择 | 经验或金币关卡 / 光电天赋 / 霜毒天赋 / 火黯天赋 / 剧毒墓穴 / 诅咒巢穴 / 腐烂墓穴 / 异教遗迹 / 古战场遗迹 | 经验或金币关卡 |
| ⚔️ 第一次刷体力、⚔️ 使用剩余体力 | 战斗方式 | 扫荡 / 正常挑战 | 正常挑战 |

- **扫荡**：使用扫荡券快速完成，必须备足扫荡券。
- **正常挑战**：不使用扫荡券，正常进入战斗。
- **副本选择**：默认「经验或金币关卡」；三个天赋副本对应游戏内的「天赋-火黯阵营 / 天赋-光电阵营 / 天赋-霜毒阵营」（游戏更新后由光黯 / 电毒 / 霜火改名），「经验或金币关卡」对应「经验-地精据点」等经验 / 金币副本，其余为对应装备副本。

## 使用前准备

- **控制器**（二选一，默认 **PC 端（Win32）**）：
    - PC 端（Win32），匹配窗口标题含「龙息」且类名为 `UnityWndClass` 的客户端窗口；连接方式与其它 PC 项目一致（`PrintWindow` 截图、`Seize` 鼠键），`display_short_side: 720`
    - 安卓端（ADB），`display_short_side: 720`，推荐 MuMu 模拟器，分辨率 **1920 × 1080**
- 关闭游戏设置里的「省电模式」
- PC 端想从 WeGame 自动启动游戏，请按下方「PC 端 WeGame 自动启动（pretask）」准备

### PC 端 WeGame 自动启动（pretask）

选择 **PC端**（Win32）控制器时，运行任务前会自动执行 `pretask` 脚本（`assets/resource/agent/`）；安卓端等非 Win32 控制器不会触发（`interface.json` 的 `pretask.controller` 限定「PC端」，脚本另按 MFA 注入的 `PI_CONTROLLER` 控制器类型兜底校验，非 Win32 直接跳过并以退出码 0 结束）。默认选项「不启动游戏」，由 pretask 负责拉起游戏：

1. 游戏已在运行则直接跳过，不打扰当前游戏
2. 否则通过同目录的 `wegame.lnk` 拉起 WeGame（已在运行则复用）
3. 侧边栏若是收起状态（左下角只有展开图标），先点开；OCR 识别「龙息：神寂」并点击
4. OCR 识别游戏页右下角按钮：显示「启动」直接点；显示「更新」则点击后等待更新完成、变回「启动」再点
5. 等待游戏进程 `Dragonheir.exe` 与游戏窗口出现后结束预处理
6. 同时拉起后台监视进程 `close_wegame_when_game_exit.py`：等游戏退出（自动化结束）后关闭 WeGame——先向 WeGame 窗口发 `WM_CLOSE`，若其默认仅最小化到托盘、在宽限期内未自行退出，再仅结束 WeGame 自身进程树（按 PID 结束，不带 `/T`，此时游戏已退出，不会波及游戏）。监视日志在 `assets/resource/agent/__pycache__/wegame_watcher.log`
7. 并发保护：每次启动会先结束上一轮残留的 pretask 进程与旧监视进程，并让旧监视在检测到新一轮启动时放弃关闭 WeGame，避免「刚重新拉起 WeGame 又被上一轮监视关掉」；若等待页面时 WeGame 窗口持续消失，会记录日志并尝试重新拉起后回到游戏页，不再静默空等

使用要求：

- 安装 **Python 3** 并加入系统 PATH，安装依赖：`pip install psutil pyautogui opencv-python numpy pillow`
- 把自己电脑的 WeGame 快捷方式放到 `assets/resource/agent/wegame.lnk`（`wegame.lnk` 含本机路径，不入库；缺失或失效时脚本会给出提示并以退出码 3 结束）
- OCR 使用 Windows 自带 `Windows.Media.Ocr`（中文版 Windows 默认带中文识别语言），无需额外安装 OCR 库
- 识别区域按 WeGame 窗口矩形动态计算，窗口移动 / 缩放不影响；但 `expand_sidebar.png` 模板按 **125% 系统缩放 + 1920 × 1080 + 简体中文界面** 截取，缩放不同请自行替换模板
- 运行日志在 `assets/resource/agent/__pycache__/pretask_run.log`，失败时会在同目录打包现场截图与日志为 `pretask_fail_*.zip`

## 注意事项与已知限制

- ⚠️ 刷体力前请先在选项中选好副本类型与战斗方式，并**确保能打过当前最高关卡**；体力不足时会自动从关卡内退出并结束该任务（不会转化 / 购买体力），打不过请改用扫荡（需要扫荡券），否则会卡住
- ⚠️ 游戏偶尔会自动退出登录，而重新登录需要 QQ / 微信扫码，任务会在此卡住（暂无法自动处理）
- ⚠️ 部分机型会出现材质缺失（图标变黑块），严重影响图像识别，目前无法规避

## 安装与运行

### 下载发布包（推荐）

1. 前往 [Releases](https://github.com/DADiDiDiDA/Dragonheir/releases/latest)，按操作系统与架构下载对应压缩包：
    - Windows 通常选择 `Dragonheir-win-x86_64-v*.zip`（ARM 设备选 `aarch64`）
    - macOS / Linux / Android 同理，按 `<os>-<arch>` 选择
2. 解压后运行目录中的 MFAAvalonia 启动器（Windows 为 `MFAAvalonia.exe`）。
    - 启动器为非自包含发布，若提示缺少运行时，请先安装 [.NET 10 Runtime](https://dotnet.microsoft.com/download/dotnet/10.0)
    - Android 平台压缩包不含桌面启动器，仅包含 MaaFramework 资源文件
3. 按「使用前准备」完成模拟器 / PC 端与游戏设置，在启动器中勾选任务后开始运行

### 从源码运行与打包

本仓库基于 [MaaPracticeBoilerplate](https://github.com/MaaXYZ/MaaPracticeBoilerplate) 模板：本地调试与构建流程见 [开发文档](docs/zh_cn/develop/how_to_develop.md)；推送 `v*` 标签后由 [install 工作流](.github/workflows/install.yml) 自动打包并发布 Release。

## 项目结构

```text
assets/
├── interface.json      # 任务、选项、控制器与 pretask 定义（Project Interface V2）
└── resource/
    ├── pipeline/       # 任务流水线
    ├── image/          # 图像模板
    ├── model/          # OCR 等模型
    └── agent/          # PC 端 pretask 脚本（WeGame 启动、OCR 辅助、退出后关闭 WeGame 监视、模板、wegame.lnk）
agent/                  # Python 自定义动作 / 识别器
docs/zh_cn/develop/     # 开发与打包说明
```

## 说明

- 自用稳定，日常够用；遇到问题会更新修复。
- 长期不更新，即视为弃坑。
- 本项目以 [MIT License](LICENSE) 开源，仅供学习与个人使用；请遵守游戏用户协议，使用脚本产生的账号风险由使用者自行承担。
