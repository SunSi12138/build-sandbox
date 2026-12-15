using System.Security.Cryptography;
using ModelContextProtocol.Protocol;

namespace StreetEcoTool;

public sealed record DownloadInfo(string TransferId, string Name, string Mime, long Size, string Sha256, int ChunkSize, int IdleMinutes);
public sealed record ChunkQuery(string TransferId, long Offset, int Length = 262144);
public sealed record FileChunk(string TransferId, long NextOffset, bool Done, string Base64);
public sealed record UploadPart(long Offset, long Size, string Base64, string? TransferId = null,
    string? PointId = null, string? Name = null, string? Notes = null, string? Phase = null, string? Sha256 = null);
public sealed record UploadProgress(string TransferId, long NextOffset, bool Done,
    AttachmentDto? Attachment = null, PhotoUploadDto? Photo = null);

internal sealed partial class McpApi
{
    private const int ChunkLimit = 1024 * 1024;
    private const int IdleMinutes = 10;
    private readonly Dictionary<string, Transfer> _transfers = new();
    private sealed class Transfer(FileStream file, McpConfiguration policy, UploadPart? upload)
    {
        public FileStream File { get; } = file;
        public McpConfiguration Policy { get; } = policy;
        public UploadPart? Upload { get; } = upload;
        public DateTime Expires { get; set; } = DateTime.UtcNow.AddMinutes(IdleMinutes);
    }

    private void CleanupTransfers(bool all = false)
    {
        lock (_transfers)
        {
            var policy = _settings.Current;
            foreach (var (key, item) in _transfers.ToArray())
                if (all || item.Expires <= DateTime.UtcNow || !ReferenceEquals(item.Policy, policy))
                    DropTransfer(key);
        }
    }

    private void DropTransfer(string key)
    {
        if (_transfers.Remove(key, out var item)) item.File.Dispose();
    }

    private Transfer StartTransfer(string key, UploadPart? upload)
    {
        CleanupTransfers();
        if (_transfers.Count >= 12) throw new ApiException(429, "同时传输过多，请完成现有传输后再试。");
        var stream = new FileStream(Path.Combine(_store.TemporaryDir, Guid.NewGuid().ToString("N") + ".part"),
            FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None, 65536, FileOptions.DeleteOnClose);
        var item = new Transfer(stream, _settings.Current, upload);
        _transfers.Add(key, item);
        return item;
    }

    private Transfer GetTransfer(string key, bool uploading)
    {
        CleanupTransfers();
        if (string.IsNullOrWhiteSpace(key) || !_transfers.TryGetValue(key, out var item) || uploading != (item.Upload is not null))
            throw new ApiException(404, "传输不存在或已失效，请重新开始。");
        item.Expires = DateTime.UtcNow.AddMinutes(IdleMinutes);
        return item;
    }

    private static string Digest(Stream file)
    {
        file.Position = 0;
        return Convert.ToHexStringLower(SHA256.HashData(file));
    }

    // Always copy from an already opened business file. No paths are accepted over MCP.
    private CallToolResult Download(Stream source, string name, string uri, string mime)
    {
        if (source.Length <= MaxBinaryBytes) return FileResult(ReadBinary(source), name, uri, mime);
        lock (_transfers)
        {
            var key = Guid.NewGuid().ToString("N");
            var item = StartTransfer(key, null);
            try
            {
                source.CopyTo(item.File);
                return Result(new DownloadInfo(key, name, mime, item.File.Length, Digest(item.File), ChunkLimit, IdleMinutes), Json.DownloadInfo);
            }
            catch { DropTransfer(key); throw; }
        }
    }

    private FileChunk ReadChunk(ChunkQuery query)
    {
        lock (_transfers)
        {
            var file = GetTransfer(query.TransferId, false).File;
            if (query.Offset < 0 || query.Offset >= file.Length || query.Length is < 1 or > ChunkLimit)
                throw new ApiException(400, "offset 超出范围或 length 不在 1 至 1048576 之间。");
            file.Position = query.Offset;
            var bytes = new byte[(int)Math.Min(query.Length, file.Length - query.Offset)];
            file.ReadExactly(bytes);
            return new(query.TransferId, file.Position, file.Position == file.Length, Convert.ToBase64String(bytes));
        }
    }

    private UploadProgress UploadChunk(UploadPart part)
    {
        if (string.IsNullOrWhiteSpace(part.Base64) || part.Base64.Length > (ChunkLimit + 2) / 3 * 4)
            throw new ApiException(400, "请提供非空、最多 1 MiB 的分块。");
        var data = Convert.FromBase64String(part.Base64);
        if (data.Length is 0 or > ChunkLimit || part.Size < 1 || part.Offset < 0 || part.Offset > part.Size - data.Length)
            throw new ApiException(400, "分块长度或偏移无效。");
        lock (_transfers)
        {
            string key;
            Transfer item;
            if (part.TransferId is null)
            {
                if (part.Offset != 0) throw new ApiException(400, "首块偏移必须为 0。");
                if (part.Phase is null)
                {
                    if (string.IsNullOrWhiteSpace(part.PointId) || string.IsNullOrWhiteSpace(part.Name))
                        throw new ApiException(400, "附件首块需 pointId 和 name。");
                    _ = _store.GetPoint(part.PointId);
                }
                else if (part.PointId is not null || part.Name is not null || part.Notes is not null ||
                    part.Phase is not ("point" or "site" or "after" or "review" or "activity" or "before" or "process"))
                    throw new ApiException(400, "照片首块仅指定有效 phase，不可混入附件字段。");
                if (part.Size > (part.Phase is null ? AttachmentStorage.MaximumBytes : PhotoStorage.MaximumUploadBytes))
                    throw new ApiException(413, "附件最多 25 MiB，照片最多 10 MiB。");
                if (part.Sha256 is not null && (part.Sha256.Length != 64 || !part.Sha256.All(Uri.IsHexDigit)))
                    throw new ApiException(400, "sha256 必须为 64 位十六进制。");
                key = Guid.NewGuid().ToString("N");
                item = StartTransfer(key, part with { Base64 = "" });
            }
            else
            {
                key = part.TransferId;
                if (part.Phase is not null || part.Name is not null || part.PointId is not null || part.Notes is not null || part.Sha256 is not null)
                    throw new ApiException(400, "文件信息只能在首块提交。");
                item = GetTransfer(key, true);
            }
            var header = item.Upload!;
            var file = item.File;
            if (header.Size != part.Size || file.Length != part.Offset)
                throw new ApiException(409, $"大小不符或分块顺序错误，下个偏移为 {file.Length}。");
            try
            {
                file.Write(data);
                if (file.Length < part.Size) return new(key, file.Length, false);
                if (header.Sha256 is not null && !header.Sha256.Equals(Digest(file), StringComparison.OrdinalIgnoreCase))
                    throw new ApiException(400, "文件校验失败，请重新上传。");
                file.Position = 0;
                var bytes = new byte[(int)file.Length];
                file.ReadExactly(bytes);
                return header.Phase is null
                    ? new(key, part.Size, true, Attachment: _store.UploadAttachment(header.PointId!, header.Name!, bytes, header.Notes))
                    : new(key, part.Size, true, Photo: _store.UploadPhoto(bytes, header.Phase));
            }
            catch { DropTransfer(key); throw; }
            finally { if (part.Offset + data.Length == part.Size) DropTransfer(key); }
        }
    }
}
