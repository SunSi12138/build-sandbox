using System.Globalization;
using Microsoft.Data.Sqlite;

namespace StreetEcoTool;

public sealed partial class Store : IDisposable
{
    private readonly object _gate = new();
    private readonly TimeProvider _timeProvider;
    private bool _dailySnapshotsEnabled;
    private SqliteConnection _db = null!;
    private bool _disposed;
    public const int SchemaVersion = 7;
    public const int DatabaseApplicationId = 1397048143;
    public string RootDir { get; }
    public string DataDir { get; }
    public string PhotosDir { get; }
    public string AttachmentsDir { get; }
    public string BackupDir { get; }
    public string TemporaryDir { get; }
    public string DatabasePath => Path.Combine(DataDir, "app.db");
    public static string Today => DateTime.Today.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
    public static string NewId() => Guid.NewGuid().ToString("N");

    public Store(string dataDir, TimeProvider? timeProvider = null)
    {
        _timeProvider = timeProvider ?? TimeProvider.System;
        DataDir = Path.GetFullPath(dataDir);
        RootDir = Directory.GetParent(DataDir)?.FullName ?? throw new IOException("数据目录缺少程序上级目录。");
        PhotosDir = Path.Combine(RootDir, "photos");
        AttachmentsDir = Path.Combine(RootDir, "attachments");
        BackupDir = Path.Combine(RootDir, "backup");
        TemporaryDir = Path.Combine(RootDir, "temp");
        RejectUnsupportedLayout(DataDir);
        RecoverInterruptedRestore(DataDir);
        if (!File.Exists(DatabasePath) && new[] { PhotosDir, AttachmentsDir }.Any(path => Directory.Exists(path) && Directory.EnumerateFileSystemEntries(path).Any()))
            throw new ApiException(409, "照片或附件目录已有内容但缺少数据库。已停止启动，请保留文件并检查完整备份。");
        Directory.CreateDirectory(DataDir);
        Directory.CreateDirectory(PhotosDir);
        Directory.CreateDirectory(AttachmentsDir);
        Directory.CreateDirectory(BackupDir);
        Directory.CreateDirectory(TemporaryDir);
        SQLitePCL.Batteries_V2.Init();
        try { ReopenConnection(); RecoverAttachmentFiles(); }
        catch { _db?.Dispose(); throw; }
    }

    // The caller holds _gate when replacing a live database (restore).
    internal void CloseConnection()
    {
        _db?.Dispose();
    }

    internal void ReopenConnection()
    {
        var initialize = IsEmptyOrValidateCurrentDatabase();
        _db = new SqliteConnection(new SqliteConnectionStringBuilder
        {
            DataSource = DatabasePath, Pooling = false, ForeignKeys = true, DefaultTimeout = 15
        }.ToString());
        _db.Open();
        using (var pragmas = Command("PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=15000;")) pragmas.ExecuteNonQuery();
        if (initialize) InitializeCurrentDatabase();
        _mapGeneration++;
    }

