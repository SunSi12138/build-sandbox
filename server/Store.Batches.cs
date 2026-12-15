using Microsoft.Data.Sqlite;

namespace StreetEcoTool;

public sealed partial class Store
{
    public InspectionDetailDto RecordInspectionFeedback(string inspectionId, InspectionFeedbackRequest request)
    {
        lock (_gate)
        {
            PrepareWrite();
            _ = GetInspection(inspectionId);
            var items = request.Items ?? [];
            ValidateBatchIds(items.Select(item => item?.IssueId).ToArray());
            var validated = items.Select(item =>
            {
                var issue = GetIssue(item.IssueId);
                if (issue.InspectionId != inspectionId) throw new ApiException(400, "所选问题不属于本次排查。");
                if (issue.Status != "pending") throw new ApiException(409, "所选问题当前不是待整改状态，请刷新后重试。");
                return (Issue: issue, Date: ActionDate(request.Date, issue.InspectionDate, "反馈日期"),
                    Notes: Text(item.Notes, "整改情况", 8000, true), item.PhotoIds, item.PhotoPairs);
            }).ToArray();
            using (var transaction = _db.BeginTransaction())
            {
                foreach (var item in validated)
                {
                    ApplyResolution(transaction, item.Issue.Id, "feedback", item.Date, item.Notes, item.PhotoIds, item.PhotoPairs);
                }
                transaction.Commit();
            }
            return GetInspectionDetail(inspectionId);
        }
    }

    public InspectionDetailDto ReviewInspection(string inspectionId, InspectionReviewRequest request)
    {
        lock (_gate)
        {
            PrepareWrite();
            _ = GetInspection(inspectionId);
            var items = request.Items ?? [];
            ValidateBatchIds(items.Select(item => item?.IssueId).ToArray());
            var validated = items.Select(item =>
            {
                var issue = GetIssue(item.IssueId);
                if (issue.InspectionId != inspectionId) throw new ApiException(400, "所选问题不属于本次排查。");
                if (issue.Status != "feedback") throw new ApiException(409, "所选问题尚未反馈，请刷新后重试。");
                return (Issue: issue, Date: ActionDate(request.Date, issue.FeedbackDate ?? issue.InspectionDate, "复查日期"),
                    Notes: Text(item.Conclusion, "复查结论", 8000, true), item.PhotoIds, item.PhotoPairs);
            }).ToArray();
            using (var transaction = _db.BeginTransaction())
            {
                foreach (var item in validated)
                {
                    ApplyResolution(transaction, item.Issue.Id, "review", item.Date, item.Notes, item.PhotoIds, item.PhotoPairs);
                }
                transaction.Commit();
            }
            return GetInspectionDetail(inspectionId);
        }
    }

    private void ApplyResolution(SqliteTransaction tx, string issueId, string kind, string date, string notes,
        string[]? photoIds, PhotoPair[]? pairs)
    {
        var actionId = NewId();
        AddAction(tx, actionId, issueId, kind, date, notes);
        using var update = Command(kind == "feedback"
            ? "UPDATE issues SET status='feedback',feedback_date=$date,feedback_notes=$notes,review_date=NULL,review_conclusion='',closed_date=NULL WHERE id=$id;"
            : "UPDATE issues SET status='closed',review_date=$date,review_conclusion=$notes,closed_date=$date WHERE id=$id;",
            tx, ("$id", issueId), ("$date", date), ("$notes", notes));
        update.ExecuteNonQuery();
        AttachPhotos(photoIds, kind == "feedback" ? "after" : "review", null, issueId, tx, actionId);
        SetPhotoPairs(issueId, actionId, pairs, tx);
    }

    private static void ValidateBatchIds(string?[] ids)
    {
        if (ids.Length is < 1 or > 50) throw new ApiException(400, "请选择 1 至 50 项问题。");
        if (ids.Any(string.IsNullOrWhiteSpace) || ids.Distinct(StringComparer.Ordinal).Count() != ids.Length)
            throw new ApiException(400, "所选问题包含空项或重复项。");
    }

    private void AddAction(SqliteTransaction transaction, string id, string issueId, string kind, string date, string notes)
    {
        using var action = Command("INSERT INTO issue_actions(id,issue_id,kind,action_date,notes) VALUES($id,$issue,$kind,$date,$notes);", transaction,
            ("$id", id), ("$issue", issueId), ("$kind", kind), ("$date", date), ("$notes", notes));
        action.ExecuteNonQuery();
    }
}
