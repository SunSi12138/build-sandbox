# MCP 工具调用示例

共 94 个工具，36 个只读，58 个写入。以下列出调用时的 arguments。实际字段类型和中文说明请查 tools/list。操作前请先用列表或详情查询真实 ID，替换示例中的占位值、日期和 Base64 数据。示例之间互相独立。删除示例仅在已得到用户明确同意时使用。

完整调用格式以查询点位为例。

```json
{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"get_point","arguments":{"id":"点位ID"}}}
```

权限配置、关联替换规则、历史问题、照片配对及大文件传输详见[接入说明](mcp.md)。

## 工作首页和业务设置

| 工具 | 权限 | 用途 | 参数示例 |
|---|---|---|---|
| `get_bootstrap` | 只读 | 获取当前日期、设置及社区、点位类型、问题类型、活动类型、整治类型、标签字典。写入前用这些真实 ID。 | `{}` |
| `get_dashboard` | 只读 | 获取首页待办、逾期、待复查、超周期排查、待办理事项等统计。 | `{}` |
| `get_work_report` | 只读 | 生成中文工作报告和汇总数。query.from、to 必填，按排查日、活动开始日、事项接收日统计，状态按当前值。可按社区和点位筛选，事项通过关联点位去重。 | `{"query":{"from":"2026-12-15","to":"2026-12-15","pointId":"点位ID"}}` |
| `get_settings` | 只读 | 读取业务设置。 | `{}` |
| `update_settings` | 写入 | 完整保存业务设置；先读取当前值。 | `{"body":{"streetName":"示例街道办事处","issuingUnit":"示例街道办事处","defaultInspector":"环保工作人员","noticeTemplate":"经我街道于{日期}对你社区辖区内{点位}开展环保排查，发现以下问题：\n{问题}\n请于{期限}前整改完毕，并将整改情况书面反馈我街道。","jpegQuality":75}}` |
| `list_backups` | 只读 | 读取已有自动备份概况；不包含恢复或删除操作。 | `{}` |

## 点位和历史问题

| 工具 | 权限 | 用途 | 参数示例 |
|---|---|---|---|
| `list_points` | 只读 | 按名称、社区、类型、状态、标签、超周期等条件分页查询点位。temporary 和 disabled 可传 all。 | `{"query":{"q":"工具验收点位","page":1,"pageSize":20}}` |
| `get_point` | 只读 | 查看点位详情、关联排查、活动、事项、照片、附件及未闭环问题。 | `{"id":"点位ID"}` |
| `get_point_history` | 只读 | 按点位查询问题、反馈、复核、退回和各轮照片，按原排查日期筛选。query.pointId 必填，status 可用 pending、feedback、closed，pageSize 最大 30。 | `{"query":{"pointId":"点位ID","from":"2026-12-15","to":"2026-12-15"}}` |
| `create_point` | 写入 | 新增点位；communityId 和 typeId 从字典查询，photoIds 为已上传照片 ID。 | `{"body":{"name":"工具验收点位","address":"示范路","communityId":"社区ID","typeId":"类型ID"}}` |
| `update_point` | 写入 | 完整编辑点位基本信息；未提交 photoIds 或 tagIds 保留原关联。 | `{"id":"点位ID","body":{"name":"工具验收点位","address":"示范路","communityId":"社区ID","typeId":"类型ID","contact":"测试"}}` |
| `promote_point` | 写入 | 将临时点位转为常态点位。 | `{"id":"记录ID","body":{"frequency":"weekly"}}` |
| `set_point_status` | 写入 | 启用或停用点位。 | `{"id":"点位ID","body":{"disabled":true}}` |
| `attach_point_photos` | 写入 | 将已上传的 point 阶段照片附加到点位，不替换原照片。 | `{"id":"点位ID","body":{"photoIds":["记录ID"]}}` |
| `delete_point` | 写入 | 删除无业务引用的点位，需明确确认；服务端执行引用保护。 | `{"id":"记录ID","confirm":true}` |
| `delete_points_batch` | 写入 | 批量删除无业务引用的点位，全部通过检查后才删除。须由用户明确确认。 | `{"ids":["点位ID"],"confirm":true}` |

