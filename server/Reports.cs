using System.Globalization;
using System.IO.Compression;
using System.Text;
using System.Text.Json.Serialization;
using System.Xml.Linq;

namespace StreetEcoTool;
public sealed record ReportSection(string Title, string[] Headers, string[][] Rows);
public sealed record ReportDto(string Title, string Scope, string[] Headers, string[][] Rows, ReportSection[]? Sections = null);
public sealed record ReportQuery(string Kind, string From = "", string To = "", string CommunityId = "", string Status = "", string Search = "", string TypeId = "", string PlanId = "", string[]? Ids = null, string Temporary = "");
[JsonSourceGenerationOptions(PropertyNamingPolicy = JsonKnownNamingPolicy.CamelCase)]
[JsonSerializable(typeof(ReportDto))]
public partial class ReportJsonContext : JsonSerializerContext;

public sealed partial class Store
{
    public ReportDto GetReport(ReportQuery query)
    {
        lock (_gate)
        {
            var from = string.IsNullOrEmpty(query.From) ? "0001-01-01" : DateText(query.From, "开始日期");
            var to = string.IsNullOrEmpty(query.To) ? "9999-12-31" : DateText(query.To, "结束日期");
            CheckDateRange(from, to);
            if (query.Ids is { Length: > 200 }) throw new ApiException(400, "一次最多选择 200 条，请缩小查询范围。");
            var rows = new List<string[]>();
            string title; string[] headers;
            ReportSection[]? sections = null;
            bool Match(string value) => string.IsNullOrEmpty(query.Search) || value.Contains(query.Search, StringComparison.OrdinalIgnoreCase);
            var scopeName = query.CommunityId.Length == 0 ? "全部" :
                (GetCommunities().FirstOrDefault(x => x.Id == query.CommunityId)?.Name ?? "未知网格") + "（含下级）";
            var scope = $"网格：{scopeName}；状态：{ReportStatus(query.Status)}";
            if (query.Kind == "statistics")
            {
                title = "工作统计"; headers = ["编号", "分组", "在用场所", "已查场所", "检查次数", "未完成检查", "问题数", "已完成整改", "尚未完成且超期"];
                var statistics = GetStatistics(query.From, query.To, query.CommunityId);
                var gridRows = new[] { statistics.Total }.Concat(statistics.Grids).Select(x => new[] {
                    x.Id, x.Name, x.Places.ToString(CultureInfo.InvariantCulture), x.CheckedPlaces.ToString(CultureInfo.InvariantCulture),
                    x.Inspections.ToString(CultureInfo.InvariantCulture), x.Incomplete.ToString(CultureInfo.InvariantCulture),
                    x.Issues.ToString(CultureInfo.InvariantCulture), x.Closed.ToString(CultureInfo.InvariantCulture),
                    x.Overdue.ToString(CultureInfo.InvariantCulture)
                }).ToArray();
                var typeRows = statistics.Types.Select(x => new[] {
                    x.Id, x.Name, "—", x.CheckedPlaces.ToString(CultureInfo.InvariantCulture),
                    x.Inspections.ToString(CultureInfo.InvariantCulture), x.Incomplete.ToString(CultureInfo.InvariantCulture),
                    x.Issues.ToString(CultureInfo.InvariantCulture), x.Closed.ToString(CultureInfo.InvariantCulture),
                    x.Overdue.ToString(CultureInfo.InvariantCulture)
                }).ToArray();
                // Preserve an explicit section boundary for spreadsheet exports.
                rows.Add(["", "【按网格】", "", "", "", "", "", "", ""]);
                rows.AddRange(gridRows);
                rows.Add(["", "【按检查类型】", "", "", "", "", "", "", ""]);
                rows.AddRange(typeRows);
                sections = [
                    new("按网格", ["名称", "在用场所", "已查场所", "检查次数", "未完成检查", "问题数", "已完成整改", "超期"],
                        gridRows.Select(x => x.Skip(1).ToArray()).ToArray()),
                    new("按检查类型", ["检查类型", "已查场所", "检查次数", "未完成检查", "问题数", "已完成整改", "超期"],
                        typeRows.Select(x => x.Skip(3).Prepend(x[1]).ToArray()).ToArray())
                ];
                scope = $"检查日期：{statistics.From} 至 {statistics.To}；整改为这些检查发现问题的当前状态；" + scope;
            }
            else if (query.Kind == "places")
            {
                title = "场所台账"; headers = ["编号", "名称", "网格", "场所形态", "地址", "联系人", "电话", "状态", "性质"];
                var temporary = query.Temporary.Length > 0 ? query.Temporary : query.Ids is { Length: > 0 } ? "all" : "false";
                if (temporary is not ("all" or "true" or "false")) throw new ApiException(400, "场所性质筛选无效。");
                var q = Text(query.Search, "搜索内容", 200);
                using var command = Command($"""
                    SELECT p.id,p.name,c.name,t.name,p.address,p.contact,p.phone,p.disabled,p.temporary
                    FROM points p JOIN communities c ON c.id=p.community_id JOIN point_types t ON t.id=p.type_id
                    WHERE {PointGridFilter} AND ($type='' OR p.type_id=$type)
                        AND ($inactive=-1 OR p.disabled=$inactive) AND ($temporary=-1 OR p.temporary=$temporary)
                        AND ($q='' OR p.name LIKE $like OR p.address LIKE $like OR p.contact LIKE $like)
                    """ + LedgerPointSql(query.Ids?.Length ?? 0, "p.id") + " ORDER BY p.name COLLATE NOCASE,p.rowid;", null,
                    [("$community", query.CommunityId), ("$type", query.TypeId), ("$q", q), ("$like", "%" + q + "%"),
                     ("$inactive", query.Status == "true" ? 1 : query.Status == "false" ? 0 : -1),
                     ("$temporary", temporary == "all" ? -1 : temporary == "true" ? 1 : 0), .. LedgerPointParameters(query.Ids)]);
                using var reader = command.ExecuteReader();
                while (reader.Read()) rows.Add([reader.GetString(0), reader.GetString(1), reader.GetString(2), reader.GetString(3),
                    reader.GetString(4), reader.GetString(5), reader.GetString(6), reader.GetInt32(7) == 1 ? "已停用" : "使用中",
                    reader.GetInt32(8) == 1 ? "临时" : "常态"]);
                scope = (temporary == "all" ? "全部场所" : temporary == "true" ? "临时场所" : "常态场所") + "；" + scope;
            }
            else if (query.Kind == "uses")
            {
                title = "经营使用台账"; headers = ["编号", "场所", "位置", "名称", "用途", "用途信息", "联系人", "电话", "开始日期", "结束日期", "状态"];
                var places = ReportPlaces(query.CommunityId);
                foreach (var record in ListCommunityRecords("use", includeArchived: true))
                {
                    if (!places.TryGetValue(record.ParentId, out var point) || !Match(record.Name + point.Name)) continue;
                    var state = JsonText(record.Data, "state");
                    if (query.Status.Length > 0 && query.Status != state) continue;
                    var purposes = PurposeName(record.Data);
                    rows.Add([record.Id, point.Name, JsonText(record.Data,"position"), record.Name, purposes, string.Join("\n", UseFieldValues(record.Data).Select(f => f.Label + "：" + f.Value)
                        .Concat(UseFieldImages(record.Data).Select(f => f.Label + "：已附图片"))), JsonText(record.Data,"contact"),JsonText(record.Data,"phone"),JsonText(record.Data,"startDate"),JsonText(record.Data,"endDate"),state]);
                }
            }
            else if (query.Kind == "inspections")
            {
                title = "检查台账"; headers = ["编号", "检查日期", "场所", "经营使用", "网格", "检查类型", "检查人", "结果", "问题数", "完成数"];
                var records = ReadInspectionList($"WHERE n.inspection_date>=$from AND n.inspection_date<=$to AND {InspectionGridFilter} ORDER BY n.inspection_date DESC,n.rowid DESC;", [("$from", from), ("$to", to), ("$community", query.CommunityId)]);
                foreach (var x in records)
                {
                    if (!Match(x.PointName + x.UseName + x.Inspector) || query.Status.Length > 0 && query.Status != x.Result && query.Status != x.RectifyStatus || query.TypeId.Length > 0 && query.TypeId != x.InspectionTypeId) continue;
                    rows.Add([x.Id, x.Date, x.PointName, x.UseName, x.CommunityName, x.InspectionTypeName, x.Inspector, ReportStatus(x.Result), x.IssueCount.ToString(CultureInfo.InvariantCulture), x.ClosedCount.ToString(CultureInfo.InvariantCulture)]);
                }
                scope = $"检查日期：{(query.From.Length == 0 ? "不限" : query.From)} 至 {(query.To.Length == 0 ? "不限" : query.To)}；" + scope;
            }
            else if (query.Kind == "issues")
            {
                title = "问题整改台账"; headers = ["编号", "发现日期", "场所", "问题", "整改要求", "责任单位", "整改期限", "状态", "完成日期"];
                var records = ReadIssueList($"WHERE n.inspection_date>=$from AND n.inspection_date<=$to AND {InspectionGridFilter} ORDER BY x.deadline,x.rowid;", Today, [("$from", from), ("$to", to), ("$community", query.CommunityId)]);
                foreach (var x in records)
                {
                    if (!Match(x.PointName + x.Description + x.ResponsibleUnit)) continue;
                    if (query.Status == "overdue" ? !x.Overdue : query.Status.Length > 0 && query.Status != x.Status) continue;
                    rows.Add([x.Id,x.InspectionDate,x.PointName,x.Description,x.Requirement,x.ResponsibleUnit,x.Deadline,ReportStatus(x.Status) + (x.Overdue ? "（超期）" : ""),x.ClosedDate ?? ""]);
                }
                scope = $"发现日期：{(query.From.Length == 0 ? "不限" : query.From)} 至 {(query.To.Length == 0 ? "不限" : query.To)}；" + scope;
            }
            else if (query.Kind == "plans")
            {
                title = "检查安排进度"; headers = ["安排编号", "安排名称", "检查人员", "检查类型", "开始日期", "完成期限", "场所", "网格", "进度", "检查日期"];
                var types = ListCommunityRecords("inspection-type", includeArchived: true);
                var places = ReportPlaces(query.CommunityId);
                foreach (var plan in ListCommunityRecords("plan", includeArchived: true))
                {
                    if (query.PlanId.Length > 0 && plan.Id != query.PlanId || !Match(plan.Name + JsonText(plan.Data, "inspector"))) continue;
                    var start = JsonText(plan.Data, "from"); var end = JsonText(plan.Data, "to"); var type = JsonText(plan.Data, "typeId");
                    if (string.CompareOrdinal(end, from) < 0 || string.CompareOrdinal(start, to) > 0) continue;
                    var ids = plan.Data.GetProperty("pointIds").EnumerateArray().Select(x => x.GetString()!).Distinct().ToArray();
                    foreach (var id in ids)
                    {
                        if (!places.TryGetValue(id, out var point)) continue;
                        using var checkedQuery = Command("SELECT MAX(inspection_date) FROM active_inspections WHERE point_id=$point AND result<>'incomplete' AND inspection_date>=$from AND inspection_date<=$to AND ($type='' OR inspection_type_id=$type);", null, ("$point", id), ("$from", start), ("$to", end), ("$type", type));
                        var date = checkedQuery.ExecuteScalar() as string ?? "";
                        var status = plan.Archived ? "archived" : date.Length > 0 ? "completed" : string.CompareOrdinal(Today, end) > 0 ? "overdue" : "pending";
                        if (query.Status.Length > 0 && query.Status != status) continue;
                        rows.Add([plan.Id, plan.Name, JsonText(plan.Data, "inspector"), types.FirstOrDefault(x => x.Id == type)?.Name ?? "", start, end, point.Name, point.CommunityName, status switch { "archived" => "已取消", "completed" => "已检查", "overdue" => "逾期未查", _ => "待检查" }, date]);
                    }
                }
                scope = $"安排期间：{(query.From.Length == 0 ? "不限" : query.From)} 至 {(query.To.Length == 0 ? "不限" : query.To)}；" + scope;
            }
            else throw new ApiException(400, "不支持的台账类型。");
            if (query.Search.Length > 0) scope += "；搜索：" + query.Search;
            if (query.TypeId.Length > 0) scope += "；类型：" + (query.Kind == "inspections" ? ListCommunityRecords("inspection-type", includeArchived: true).FirstOrDefault(x => x.Id == query.TypeId)?.Name : GetPointTypes().FirstOrDefault(x => x.Id == query.TypeId)?.Name);
            if (query.Ids is { Length: > 0 })
            {
                if (query.Kind == "statistics") throw new ApiException(400, "统计表按查询条件整体导出，不支持逐行勾选。");
                var ids = query.Ids.ToHashSet(StringComparer.Ordinal);
                rows = rows.Where(x => ids.Contains(x[0])).ToList();
                scope += $"；已勾选 {rows.Count} 条";
            }
            return new(title, scope, headers, [.. rows], sections);
        }
    }
    private Dictionary<string, (string Name, string CommunityName)> ReportPlaces(string communityId)
    {
        using var command = Command($"SELECT p.id,p.name,c.name FROM points p JOIN communities c ON c.id=p.community_id WHERE {PointGridFilter}", null, ("$community", communityId));
        using var rows = command.ExecuteReader();
        var places = new Dictionary<string, (string Name, string CommunityName)>(StringComparer.Ordinal);
        while (rows.Read()) places.Add(rows.GetString(0), (rows.GetString(1), rows.GetString(2)));
        return places;
    }

