using System.Globalization;
using System.IO.Compression;
using System.Text;
using System.Text.Json.Serialization;
using System.Xml.Linq;

namespace StreetEcoTool;
public sealed record PlanCompletion(string PlanId, string PointId, string LastDate);
public sealed record ReportSection(string Title, string[] Headers, string[][] Rows);
public sealed record ReportDto(string Title, string Scope, string[] Headers, string[][] Rows, ReportSection[]? Sections = null, int? Total = null, int Page = 1, int PageSize = 0);
public sealed record ReportQuery(string Kind, string From = "", string To = "", string CommunityId = "", string Status = "", string Search = "", string TypeId = "", string PlanId = "", string[]? Ids = null, string Temporary = "", int Page = 1, int PageSize = 0);
[JsonSourceGenerationOptions(PropertyNamingPolicy = JsonKnownNamingPolicy.CamelCase)]
[JsonSerializable(typeof(ReportDto))]
[JsonSerializable(typeof(PlanCompletion[]))]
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
            var scopeName = query.CommunityId.Length == 0 ? "全部" :
                (GetCommunities().FirstOrDefault(x => x.Id == query.CommunityId)?.Name ?? "未知网格") + "（含下级）";
            var status = query.Kind == "plans" ? PlanReportStatus(query.Status) : ReportStatus(query.Status);
            var scope = $"网格：{scopeName}；状态：{status}";
            if (query.Kind == "work") return WorkReport(query, scopeName);
            if (query.Kind == "statistics")
            {
                title = "工作统计";
                var statistics = GetStatistics(query.From, query.To, query.CommunityId);
                headers = ["编号", "分组", "在用常态", "已查常态", "常态覆盖率", "在用临时", "已查临时", "停用", "停用场所已查",
                    "检查次数", "未完成检查", "问题数", "待整改", "待复查", "已完成整改", "尚未完成且超期", "曾退回", "重复整改"];
                static string Count(int value) => value.ToString(CultureInfo.InvariantCulture);
                static string[] Values(StatisticsRow row, bool type) => [
                    row.Id, row.Name, type ? "—" : Count(row.Places), Count(row.CheckedPlaces), row.Coverage,
                    type ? "—" : Count(row.TemporaryPlaces), Count(row.CheckedTemporary),
                    type ? "—" : Count(row.DisabledPlaces), Count(row.CheckedDisabled),
                    Count(row.Inspections), Count(row.Incomplete), Count(row.Issues), Count(row.Pending), Count(row.Awaiting),
                    Count(row.Closed), Count(row.Overdue), Count(row.Returned), Count(row.Repeated)
                ];
                var gridRows = new[] { statistics.Total }.Concat(statistics.Grids).Select(x => Values(x, false)).ToArray();
                var typeRows = statistics.Types.Select(x => Values(x, true)).ToArray();
                string[] Divider(string label) => ["", label, .. Enumerable.Repeat("", headers.Length - 2)];
                rows.Add(Divider("【按网格】"));
                rows.AddRange(gridRows);
                rows.Add(Divider("【按检查类型】"));
                rows.AddRange(typeRows);
                sections = [
                    new("按网格", headers[1..], gridRows.Select(x => x[1..]).ToArray()),
                    new("按检查类型", ["检查类型", headers[3], headers[6], .. headers[8..]],
                        typeRows.Select(x => new[] { x[1], x[3], x[6] }.Concat(x[8..]).ToArray()).ToArray())
                ];
                scope = $"检查日期：{statistics.From} 至 {statistics.To}；{scope}；覆盖率按在用常态场所去重，未完成和跨网格调动前的检查不计覆盖。整改为这些检查发现问题的当前状态，重复整改指同一问题至少两次反馈。";
            }
            else return LedgerReport(query, from, to, scope);
            if (query.Ids is { Length: > 0 }) throw new ApiException(400, "统计表按查询条件整体导出，不支持逐行勾选。");
            return new(title, scope, headers, [.. rows], sections);
        }
    }

    private static string PlanReportStatus(string status) => status switch
    {
        "archived" => "已取消", "completed" => "已检查", "overdue" => "逾期未查", "pending" => "待检查", _ => ReportStatus(status)
    };
    private static string ReportStatus(string s) => s switch { "" or "all" => "全部", "pending" => "待整改", "feedback" => "待复查", "closed" => "已完成", "overdue" => "已超期", "true" => "已停用", "false" => "使用中", "normal" => "未发现问题", "issues" => "发现问题", "incomplete" => "未完成检查", _ => s };
    public void MapReportApi(WebApplication app)
    {
        static ReportQuery Query(HttpContext c) => new(c.Request.RouteValues["kind"]!.ToString()!, c.Request.Query["from"].ToString(), c.Request.Query["to"].ToString(),c.Request.Query["communityId"].ToString(),c.Request.Query["status"].ToString(),c.Request.Query["q"].ToString(),c.Request.Query["typeId"].ToString(),c.Request.Query["planId"].ToString(), c.Request.Query["ids"].ToString().Split(',', StringSplitOptions.RemoveEmptyEntries), c.Request.Query["temporary"].ToString());
        RequestDelegate preview = c => Api.Write(c, GetReport(Query(c) with {
            Page = int.TryParse(c.Request.Query["page"].ToString(), out var page) ? page : 1,
            PageSize = int.TryParse(c.Request.Query["pageSize"].ToString(), out var size) ? Math.Max(1, size) : 0
        }), ReportJsonContext.Default.ReportDto);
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
        RequestDelegate completions = c => Api.Write(c, GetPlanCompletions(), ReportJsonContext.Default.PlanCompletionArray);
        app.MapGet("/api/plans/progress", completions);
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