## 排查

| 工具 | 权限 | 用途 | 参数示例 |
|---|---|---|---|
| `list_inspections` | 只读 | 按日期、点位、问题状态、标签、事项、逾期等条件分页查询排查记录。 | `{"query":{"pointId":"点位ID","page":1,"pageSize":20}}` |
| `count_inspections` | 只读 | 按排查筛选条件获取分类计数。 | `{"query":{"pointId":"点位ID"}}` |
| `get_inspection` | 只读 | 读取排查详情、所有问题、办理时间线及关联照片。 | `{"id":"排查ID"}` |
| `create_inspection` | 写入 | 新增排查。result 为 normal 或 issues；pointId 和 newPoint 二选一。已有点位可传 previousActions，逐项填 issueId、kind（pending 记入备注、feedback 反馈、review 复核、return 退回）、notes 和可选照片。与排查同日、同一事务。 | `{"body":{"date":"2026-12-15","inspector":"验收员","pointId":"点位ID","result":"normal","photoIds":["照片18"]}}` |
| `update_inspection` | 写入 | 编辑排查日期、人员、来源、编号、备注、现场照片；photoIds 省略时保留。 | `{"id":"排查ID","body":{"date":"2026-12-15","inspector":"经办人"}}` |
| `reassign_inspection_point` | 写入 | 更换排查关联点位，服务端同步相关快照和问题。 | `{"id":"排查ID","body":{"pointId":"点位ID"}}` |
| `delete_inspection` | 写入 | 删除排查及其问题、办理记录和照片，必须经用户明确确认。 | `{"id":"记录ID","confirm":true}` |

## 问题办理与复核

| 工具 | 权限 | 用途 | 参数示例 |
|---|---|---|---|
| `list_issues` | 只读 | 按状态、点位、日期、类型、逾期等条件分页查询问题。 | `{"query":{"pointId":"点位ID","page":1,"pageSize":20}}` |
| `get_issue` | 只读 | 查看问题详情、反馈与复查历史，每条 action 含独立 ID 和照片。 | `{"id":"问题ID"}` |
| `update_issue` | 写入 | 编辑问题类型、描述、要求、期限、责任单位、问题现场照片及关联事项；不改变整改状态。 | `{"id":"问题ID","body":{"issueTypeId":"问题类型ID","description":"验收问题","requirement":"清运","deadline":"2026-12-15","responsibleUnit":"测试单位"}}` |
| `record_feedback` | 写入 | 对待整改问题记录反馈，日期、说明和整改后照片；状态转为待复查。 | `{"id":"问题ID","body":{"photoIds":["照片20","照片21"],"photoPairs":[{"photoId":"照片21","sitePhotoId":"现场图ID"}],"date":"2026-12-15","notes":"清理"}}` |
| `review_issue` | 写入 | 对待复查问题记录复查结论及照片并闭环。 | `{"id":"问题ID","body":{"date":"2026-12-15","conclusion":"通过","photoIds":["照片23"],"photoPairs":[{"photoId":"照片23","sitePhotoId":"现场图ID"}]}}` |
| `return_issue` | 写入 | 将待复查或已闭环问题退回待整改，历史记录与照片保留。 | `{"id":"问题ID","body":{"reason":"再次核实"}}` |
| `update_issue_action` | 写入 | 编辑已有整改反馈或复查记录的日期、说明和照片。先 get_issue 找到 actionId。保留时间线及当前状态。 | `{"id":"问题ID","actionId":"办理记录ID","body":{"date":"2026-12-15","notes":"修订"}}` |
| `record_inspection_feedback_batch` | 写入 | 同一次排查的多个待整改问题批量反馈，逐项独立照片 ID。 | `{"id":"排查ID","body":{"date":"2026-12-15","items":[{"issueId":"问题ID","notes":"第二次整改","photoIds":["照片25"],"photoPairs":[{"photoId":"照片25","sitePhotoId":"现场图ID"}]}]}}` |
| `review_inspection_batch` | 写入 | 同一次排查的多个待复查问题批量复查闭环。 | `{"id":"排查ID","body":{"date":"2026-12-15","items":[{"issueId":"问题ID","conclusion":"通过","photoIds":["照片26"],"photoPairs":[{"photoId":"照片26","sitePhotoId":"现场图ID"}]}]}}` |