    private void InitializeCurrentDatabase()
    {
        using var transaction = _db.BeginTransaction();
        using (var create = Command("""
            CREATE TABLE settings (
                id INTEGER PRIMARY KEY CHECK(id=1), street_name TEXT NOT NULL, issuing_unit TEXT NOT NULL,
                default_inspector TEXT NOT NULL, notice_template TEXT NOT NULL, jpeg_quality INTEGER NOT NULL CHECK(jpeg_quality BETWEEN 1 AND 100)
            );
            CREATE TABLE map_providers (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, folder TEXT NOT NULL,
                scheme TEXT NOT NULL CHECK(scheme IN ('xyz','tms')), url_template TEXT NOT NULL DEFAULT '',
                api_key TEXT NOT NULL DEFAULT '', map_key TEXT NOT NULL DEFAULT '', subdomains TEXT NOT NULL,
                force_refresh INTEGER NOT NULL DEFAULT 0 CHECK(force_refresh IN (0,1)),
                enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)), sort_order INTEGER NOT NULL CHECK(sort_order>=0)
            );
            CREATE TABLE communities (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, title TEXT NOT NULL);
            CREATE TABLE point_types (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE);
            CREATE TABLE points (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE RESTRICT,
                type_id TEXT NOT NULL REFERENCES point_types(id) ON DELETE RESTRICT, address TEXT NOT NULL,
                contact TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '',
                frequency TEXT NOT NULL CHECK(frequency IN ('weekly','monthly','quarterly','irregular')),
                notes TEXT NOT NULL DEFAULT '', disabled INTEGER NOT NULL DEFAULT 0 CHECK(disabled IN (0,1)),
                longitude REAL CHECK(longitude IS NULL OR longitude BETWEEN -180 AND 180),
                latitude REAL CHECK(latitude IS NULL OR latitude BETWEEN -90 AND 90),
                temporary INTEGER NOT NULL DEFAULT 0 CHECK(temporary IN (0,1)), shape TEXT
            );
            CREATE TABLE inspections (
                id TEXT PRIMARY KEY, point_id TEXT NOT NULL REFERENCES points(id) ON DELETE RESTRICT,
                inspection_date TEXT NOT NULL, inspector TEXT NOT NULL, result TEXT NOT NULL CHECK(result IN ('normal','issues')),
                notes TEXT NOT NULL DEFAULT '', notice_number TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'routine' CHECK(source IN ('routine','matter','other')),
                point_name TEXT NOT NULL, community_id TEXT NOT NULL REFERENCES communities(id) ON DELETE RESTRICT,
                community_name TEXT NOT NULL, community_title TEXT NOT NULL,
                type_id TEXT NOT NULL REFERENCES point_types(id) ON DELETE RESTRICT, type_name TEXT NOT NULL,
                address TEXT NOT NULL, contact TEXT NOT NULL, phone TEXT NOT NULL, shape TEXT
            );
            CREATE TABLE issues (
                id TEXT PRIMARY KEY, inspection_id TEXT NOT NULL REFERENCES inspections(id) ON DELETE RESTRICT,
                issue_type_id TEXT NOT NULL REFERENCES issue_types(id) ON DELETE RESTRICT, issue_type_name TEXT NOT NULL,
                description TEXT NOT NULL, requirement TEXT NOT NULL DEFAULT '', deadline TEXT NOT NULL, responsible_unit TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','feedback','closed')),
                feedback_date TEXT, feedback_notes TEXT NOT NULL DEFAULT '', review_date TEXT,
                review_conclusion TEXT NOT NULL DEFAULT '', closed_date TEXT
            );
            CREATE TABLE issue_types (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE);
            CREATE TABLE activity_types (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE,
                template TEXT NOT NULL DEFAULT 'general' CHECK(template IN ('general','remediation')),
                built_in INTEGER NOT NULL DEFAULT 0 CHECK(built_in IN (0,1)), UNIQUE(id,template));
            CREATE UNIQUE INDEX ix_activity_remediation_type ON activity_types(template) WHERE template='remediation';
            CREATE TABLE remediation_types (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE);
            CREATE TABLE activities (
                id TEXT PRIMARY KEY, name TEXT NOT NULL,
                type_id TEXT NOT NULL, type_name TEXT NOT NULL, template TEXT NOT NULL,
                point_id TEXT REFERENCES points(id) ON DELETE RESTRICT, point_name TEXT NOT NULL DEFAULT '',
                community_id TEXT REFERENCES communities(id) ON DELETE RESTRICT, community_name TEXT NOT NULL DEFAULT '',
                location TEXT NOT NULL DEFAULT '', activity_date TEXT NOT NULL, end_date TEXT,
                organizer TEXT NOT NULL DEFAULT '', participants TEXT NOT NULL DEFAULT '',
                participant_count INTEGER CHECK(participant_count IS NULL OR participant_count BETWEEN 0 AND 100000000),
                content TEXT NOT NULL, outcome TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
                FOREIGN KEY(type_id,template) REFERENCES activity_types(id,template) ON DELETE RESTRICT,
                CHECK(template<>'remediation' OR point_id IS NOT NULL), CHECK(end_date IS NULL OR end_date>=activity_date)
            );
            CREATE TABLE activity_remediations (
                activity_id TEXT PRIMARY KEY REFERENCES activities(id) ON DELETE CASCADE,
                type_id TEXT NOT NULL REFERENCES remediation_types(id) ON DELETE RESTRICT, type_name TEXT NOT NULL,
                vehicle_count INTEGER CHECK(vehicle_count IS NULL OR vehicle_count BETWEEN 0 AND 100000000),
                garbage_tons REAL CHECK(garbage_tons IS NULL OR garbage_tons BETWEEN 0 AND 1000000000000),
                area_sqm REAL CHECK(area_sqm IS NULL OR area_sqm BETWEEN 0 AND 1000000000000)
            );
            CREATE TABLE issue_actions (
                id TEXT PRIMARY KEY, issue_id TEXT NOT NULL REFERENCES issues(id) ON DELETE RESTRICT,
                kind TEXT NOT NULL CHECK(kind IN ('feedback','review','return')), action_date TEXT NOT NULL, notes TEXT NOT NULL
            );
            CREATE TABLE photos (
                    id TEXT PRIMARY KEY, inspection_id TEXT REFERENCES inspections(id) ON DELETE RESTRICT,
                    issue_id TEXT REFERENCES issues(id) ON DELETE RESTRICT,
                    action_id TEXT REFERENCES issue_actions(id) ON DELETE RESTRICT,
                    point_id TEXT REFERENCES points(id) ON DELETE RESTRICT,
                    activity_id TEXT REFERENCES activities(id) ON DELETE RESTRICT,
                    phase TEXT NOT NULL CHECK(phase IN ('site','after','review','point','before','process','activity')),
                    relative_path TEXT NOT NULL UNIQUE, width INTEGER NOT NULL CHECK(width>0), height INTEGER NOT NULL CHECK(height>0),
                    uploaded_at TEXT NOT NULL, has_thumb INTEGER NOT NULL DEFAULT 0 CHECK(has_thumb IN (0,1)),
                    CHECK((inspection_id IS NOT NULL)+(issue_id IS NOT NULL)+(point_id IS NOT NULL)+(activity_id IS NOT NULL) <= 1),
                    CHECK(action_id IS NULL OR issue_id IS NOT NULL),
                    CHECK(inspection_id IS NULL OR phase='site'),
                    CHECK(issue_id IS NULL OR phase IN ('site','after','review')),
                    CHECK(point_id IS NULL OR phase='point'),
                    CHECK(activity_id IS NULL OR phase IN ('activity','before','process','after'))
                );
            CREATE INDEX ix_points_community_type ON points(community_id,type_id,disabled);
            CREATE INDEX ix_inspections_point_date ON inspections(point_id,inspection_date);
            CREATE INDEX ix_inspections_community_date ON inspections(community_id,inspection_date);
            CREATE INDEX ix_issues_status_deadline ON issues(status,deadline);
            CREATE INDEX ix_issues_type ON issues(issue_type_id);
            CREATE INDEX ix_issues_inspection ON issues(inspection_id);
            CREATE INDEX ix_actions_issue ON issue_actions(issue_id);
            ALTER TABLE photos ADD COLUMN site_photo_id TEXT REFERENCES photos(id) ON DELETE SET NULL;
            CREATE UNIQUE INDEX ix_photo_pair ON photos(action_id,site_photo_id) WHERE site_photo_id IS NOT NULL;
            CREATE INDEX ix_photos_inspection ON photos(inspection_id);
            CREATE INDEX ix_photos_issue ON photos(issue_id);
            CREATE INDEX ix_photos_unattached ON photos(uploaded_at) WHERE inspection_id IS NULL AND issue_id IS NULL AND point_id IS NULL AND activity_id IS NULL;
            CREATE INDEX ix_photos_point ON photos(point_id);
            CREATE INDEX ix_photos_activity ON photos(activity_id);
            CREATE INDEX ix_activities_date ON activities(activity_date,community_id,type_id);
            CREATE INDEX ix_activities_point_date ON activities(point_id,activity_date);
            CREATE INDEX ix_points_temporary ON points(temporary,disabled);
            CREATE TABLE matters (
                id TEXT PRIMARY KEY, title TEXT NOT NULL, source TEXT NOT NULL CHECK(source IN ('public','hotline','assigned','discovered','other')),
                received_date TEXT NOT NULL, content TEXT NOT NULL,
                location TEXT NOT NULL DEFAULT '', deadline TEXT,
                handler TEXT NOT NULL DEFAULT '', reference_number TEXT NOT NULL DEFAULT '', contact TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','processing','closed')),
                closed_date TEXT, outcome TEXT NOT NULL DEFAULT '', conclusion TEXT NOT NULL DEFAULT '',
                CHECK(deadline IS NULL OR deadline>=received_date), CHECK(closed_date IS NULL OR closed_date>=received_date),
                CHECK((status='closed' AND closed_date IS NOT NULL AND outcome IN ('resolved','no_issue','transferred','withdrawn')) OR (status<>'closed' AND closed_date IS NULL AND outcome=''))
            );
            CREATE INDEX ix_matters_status_deadline ON matters(status,deadline);
            CREATE TABLE point_matters (
                point_id TEXT NOT NULL REFERENCES points(id) ON DELETE RESTRICT,
                matter_id TEXT NOT NULL REFERENCES matters(id) ON DELETE CASCADE,
                PRIMARY KEY(point_id,matter_id));
            CREATE INDEX ix_point_matters_matter ON point_matters(matter_id);
            CREATE TABLE matter_actions (
                id TEXT PRIMARY KEY, matter_id TEXT NOT NULL REFERENCES matters(id) ON DELETE CASCADE,
                kind TEXT NOT NULL CHECK(kind IN ('note','reply','transfer','close','reopen')), action_date TEXT NOT NULL,
                handler TEXT NOT NULL, notes TEXT NOT NULL, outcome TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX ix_matter_actions ON matter_actions(matter_id,action_date);
            CREATE TABLE tags (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, disabled INTEGER NOT NULL DEFAULT 0 CHECK(disabled IN (0,1)));
            CREATE TABLE point_tags (point_id TEXT NOT NULL REFERENCES points(id) ON DELETE CASCADE, tag_id TEXT NOT NULL REFERENCES tags(id) ON DELETE RESTRICT, PRIMARY KEY(point_id,tag_id));
            CREATE INDEX ix_point_tags_tag ON point_tags(tag_id);
            CREATE TABLE inspection_tags (inspection_id TEXT NOT NULL REFERENCES inspections(id) ON DELETE CASCADE, tag_id TEXT NOT NULL REFERENCES tags(id) ON DELETE RESTRICT, PRIMARY KEY(inspection_id,tag_id));
            CREATE INDEX ix_inspection_tags_tag ON inspection_tags(tag_id);
            CREATE TABLE activity_tags (activity_id TEXT NOT NULL REFERENCES activities(id) ON DELETE CASCADE, tag_id TEXT NOT NULL REFERENCES tags(id) ON DELETE RESTRICT, PRIMARY KEY(activity_id,tag_id));
            CREATE INDEX ix_activity_tags_tag ON activity_tags(tag_id);
            CREATE TABLE matter_tags (matter_id TEXT NOT NULL REFERENCES matters(id) ON DELETE CASCADE, tag_id TEXT NOT NULL REFERENCES tags(id) ON DELETE RESTRICT, PRIMARY KEY(matter_id,tag_id));
            CREATE INDEX ix_matter_tags_tag ON matter_tags(tag_id);
            CREATE TABLE inspection_matters (inspection_id TEXT NOT NULL REFERENCES inspections(id) ON DELETE CASCADE, matter_id TEXT NOT NULL REFERENCES matters(id) ON DELETE RESTRICT, PRIMARY KEY(inspection_id,matter_id));
            CREATE INDEX ix_inspection_matters_matter ON inspection_matters(matter_id);
            CREATE TABLE issue_matters (issue_id TEXT NOT NULL REFERENCES issues(id) ON DELETE CASCADE, matter_id TEXT NOT NULL REFERENCES matters(id) ON DELETE RESTRICT, PRIMARY KEY(issue_id,matter_id));
            CREATE INDEX ix_issue_matters_matter ON issue_matters(matter_id);
            CREATE TABLE activity_matters (activity_id TEXT NOT NULL REFERENCES activities(id) ON DELETE CASCADE, matter_id TEXT NOT NULL REFERENCES matters(id) ON DELETE RESTRICT, PRIMARY KEY(activity_id,matter_id));
            CREATE INDEX ix_activity_matters_matter ON activity_matters(matter_id);
            CREATE TABLE activity_issues (activity_id TEXT NOT NULL REFERENCES activities(id) ON DELETE CASCADE, issue_id TEXT NOT NULL REFERENCES issues(id) ON DELETE RESTRICT, PRIMARY KEY(activity_id,issue_id));
            CREATE TABLE attachments (
                id TEXT PRIMARY KEY, point_id TEXT NOT NULL REFERENCES points(id) ON DELETE RESTRICT, name TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '', relative_path TEXT NOT NULL UNIQUE, size INTEGER NOT NULL CHECK(size>0 AND size<=26214400),
                content_type TEXT NOT NULL, uploaded_at TEXT NOT NULL, sha256 TEXT NOT NULL
            );
            CREATE INDEX ix_attachments_point ON attachments(point_id,uploaded_at);
            PRAGMA application_id=1397048143;
            PRAGMA user_version=7;
            """, transaction)) create.ExecuteNonQuery();
        using (var settings = Command("INSERT INTO settings(id,street_name,issuing_unit,default_inspector,notice_template,jpeg_quality) VALUES(1,$street,$unit,$inspector,$template,$quality);", transaction,
            ("$street", ""), ("$unit", ""), ("$inspector", ""),
            ("$template", "经我街道于{日期}对你社区辖区内{点位}开展环保排查，发现以下问题：\n{问题}\n请于{期限}前整改完毕，并将整改情况书面反馈我街道。"), ("$quality", 75))) settings.ExecuteNonQuery();
        foreach (var name in new[] { "餐饮油烟", "工地扬尘", "河道水体", "垃圾堆放", "小散乱污", "其他" })
        {
            using var type = Command("INSERT INTO point_types(id,name) VALUES($id,$name);", transaction, ("$id", NewId()), ("$name", name));
            type.ExecuteNonQuery();
        }
        foreach (var name in new[] { "环境卫生", "垃圾堆放", "餐饮油烟", "扬尘污染", "水体污染", "噪声污染", "其他" })
        {
            using var command = Command("INSERT INTO issue_types(id,name) VALUES($id,$name);", transaction, ("$id", NewId()), ("$name", name));
            command.ExecuteNonQuery();
        }
        foreach (var name in new[] { "工作部署会议", "宣传教育", "集中学习", "业务培训", "志愿服务", "其他" })
        {
            using var command = Command("INSERT INTO activity_types(id,name) VALUES($id,$name);", transaction, ("$id", NewId()), ("$name", name));
            command.ExecuteNonQuery();
        }
        foreach (var name in new[] { "卫生大扫除", "垃圾清运", "河道清理", "乱堆乱放清理", "小广告清除", "绿化补种", "其他" })
        {
            using var command = Command("INSERT INTO remediation_types(id,name) VALUES($id,$name);", transaction, ("$id", NewId()), ("$name", name));
            command.ExecuteNonQuery();
        }
        using (var builtin = Command("INSERT INTO activity_types(id,name,template,built_in) VALUES($id,'整治','remediation',1);", transaction, ("$id", NewId()))) builtin.ExecuteNonQuery();
        foreach (var provider in DefaultMapProviders().Take(1))
        {
            using var command = Command("INSERT INTO map_providers(id,name,folder,scheme,subdomains,sort_order) VALUES($id,$name,$folder,$scheme,$subdomains,0);", transaction,
                ("$id", NewId()), ("$name", provider.Name), ("$folder", provider.Folder), ("$scheme", provider.Scheme), ("$subdomains", provider.Subdomains));
            command.ExecuteNonQuery();
        }
        transaction.Commit();
    }

