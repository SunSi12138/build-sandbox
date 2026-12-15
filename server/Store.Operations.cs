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
}