## 事项办理

| 工具 | 权限 | 用途 | 参数示例 |
|---|---|---|---|
| `list_matters` | 只读 | 按状态、来源、点位、日期、标签、逾期等条件分页查询事项。 | `{"query":{"q":"工具验收事项","page":1,"pageSize":20}}` |
| `get_matter` | 只读 | 读取事项详情、办理记录和关联排查、问题、活动。 | `{"id":"事项ID"}` |
| `create_matter` | 写入 | 登记事项。tagIds、pointIds、inspectionIds、activityIds 可一次绑定，失败全部撤销。单点可用 pointId，不能与 pointIds 同传。 | `{"body":{"title":"工具验收事项","receivedDate":"2026-12-15","source":"public","content":"记录","handler":"经办人","tagIds":["标签ID"],"pointIds":["点位ID","点位乙"],"inspectionIds":["排查ID"],"activityIds":["活动ID"]}}` |
| `update_matter` | 写入 | 完整编辑未办结事项，同时替换 tagIds、pointIds、inspectionIds、activityIds。省略列表保留，空数组清除。 | `{"id":"事项ID","body":{"title":"工具验收事项","receivedDate":"2026-12-15","source":"public","content":"记录","handler":"经办人","pointIds":["点位甲","点位乙"]}}` |
| `record_matter_action` | 写入 | 添加事项办理记录、回复、办结或重新办理，遵守原业务状态校验。 | `{"id":"事项ID","body":{"kind":"note","date":"2026-12-15","notes":"跟进"}}` |
| `delete_matter` | 写入 | 删除没有关联排查、问题、活动的事项，需确认。 | `{"id":"事项ID","confirm":true}` |

## 活动和整治

| 工具 | 权限 | 用途 | 参数示例 |
|---|---|---|---|
| `list_activities` | 只读 | 分页查询活动和整治。template=remediation 仅查整治，general 仅查普通活动。 | `{"query":{"pointId":"记录ID","page":1,"pageSize":20}}` |
| `get_activity` | 只读 | 查看活动或整治详情及各阶段照片、关联问题、事项和标签。 | `{"id":"活动ID"}` |
| `create_activity` | 写入 | 新增普通活动或整治；typeId 决定模板，整治需 remediation。 | `{"body":{"name":"工具验收活动","typeId":"类型ID","pointId":"点位ID","date":"2026-12-15","content":"宣讲","photoIds":["照片29"]}}` |
| `update_activity` | 写入 | 完整编辑活动或整治；先读取详情，保留 pointId 和整治类型。省略的照片数组保持原状，空数组清空该阶段。 | `{"id":"活动ID","body":{"name":"工具验收活动","typeId":"类型ID","pointId":"点位ID","date":"2026-12-15","content":"宣讲"}}` |
| `reassign_activity_point` | 写入 | 更换活动的关联点位。 | `{"id":"活动ID","body":{"pointId":"记录ID"}}` |
| `delete_activity` | 写入 | 删除活动或整治及相关照片，需确认。 | `{"id":"活动ID","confirm":true}` |

## 标签和关联