    // Refuse unsupported input before enabling WAL or running any mutation.
    // A schema version of zero is only an empty SQLite database, never an
    // invitation to recreate tables in an unrelated existing database.
    private bool IsEmptyOrValidateCurrentDatabase()
    {
        if (!File.Exists(DatabasePath)) return true;
        // Even SQLite's read-only mode may create WAL/SHM sidecars. Inspect a
        // private copy instead, including recovery data, so a refused version
        // cannot alter any original file. Called before serving requests or with
        // _gate held after the old connection has been closed.
        var probeDirectory = Path.Combine(Path.GetTempPath(), "hbtool-schema-" + NewId());
        Directory.CreateDirectory(probeDirectory);
        try
        {
            var probePath = Path.Combine(probeDirectory, "app.db");
            foreach (var suffix in new[] { "", "-wal", "-journal" })
            {
                var source = DatabasePath + suffix;
                if (File.Exists(source)) File.Copy(source, probePath + suffix);
            }
            using var connection = new SqliteConnection(new SqliteConnectionStringBuilder
            {
                DataSource = probePath, Mode = SqliteOpenMode.ReadWrite, Pooling = false
            }.ToString());
            connection.Open();
            static long Number(SqliteConnection db, string sql)
            {
                using var command = db.CreateCommand(); command.CommandText = sql;
                return Convert.ToInt64(command.ExecuteScalar(), CultureInfo.InvariantCulture);
            }
            var version = Number(connection, "PRAGMA user_version;");
            var application = Number(connection, "PRAGMA application_id;");
            if (version == 0 && application == 0 && Number(connection, "SELECT COUNT(*) FROM sqlite_master;") == 0) return true;
            if (version != SchemaVersion || application != DatabaseApplicationId)
                throw new ApiException(409, "数据库版本或标识不受支持。现有文件未被重建，请保留数据并使用对应版本的程序。v6 数据请停机备份后运行独立迁移工具 tools/migrate-v6-v7.py。");
            foreach (var sql in RequiredSchemaQueries)
            {
                using var command = connection.CreateCommand(); command.CommandText = sql;
                using var reader = command.ExecuteReader();
            }
            return false;
        }
        finally { Directory.Delete(probeDirectory, true); }
    }

