using System.Globalization;
using Microsoft.Data.Sqlite;

namespace StreetEcoTool;

public sealed partial class Store
{
    private const string InspectionSelect = """
        SELECT n.id,n.point_id,n.point_name,n.community_id,n.community_name,n.community_title,n.type_id,n.type_name,
        n.address,n.contact,n.phone,n.inspection_date,n.inspector,n.result,n.notes,n.notice_number,
        (SELECT COUNT(*) FROM issues x WHERE x.inspection_id=n.id),
        (SELECT COUNT(*) FROM issues x WHERE x.inspection_id=n.id AND x.status<>'closed'),
        CASE WHEN n.result='normal' THEN 'none'
             WHEN EXISTS(SELECT 1 FROM issues x WHERE x.inspection_id=n.id AND x.status='pending') THEN 'pending'
             WHEN EXISTS(SELECT 1 FROM issues x WHERE x.inspection_id=n.id AND x.status='feedback') THEN 'feedback' ELSE 'closed' END,
        (SELECT COUNT(*) FROM issues x WHERE x.inspection_id=n.id AND x.status='closed'),
        (SELECT COUNT(*) FROM issues x WHERE x.inspection_id=n.id AND x.status<>'closed' AND x.deadline<$today),
        (SELECT MIN(x.deadline) FROM issues x WHERE x.inspection_id=n.id AND x.status<>'closed'),
        pt.temporary,json_extract(n.shape,'$.coordinates[0][0]'),json_extract(n.shape,'$.coordinates[0][1]'),n.shape,n.source
        FROM inspections n JOIN points pt ON pt.id=n.point_id
        """;
    private const string InspectionWhere = """
        WHERE ($matter='' OR EXISTS(SELECT 1 FROM inspection_matters link WHERE link.inspection_id=n.id AND link.matter_id=$matter)) AND ($point='' OR n.point_id=$point) AND ($community='' OR n.community_id=$community)
        AND ($from='' OR n.inspection_date>=$from) AND ($to='' OR n.inspection_date<=$to)
        AND ($q='' OR n.point_name LIKE $like OR n.notice_number LIKE $like OR n.inspector LIKE $like)
        AND ($type='' OR n.type_id=$type) AND ($issueType='' OR EXISTS(SELECT 1 FROM issues x WHERE x.inspection_id=n.id AND x.issue_type_id=$issueType)) AND ($temporary=0 OR pt.temporary=1)
        AND (($overdue=0 AND $soon=0 AND $awaiting=0 AND $open=0) OR EXISTS(
            SELECT 1 FROM issues x WHERE x.inspection_id=n.id
            AND ($overdue=0 OR (x.status<>'closed' AND x.deadline<$today))
            AND ($soon=0 OR (x.status<>'closed' AND x.deadline>=$today AND x.deadline<=$through))
            AND ($awaiting=0 OR x.status='feedback') AND ($open=0 OR x.status<>'closed')
            AND ($issueType='' OR x.issue_type_id=$issueType)))
        AND ($rectify='' OR $rectify=CASE WHEN n.result='normal' THEN 'none'
             WHEN EXISTS(SELECT 1 FROM issues x WHERE x.inspection_id=n.id AND x.status='pending') THEN 'pending'
             WHEN EXISTS(SELECT 1 FROM issues x WHERE x.inspection_id=n.id AND x.status='feedback') THEN 'feedback' ELSE 'closed' END)
        """;

    private InspectionDto ReadInspection(SqliteDataReader row) => new(row.GetString(0), row.GetString(1), row.GetString(2), row.GetString(3),
        row.GetString(4), row.GetString(5), row.GetString(6), row.GetString(7), row.GetString(8), row.GetString(9), row.GetString(10),
        row.GetString(11), row.GetString(12), row.GetString(13), row.GetString(14), row.GetString(15), row.GetInt32(16), row.GetInt32(17), row.GetString(18), row.GetInt32(19), row.GetInt32(20), NullableString(row, 21),
        row.GetInt32(22) != 0, row.IsDBNull(23) ? null : row.GetDouble(23), row.IsDBNull(24) ? null : row.GetDouble(24), row.GetString(26), ReadShape(NullableString(row, 25))) { Tags = ReadTags("inspection", row.GetString(0)), Matters = ReadMatterLinks("inspection", row.GetString(0)) };