| 工具 | 权限 | 用途 | 参数示例 |
|---|---|---|---|
| `list_tags` | 只读 | 查询标签及使用数量。 | `{}` |
| `create_tag` | 写入 | 创建共享标签。 | `{"body":{"name":"工具验收tag"}}` |
| `update_tag` | 写入 | 编辑或停用标签。 | `{"id":"记录ID","body":{"name":"工具验收tag二"}}` |
| `delete_tag` | 写入 | 删除未引用的标签。 | `{"id":"记录ID","confirm":true}` |
| `batch_update_tags` | 写入 | 同类记录批量改标签。kind 为 point、inspection、activity 或 matter，ids 最多 100 项，operation 为 add、remove 或 replace。replace 配合空 tagIds 清空。整批提交。 | `{"body":{"ids":["点位ID","点位乙"],"kind":"point","operation":"add","tagIds":["标签ID"]}}` |
| `set_matter_relations` | 写入 | 批量替换事项的标签、点位、排查、活动关联。省略的列表保持不变，空数组解除该类关联。 | `{"id":"事项ID","body":{"tagIds":["标签ID"],"pointIds":["点位ID","点位乙"],"inspectionIds":["排查ID"],"activityIds":["活动ID"]}}` |
| `set_point_relations` | 写入 | 替换标签或事项关联。未提交的列表保持不变，空数组清空该类关联。 | `{"id":"点位ID","body":{"matterIds":["事项ID"]}}` |
| `set_inspection_relations` | 写入 | 替换标签或事项关联。未提交的列表保持不变，空数组清空该类关联。 | `{"id":"排查ID","body":{"matterIds":["事项ID"]}}` |
| `set_activity_relations` | 写入 | 替换标签或事项关联。未提交的列表保持不变，空数组清空该类关联。 | `{"id":"活动ID","body":{"matterIds":["事项ID"]}}` |
| `set_issue_relations` | 写入 | 替换问题的事项关联，空数组解除全部。问题沿用排查标签。 | `{"id":"问题ID","body":{"matterIds":["事项ID"]}}` |

## 照片、附件和分块传输

| 工具 | 权限 | 用途 | 参数示例 |
|---|---|---|---|
| `upload_photo` | 写入 | 上传压缩 JPEG 的 Base64 数据（最多 6 MiB），返回照片 id。phase: point/site/after/review/activity/before/process；随后在对应业务工具中关联。 | `{"phase":"point","base64":"替换为实际Base64"}` |
| `upload_photo_thumbnail` | 写入 | 为现有照片上传 JPEG 缩略图 Base64，服务端执行原有缩略图大小和尺寸校验。 | `{"id":"记录ID","base64":"替换为实际Base64"}` |
| `read_photo` | 只读 | 读取照片并返回可供视觉模型查看的 JPEG，默认缩略图。 | `{"id":"记录ID"}` |
| `delete_photo` | 写入 | 删除照片文件与关联，必须经用户明确确认。通常优先在对应记录编辑时替换 photoIds。 | `{"id":"记录ID","confirm":true}` |
| `list_point_attachments` | 只读 | 查询点位附件列表。 | `{"id":"点位ID"}` |
| `get_attachment` | 只读 | 获取附件名称、大小、类型及关联点位。 | `{"id":"附件ID"}` |
| `read_attachment` | 只读 | 下载附件，超过 6 MiB 返回 transferId，使用 read_file_chunk 继续。 | `{"id":"附件ID"}` |
| `upload_attachment` | 写入 | 上传点位附件 Base64（最多 6 MiB）；文件格式由原业务接口校验。 | `{"pointId":"点位ID","name":"验收.txt","base64":"b2s="}` |
| `update_attachment` | 写入 | 编辑附件名称和备注，不替换文件内容。 | `{"id":"附件ID","body":{"name":"文件.txt","notes":"修订"}}` |
| `delete_attachment` | 写入 | 删除附件及原文件，需要明确确认。 | `{"id":"附件ID","confirm":true}` |
| `read_file_chunk` | 只读 | 读取大文件。将下载结果的 transferId 放入 query，offset 从 0 开始，length 最多 1048576。按 nextOffset 继续至 done=true，每块单独解码。 | `{"query":{"transferId":"传输编号","offset":0,"length":1048576}}` |
| `upload_file_chunk` | 写入 | 顺序上传附件或照片。每块提交 offset、size（总字节数）和 base64（原始块最多 1 MiB）。首块指定 pointId、name 或照片 phase，可带 sha256。后续仅补传 transferId。最后一块自动保存。 | `{"body":{"offset":0,"size":6553600,"base64":"替换为实际Base64","name":"大附件.txt","pointId":"点位ID"}}` |

