# CommunityGIS 社区管理

在一台电脑上管理社区地图、场所档案、检查、问题整改和整治记录。手机可通过局域网使用同一套页面。程序包含 .NET 10 Native AOT 服务和 Nuxt 静态站点，电脑无需另装 .NET、Node.js 或 Office。

## 首次使用

从 [Community GIS validation](https://github.com/SunSi12138/build-sandbox/actions/workflows/community-gis-verify.yml?query=branch%3Acommunity-gis) 最近一次全部通过的运行中，下载名称以 `CommunityGIS-` 开头、架构匹配的成品包。若下载后还有一层 ZIP，请继续解压。在新的可写目录运行。

- Windows x64 双击 `启动社区管理.cmd`。
- Linux x64 或 ARM64 进入解压后的 `CommunityGIS` 目录，执行 `chmod +x CommunityGIS`，再执行 `./CommunityGIS --no-browser`。
- 在本机打开 [工作首页](http://127.0.0.1:5180/)。可从首页“手机连接”或“设置 → 访问设置”切换监听地址。
- 程序包不含地图缓存、服务商私有配置或业务数据。把离线地图包解压到同一上级目录，或将原瓦片按级别、列号、行号放进程序旁的 `tiles/satellite`（卫星图）和 `tiles/labels`（标注）。已有地图目录也可在“设置 → 地图设置”中填写绝对路径。

当前版本面向新建数据库，使用独立的 CommunityGIS 标识和结构版本 8。请保留旧目录，不要把旧库或 hbtool 的数据文件放入新目录。

## 常用功能

- 在地图框选或圈选场所，可安排检查、调整网格、导出台账。支持测距、测面、边界自查、用途与整改等专题图、带图例的 PNG 导出。
- 场所档案按单元维护当前和历史使用记录，支持标签反查、附件和相近场所提示。
- 登记检查时可查看上次结论，办理历史问题，按检查项登记一条或多条新问题。反馈和复核可对应现场原图或单独上传补充照片。
- 报表可按父网格及其下级筛选，支持跨页选择、综合工作报告和 Word、Excel 导出。

详见[使用说明](docs/开始使用.txt)、[构建说明](docs/开发与交付.txt)和[历史开发记录](docs/COMMUNITY-PLAN.md)。
