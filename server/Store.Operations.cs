namespace StreetEcoTool;

public sealed partial class Store
{

    public BatchTagsResult UpdateTagsBatch(BatchTagsRequest request)
    {
        lock (_gate)
        {
            if (request.Kind is not ("point" or "inspection" or "activity" or "matter"))
                throw new ApiException(400, "请选择点位、排查、活动或事项。");
            var ids = RelationIds(request.Ids, "记录", 100);
            var tags = RelationIds(request.TagIds, "标签");
            if (ids.Length == 0 || request.TagIds is null || (tags.Length == 0 && request.Operation != "replace"))
                throw new ApiException(400, "请选择记录和标签，仅 replace 允许传空标签数组。");
            PrepareWrite();
            using var tx = _db.BeginTransaction();
            foreach (var id in ids)
            {
                RequireOwner(request.Kind, id, tx);
                var current = ReadTags(request.Kind, id, tx).Select(t => t.Id);
                var next = request.Operation switch
                {
                    "add" => current.Union(tags).ToArray(),
                    "remove" => current.Except(tags).ToArray(),
                    "replace" => tags,
                    _ => throw new ApiException(400, "标签操作必须是 add、remove 或 replace。")
                };
                ReplaceTags(request.Kind, id, next, tx);
            }
            tx.Commit();
            return new(ids.Length);
        }
    }

    public PointHistoryPage PointHistory(PointHistoryQuery query)
    {
        lock (_gate)
        {
            RequireOwner("point", query.PointId);
            var issues = ListIssues(new(PointId: query.PointId, From: query.From, To: query.To,
                Status: query.Status, Page: query.Page, PageSize: Math.Clamp(query.PageSize, 1, 30)));
            return new(issues.Items.Select(i => GetIssueDetail(i.Id)).ToArray(), issues.Total, issues.Page, issues.PageSize);
        }
    }

    public WorkReportDto WorkReport(WorkReportQuery query)
    {
        lock (_gate)
        {
            var from = DateText(query.From, "开始日期");
            var to = DateText(query.To, "结束日期");
            CheckDateRange(from, to);
            var community = Text(query.CommunityId, "社区", 100);
            var point = Text(query.PointId, "点位", 100);
            var scope = community.Length == 0 ? "全部社区" : RequireCommunity(community).Name;
            if (point.Length > 0) scope += " · " + GetPoint(point).Name;
            using var command = Command("""
                WITH visits AS (
                  SELECT id,point_id FROM inspections WHERE inspection_date BETWEEN $from AND $to
                    AND ($c='' OR community_id=$c) AND ($p='' OR point_id=$p)
                ), problems AS (
                  SELECT status,deadline FROM issues WHERE inspection_id IN (SELECT id FROM visits)
                ), events AS (
                  SELECT template FROM activities WHERE activity_date BETWEEN $from AND $to
                    AND ($c='' OR community_id=$c) AND ($p='' OR point_id=$p)
                ), requests AS (
                  SELECT m.status FROM matters m WHERE m.received_date BETWEEN $from AND $to
                    AND (($p='' AND $c='') OR EXISTS (
                      SELECT 1 FROM point_matters r JOIN points p ON r.point_id=p.id
                      WHERE r.matter_id=m.id AND ($p='' OR p.id=$p) AND ($c='' OR p.community_id=$c)))
                )
                SELECT (SELECT COUNT(*) FROM visits), (SELECT COUNT(DISTINCT point_id) FROM visits),
                  COUNT(*), COUNT(*) FILTER (WHERE status='pending'), COUNT(*) FILTER (WHERE status='feedback'),
                  COUNT(*) FILTER (WHERE status='closed'), COUNT(*) FILTER (WHERE status<>'closed' AND deadline<$today),
                  (SELECT COUNT(*) FROM events), (SELECT COUNT(*) FROM events WHERE template='remediation'),
                  (SELECT COUNT(*) FROM requests), (SELECT COUNT(*) FROM requests WHERE status='closed') FROM problems;
                """, null, ("$from", from), ("$to", to), ("$c", community), ("$p", point), ("$today", Today));
            using var rows = command.ExecuteReader();
            rows.Read();
            var summary = $"{from} 至 {to}，{scope}共排查 {rows.GetInt32(0)} 次，覆盖 {rows.GetInt32(1)} 个点位，发现 {rows.GetInt32(2)} 个问题。" +
                $"目前待整改 {rows.GetInt32(3)} 个，待复核 {rows.GetInt32(4)} 个，已闭环 {rows.GetInt32(5)} 个，未闭环中逾期 {rows.GetInt32(6)} 个。" +
                $"开展活动 {rows.GetInt32(7)} 次，其中整治 {rows.GetInt32(8)} 次。收到事项 {rows.GetInt32(9)} 件，目前已办结 {rows.GetInt32(10)} 件。";
            return new(from, to, scope, rows.GetInt32(0), rows.GetInt32(1), rows.GetInt32(2), rows.GetInt32(3),
                rows.GetInt32(4), rows.GetInt32(5), rows.GetInt32(6), rows.GetInt32(7), rows.GetInt32(8),
                rows.GetInt32(9), rows.GetInt32(10), summary);
        }
    }
}