    private InspectionDto[] ReadInspectionList(string suffix, (string Name, object? Value)[] parameters, string? today = null)
    {
        using var command = Command(InspectionSelect + " " + suffix, null, [.. parameters, ("$today", today ?? Today)]);
        using var rows = command.ExecuteReader();
        var result = new List<InspectionDto>();
        while (rows.Read()) result.Add(ReadInspection(rows));
        return result.ToArray();
    }

    public InspectionDto GetInspection(string id)
    {
        lock (_gate)
        {
            var rows = ReadInspectionList("WHERE n.id=$id;", [("$id", id)]);
            return rows.Length == 0 ? throw new ApiException(404, "排查记录不存在。") : rows[0];
        }
    }

    public InspectionDetailDto GetInspectionDetail(string id)
    {
        lock (_gate)
        {
            var inspection = GetInspection(id);
            var issues = ReadIssueList("WHERE x.inspection_id=$id ORDER BY x.rowid;", Today, [("$id", id)]);
            return new(inspection, issues, ReadPhotos(inspectionId: id, includeIssuePhotos: true), issues.Select(issue => GetIssueDetail(issue.Id)).ToArray());
        }
    }

    private static (string Name, object? Value)[] InspectionParameters(InspectionQuery query)
    {
        var from = OptionalDate(query.From, "开始日期");
        var to = OptionalDate(query.To, "结束日期");
        CheckDateRange(from, to);
        var q = Text(query.Q, "搜索内容", 200);
        var rectify = query.Rectify is null or "all" ? "" : query.Rectify;
        if (rectify is not ("" or "none" or "pending" or "feedback" or "closed")) throw new ApiException(400, "整改状态筛选无效。");
        return [("$point", query.PointId ?? ""), ("$community", query.CommunityId ?? ""),
            ("$from", from ?? ""), ("$to", to ?? ""), ("$q", q), ("$like", "%" + q + "%"),
            ("$type", query.TypeId ?? ""), ("$issueType", query.IssueTypeId ?? ""), ("$temporary", query.Temporary ? 1 : 0), ("$overdue", query.Overdue ? 1 : 0),
            ("$soon", query.DueSoon ? 1 : 0), ("$awaiting", query.AwaitingReview ? 1 : 0), ("$open", query.OpenOnly ? 1 : 0), ("$rectify", rectify),
            ("$through", DateTime.Today.AddDays(3).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture)), ("$matter", query.MatterId ?? ""), .. TagParameters(query.TagIds)];
    }

    private int CountMatchingIssues((string Name, object? Value)[] parameters, string[]? tags = null)
    {
        using var command = Command("""
            SELECT COUNT(*) FROM inspections n JOIN points pt ON pt.id=n.point_id JOIN issues matched ON matched.inspection_id=n.id
            """ + " " + InspectionWhere + TagFilterSql("inspection", "n.id", tags) + " " + """
             AND ($overdue=0 OR (matched.status<>'closed' AND matched.deadline<$today))
             AND ($soon=0 OR (matched.status<>'closed' AND matched.deadline>=$today AND matched.deadline<=$through))
             AND ($awaiting=0 OR matched.status='feedback') AND ($open=0 OR matched.status<>'closed')
             AND ($issueType='' OR matched.issue_type_id=$issueType);
            """, null, [.. parameters, ("$today", Today)]);
        return Convert.ToInt32(command.ExecuteScalar());
    }

    public PageDto<InspectionDto> ListInspections(InspectionQuery query)
    {
        lock (_gate)
        {
            var parameters = InspectionParameters(query);
            var (page, pageSize) = Paging(query.Page, query.PageSize);
            int total;
            using (var count = Command("SELECT COUNT(*) FROM inspections n JOIN points pt ON pt.id=n.point_id " + InspectionWhere + TagFilterSql("inspection", "n.id", query.TagIds), null, [.. parameters, ("$today", Today)]))
                total = Convert.ToInt32(count.ExecuteScalar());
            if (query.Map) (page, pageSize) = (1, Math.Max(total, 1));
            var items = ReadInspectionList(InspectionWhere + TagFilterSql("inspection", "n.id", query.TagIds) + " ORDER BY n.inspection_date DESC,n.rowid DESC LIMIT $limit OFFSET $offset;",
                [.. parameters, ("$limit", pageSize), ("$offset", (page - 1) * pageSize)]);
            return new(items, total, page, pageSize, CountMatchingIssues(parameters, query.TagIds));
        }
    }

    public InspectionCountsDto GetInspectionCounts(InspectionQuery query)
    {
        lock (_gate)
        {
            var parameters = InspectionParameters(query with { Rectify = null });
            using var command = Command("""
                WITH matching AS (
                    SELECT n.result,
                        EXISTS(SELECT 1 FROM issues x WHERE x.inspection_id=n.id AND x.status='pending') AS pending,
                        EXISTS(SELECT 1 FROM issues x WHERE x.inspection_id=n.id AND x.status='feedback') AS feedback
                    FROM inspections n JOIN points pt ON pt.id=n.point_id
                """ + " " + InspectionWhere + TagFilterSql("inspection", "n.id", query.TagIds) + """
                )
                SELECT COUNT(*),COALESCE(SUM(result='normal'),0),
                    COALESCE(SUM(result<>'normal' AND pending),0),
                    COALESCE(SUM(result<>'normal' AND NOT pending AND feedback),0),
                    COALESCE(SUM(result<>'normal' AND NOT pending AND NOT feedback),0)
                FROM matching;
                """, null, [.. parameters, ("$today", Today)]);
            using var row = command.ExecuteReader(); row.Read();
            return new(row.GetInt32(0), row.GetInt32(1), row.GetInt32(2), row.GetInt32(3), row.GetInt32(4), CountMatchingIssues(parameters, query.TagIds));
        }
    }

    public InspectionDto[] GetLedgerInspections(string from, string to, string? communityId = null, string[]? pointIds = null, InspectionQuery? filters = null)
    {
        lock (_gate)
        {
            var parameters = InspectionParameters((filters ?? new()) with { CommunityId = communityId, From = from, To = to });
            return ReadInspectionList(InspectionWhere + TagFilterSql("inspection", "n.id", filters?.TagIds) + LedgerPointSql(pointIds?.Length ?? 0, "n.point_id") + " ORDER BY n.inspection_date,n.rowid;", [.. parameters, .. LedgerPointParameters(pointIds)]);
        }
    }

    public InspectionDetailDto CreateInspection(InspectionCreateRequest request)
    {
        lock (_gate)
        {
            PrepareWrite();
            if (string.IsNullOrWhiteSpace(request.PointId) == (request.NewPoint is null))
                throw new ApiException(400, "请选择已有点位或填写新临时点位，不能同时提交。");
            var date = DateText(request.Date, "排查日期", true);
            if (string.CompareOrdinal(date, Today) > 0) throw new ApiException(400, "排查日期不能晚于今天。");
            var inspector = Text(string.IsNullOrWhiteSpace(request.Inspector) ? GetSettings().DefaultInspector : request.Inspector, "排查人", 100, true);
            if (request.Result is not ("normal" or "issues")) throw new ApiException(400, "排查结果必须是 normal 或 issues。");
            var inputIssues = request.Issues ?? [];
            if (request.Result == "normal" && inputIssues.Length > 0) throw new ApiException(400, "正常排查不能同时包含问题。");
            if (request.Result == "issues" && inputIssues.Length == 0) throw new ApiException(400, "发现问题时，请至少登记一条问题。");
            if (inputIssues.Any(issue => issue is null)) throw new ApiException(400, "问题列表中不能包含空项。");
            if (inputIssues.Length > 50) throw new ApiException(400, "单次排查最多登记 50 条问题。");
            var notes = Text(request.Notes, "排查备注", 8000);
            var previous = request.PreviousActions ?? [];
            if (previous.Length != 0) ValidateBatchIds(previous.Select(a => a?.IssueId).ToArray());
            // Resolve all existing issues under the store lock, before the write transaction.
            foreach (var item in previous)
            {
                var issue = GetIssue(item.IssueId);
                if (issue.PointId != request.PointId) throw new ApiException(400, "历史问题不属于当前点位。");
                var expected = item.Kind switch
                {
                    "pending" or "feedback" => "pending", "review" or "return" => "feedback",
                    _ => throw new ApiException(400, "历史问题操作类型无效。")
                };
                if (issue.Status != expected) throw new ApiException(409, "历史问题状态已变化，请重新查询。");
                _ = ActionDate(date, issue.FeedbackDate ?? issue.InspectionDate, "办理日期");
                if (item.Kind is "pending" or "return" && (item.PhotoIds is not null || item.PhotoPairs is not null))
                    throw new ApiException(400, "仅反馈和复核可绑定照片。");
                if (item.Kind == "pending")
                {
                    var note = Text(item.Notes, "跟进说明", 8000);
                    var line = $"{issue.InspectionDate} 排查问题仍未处理：{issue.Description}" + (note.Length > 0 ? $"（{note}）" : "");
                    notes = Text(notes.Length == 0 ? line : notes + "\n" + line, "排查备注", 8000);
                }
            }
            var noticeNumber = Text(request.NoticeNumber, "通知单编号", 100);
            var inspectionId = NewId();
            if (request.Source is not ("routine" or "matter" or "other")) throw new ApiException(400, "排查来源无效。");
            var matterIds = RelationIds(request.MatterIds, "关联事项");
            if (request.Source == "matter" && matterIds.Length == 0) throw new ApiException(400, "事项核查需要选择关联事项。");
            using (var transaction = _db.BeginTransaction())
            {
                var point = ResolveRecordPoint(request.PointId, request.NewPoint, transaction);
                var community = RequireCommunity(point.CommunityId, transaction);
                var shape = request.Shape is null ? point.Shape : NormalizeShape(request.Shape);
                var validatedIssues = inputIssues.Select(issue => new IssueCreateRequest(Text(issue.Description, "问题描述", 8000, true),
                    Text(issue.Requirement, "整改要求", 8000), DateText(issue.Deadline, "整改期限"),
                    Text(string.IsNullOrWhiteSpace(issue.ResponsibleUnit) ? point.CommunityName : issue.ResponsibleUnit, "责任单位", 200, true), issue.PhotoIds, issue.IssueTypeId, issue.MatterIds)).ToArray();
                using (var insert = Command("""
                    INSERT INTO inspections(id,point_id,inspection_date,inspector,result,notes,notice_number,
                    point_name,community_id,community_name,community_title,type_id,type_name,address,contact,phone,shape)
                    VALUES($id,$point,$date,$inspector,$result,$notes,$number,$name,$community,$communityName,$title,$type,$typeName,$address,$contact,$phone,$shape);
                    """, transaction, ("$id", inspectionId), ("$point", point.Id), ("$date", date), ("$inspector", inspector),
                    ("$result", request.Result), ("$notes", notes), ("$number", noticeNumber), ("$name", point.Name),
                    ("$community", point.CommunityId), ("$communityName", point.CommunityName), ("$title", community.Title),
                    ("$type", point.TypeId), ("$typeName", point.TypeName), ("$address", point.Address), ("$contact", point.Contact), ("$phone", point.Phone), ("$shape", WriteShape(shape)))) insert.ExecuteNonQuery();
                ReplaceTags("inspection", inspectionId, request.TagIds, transaction);
                ReplaceMatterLinks("inspection", inspectionId, matterIds, transaction);
                using (var source = Command("UPDATE inspections SET source=$source WHERE id=$id;", transaction, ("$id", inspectionId), ("$source", matterIds.Length > 0 ? "matter" : request.Source))) source.ExecuteNonQuery();
                AttachPhotos(request.PhotoIds, "site", inspectionId, null, transaction);
                foreach (var issue in validatedIssues)
                {
                    var issueId = NewId();
                    var kind = RequireIssueType(issue.IssueTypeId, transaction);
                    using (var insertIssue = Command("INSERT INTO issues(id,inspection_id,issue_type_id,issue_type_name,description,requirement,deadline,responsible_unit,status) VALUES($id,$inspection,$type,$typeName,$description,$requirement,$deadline,$unit,'pending');",
                        transaction, ("$id", issueId), ("$inspection", inspectionId), ("$type", kind.Id), ("$typeName", kind.Name), ("$description", issue.Description), ("$requirement", issue.Requirement),
                        ("$deadline", issue.Deadline), ("$unit", issue.ResponsibleUnit))) insertIssue.ExecuteNonQuery();
                    ReplaceMatterLinks("issue", issueId, issue.MatterIds ?? (matterIds.Length == 1 ? matterIds : []), transaction);
                    AttachPhotos(issue.PhotoIds, "site", null, issueId, transaction);
                }
                foreach (var item in previous)
                {
                    if (item.Kind == "pending") continue;
                    var message = Text(item.Notes, "历史问题办理说明", 8000, true);
                    if (item.Kind == "return") ApplyReturn(transaction, item.IssueId, date, message);
                    else ApplyResolution(transaction, item.IssueId, item.Kind, date, message, item.PhotoIds, item.PhotoPairs);
                }
                transaction.Commit();
            }
            return GetInspectionDetail(inspectionId);
        }
    }
    public InspectionDetailDto UpdateInspection(string id, InspectionUpdateRequest request)
    {
        lock (_gate)
        {
            PrepareWrite();
            var existing = GetInspection(id);
            var source = request.Source ?? existing.Source;
            if (source is not ("routine" or "matter" or "other") || (source == "matter") != (existing.Matters.Length > 0)) throw new ApiException(400, "排查来源与关联事项不一致。");
            var date = DateText(request.Date, "排查日期");
            if (string.CompareOrdinal(date, Today) > 0) throw new ApiException(400, "排查日期不能晚于今天。");
            using (var earliest = Command("SELECT MIN(a.action_date) FROM issue_actions a JOIN issues x ON x.id=a.issue_id WHERE x.inspection_id=$id;", null, ("$id", id)))
                if (earliest.ExecuteScalar() is string minimum && string.CompareOrdinal(date, minimum) > 0)
                    throw new ApiException(400, "排查日期不能晚于已有办理日期。");
            var photos = ReadPhotos(inspectionId: id).Where(photo => photo.Phase == "site" && photo.IssueId is null).Select(photo => photo.Id).ToArray();
            var (removed, additions) = PhotoChanges(photos, request.PhotoIds);
            ExecuteWithPhotoDeletion(removed, transaction =>
            {
                using var update = Command("UPDATE inspections SET inspection_date=$date,inspector=$inspector,notice_number=$number,notes=$notes,source=$source WHERE id=$id;", transaction,
                    ("$id", id), ("$source", source), ("$date", date), ("$inspector", Text(request.Inspector, "排查人", 100, true)),
                    ("$number", Text(request.NoticeNumber, "通知单编号", 100)), ("$notes", Text(request.Notes, "备注", 8000)));
                update.ExecuteNonQuery();
                AttachPhotos(additions, "site", id, null, transaction);
            });
            return GetInspectionDetail(id);
        }
    }

    public void DeleteInspection(string id)
    {
        lock (_gate)
        {
            PrepareWrite();
            var inspection = GetInspection(id);
            var photos = ReadPhotos(inspectionId: id, includeIssuePhotos: true).Select(photo => photo.Id).ToList();
            ExecuteWithPhotoDeletion(photos.ToArray(), transaction =>
            {
                using var delete = Command("""
                    DELETE FROM issue_actions WHERE issue_id IN (SELECT id FROM issues WHERE inspection_id=$id);
                    DELETE FROM issues WHERE inspection_id=$id;
                    DELETE FROM inspections WHERE id=$id;
                    """, transaction, ("$id", id));
                delete.ExecuteNonQuery();
            });
        }
    }

}