    private static string ReportStatus(string s) => s switch { "" or "all" => "全部", "pending" => "待整改", "feedback" => "待复查", "closed" => "已完成", "overdue" => "已超期", "true" => "已停用", "false" => "使用中", "normal" => "未发现问题", "issues" => "发现问题", "incomplete" => "未完成检查", _ => s };
    public void MapReportApi(WebApplication app)
    {
        static ReportQuery Query(HttpContext c) => new(c.Request.RouteValues["kind"]!.ToString()!, c.Request.Query["from"].ToString(), c.Request.Query["to"].ToString(),c.Request.Query["communityId"].ToString(),c.Request.Query["status"].ToString(),c.Request.Query["q"].ToString(),c.Request.Query["typeId"].ToString(),c.Request.Query["planId"].ToString(), c.Request.Query["ids"].ToString().Split(',', StringSplitOptions.RemoveEmptyEntries), c.Request.Query["temporary"].ToString());
        RequestDelegate preview = c => Api.Write(c, GetReport(Query(c)), ReportJsonContext.Default.ReportDto);
        RequestDelegate download = async c =>
        {
            var report = GetReport(Query(c));
            var format = c.Request.RouteValues["format"]?.ToString();
            if (format is not ("xlsx" or "docx")) throw new ApiException(400, "请选择 Word 或 Excel。");
            using var stream = new MemoryStream();
            if (format == "xlsx") ExcelReport.Write(stream, report); else WordExporter.WriteCommunityReport(stream, report, GetSettings());
            c.Response.ContentType = format == "xlsx" ? "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" : "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
            c.Response.Headers.ContentDisposition = $"attachment; filename*=UTF-8''{Uri.EscapeDataString(report.Title + "-" + Today + "." + format)}";
            c.Response.ContentLength = stream.Length; stream.Position = 0; await stream.CopyToAsync(c.Response.Body, c.RequestAborted);
        };
        app.MapGet("/api/reports/{kind}", preview); app.MapGet("/api/reports/{kind}/{format}", download);
    }
}

