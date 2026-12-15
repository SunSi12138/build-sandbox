using System.Globalization;
using Microsoft.Data.Sqlite;

namespace StreetEcoTool;

public sealed partial class Store
{
    private const string IssueSelect = """
        SELECT x.id,x.inspection_id,n.point_id,n.point_name,n.community_id,n.community_name,n.inspection_date,
        x.description,x.requirement,x.deadline,x.responsible_unit,x.status,x.feedback_date,x.feedback_notes,
        x.review_date,x.review_conclusion,x.closed_date,CASE WHEN x.status<>'closed' AND x.deadline<$today THEN 1 ELSE 0 END,x.issue_type_id,x.issue_type_name
        FROM issues x JOIN inspections n ON n.id=x.inspection_id
        """;
    private const string IssueWhere = """
        WHERE ($status='' OR x.status=$status) AND ($community='' OR n.community_id=$community)
        AND ($point='' OR n.point_id=$point) AND ($inspection='' OR x.inspection_id=$inspection) AND ($type='' OR x.issue_type_id=$type)
        AND ($overdue=0 OR (x.status<>'closed' AND x.deadline<$today))
        AND ($soon=0 OR (x.status<>'closed' AND x.deadline>=$today AND x.deadline<=$through))
        AND ($from='' OR n.inspection_date>=$from) AND ($to='' OR n.inspection_date<=$to)
        AND ($q='' OR n.point_name LIKE $like OR x.description LIKE $like OR x.responsible_unit LIKE $like)
        """;

    private IssueDto ReadIssue(SqliteDataReader row) => new(row.GetString(0), row.GetString(1), row.GetString(2), row.GetString(3),
        row.GetString(4), row.GetString(5), row.GetString(6), row.GetString(7), row.GetString(8), row.GetString(9), row.GetString(10), row.GetString(11),
        NullableString(row, 12), row.GetString(13), NullableString(row, 14), row.GetString(15), NullableString(row, 16), row.GetInt32(17) != 0, row.GetString(18), row.GetString(19)) { Matters = ReadMatterLinks("issue", row.GetString(0)) };

    private IssueDto[] ReadIssueList(string suffix, string today, (string Name, object? Value)[] parameters)
    {
        using var command = Command(IssueSelect + " " + suffix, null, [.. parameters, ("$today", today)]);
        using var rows = command.ExecuteReader();
        var result = new List<IssueDto>();
        while (rows.Read()) result.Add(ReadIssue(rows));
        return result.ToArray();
    }

    public IssueDto GetIssue(string id)
    {
        lock (_gate)
        {
            var rows = ReadIssueList("WHERE x.id=$id;", Today, [("$id", id)]);
            return rows.Length == 0 ? throw new ApiException(404, "问题不存在。") : rows[0];
        }
    }

    public IssueDetailDto GetIssueDetail(string id)
    {
        lock (_gate)
        {
            var issue = GetIssue(id);
            var inspection = GetInspection(issue.InspectionId);
            var actionRows = new List<(string Id, string Kind, string Date, string Notes)>();
            using (var command = Command("SELECT id,kind,action_date,notes FROM issue_actions WHERE issue_id=$id ORDER BY rowid;", null, ("$id", id)))
            using (var rows = command.ExecuteReader())
                while (rows.Read()) actionRows.Add((rows.GetString(0), rows.GetString(1), rows.GetString(2), rows.GetString(3)));
            var actions = actionRows.Select(action => new IssueActionDto(action.Id, action.Kind, action.Date, action.Notes, ReadPhotos(actionId: action.Id))).ToArray();
            return new(issue, inspection, ReadPhotos(issueId: id), actions);
        }
    }

    public PageDto<IssueDto> ListIssues(IssueQuery query)
    {
        lock (_gate)
        {
            var status = query.Status == "all" ? "" : query.Status ?? "";
            if (status is not ("" or "pending" or "feedback" or "closed")) throw new ApiException(400, "问题状态无效。");
            var from = OptionalDate(query.From, "开始日期");
            var to = OptionalDate(query.To, "结束日期");
            CheckDateRange(from, to);
            var q = Text(query.Q, "搜索内容", 200);
            var (page, pageSize) = Paging(query.Page, query.PageSize);
            var today = Today;
            var through = DateOnly.ParseExact(today, "yyyy-MM-dd", CultureInfo.InvariantCulture).AddDays(3).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
            (string Name, object? Value)[] parameters = [("$status", status), ("$community", query.CommunityId ?? ""), ("$point", query.PointId ?? ""),
                ("$inspection", query.InspectionId ?? ""), ("$type", query.TypeId ?? ""), ("$overdue", query.Overdue ? 1 : 0), ("$soon", query.DueSoon ? 1 : 0), ("$through", through),
                ("$from", from ?? ""), ("$to", to ?? ""), ("$q", q), ("$like", "%" + q + "%")];
            int total;
            using (var count = Command("SELECT COUNT(*) FROM issues x JOIN inspections n ON n.id=x.inspection_id " + IssueWhere, null, [.. parameters, ("$today", today)])) total = Convert.ToInt32(count.ExecuteScalar());
            var items = ReadIssueList(IssueWhere + " ORDER BY CASE x.status WHEN 'pending' THEN 0 WHEN 'feedback' THEN 1 ELSE 2 END,x.deadline,x.rowid DESC LIMIT $limit OFFSET $offset;", today,
                [.. parameters, ("$limit", pageSize), ("$offset", (page - 1) * pageSize)]);
            return new(items, total, page, pageSize);
        }
    }

