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
}
