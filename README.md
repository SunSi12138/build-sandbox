# 考勤报表 2.6

面向银河麒麟 V10 和其他 Debian 系桌面的考勤工具。Go 负责 SMB、SQLite 和考勤计算，PyQt5 提供桌面窗口与 PDF 排版。应用可以直接读共享文件，无需预先挂载。

## 构建 Deb

在 Debian 或 Ubuntu 上准备 Go 1.25 或更新版本。首次构建需要联网下载 go.mod 中的依赖。构建机可以是 x64，也可以是 ARM64。

```bash
sudo apt-get update
sudo apt-get install -y git dpkg-dev python3-pyqt5 fonts-noto-cjk fonts-liberation2
git clone --single-branch --branch kylin-attendance https://github.com/SunSi12138/build-sandbox.git kylin-attendance
cd kylin-attendance
./build-deb.sh
```

| 命令 | 目标 |
| --- | --- |
| `./build-deb.sh` 或 `./build-deb.sh arm64` | 银河麒麟 AArch64 |
| `./build-deb.sh amd64` | Linux x86_64 |
| `./build-deb.sh all` | 同时构建两种架构 |

脚本先检查 Python、Shell 并运行 Go 测试和静态检查，再交叉编译和打包。输出在 `dist/`，包含 Deb 和对应的 SHA-256 校验文件。构建无需 root 或考勤机。默认使用系统字体，需要在本地嵌入字体时请看 [字体说明](fonts/README.md)。

推送到 `kylin-attendance` 分支会触发 GitHub Actions 的 **Build attendance debs**。在运行详情底部的 Artifacts 下载 `kylin-attendance-debs` 并解压。

## 安装与使用

用 `dpkg --print-architecture` 确认目标机架构，双击相应的 Deb 安装。也可在安装包目录执行以下命令。

```bash
arch=$(dpkg --print-architecture)
sha256sum -c kylin-attendance_2.6.0_${arch}.deb.sha256
sudo apt install ./kylin-attendance_2.6.0_${arch}.deb
```

1. 在应用菜单打开「考勤报表」。进入「设置」，选择本地 SQLite 文件，或分别填写 SMB 的主机与端口、共享名、共享内相对路径和登录方式。测试连接并保存。
2. 根据需要修改单位、标题、导出目录和导出人员。默认工作日为周一到周五，四个时段分别以 10:00、13:00、15:30、18:30 为中心，前后各一小时。每个时段可单独调整。
3. 打开后自动预览上周。选择日期可重新预览，单击备注格直接填写。会话内复用数据最长 30 分钟，需要立即更新时点击「同步最新」。可单独导出考勤表、统计或原始明细 PDF。额外打卡保留实际时间。
4. 「手动补打」从已有有效报表的结束日期次日起补到昨天，无历史时取最近七个完整自然日。
5. 如需定时导出，先在「设置」的「定时导出」页确认时间，再点击「安装或更新定时任务」并完成系统授权。默认每周一 08:00 导出上一周。任务由 systemd 调用，关闭窗口后仍可运行。关机期间错过的任务在开机后补跑，自动开机需要设备固件另行支持和设置。

## 按姓名筛选导出

点击「考勤登记」或「人员统计」的 **姓名 ▾** 表头。输入姓名或设备编号，直接回车可应用匹配结果。需要多人时，在下拉框中勾选或点「全选结果」，可以跨多次搜索累加。已勾选时以勾选名单为准。再次点表头，选「取消筛选」恢复全部。

这项筛选只影响当前窗口和手动导出的考勤表、统计、明细。数字合计同步更新。筛选文件名带有「筛选人数」标识，不计入整份报表的补打进度。常用名单、定时任务和休息日人数判断不受影响。缺卡等状态筛选只影响预览。

## 周末与调休

「班次设置」里可调整休息日自动转工作日的人数门槛，默认超过 **5 人**。按导出名单逐日统计，每人每天只算一次。预览、PDF、统计、补打和定时导出共用同一规则。

| 休息日打卡人数 | 考勤表和统计 |
| --- | --- |
| 0 人 | 无备注和个人出勤安排时，省略当天 |
| 1 到 5 人 | 只列有打卡或备注的人，时间列在「额外打卡」，不计缺卡、迟到、早退或加班时长 |
| 6 人及以上 | 当天按工作日核对全体导出人员，正常统计四个时段 |

正常工作日不因人数少而变成休息日。个人安排优先，其次是手动填写的「额外休息日」「调班出勤日」，最后才应用每周班次及人数规则。遇到多人集体加班，可把日期填入「额外休息日」。

需要为没打卡的个人设置出勤时，预览筛选选「含休息日空行」，双击该行调整。报表的起止日期和补打进度仍按完整区间计算。更新设置不会改写已生成的 PDF。

## 数据与开发

- 数据库需要 `User(uid, name)` 和 `SwipeCard(faceUid, name, touchTime)` 两张表。打卡时间为 Unix 毫秒，按北京时间处理。程序读取副本，名单筛选和备注保存在本机。
- 配置和进度在 `~/.config/weekly-attendance/`，默认输出目录为 `~/考勤周报/`。数据库、报表、个人配置、私有字体和构建产物均应保留在本机。提交前请检查 `git diff --cached`。
- Go 代码在项目根目录。桌面界面、PDF 排版和定时服务在 `linux/`，Deb 元数据在 `packaging/`。使用 `go test ./...` 运行测试。测试会创建模拟数据，PDF 测试需要系统 Python 的 PyQt5 和中文字体。
- 依赖许可见 [THIRD-PARTY.txt](THIRD-PARTY.txt)。
