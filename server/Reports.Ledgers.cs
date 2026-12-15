using System.Globalization;
using Microsoft.Data.Sqlite;

namespace StreetEcoTool;

public sealed partial class Store
{
    // The plan list and the exports must use the same inspection type, period and void rules.
    private const string PlanProgressSource = $"""
        FROM (
            SELECT r.id,p.id AS point_id,r.name,json_extract(r.body,'$.inspector') AS inspector,COALESCE(t.name,'') AS type_name,
                json_extract(r.body,'$.from') AS start_date,json_extract(r.body,'$.to') AS end_date,
                p.name AS place_name,c.name AS grid_name,COALESCE(MAX(n.inspection_date),'') AS last_date,
                CASE WHEN r.archived=1 THEN 'archived' WHEN MAX(n.inspection_date) IS NOT NULL THEN 'completed'
                    WHEN json_extract(r.body,'$.to')<$today THEN 'overdue' ELSE 'pending' END AS state,
                r.updated_at,r.rowid AS plan_order,MIN(item.key) AS point_order
            FROM community_records r JOIN json_each(r.body,'$.pointIds') item
            JOIN points p ON p.id=item.value JOIN communities c ON c.id=p.community_id
            LEFT JOIN community_records t ON t.id=json_extract(r.body,'$.typeId') AND t.kind='inspection-type'
            LEFT JOIN active_inspections n ON n.point_id=p.id AND n.result<>'incomplete'
                AND n.inspection_date BETWEEN json_extract(r.body,'$.from') AND json_extract(r.body,'$.to')
                AND (COALESCE(json_extract(r.body,'$.typeId'),'')='' OR n.inspection_type_id=json_extract(r.body,'$.typeId'))
            WHERE r.kind='plan' AND {PointGridFilter} AND ($plan='' OR r.id=$plan)
                AND json_extract(r.body,'$.to')>=$from AND json_extract(r.body,'$.from')<=$to
                AND ($type='' OR json_extract(r.body,'$.typeId')=$type)
                AND ($q='' OR r.name LIKE $like OR json_extract(r.body,'$.inspector') LIKE $like)
            GROUP BY r.id,p.id
        ) v
        """;

    public PlanCompletion[] GetPlanCompletions()
    {
        lock (_gate)
        {
            using var command = Command("SELECT v.id,v.point_id,v.last_date " + PlanProgressSource +
                " WHERE v.last_date<>'' ORDER BY v.id,v.point_order", null,
                ("$today", Today), ("$community", ""), ("$plan", ""), ("$from", "0001-01-01"),
                ("$to", "9999-12-31"), ("$type", ""), ("$q", ""), ("$like", ""));
            using var rows = command.ExecuteReader();
            var result = new List<PlanCompletion>();
            while (rows.Read()) result.Add(new(rows.GetString(0), rows.GetString(1), rows.GetString(2)));
            return [.. result];
        }
    }