## Word 单据和台账

| 工具 | 权限 | 用途 | 参数示例 |
|---|---|---|---|
| `export_inspection_record` | 只读 | 生成排查记录单 Word 文件（超过 6 MiB 返回分块凭据）。 | `{"id":"记录ID"}` |
| `export_inspection_notice` | 只读 | 生成整改通知单 Word 文件。 | `{"id":"排查ID"}` |
| `export_rectification_record` | 只读 | 生成全部问题已闭环的整改记录单 Word 文件。 | `{"id":"排查ID"}` |
| `export_activity_record` | 只读 | 生成活动或整治记录单 Word 文件。 | `{"id":"活动ID"}` |
| `export_inspection_ledger` | 只读 | 按日期、社区、点位和筛选条件生成排查台账。 | `{"from":"2026-12-15","to":"2026-12-15"}` |
| `export_rectification_ledger` | 只读 | 按日期、社区、点位和筛选条件生成整改台账，可含照片。 | `{"from":"2026-12-15","to":"2026-12-15"}` |
| `export_activity_ledger` | 只读 | 按日期、社区、活动类型和筛选条件生成活动台账，可含照片。 | `{"from":"2026-12-15","to":"2026-12-15"}` |
| `export_remediation_ledger` | 只读 | 按日期、社区、整治类型和点位生成整治台账，可含照片。 | `{"from":"2026-12-15","to":"2026-12-15"}` |

## 字典维护

| 工具 | 权限 | 用途 | 参数示例 |
|---|---|---|---|
| `list_communities` | 只读 | 查询全部社区。 | `{}` |
| `create_community` | 写入 | 新增社区字典项。 | `{"body":{"name":"工具验收community","title":"验收社区"}}` |
| `update_community` | 写入 | 编辑社区名称与抬头。 | `{"id":"记录ID","body":{"name":"工具验收community二","title":"验收社区"}}` |
| `delete_community` | 写入 | 删除未引用的社区。 | `{"id":"记录ID","confirm":true}` |
| `list_point_types` | 只读 | 查询点位类型。 | `{}` |
| `create_point_type` | 写入 | 新增点位类型。 | `{"body":{"name":"工具验收point_type"}}` |
| `update_point_type` | 写入 | 编辑点位类型。 | `{"id":"记录ID","body":{"name":"工具验收point_type二"}}` |
| `delete_point_type` | 写入 | 删除未引用的点位类型。 | `{"id":"记录ID","confirm":true}` |
| `list_issue_types` | 只读 | 查询问题类型。 | `{}` |
| `create_issue_type` | 写入 | 新增问题类型。 | `{"body":{"name":"工具验收issue_type"}}` |
| `update_issue_type` | 写入 | 编辑问题类型。 | `{"id":"记录ID","body":{"name":"工具验收issue_type二"}}` |
| `delete_issue_type` | 写入 | 删除未引用的问题类型。 | `{"id":"记录ID","confirm":true}` |
| `list_activity_types` | 只读 | 查询活动类型，包含 template 区分普通活动和整治。 | `{}` |
| `create_activity_type` | 写入 | 新增普通活动类型。 | `{"body":{"name":"工具验收activity_type"}}` |
| `update_activity_type` | 写入 | 编辑活动类型。 | `{"id":"记录ID","body":{"name":"工具验收activity_type二"}}` |
| `delete_activity_type` | 写入 | 删除未引用的活动类型。 | `{"id":"记录ID","confirm":true}` |
| `list_remediation_types` | 只读 | 查询整治类型。 | `{}` |
| `create_remediation_type` | 写入 | 新增整治类型。 | `{"body":{"name":"工具验收remediation_type"}}` |
| `update_remediation_type` | 写入 | 编辑整治类型。 | `{"id":"记录ID","body":{"name":"工具验收remediation_type二"}}` |
| `delete_remediation_type` | 写入 | 删除未引用的整治类型。 | `{"id":"记录ID","confirm":true}` |
