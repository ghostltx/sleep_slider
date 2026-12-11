# sleep_slider

一个原生 Windows 贴边睡眠开关：滑块拖到右侧后进入 3 秒倒计时，倒计时期间按空格键即可取消。

当前版本：`v1.5.0`

## 功能

- 透明高精度滑动开关，默认嵌入在任务栏右下角日期上方、时间左侧：开关左边缘与日期文字左边缘对齐，垂直中心与顶部时间文字对齐（按任务栏实际渲染的像素测量，不是估算）。
- 开关与右键菜单全部按显示器 DPI 缩放，在 100% 1080p、150% / 200% 4K 显示器上保持一致的物理大小。
- 右键菜单为自绘分层窗口：圆角、勾选状态、悬停高亮，跟随系统深/浅色主题。
- 支持右键菜单切换「嵌入任务栏时间区域」；取消嵌入并解锁后可自由拖动位置。
- 拖到右侧或连续双击右侧 `Ctrl` 键后倒计时 3 秒，期间按空格键取消。
- 播放器或游戏进入真正的全屏状态时自动隐藏，退出全屏后恢复。
- 常驻通知区域（系统托盘），右键提供「设置…」与退出程序。
- **设置界面**：右键菜单 →「设置…」，把全部功能收进一个原生窗口——显示/隐藏、锁定位置、嵌入任务栏三个复选框，以及「显示大小」滑动条、退出与关闭按钮。窗口按显示器 DPI 缩放，支持 `Tab` / `Enter` / `Esc`。
- **显示大小滑动条微调**：范围 `30%` – `200%`，每格 `10%`，拖动或点刻度即时改变开关大小，并自动重新贴回日期左边缘 / 时间垂直中心。
- 自动记录上次位置、缩放档位和锁定状态；下次启动会恢复上次设置。
- 配置按电脑和 Windows 用户分别保存，不会把一台电脑的位置带到另一台电脑。
- 单实例保护，重复启动不会创建多个浮层。
- 不抢其他程序的托盘菜单：只有任务栏本身重绘盖住开关时才会重新置顶，其他程序/系统托盘的弹出菜单始终在开关之上，不会被压到下层。
- 使用透明绿色滑动开关作为 EXE 与托盘图标。

## 运行

直接运行 Release 中的 `sleep_slider-v1.5.0-windows-x64.exe`（或解压便携包 `sleep_slider-v1.5.0-windows-x64-portable.zip` 后运行其中的 `sleep_slider_win11_native.exe`）。程序没有主界面窗口，启动后会默认嵌入在任务栏右下角日期上方、时间左侧，并在通知区域驻留。

右键浮层或托盘图标可以：

1. 显示或隐藏桌面睡眠开关；
2. 锁定或解锁开关位置；
3. 切换「嵌入任务栏时间区域」；
4. 打开「设置…」——里面有同样三个复选框、显示大小滑动条和退出按钮；
5. 退出程序。

菜单可以用鼠标点击，也可以用 `↑` / `↓` 加 `Enter` 操作，按 `Esc`、在菜单外点击或右键都会关闭。

设置窗口里，「显示大小」轨道条每格 `10%`（`30%` – `200%`），可以直接拖动，也可以点刻度或按 `←` / `→` 微调一档、`PgUp` / `PgDn` 跳两档；百分比文字与开关尺寸实时同步。

如果没有历史配置，程序首次启动会自动嵌入在任务栏时间区域（`100%` 且锁定）；之后的缩放比例、位置、嵌入模式和锁定状态会随本机设置一起记忆。

位置、嵌入模式和锁定状态保存在当前 Windows 用户的 `%LOCALAPPDATA%\SleepSlider\settings.json`。换到另一台电脑首次运行时，程序会自动创建该文件；从 `v1.2.0` 升级时若已有旧版 `settings.json`，程序会自动沿用旧配置并在首次保存时补全 `dock_to_clock` 字段（默认开启嵌入，如需恢复自由拖动可在右键菜单取消勾选「嵌入任务栏时间区域」）。

## 下载

- [下载 v1.5.0 Windows 单文件 EXE](https://github.com/ghostltx/sleep_slider/releases/download/v1.5.0/sleep_slider-v1.5.0-windows-x64.exe)
- [下载 v1.5.0 Windows 便携版 ZIP](https://github.com/ghostltx/sleep_slider/releases/download/v1.5.0/sleep_slider-v1.5.0-windows-x64-portable.zip)
- [查看所有版本](https://github.com/ghostltx/sleep_slider/releases)

## 从源码构建

环境：Windows 10/11、Python 3.12 或更高版本。

```powershell
python -m pip install -r requirements.txt
python -m PyInstaller --clean --noconfirm --onefile --windowed `
  --icon work/sleep_slider_download.ico `
  --add-data "outputs/download.png;." `
  --name sleep_slider_win11_native `
  --distpath outputs `
  --workpath build/pyinstaller `
  work/sleep_slider_app.py
```

安全测试（不会真正让电脑睡眠）：

```powershell
python work/sleep_slider_app.py --dry-run
```

## 项目结构

```text
work/sleep_slider_app.py       # 托盘驻留与单实例入口
work/sleep_slider_alpha.py     # 原生透明浮层、拖动、倒计时与任务栏对齐
work/sleep_slider_menu.py      # 按 DPI 缩放的自绘右键菜单
work/sleep_slider_settings.py  # DPI 自适应设置窗口（复选框 + 显示大小轨道条）
outputs/download.png           # 透明绿色开关图标源
work/sleep_slider_download.ico # 多尺寸 EXE 图标
```

## 许可

当前仓库未指定开源许可证；如需对外分发，请先补充许可证文件。
