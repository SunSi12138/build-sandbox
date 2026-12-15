using System.Text.Json.Serialization;

namespace StreetEcoTool;

public sealed record PlaceFile(string Id, string Name, int Size, string UploadedAt);

[JsonSourceGenerationOptions(PropertyNamingPolicy = JsonKnownNamingPolicy.CamelCase)]
[JsonSerializable(typeof(PlaceFile[]))]
[JsonSerializable(typeof(PlaceFile))]
internal partial class PlaceFilesJsonContext : JsonSerializerContext;

public sealed partial class Store
{
    private const int PlaceFileLimit = 10 * 1024 * 1024;
    private const string PlaceFileSizeError = "单个附件不能超过 10 MB。";

    internal void MapPlaceAttachments(WebApplication app)
    {
        const string route = "/api/points/{id}/attachments";
        static string FileId(HttpContext c) => (string)c.Request.RouteValues["fileId"]!;
        RequestDelegate upload = async c =>
        {
            if (c.Request.ContentLength > PlaceFileLimit) throw new ApiException(413, PlaceFileSizeError);
            using var buffer = new MemoryStream();
            await CopyLimitedAsync(c.Request.Body, buffer, PlaceFileLimit, c.RequestAborted, PlaceFileSizeError);
            var saved = SavePlaceFile(Api.Id(c), c.Request.Query["name"].ToString(), buffer.ToArray());
            await Api.Write(c, saved, PlaceFilesJsonContext.Default.PlaceFile, 201);
        };
        RequestDelegate download = async c =>
        {
            var (name, content) = GetPlaceFile(Api.Id(c), FileId(c));
            c.Response.ContentType = "application/octet-stream";
            c.Response.Headers.ContentDisposition = "attachment; filename*=UTF-8''" + Uri.EscapeDataString(name);
            c.Response.Headers.CacheControl = "private, no-store";
            c.Response.ContentLength = content.Length;
            await c.Response.Body.WriteAsync(content, c.RequestAborted);
        };
        RequestDelegate delete = c =>
        {
            Api.RequireDeleteConfirmation(c);
            DeletePlaceFile(Api.Id(c), FileId(c));
            c.Response.StatusCode = 204;
            return Task.CompletedTask;
        };
        app.MapGet(route, c => Api.Write(c, ListPlaceFiles(Api.Id(c)), PlaceFilesJsonContext.Default.PlaceFileArray));
        app.MapPost(route, upload);
        app.MapGet(route + "/{fileId}", download);
        app.MapDelete(route + "/{fileId}", delete);
    }

    public PlaceFile[] ListPlaceFiles(string pointId)
    {
        lock (_gate)
        {
            _ = GetPointInternal(pointId);
            using var query = Command("SELECT id,name,length(content),uploaded_at FROM place_attachments WHERE point_id=$id ORDER BY uploaded_at DESC,rowid DESC;",
                null, ("$id", pointId));
            using var row = query.ExecuteReader();
            var files = new List<PlaceFile>();
            while (row.Read()) files.Add(new(row.GetString(0), row.GetString(1), row.GetInt32(2), row.GetString(3)));
            return [.. files];
        }
    }

    public PlaceFile SavePlaceFile(string pointId, string name, byte[] content)
    {
        name = Text(name, "文件名", 180, true);
        if (name.IndexOfAny(['/', '\\', ':']) >= 0 || name.Any(char.IsControl) ||
            Path.GetExtension(name).ToLowerInvariant() is not (".pdf" or ".docx" or ".xlsx" or ".txt" or ".jpg" or ".jpeg" or ".png"))
            throw new ApiException(400, "请上传 PDF、DOCX、XLSX、TXT、JPG 或 PNG 文件。");
        if (content.Length == 0) throw new ApiException(400, "不能上传空文件。");
        if (content.Length > PlaceFileLimit) throw new ApiException(413, PlaceFileSizeError);
        lock (_gate)
        {
            PrepareWrite();
            _ = GetPointInternal(pointId);
            RequireUnmergedPoint(pointId);
            var file = new PlaceFile(NewId(), name, content.Length, DateTime.Now.ToString("s"));
            using var add = Command("INSERT INTO place_attachments(id,point_id,name,uploaded_at,content) VALUES($id,$point,$name,$time,$content);",
                null, ("$id", file.Id), ("$point", pointId), ("$name", name), ("$time", file.UploadedAt), ("$content", content));
            add.ExecuteNonQuery();
            return file;
        }
    }

    public (string Name, byte[] Content) GetPlaceFile(string pointId, string fileId)
    {
        lock (_gate)
        {
            using var query = Command("SELECT name,content FROM place_attachments WHERE point_id=$point AND id=$id;",
                null, ("$point", pointId), ("$id", fileId));
            using var row = query.ExecuteReader();
            if (!row.Read()) throw new ApiException(404, "附件不存在或已移至其他场所。");
            return (row.GetString(0), (byte[])row[1]);
        }
    }

    public void DeletePlaceFile(string pointId, string fileId)
    {
        lock (_gate)
        {
            PrepareWrite();
            using var delete = Command("DELETE FROM place_attachments WHERE point_id=$point AND id=$id;",
                null, ("$point", pointId), ("$id", fileId));
            RequireChanged(delete.ExecuteNonQuery(), "场所附件");
        }
    }
}