    // Preview and download share the same SQL. Only the preview endpoint adds a page limit.
    private ReportDto LedgerReport(ReportQuery query, string from, string to, string scope)
    {
        var search = Text(query.Search, "搜索内容", 200);
        string title, select, source, id, ordering;
        string[] headers;
        Func<SqliteDataReader, string[]> project;
        var parameters = new List<(string Name, object? Value)> {
            ("$community", query.CommunityId), ("$like", "%" + search + "%"), ("$q", search),
            ("$status", query.Status == "all" ? "" : query.Status), ("$type", query.TypeId),
            ("$from", from), ("$to", to), ("$today", Today)
        };
        switch (query.Kind)
        {
            case "places":
                title = "场所台账"; headers = ["编号", "名称", "网格", "场所形态", "地址", "联系人", "电话", "状态", "性质"];
                var temporary = query.Temporary.Length > 0 ? query.Temporary : query.Ids is { Length: > 0 } ? "all" : "false";
                if (temporary is not ("all" or "true" or "false")) throw new ApiException(400, "场所性质筛选无效。");
                parameters.Add(("$inactive", query.Status == "true" ? 1 : query.Status == "false" ? 0 : -1));
                parameters.Add(("$temporary", temporary == "all" ? -1 : temporary == "true" ? 1 : 0));
                scope = (temporary == "all" ? "全部场所" : temporary == "true" ? "临时场所" : "常态场所") + "；" + scope;
                select = "p.id,p.name,c.name,t.name,p.address,p.contact,p.phone,p.disabled,p.temporary";
                source = $"""
                    FROM points p JOIN communities c ON c.id=p.community_id JOIN point_types t ON t.id=p.type_id
                    WHERE {PointGridFilter} AND ($type='' OR p.type_id=$type)
                        AND ($inactive=-1 OR p.disabled=$inactive) AND ($temporary=-1 OR p.temporary=$temporary)
                        AND ($q='' OR p.name LIKE $like OR p.address LIKE $like OR p.contact LIKE $like)
                    """;
                id = "p.id";
                ordering = "p.name COLLATE NOCASE,p.rowid";
                project = r => [r.GetString(0), r.GetString(1), r.GetString(2), r.GetString(3), r.GetString(4), r.GetString(5),
                    r.GetString(6), r.GetInt32(7) == 1 ? "已停用" : "使用中", r.GetInt32(8) == 1 ? "临时" : "常态"];
                break;
            case "uses":
                title = "经营使用台账"; headers = ["编号", "场所", "位置", "名称", "用途", "用途信息", "联系人", "电话", "开始日期", "结束日期", "状态"];
                select = "u.id,u.kind,u.parent_id,u.name,u.body,u.revision,u.updated_at,u.archived,p.name";
                source = $"""
                    FROM community_records u JOIN points p ON p.id=u.parent_id
                    WHERE u.kind='use' AND {PointGridFilter} AND ($status='' OR json_extract(u.body,'$.state')=$status)
                        AND ($q='' OR u.name LIKE $like OR p.name LIKE $like)
                    """;
                id = "u.id";
                ordering = "u.updated_at DESC,u.rowid DESC";
                project = reader =>
                {
                    var use = ReadCommunityRecord(reader);
                    return [use.Id, reader.GetString(8), JsonText(use.Data,"position"), use.Name, PurposeName(use.Data),
                        string.Join("\n", UseFieldValues(use.Data).Select(f => f.Label + "：" + f.Value)
                            .Concat(UseFieldImages(use.Data).Select(f => f.Label + "：已附图片"))),
                        JsonText(use.Data,"contact"), JsonText(use.Data,"phone"), JsonText(use.Data,"startDate"),
                        JsonText(use.Data,"endDate"), JsonText(use.Data,"state")];
                };
                break;
            case "inspections":
                title = "检查台账"; headers = ["编号", "检查日期", "场所", "经营使用", "网格", "检查类型", "检查人", "结果", "问题数", "完成数"];
                select = """
                    n.id,n.inspection_date,n.point_name,n.use_name,n.community_name,n.inspection_type_name,n.inspector,n.result,
                    (SELECT COUNT(*) FROM active_issues x WHERE x.inspection_id=n.id),
                    (SELECT COUNT(*) FROM active_issues x WHERE x.inspection_id=n.id AND x.status='closed')
                    """;
                source = $"""
                    FROM active_inspections n WHERE n.inspection_date BETWEEN $from AND $to AND {InspectionGridFilter}
                        AND ($type='' OR n.inspection_type_id=$type)
                        AND ($status='' OR n.result=$status OR {InspectionRectifySql}=$status)
                        AND ($q='' OR n.point_name LIKE $like OR n.use_name LIKE $like OR n.inspector LIKE $like OR n.notice_number LIKE $like)
                    """;
                id = "n.id";
                ordering = "n.inspection_date DESC,n.rowid DESC";
                project = r => [r.GetString(0), r.GetString(1), r.GetString(2), r.GetString(3), r.GetString(4), r.GetString(5), r.GetString(6),
                    ReportStatus(r.GetString(7)), r.GetInt32(8).ToString(CultureInfo.InvariantCulture), r.GetInt32(9).ToString(CultureInfo.InvariantCulture)];
                break;
            case "issues":
                title = "问题整改台账"; headers = ["编号", "发现日期", "场所", "问题", "整改要求", "责任单位", "整改期限", "状态", "完成日期"];
                select = """
                    x.id,n.inspection_date,n.point_name,x.description,x.requirement,x.responsible_unit,x.deadline,x.status,
                    x.status<>'closed' AND x.deadline<$today,COALESCE(x.closed_date,'')
                    """;
                source = $"""
                    FROM active_issues x JOIN active_inspections n ON n.id=x.inspection_id
                    WHERE n.inspection_date BETWEEN $from AND $to AND {InspectionGridFilter}
                        AND ($status='' OR x.status=$status OR ($status='overdue' AND x.status<>'closed' AND x.deadline<$today))
                        AND ($q='' OR n.point_name LIKE $like OR x.description LIKE $like OR x.responsible_unit LIKE $like)
                    """;
                id = "x.id";
                ordering = "x.deadline,x.rowid";
                project = r => [r.GetString(0), r.GetString(1), r.GetString(2), r.GetString(3), r.GetString(4), r.GetString(5), r.GetString(6),
                    ReportStatus(r.GetString(7)) + (r.GetInt32(8) == 1 ? "（超期）" : ""), r.GetString(9)];
                break;
            case "plans":
                title = "检查安排进度"; headers = ["安排编号", "安排名称", "检查人员", "检查类型", "开始日期", "完成期限", "场所", "网格", "进度", "检查日期"];
                parameters.Add(("$plan", query.PlanId));
                select = "v.id,v.name,v.inspector,v.type_name,v.start_date,v.end_date,v.place_name,v.grid_name,v.state,v.last_date";
                source = PlanProgressSource + " WHERE ($status='' OR v.state=$status)";
                id = "v.id";
                ordering = "v.updated_at DESC,v.plan_order DESC,v.point_order";
                project = r => [r.GetString(0), r.GetString(1), r.GetString(2), r.GetString(3), r.GetString(4), r.GetString(5), r.GetString(6),
                    r.GetString(7), PlanReportStatus(r.GetString(8)), r.GetString(9)];
                break;
            default: throw new ApiException(400, "不支持的台账类型。");
        }

        if (query.Kind is "inspections" or "issues" or "plans")
        {
            var dateLabel = query.Kind switch { "issues" => "发现日期", "plans" => "安排期间", _ => "检查日期" };
            scope = $"{dateLabel}：{(query.From.Length == 0 ? "不限" : query.From)} 至 {(query.To.Length == 0 ? "不限" : query.To)}；" + scope;
        }
        if (search.Length > 0) scope += "；搜索：" + search;
        if (query.TypeId.Length > 0 && query.Kind is "places" or "inspections" or "plans")
            scope += "；类型：" + (query.Kind is "inspections" or "plans"
                ? ListCommunityRecords("inspection-type", includeArchived: true).FirstOrDefault(x => x.Id == query.TypeId)?.Name
                : GetPointTypes().FirstOrDefault(x => x.Id == query.TypeId)?.Name);

        source += LedgerPointSql(query.Ids?.Length ?? 0, id);
        parameters.AddRange(LedgerPointParameters(query.Ids));
        int? total = null;
        var page = 1;
        var pageSize = 0;
        var sql = "SELECT " + select + " " + source + " ORDER BY " + ordering;
        if (query.PageSize > 0)
        {
            using var count = Command("SELECT COUNT(*) " + source, null, [.. parameters]);
            total = Convert.ToInt32(count.ExecuteScalar());
            (page, pageSize) = Paging(query.Page, query.PageSize);
            page = Math.Min(page, Math.Max(1, (int)Math.Ceiling((double)total.Value / pageSize)));
            parameters.Add(("$limit", pageSize));
            parameters.Add(("$offset", (page - 1) * pageSize));
            sql += " LIMIT $limit OFFSET $offset";
        }
        using var command = Command(sql, null, [.. parameters]);
        using var rows = command.ExecuteReader();
        var result = new List<string[]>();
        while (rows.Read()) result.Add(project(rows));
        if (query.Ids is { Length: > 0 }) scope += $"；已勾选 {total ?? result.Count} 条";
        return new(title, scope, headers, [.. result], Total: total ?? result.Count, Page: page, PageSize: pageSize);
    }
}