    private static void RejectUnsupportedLayout(string dataDir)
    {
        foreach (var name in new[] { "photos", "backup", ".temporary", ".restore-staging", ".restore-journal.json", ".restore-journal.json.tmp" })
        {
            var path = Path.Combine(dataDir, name);
            if (File.Exists(path) || Directory.Exists(path))
                throw new ApiException(409, $"检测到不支持的旧版目录或恢复日志：{path}。已停止启动，未移动或删除任何文件。");
        }
    }

    // Called at the actual mutation boundary under _gate, after HTTP body reads.
    // A request spanning midnight must snapshot before its first new-day write.
    private void PrepareWrite()
    {
        if (_dailySnapshotsEnabled) EnsurePreviousDaySnapshot(DateOnly.FromDateTime(_timeProvider.GetLocalNow().Date));
    }

    private SqliteCommand Command(string sql, SqliteTransaction? transaction = null, params (string Name, object? Value)[] parameters)
    {
        var command = _db.CreateCommand();
        command.CommandText = sql;
        command.Transaction = transaction;
        foreach (var parameter in parameters) command.Parameters.AddWithValue(parameter.Name, parameter.Value ?? DBNull.Value);
        return command;
    }

    private static string Text(string? value, string label, int maximum = 2000, bool required = false)
    {
        var result = value?.Trim() ?? "";
        if (required && result.Length == 0) throw new ApiException(400, $"请填写{label}。");
        if (result.Length > maximum) throw new ApiException(400, $"{label}不能超过 {maximum} 个字符。");
        if (result.Any(c => char.IsControl(c) && c != '\n' && c != '\r' && c != '\t')) throw new ApiException(400, $"{label}含有无效控制字符。");
        return result;
    }

    private static string DateText(string? value, string label, bool defaultToday = false)
    {
        if (string.IsNullOrWhiteSpace(value) && defaultToday) return Today;
        if (!DateOnly.TryParseExact(value, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var date)) throw new ApiException(400, $"{label}必须是 yyyy-MM-dd 格式的有效日期。");
        return date.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
    }

    private static string? OptionalDate(string? value, string label) => string.IsNullOrWhiteSpace(value) ? null : DateText(value, label);
    private static string? NullableString(SqliteDataReader reader, int ordinal) => reader.IsDBNull(ordinal) ? null : reader.GetString(ordinal);
    private static (int Page, int PageSize) Paging(int page, int pageSize) => (Math.Clamp(page, 1, 1000000), Math.Clamp(pageSize, 1, 100));
    private static void RequireChanged(int count, string name) { if (count == 0) throw new ApiException(404, $"{name}不存在。"); }
    private static void CheckDateRange(string? from, string? to) { if (from is not null && to is not null && string.CompareOrdinal(from, to) > 0) throw new ApiException(400, "开始日期不能晚于结束日期。"); }

    public void Dispose()
    {
        lock (_gate)
        {
            if (_disposed) return;
            _disposed = true;
            CloseConnection();
        }
    }
}