public static class ExcelReport
{
    private static readonly XNamespace S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main";
    public static void Write(Stream destination, ReportDto report)
    {
        using var zip = new ZipArchive(destination, ZipArchiveMode.Create, true);
        void Text(string path,string text) { using var stream=zip.CreateEntry(path).Open();using var writer=new StreamWriter(stream,new UTF8Encoding(false));writer.Write(text); }
        Text("[Content_Types].xml", """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>""");
        Text("_rels/.rels", """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>""");
        Text("xl/_rels/workbook.xml.rels", """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>""");
        Text("xl/workbook.xml", $"<workbook xmlns=\"{S}\" xmlns:r=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships\"><sheets><sheet name=\"台账\" sheetId=\"1\" r:id=\"rId1\"/></sheets></workbook>");
        Text("xl/styles.xml", $"""<styleSheet xmlns="{S}"><fonts count="2"><font><sz val="11"/><name val="Microsoft YaHei"/></font><font><b/><sz val="11"/><name val="Microsoft YaHei"/><color rgb="FFFFFFFF"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF0F6E5A"/></patternFill></fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>""");
        XElement Row(string[] cells,int row,bool header=false) => new(S+"row",new XAttribute("r",row),cells.Select((text,i)=>new XElement(S+"c",new XAttribute("r",Column(i)+row),new XAttribute("t","inlineStr"),new XAttribute("s",header?1:0),new XElement(S+"is",new XElement(S+"t",new XAttribute(XNamespace.Xml+"space","preserve"),text)))));
        var sheet=new XElement(S+"worksheet",
            new XElement(S+"sheetViews",new XElement(S+"sheetView",new XAttribute("workbookViewId",0),new XElement(S+"pane",new XAttribute("ySplit",3),new XAttribute("topLeftCell","A4"),new XAttribute("activePane","bottomLeft"),new XAttribute("state","frozen")))),
            new XElement(S+"cols",report.Headers.Select((h,i)=>new XElement(S+"col",new XAttribute("min",i+1),new XAttribute("max",i+1),new XAttribute("width",i==0?35:h is "问题" or "整改要求" or "地址"?40:22),new XAttribute("customWidth",1)))),
            new XElement(S+"sheetData",Row([report.Title],1),Row([report.Scope],2),Row(report.Headers,3,true),report.Rows.Select((r,i)=>Row(r,i+4))),
            new XElement(S+"autoFilter",new XAttribute("ref",$"A3:{Column(report.Headers.Length-1)}{report.Rows.Length+3}")));
        using var output=zip.CreateEntry("xl/worksheets/sheet1.xml").Open();sheet.Save(output);
    }
    private static string Column(int index){var value="";for(var n=index+1;n>0;n=(n-1)/26)value=(char)('A'+(n-1)%26)+value;return value;}
}
