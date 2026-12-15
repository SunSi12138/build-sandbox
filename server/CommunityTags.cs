using System.Text.Json.Serialization;
using Microsoft.Data.Sqlite;

namespace StreetEcoTool;

public sealed record CommunityTag(string Id, string Name);
public sealed record TagName(string Name);
public sealed record TagChange(string[] TagIds, int? Revision);
public sealed record TagSelection(CommunityTag[] Tags, int Revision);
public sealed record TaggedRecord(string Kind, string Id, string Name, string ParentId);

[JsonSourceGenerationOptions(PropertyNamingPolicy = JsonKnownNamingPolicy.CamelCase)]
[JsonSerializable(typeof(TagName))]
[JsonSerializable(typeof(CommunityTag))]
[JsonSerializable(typeof(CommunityTag[]))]
[JsonSerializable(typeof(TagChange))]
[JsonSerializable(typeof(TagSelection))]
[JsonSerializable(typeof(TaggedRecord[]))]
internal partial class TagJsonContext : JsonSerializerContext;

public sealed partial class Store
{
    private static HashSet<string> TagCleanupTriggers()
    {
        static string Cleanup(string kind, string table) =>
            $"CREATE TRIGGER clear_{kind}_tags AFTER DELETE ON {table} BEGIN DELETE FROM record_tag_sets WHERE kind='{kind}' AND record_id=OLD.id; END";
        return [Cleanup("point","points"), Cleanup("inspection","inspections"), Cleanup("campaign","campaigns"),
            Cleanup("issue","issues"), Cleanup("use","community_records")];
    }

    internal void MapTags(WebApplication app)
    {
        var json = TagJsonContext.Default;
        static string Kind(HttpContext c) => (string)c.Request.RouteValues["kind"]!;
        RequestDelegate create = async c => await Api.Write(c, CreateTag((await Api.Read(c, json.TagName)).Name), json.CommunityTag, 201);
        RequestDelegate update = async c => await Api.Write(c, SaveTags(Kind(c), Api.Id(c), await Api.Read(c, json.TagChange)), json.TagSelection);
        app.MapPost("/api/tags", create);
        app.MapGet("/api/tags", c => Api.Write(c, ListTags(), json.CommunityTagArray));
        app.MapGet("/api/tags/{kind}/{id}", c => Api.Write(c, RecordTags(Kind(c), Api.Id(c)), json.TagSelection));
        app.MapPut("/api/tags/{kind}/{id}", update);
        app.MapGet("/api/tags/{id}/records", c => Api.Write(c, TaggedRecords(Api.Id(c)), json.TaggedRecordArray));
    }

    public CommunityTag CreateTag(string name)
    {
        name = Text(name, "标签名称", 60, true);
        lock (_gate)
        {
            PrepareWrite();
            using var insert = Command("INSERT INTO community_tags(id,name) VALUES($id,$name) ON CONFLICT(name) DO NOTHING;",
                null, ("$id", NewId()), ("$name", name));
            insert.ExecuteNonQuery();
            using var lookup = Command("SELECT id,name FROM community_tags WHERE name=$name;", null, ("$name", name));
            using var row = lookup.ExecuteReader();
            row.Read();
            return new(row.GetString(0), row.GetString(1));
        }
    }

    private CommunityTag[] ListTags(string? kind = null, string? id = null)
    {
        lock (_gate)
        {
            using var query = kind is null
                ? Command("SELECT id,name FROM community_tags ORDER BY name;")
                : Command("SELECT t.id,t.name FROM community_tags t JOIN record_tags r ON t.id=r.tag_id WHERE r.kind=$kind AND r.record_id=$id ORDER BY t.name;",
                    null, ("$kind", kind), ("$id", id));
            using var row = query.ExecuteReader();
            var tags = new List<CommunityTag>();
            while (row.Read()) tags.Add(new(row.GetString(0), row.GetString(1)));
            return [.. tags];
        }
    }

    private int TagRevision(string kind, string id, SqliteTransaction? tx = null)
    {
        using var query = Command("""
            SELECT COALESCE(s.revision,0) FROM tagged_records t
            LEFT JOIN record_tag_sets s ON s.kind=t.kind AND s.record_id=t.id
            WHERE t.kind=$kind AND t.id=$id;
            """, tx, ("$kind", kind), ("$id", id));
        return Convert.ToInt32(query.ExecuteScalar() ?? throw new ApiException(404, "未找到对应记录。"));
    }

    public TagSelection RecordTags(string kind, string id)
    {
        lock (_gate) return new(ListTags(kind, id), TagRevision(kind, id));
    }

    public TagSelection SaveTags(string kind, string id, TagChange change)
    {
        if (change.TagIds is null || change.TagIds.Any(string.IsNullOrWhiteSpace))
            throw new ApiException(400, "请选择有效标签。");
        lock (_gate)
        {
            PrepareWrite();
            using var tx = _db.BeginTransaction();
            if (kind == "point") RequireUnmergedPoint(id, tx);
            CheckRevision(change.Revision, TagRevision(kind, id, tx));
            using (var replace = Command("""
                INSERT INTO record_tag_sets VALUES($kind,$id,1) ON CONFLICT(kind,record_id) DO UPDATE SET revision=revision+1;
                DELETE FROM record_tags WHERE kind=$kind AND record_id=$id;
                """, tx, ("$kind", kind), ("$id", id))) replace.ExecuteNonQuery();
            foreach (var tag in change.TagIds.Distinct())
            {
                using var insert = Command("INSERT INTO record_tags SELECT $kind,$id,id FROM community_tags WHERE id=$tag;",
                    tx, ("$kind", kind), ("$id", id), ("$tag", tag));
                if (insert.ExecuteNonQuery() != 1) throw new ApiException(400, "标签不存在，请重新选择。");
            }
            tx.Commit();
            return RecordTags(kind, id);
        }
    }

    public TaggedRecord[] TaggedRecords(string tag)
    {
        lock (_gate)
        {
            using var query = Command("""
                SELECT t.kind,t.id,t.name,t.parent_id FROM record_tags r
                JOIN tagged_records t ON t.kind=r.kind AND t.id=r.record_id
                WHERE r.tag_id=$tag ORDER BY t.kind,t.name,t.id;
                """, null, ("$tag", tag));
            using var row = query.ExecuteReader();
            var records = new List<TaggedRecord>();
            while (row.Read()) records.Add(new(row.GetString(0), row.GetString(1), row.GetString(2), row.GetString(3)));
            return [.. records];
        }
    }
}
