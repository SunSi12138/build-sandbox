# MCP 接入

在「工具设置 → 访问设置」启用 MCP 后，可复制当前监听地址对应的 Streamable HTTP 端点。以下以默认本机地址为例，切换网卡后请更新客户端 URL。使用官方 MCP C# SDK 2.4.0，支持 2026-07-28 版协议及旧版初始化流程。无需启动第二个程序或直接访问数据库。

支持 Streamable HTTP 的客户端可以添加：

```json
{
  "mcpServers": {
    "hbtool": {
      "type": "http",
      "url": "http://127.0.0.1:5180/mcp"
    }
  }
}
```

各 AI 客户端的配置格式可能不同。Codex CLI 可使用 `codex mcp add hbtool --url http://127.0.0.1:5180/mcp`。地址跟随工作首页的访问设置，可在访问设置页逐条复制。

## 权限设置

在「工具设置 → 访问设置」中选择权限并保存，立即生效，不需要环境变量或重启程序。

- 关闭（默认）：拒绝 MCP 请求。
- 只读：仅查询和导出；即使 AI 缓存了旧工具列表，也无法调用写入工具。
- 读写：查询及业务写入，删除须传入 `confirm: true` 并先取得用户明确同意。
- 访问令牌：本机回环可选，访问网卡地址必填，点击生成后保存，新令牌只显示一次，可复制给客户端；客户端发送 `Authorization: Bearer <token>`。重新生成或清除后旧令牌失效。

MCP 配置保存在原有 `appsettings.json` 的 `mcp` 配置段（令牌仅保存 SHA-256 哈希），监听地址、端口及其他配置保持不变。现有业务数据库和备份不受影响。选择网卡后，局域网客户端须使用访问令牌。未配置令牌时仅允许本机回环地址。只在可信网络使用 HTTP，不向公网开放。管理权限限运行程序的电脑。

## 工具使用

工具通过 `tools/list` 自动发现，名称与参数有 JSON Schema 和读写标记。覆盖首页、设置、社区与类别字典、标签、点位、排查、多问题整改、反馈/复查历史、批量整改、事项、活动/整治、照片、附件和 Word 单据/台账导出，以及已有备份概况。先使用列表、详情和字典工具取得真实 ID；新增/更新使用 `body` 参数，列表使用可选 `query` 参数；编辑记录前读取现有字段，提交完整业务表单。关联列表省略表示不修改，空数组表示清空（原业务规则适用）。

照片上传返回 ID，须再通过业务工具关联；照片读取直接返回 JPEG。附件和 Word 导出通过 MCP 内嵌二进制资源返回。6 MiB 以内可直接传输，较大文件按下文分块传输。业务日期、状态、引用保护、事务及照片回滚规则与网页 API 一致。未暴露备份恢复、系统监听和地图文件配置，不接受任意文件路径、SQL 或系统命令。

## 工具示例和办理规则

[完整工具清单与 94 个调用示例](mcp-tools.md) 按工作场景分组。客户端应读取当前权限下的 `tools/list`。未知字段、拼写错误和空关联请求会报错。客户端缓存了旧工具说明时请刷新工具列表。

- 事项新增和编辑可一次提交 `tagIds`、`pointIds`、`inspectionIds`、`activityIds`。选填的 `pointId` 仅用于单点位，不能与 `pointIds` 同传。完整的点位列表在 `get_matter` 返回的 `matter.points` 中。只改关联用 `set_matter_relations`。
- `set_point_relations`、`set_inspection_relations`、`set_activity_relations` 仅接收 `tagIds` 和 `matterIds`。问题使用所属排查的标签，`set_issue_relations` 只接受 `matterIds`。更换排查或活动对应的点位请分别使用 `reassign_inspection_point` 和 `reassign_activity_point`。
- `batch_update_tags` 每次修改同一类的 1 至 100 条记录。追加和移除使用非空标签数组，替换时可传空数组清空。每条记录最多 20 个标签。任一记录处理失败则整批回滚。
- `get_point_history` 按原排查日期分页获取问题及办理时间线，默认每页 10 项，最多 30 项。照片读取用 `read_photo`，共享现场图可从 `get_inspection` 的 `photos` 取得。
- `get_work_report` 返回分项统计和中文 `summary`。按排查日期统计发现的问题，按活动开始日期和事项接收日期统计活动和事项。闭环、逾期和办结为当前状态。社区和点位筛选同时生效，事项通过当前关联点位筛选，同一事项只计一次。未关联点位的事项只纳入不限定社区和点位的统计。

### 新排查同步办理历史问题

先查询点位的历史问题。调用 `create_inspection` 时只在 `issues` 里填写本次新发现的问题。下例中没有新问题，原问题一条记入备注，另一条提交反馈。

```json
{
  "body": {
    "pointId": "点位ID",
    "date": "2026-12-15",
    "inspector": "经办人",
    "result": "normal",
    "previousActions": [
      {"issueId": "原问题甲", "kind": "pending"},
      {"issueId": "原问题乙", "kind": "feedback", "notes": "已完成清运"}
    ]
  }
}
```

`pending` 和 `feedback` 用于待整改问题，`review` 和 `return` 用于待复核问题。除 `pending` 外必须填写 `notes`。同一问题只能出现一次，最多 50 项。操作日期使用本次排查日期。点位、状态、照片或其他校验失败会回滚整个请求。网页中单独点开的反馈和复核弹窗仍即时保存。

### 配对照片

1. 从原问题或所属排查获取 `phase=site` 的现场图 ID。调用 `upload_photo` 上传反馈图时选 `after`，复核图选 `review`。
2. `photoIds` 传本轮全部照片 ID。`photoPairs` 每项包含结果图 `photoId` 和现场图 `sitePhotoId`，两者不能互换。复核也对应原始现场图。每张现场图在同一轮操作中至多配一张结果图。
3. 只出现在 `photoIds` 的新照片是补充照片。可以跳过部分或全部原图。批量办理时在每个 `items` 项下填写，和新增排查同时办理时在对应 `previousActions` 项下填写。
4. 修改既有办理记录时省略照片数组以保留原图和配对。仅传 `photoPairs: []` 可解除配对而保留照片。显式传 `photoIds: []` 会移除本轮照片。

### 大文件传输

超过 6 MiB 的照片原图、附件或 Word 导出会返回 `transferId`、文件名、字节数 `size`、`sha256`、分块上限及空闲有效期。读取工具为 `read_file_chunk`，从偏移 0 开始，每次将返回的 `base64` 独立解码，按 `nextOffset` 继续，直至 `done` 为真。核对完整大小和摘要后使用。

上传用 `upload_file_chunk`。每块单独编码，编码前最多 1 MiB。首块给出附件的 `pointId`、`name`、可选 `notes`，或照片的 `phase`，可附全文件 `sha256`。后续只传 `transferId`、`offset`、`size`、`base64`。总大小保持不变。最后一块通过校验后返回 `attachment` 或 `photo`。照片仍需绑定至对应业务记录。附件上限 25 MiB，JPEG 上限 10 MiB。

服务端同时保留最多 12 个传输，空闲 10 分钟、重新保存 MCP 权限或重启后需重新开始。客户端只需传输编号，无需提供本机文件路径。

v6 数据请先按 [升级说明](upgrade-v7.md) 迁移。
