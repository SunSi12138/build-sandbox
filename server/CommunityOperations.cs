using System.Text.Json;
using System.Text.Json.Serialization;

namespace StreetEcoTool;

public sealed record GridTarget(string Id, int? Revision);
public sealed record GridMove(string CommunityId, GridTarget[] Items);

[JsonSourceGenerationOptions(PropertyNamingPolicy = JsonKnownNamingPolicy.CamelCase)]
[JsonSerializable(typeof(GridMove))]
internal partial class OperationsJsonContext : JsonSerializerContext;

public sealed partial class Store
{
    internal void MapCommunityOperations(WebApplication app)
    {
        RequestDelegate move = async c =>
        {
            MovePlaces(await Api.Read(c, OperationsJsonContext.Default.GridMove));
            c.Response.StatusCode = 204;
        };
        app.MapPost("/api/points/batch-grid", move);
    }

    public void MovePlaces(GridMove request)
    {
        if (request.Items is not { Length: >= 1 and <= 100 } ||
            request.Items.Any(x => x is null || string.IsNullOrWhiteSpace(x.Id)) ||
            request.Items.Select(x => x.Id).Distinct().Count() != request.Items.Length)
            throw new ApiException(400, "请选择 1 至 100 个不同场所。");
        lock (_gate)
        {
            PrepareWrite();
            using var tx = _db.BeginTransaction();
            var target = RequireCommunity(Text(request.CommunityId, "目标网格", 100, true), tx);
            foreach (var item in request.Items)
            {
                var before = GetPointInternal(item.Id, tx);
                RequireUnmergedPoint(item.Id, tx);
                CheckRevision(item.Revision, before.Revision);
                if (before.CommunityId == target.Id) continue;
                using var update = Command("UPDATE points SET community_id=$grid WHERE id=$id;", tx,
                    ("$grid", target.Id), ("$id", item.Id));
                RequireChanged(update.ExecuteNonQuery(), "场所");
                var after = before with { CommunityId = target.Id, CommunityName = target.Name };
                AddCommunityHistory("point", item.Id,
                    JsonSerializer.Serialize(before, AppJsonContext.Default.PointDto),
                    JsonSerializer.Serialize(after, AppJsonContext.Default.PointDto), "批量调整网格", tx);
            }
            tx.Commit();
        }
    }
}