    public IssueDto[] GetLedgerIssues(string from, string to, string? communityId = null, string[]? pointIds = null, InspectionQuery? filters = null)
    {
        lock (_gate)
        {
            from = DateText(from, "开始日期");
            to = DateText(to, "结束日期");
            CheckDateRange(from, to);
            var parameters = InspectionParameters((filters ?? new()) with { CommunityId = communityId, From = from, To = to });
            return ReadIssueList("JOIN points pt ON pt.id=n.point_id " + InspectionWhere + TagFilterSql("inspection", "n.id", filters?.TagIds) + """
                 AND ($issueType='' OR x.issue_type_id=$issueType)
                 AND ($overdue=0 OR (x.status<>'closed' AND x.deadline<$today))
                 AND ($soon=0 OR (x.status<>'closed' AND x.deadline>=$today AND x.deadline<=$through))
                 AND ($awaiting=0 OR x.status='feedback') AND ($open=0 OR x.status<>'closed')
                """ + LedgerPointSql(pointIds?.Length ?? 0, "n.point_id") + " ORDER BY n.inspection_date,n.rowid,x.rowid;",
                Today, [.. parameters, .. LedgerPointParameters(pointIds)]);
        }
    }

    public IssueDetailDto UpdateIssue(string id, IssueUpdateRequest request)
    {
        lock (_gate)
        {
            PrepareWrite();
            _ = GetIssue(id);
            var photos = ReadPhotos(issueId: id).Where(photo => photo.Phase == "site" && photo.ActionId is null).Select(photo => photo.Id).ToArray();
            var (removed, additions) = PhotoChanges(photos, request.PhotoIds);
            ExecuteWithPhotoDeletion(removed, tx =>
            {
                var kind = RequireIssueType(request.IssueTypeId, tx);
                using var command = Command("UPDATE issues SET description=$description,requirement=$requirement,deadline=$deadline,responsible_unit=$unit,issue_type_id=$type,issue_type_name=$typeName WHERE id=$id;", tx,
                    ("$id", id), ("$type", kind.Id), ("$typeName", kind.Name), ("$description", Text(request.Description, "问题描述", 8000, true)), ("$requirement", Text(request.Requirement, "整改要求", 8000)),
                    ("$deadline", DateText(request.Deadline, "整改期限")), ("$unit", Text(request.ResponsibleUnit, "责任单位", 200, true)));
                command.ExecuteNonQuery();
                ReplaceMatterLinks("issue", id, request.MatterIds, tx);
                AttachPhotos(additions, "site", null, id, tx);
            });
            return GetIssueDetail(id);
        }
    }

    private static string ActionDate(string? input, string minimum, string label)
    {
        var date = DateText(input, label, true);
        if (string.CompareOrdinal(date, Today) > 0) throw new ApiException(400, $"{label}不能晚于今天。");
        if (string.CompareOrdinal(date, minimum) < 0) throw new ApiException(400, $"{label}不能早于 {minimum}。");
        return date;
    }

    public IssueDetailDto RecordFeedback(string id, FeedbackRequest request)
    {
        lock (_gate)
        {
            var issue = GetIssue(id);
            RecordInspectionFeedback(issue.InspectionId, new(request.Date, [new(id, request.Notes, request.PhotoIds, request.PhotoPairs)]));
            return GetIssueDetail(id);
        }
    }

    public IssueDetailDto ReviewAndClose(string id, ReviewRequest request)
    {
        lock (_gate)
        {
            var issue = GetIssue(id);
            ReviewInspection(issue.InspectionId, new(request.Date, [new(id, request.Conclusion, request.PhotoIds, request.PhotoPairs)]));
            return GetIssueDetail(id);
        }
    }

