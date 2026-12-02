[README.md](https://github.com/user-attachments/files/35602955/README.md)
# 小豆泥桌宠

小豆泥是一个会跟随键鼠、自动做日常动作的桌面猫。支持四种猫、换班、全屏自动隐藏和 11 款饮品。单击杯子补满，双击更换饮品。喝饮品时液位逐渐下降。

## 使用与构建

| 平台 | 发行包 | 源码与构建 |
| --- | --- | --- |
| Windows | 小豆泥_Windows.zip | Windows源码，WPF / .NET Framework。在 Windows 中运行 Windows源码/build.ps1。 |
| macOS Apple Silicon | 小豆泥_Mac_M系列.zip | 跨平台源码，.NET 8 / Avalonia / SkiaSharp。在 Apple Silicon Mac 中运行 跨平台源码/build.sh osx-arm64。 |
| Linux x64 | 小豆泥_Linux_x64.zip | 跨平台源码，.NET 8 / Avalonia / SkiaSharp。在 Linux 中运行 跨平台源码/build.sh linux-x64。 |

Mac 的全局键鼠联动需要在系统设置中为小豆泥授权「输入监控」。Linux 需要 X11 才能使用全局键鼠联动。更多说明见[跨平台 README](跨平台源码/README.md)。

## 第三方素材与依赖

依赖、字体、声音与饮品标识的来源和随附许可见[依赖及素材来源](跨平台源码/Licenses/SOURCES.md)、[音频来源](Windows源码/audio-source.txt)和[饮品来源](Windows源码/drinks/SOURCES.txt)。Clack 黑猫图层来自 Clack Clack 0.2.32，生成工具位于 Windows源码/clack。正常构建使用已随附的图层。公开发布前请核对角色图层、声音和品牌标识各自的再分发许可。

## v1.1.5

Nobeko 的圆眼眶保留弯弯的笑眼。三色豆泥新增一起躺躺、梳毛、拨纸团，可从「饲主与伙伴」菜单播放，也会加入随机日常。

v1.1.5 三端发行包已构建，GitHub 完整发行草稿待上传 Mac 与 Linux 附件。

## v1.1.6

三色豆泥的跑步机动作现在从慢跑逐步提速，冲刺后减速下机，再喘气擦汗。四足使用各自的落脚和摆动时机，侧面躯干随步幅伸缩。自动更新默认开启，启动后约 20 秒检查；短暂断线会重试，大包支持断点续传，下载完成后正常退出自动安装。

[下载 Windows x64](https://github.com/Naiveeeeeeeeeee/DeskpetAzuki/releases/tag/v1.1.6-windows)。Mac Apple Silicon 和 Linux x64 已构建，GitHub 附件上传待完成。

## v1.1.7 跑步机猫后腿修正

重画三色豆泥的后腿和后爪。大腿顺着臀部连入躯干，抬脚时膝盖与跗关节收拢，落脚是带趾线的圆爪。保持跑步机的提速、冲刺、减速、下机和擦汗。

[Windows x64 发行页](https://github.com/Naiveeeeeeeeeee/DeskpetAzuki/releases/tag/v1.1.7-windows)。

## v1.1.8 跑步机前后腿与擦汗

跑步机前后腿共用同一套圆爪宽度、毛色渐变和轮廓。后腿保留自己的关节曲线。下机后抬爪贴额头停一下，横向慢擦，再松爪喘气。

[Windows x64 发行页](https://github.com/Naiveeeeeeeeeee/DeskpetAzuki/releases/tag/v1.1.8-windows)。

## v1.1.9

右键小豆泥或托盘图标，打开「日常动作」，可选择「举铁」「钻被窝睡觉」「戴眼镜用电脑」。三个动作支持暹罗、黑色和橘白三种豆泥造型。

举铁时，豆泥蹲下握住杠铃，连续举放两次。双爪遮住握点，前腿从胸侧连到爪尖。睡觉时被面随呼吸起伏；工作时豆泥推好圆眼镜，再用双爪敲笔记本。

附件分别适用于 Windows x64、Apple Silicon Mac 和 Linux x64。Windows 已实机验证，Mac 与 Linux 已交叉构建并校验归档。

[下载 v1.1.9](https://github.com/Naiveeeeeeeeeee/DeskpetAzuki/releases/tag/v1.1.9)
