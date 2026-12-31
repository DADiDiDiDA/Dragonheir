# 龙息：神寂 · 日常挂机

[![Release](https://img.shields.io/github/v/release/DADiDiDiDA/Dragonheir?label=release)](https://github.com/DADiDiDiDA/Dragonheir/releases/latest)
[![License](https://img.shields.io/github/license/DADiDiDiDA/Dragonheir?label=license)](LICENSE)
[![MaaFramework](https://img.shields.io/badge/framework-MaaFramework-blueviolet)](https://github.com/MaaXYZ/MaaFramework)
![Platform](https://img.shields.io/badge/platform-Android%20(ADB)-3ddc84)

> 个人自用存档：基于 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 把《龙息：神寂》的日常任务自动化。
> 任务逻辑都写在 `assets/` 里，欢迎直接 copy 改造，无需询问，也无需另行告知。
> 仅在 MuMu 模拟器上测试过。

## 它能做什么

基于 `assets/interface.json` 共提供 **12 项任务**。除海岛资源相关的 3 项外**默认全部勾选**；在 MAA 启动器（MFAAvalonia）的任务列表中勾选 / 取消对应项，即可自定义要运行的任务。

| 任务 | 说明 | 默认勾选 | 相关选项 |
| --- | --- | --- | --- |
| **🎮 启动游戏** | 启动游戏并进入主界面 | 是 | 选择是否启动游戏 |
| **📧 领取邮箱奖励** | 一键领取邮箱中的所有奖励 | 是 | — |
| **⚔️ 第一次刷体力** | 自动扫荡指定副本；需先在选项中选好副本类型与战斗方式 | 是 | 副本选择、战斗方式 |
| **🏛️ 工会签到** | 进入工会并进行金币捐赠签到 | 是 | — |
| **🏝️ 收取海岛矿场资源** | 领取海岛矿场资源 | 否 | — |
| **🐾 收取海岛宠物资源** | 领取海岛宠物孵化资源并开始新的孵化 | 否 | — |
| **📤 收取海岛派遣资源** | 领取海岛派遣任务奖励 | 否 | — |
| **🎲 召唤界面购买骰子** | 在召唤界面购买一个骰子以完成每日任务（每次执行都会买一次） | 是 | — |
| **🌀 刷取时空涡流** | 自动挑战时空涡流并领取奖励（不打狂暴时空涡流） | 是 | — |
| **⚔️ 使用剩余体力** | 自动扫荡指定副本；需先在选项中选好副本类型与战斗方式 | 是 | 副本选择、战斗方式 |
| **📋 领取任务奖励** | 领取每日任务奖励 | 是 | — |
| **🎫 领取游踪奖励** | 领取游踪奖励 | 是 | — |

> 海岛相关 3 项（矿场 / 宠物 / 派遣）默认不勾选，需要时请手动勾选。

## 任务选项

| 适用任务 | 选项 | 可选值 | 默认 |
| --- | --- | --- | --- |
| 🎮 启动游戏 | 选择是否启动游戏 | 启动游戏 / 不启动游戏（游戏已在后台） | 启动游戏 |
| ⚔️ 第一次刷体力、⚔️ 使用剩余体力 | 副本选择 | 经验或金币关卡 / 电毒天赋 / 霜火天赋 / 光黯天赋 / 剧毒墓穴 / 诅咒巢穴 / 腐烂墓穴 / 异教遗迹 / 古战场遗迹 | 剧毒墓穴 |
| ⚔️ 第一次刷体力、⚔️ 使用剩余体力 | 战斗方式 | 扫荡 / 正常挑战 | 正常挑战 |

- **扫荡**：使用扫荡券快速完成，必须备足扫荡券。
- **正常挑战**：不使用扫荡券，正常进入战斗。
- **副本选择**：默认「剧毒墓穴」；「经验或金币关卡」对应扫荡经验或金币副本，其余为对应天赋 / 装备副本。

## 使用前准备

- **控制器**：安卓端（ADB），`display_short_side: 720`
- **模拟器**：MuMu 模拟器，分辨率建议 **1920 × 1080**
- 关闭游戏设置里的「省电模式」

## 注意事项与已知限制

- ⚠️ 刷体力前请先在选项中选好副本类型与战斗方式，并**确保能打过当前最高关卡**；打不过请改用扫荡（需要扫荡券），否则会卡住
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
3. 按「使用前准备」完成模拟器与游戏设置，在启动器中勾选任务后开始运行

### 从源码运行与打包

本仓库基于 [MaaPracticeBoilerplate](https://github.com/MaaXYZ/MaaPracticeBoilerplate) 模板：本地调试与构建流程见 [开发文档](docs/zh_cn/develop/how_to_develop.md)；推送 `v*` 标签后由 [install 工作流](.github/workflows/install.yml) 自动打包并发布 Release。

## 项目结构

```text
assets/
├── interface.json      # 任务、选项与控制器定义（Project Interface V2）
└── resource/
    ├── pipeline/       # 任务流水线
    ├── image/          # 图像模板
    └── model/          # OCR 等模型
agent/                  # Python 自定义动作 / 识别器
docs/zh_cn/develop/     # 开发与打包说明
```

## 说明

- 自用稳定，日常够用；遇到问题会更新修复。
- 长期不更新，即视为弃坑。
- 本项目以 [MIT License](LICENSE) 开源，仅供学习与个人使用；请遵守游戏用户协议，使用脚本产生的账号风险由使用者自行承担。
