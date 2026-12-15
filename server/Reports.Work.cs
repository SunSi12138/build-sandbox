using System.Globalization;

namespace StreetEcoTool;

public sealed partial class Store
{
    private ReportDto WorkReport(ReportQuery query, string gridName)
    {
        if (query.Ids is { Length: > 0 } || query.Status.Length > 0 || query.TypeId.Length > 0 ||
            query.Search.Length > 0 || query.PlanId.Length > 0 || query.Temporary.Length > 0)
            throw new ApiException(400, "综合工作报告仅支持日期和网格筛选。");
        var data = GetStatistics(query.From, query.To, query.CommunityId);
        var total = data.Total;
        var scope = $"检查日期：{data.From} 至 {data.To}；网格：{gridName}。检查按当时所属网格归集，场所和整改进度按当前状态统计。";
        static string Number(int n) => n.ToString(CultureInfo.InvariantCulture);
        static string[] Progress(StatisticsRow row) =>
            [row.Name, Number(row.Inspections), Number(row.Incomplete), Number(row.Issues),
             Number(row.Pending), Number(row.Awaiting), Number(row.Closed), Number(row.Overdue), Number(row.Returned), Number(row.Repeated)];
        string[] progress = ["检查次数", "未完成", "问题", "待整改", "待复查", "已完成", "超期", "曾退回", "重复整改"];
        ReportSection[] sections =
        [
            new("工作概况", ["项目", "情况"], [
                ["场所", $"在用常态 {total.Places} 处，在用临时 {total.TemporaryPlaces} 处，停用 {total.DisabledPlaces} 处。"],
                ["覆盖", $"常态场所已查 {total.CheckedPlaces} 处，覆盖率 {total.Coverage}。同一场所去重，未完成和调入当前网格前的检查不计覆盖。"],
                ["检查", $"共 {total.Inspections} 次，完成 {total.Inspections - total.Incomplete} 次，未完成 {total.Incomplete} 次。"],
                ["整改", $"发现 {total.Issues} 个问题，已完成 {total.Closed} 个，待整改 {total.Pending} 个，待复查 {total.Awaiting} 个。其中未完成且超期 {total.Overdue} 个。"],
                ["跟进", $"曾退回 {total.Returned} 个，至少反馈两次的重复整改问题 {total.Repeated} 个。两项分别按问题去重。"]
            ]),
            new("直属场所覆盖", ["名称", "在用常态", "已查常态", "覆盖率", "在用临时", "已查临时", "停用", "已查停用"],
                data.Grids.Select(x => new[] { x.Name, Number(x.Places), Number(x.CheckedPlaces), x.Coverage,
                    Number(x.TemporaryPlaces), Number(x.CheckedTemporary), Number(x.DisabledPlaces), Number(x.CheckedDisabled) }).ToArray()),
            new("按网格", ["名称", .. progress], data.Grids.Select(Progress).ToArray()),
            new("按检查类型", ["检查类型", .. progress], data.Types.Select(Progress).ToArray()),
            WorkFollowUp(data, query.CommunityId),
            RecurringFindings(data, query.CommunityId)
        ];

        // Keep complete, rectangular rows for Excel even though Word uses sections of varying widths.
        var headings = new[] { "版块", "序号", "名称", "指标", "内容" };
        var rows = new List<string[]>();
        foreach (var section in sections)
            for (var index = 0; index < section.Rows.Length; index++)
            {
                var row = section.Rows[index];
                for (var i = 1; i < row.Length; i++)
                    rows.Add([section.Title, Number(index + 1), row[0], section.Headers[i], row[i]]);
            }
        return new("综合工作报告", scope, headings, [.. rows], sections);
    }

    private ReportSection WorkFollowUp(StatisticsDto data, string grid)
    {
        using var command = Command($"""
            SELECT n.point_name,n.use_name,n.community_name,x.description,x.deadline,x.status,
                (SELECT COUNT(*) FROM issue_actions a WHERE a.issue_id=x.id AND a.kind='feedback') AS feedbacks
            FROM active_inspections n JOIN active_issues x ON x.inspection_id=n.id
            WHERE n.inspection_date BETWEEN $from AND $to AND {InspectionGridFilter}
                AND x.status<>'closed'
            ORDER BY x.deadline,feedbacks DESC,n.point_name,x.id LIMIT 20
            """, null, ("$from", data.From), ("$to", data.To), ("$community", grid));
        using var reader = command.ExecuteReader();
        var rows = new List<string[]>();
        while (reader.Read())
        {
            var place = reader.GetString(0) + (reader.GetString(1).Length > 0 ? " · " + reader.GetString(1) : "");
            var deadline = reader.GetString(4);
            rows.Add([place, reader.GetString(2), reader.GetString(3), deadline,
                ReportStatus(reader.GetString(5)) + (string.CompareOrdinal(deadline, Today) < 0 ? "（超期）" : ""),
                reader.GetInt32(6).ToString(CultureInfo.InvariantCulture)]);
        }
        return new("未完成整改（按期限列前 20 条）", ["名称", "网格", "问题", "期限", "状态", "反馈次数"], [.. rows]);
    }

    private ReportSection RecurringFindings(StatisticsDto data, string grid)
    {
        // Different tenants and multiple entries in one inspection do not constitute a recurrence.
        using var command = Command($"""
            SELECT p.name,MAX(n.use_name),TRIM(x.description),COUNT(DISTINCT n.id) AS visits,
                MAX(n.inspection_date) AS last_seen
            FROM active_inspections n JOIN points p ON p.id=n.point_id JOIN active_issues x ON x.inspection_id=n.id
            WHERE n.inspection_date BETWEEN $from AND $to AND {InspectionGridFilter}
            GROUP BY n.point_id,n.use_id,TRIM(x.description)
            HAVING COUNT(DISTINCT n.id)>1
            ORDER BY visits DESC,last_seen DESC,p.name,n.point_id,n.use_id,TRIM(x.description) LIMIT 20
            """, null, ("$from", data.From), ("$to", data.To), ("$community", grid));
        using var reader = command.ExecuteReader();
        var rows = new List<string[]>();
        while (reader.Read()) rows.Add([reader.GetString(0), reader.GetString(1), reader.GetString(2),
            reader.GetInt32(3).ToString(CultureInfo.InvariantCulture), reader.GetString(4)]);
        return new("重复发现（同场所、同经营使用、同描述，跨检查次数前 20 项）",
            ["名称", "经营使用", "问题", "发现次数", "最近发现"], [.. rows]);
    }
}
