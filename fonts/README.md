# 本地字体

默认构建使用系统字体。需要复现早期内置字体版时，可把有权使用的四个文件放到本目录。

| 用途 | 文件名 |
| --- | --- |
| 标题 | FZXiaoBiaoSong-B05S.ttf |
| 表头 | simhei.ttf |
| 中文正文 | simfang.ttf |
| 数字 | times.ttf |

在项目根目录运行 `EMBED_FONTS=1 ./build-deb.sh arm64`。这些文件已被 Git 忽略。内置版的二进制和安装包包含原始字体文件，请按实际授权范围使用。