    public IssueDetailDto UpdateIssueAction(string issueId, string actionId, IssueActionUpdateRequest request)
    {
        lock (_gate)
        {
            PrepareWrite();
            var issue = GetIssue(issueId);
            string kind;
            using (var command = Command("SELECT kind FROM issue_actions WHERE id=$id AND issue_id=$issue;", null,
                ("$id", actionId), ("$issue", issueId)))
                kind = command.ExecuteScalar() as string ?? throw new ApiException(404, "办理记录不存在。");
            if (kind is not ("feedback" or "review"))
                throw new ApiException(409, "退回记录不可修改。");

            var dateLabel = kind == "feedback" ? "反馈日期" : "复查日期";
            var date = ActionDate(request.Date, issue.InspectionDate, dateLabel);
            var notes = Text(request.Notes, kind == "feedback" ? "整改情况" : "复查结论", 8000, true);

            // An earlier or later action (including a return to pending) must
            // not be crossed when editing this date; the history stays ordered.
            using (var previous = Command("""
                SELECT action_date FROM issue_actions WHERE issue_id=$issue AND rowid<
                (SELECT rowid FROM issue_actions WHERE id=$id) ORDER BY rowid DESC LIMIT 1;
                """, null, ("$issue", issueId), ("$id", actionId)))
                if (previous.ExecuteScalar() is string minimum && string.CompareOrdinal(date, minimum) < 0)
                    throw new ApiException(400, $"{dateLabel}不能早于上一条办理记录日期 {minimum}。");
            using (var next = Command("""
                SELECT action_date FROM issue_actions WHERE issue_id=$issue AND rowid>
                (SELECT rowid FROM issue_actions WHERE id=$id) ORDER BY rowid LIMIT 1;
                """, null, ("$issue", issueId), ("$id", actionId)))
                if (next.ExecuteScalar() is string maximum && string.CompareOrdinal(date, maximum) > 0)
                    throw new ApiException(400, $"{dateLabel}不能晚于下一条办理记录日期 {maximum}。");

            // Null photoIds means "do not touch photos" for API compatibility.
            // An explicit list means replace: retained photos keep their IDs,
            // newly uploaded photos are attached, and removed files are deleted
            // with the same database transaction/rollback safety as elsewhere.
            var existing = ReadPhotos(actionId: actionId).Select(photo => photo.Id).ToArray();
            var requested = request.PhotoIds ?? existing;
            if (requested.Length > 100 || requested.Any(string.IsNullOrWhiteSpace) ||
                requested.Distinct(StringComparer.Ordinal).Count() != requested.Length)
                throw new ApiException(400, "照片列表无效或超过 100 张。");
            var keep = new HashSet<string>(existing, StringComparer.Ordinal);
            var wanted = new HashSet<string>(requested, StringComparer.Ordinal);
            var removed = existing.Where(id => !wanted.Contains(id)).ToArray();
            var additions = requested.Where(id => !keep.Contains(id)).ToArray();

            string? activeActionId;
            using (var last = Command("""
                SELECT id FROM issue_actions WHERE issue_id=$issue AND kind=$kind
                AND rowid>COALESCE((SELECT MAX(rowid) FROM issue_actions
                    WHERE issue_id=$issue AND kind='return'),0)
                ORDER BY rowid DESC LIMIT 1;
                """, null, ("$issue", issueId), ("$kind", kind)))
                activeActionId = last.ExecuteScalar() as string;
            var currentRound = activeActionId == actionId &&
                (kind == "feedback" ? issue.Status is "feedback" or "closed" : issue.Status == "closed");

            ExecuteWithPhotoDeletion(removed, transaction =>
            {
                using (var update = Command("UPDATE issue_actions SET action_date=$date,notes=$notes WHERE id=$id;", transaction,
                    ("$date", date), ("$notes", notes), ("$id", actionId)))
                    update.ExecuteNonQuery();
                if (currentRound)
                {
                    var sql = kind == "feedback"
                        ? "UPDATE issues SET feedback_date=$date,feedback_notes=$notes WHERE id=$issue;"
                        : "UPDATE issues SET review_date=$date,review_conclusion=$notes,closed_date=$date WHERE id=$issue;";
                    using var summary = Command(sql, transaction, ("$date", date), ("$notes", notes), ("$issue", issueId));
                    summary.ExecuteNonQuery();
                }
                AttachPhotos(additions, kind == "feedback" ? "after" : "review", null, issueId, transaction, actionId);
                SetPhotoPairs(issueId, actionId, request.PhotoPairs, transaction);
            });
            return GetIssueDetail(issueId);
        }
    }

    public IssueDetailDto ReturnIssue(string id, ReturnIssueRequest request)
    {
        lock (_gate)
        {
            PrepareWrite();
            var issue = GetIssue(id);
            if (issue.Status == "pending") throw new ApiException(409, "该问题已经是待整改状态。");
            var reason = Text(request.Reason, "退回原因", 8000);
            if (reason.Length == 0) reason = "退回继续整改。";
            using (var transaction = _db.BeginTransaction())
            {
                using (var action = Command("INSERT INTO issue_actions(id,issue_id,kind,action_date,notes) VALUES($id,$issue,'return',$date,$notes);", transaction,
                    ("$id", NewId()), ("$issue", id), ("$date", Today), ("$notes", reason))) action.ExecuteNonQuery();
                // Historical actions and their photos remain; the current round starts clean.
                using (var update = Command("UPDATE issues SET status='pending',feedback_date=NULL,feedback_notes='',review_date=NULL,review_conclusion='',closed_date=NULL WHERE id=$id;", transaction, ("$id", id))) update.ExecuteNonQuery();
                transaction.Commit();
            }
            return GetIssueDetail(id);
        }
    }
}
