namespace StreetEcoTool;

public sealed partial class Store
{
    private readonly record struct PlaceCounts(int Regular, int Temporary, int Disabled);

    private Dictionary<string, PlaceCounts> PlaceInventory(string grid)
    {
        using var command = Command($"""
            SELECT p.community_id,
                COUNT(*) FILTER (WHERE p.disabled=0 AND p.temporary=0),
                COUNT(*) FILTER (WHERE p.disabled=0 AND p.temporary=1),
                COUNT(*) FILTER (WHERE p.disabled=1)
            FROM points p WHERE {PointGridFilter} GROUP BY p.community_id
            """, null, ("$community", grid));
        using var rows = command.ExecuteReader();
        var counts = new Dictionary<string, PlaceCounts>(StringComparer.Ordinal);
        while (rows.Read()) counts.Add(rows.GetString(0), new(rows.GetInt32(1), rows.GetInt32(2), rows.GetInt32(3)));
        return counts;
    }

    // Each issue, then each inspection, contributes exactly once regardless of action count.
    // Attribute activity to the original grid, but only cover places still in that grid.
    private const string StatisticsSql = $"""
        WITH selected AS (
            SELECT n.id,n.community_id,n.inspection_type_id,n.inspection_type_name,n.result,n.point_id,
                n.result<>'incomplete' AND p.community_id=n.community_id AS checked,p.temporary,p.disabled
            FROM active_inspections n JOIN points p ON p.id=n.point_id
            WHERE n.inspection_date BETWEEN $from AND $to AND {InspectionGridFilter}
        ), actions AS (
            SELECT x.inspection_id,x.id,x.status,x.deadline,
                COUNT(*) FILTER (WHERE a.kind='feedback') AS feedbacks,
                COUNT(*) FILTER (WHERE a.kind='return') AS returns
            FROM selected s JOIN active_issues x ON x.inspection_id=s.id
            LEFT JOIN issue_actions a ON a.issue_id=x.id GROUP BY x.id
        ), progress AS (
            SELECT inspection_id, COUNT(*) AS issues,
                COUNT(*) FILTER (WHERE status='closed') AS closed,
                COUNT(*) FILTER (WHERE status='feedback') AS awaiting,
                COUNT(*) FILTER (WHERE status<>'closed' AND deadline<$today) AS overdue,
                COUNT(*) FILTER (WHERE feedbacks>=2) AS repeated,
                COUNT(*) FILTER (WHERE returns>0) AS returned
            FROM actions GROUP BY inspection_id
        ), dimensions(axis) AS (VALUES('all'),('grid'),('type'))
        SELECT d.axis,
            CASE d.axis WHEN 'grid' THEN s.community_id WHEN 'type' THEN s.inspection_type_id ELSE 'all' END AS group_id,
            MAX(s.inspection_type_name),
            COUNT(DISTINCT CASE WHEN s.checked AND s.disabled=0 AND s.temporary=0 THEN s.point_id END),
            COUNT(DISTINCT CASE WHEN s.checked AND s.disabled=0 AND s.temporary=1 THEN s.point_id END),
            COUNT(DISTINCT CASE WHEN s.checked AND s.disabled=1 THEN s.point_id END),
            COUNT(*), COUNT(*) FILTER (WHERE s.result='incomplete'),
            COALESCE(SUM(p.issues),0), COALESCE(SUM(p.closed),0), COALESCE(SUM(p.awaiting),0), COALESCE(SUM(p.overdue),0), COALESCE(SUM(p.repeated),0), COALESCE(SUM(p.returned),0)
        FROM selected s LEFT JOIN progress p ON p.inspection_id=s.id CROSS JOIN dimensions d
        GROUP BY d.axis,group_id ORDER BY d.axis,group_id
        """;

    private StatisticsDto AggregateStatistics(string start, string end, string grid)
    {
        var inventory = PlaceInventory(grid);
        var grids = IncludedGrids(grid);
        StatisticsRow Empty(string id, string name, PlaceCounts counts) =>
            new(id, name, counts.Regular, 0, 0, 0, 0, 0, 0, counts.Temporary, counts.Disabled);
        var total = Empty("all", "合计", new(inventory.Values.Sum(x => x.Regular), inventory.Values.Sum(x => x.Temporary), inventory.Values.Sum(x => x.Disabled)));
        var groups = grids.ToDictionary(x => x.Id, x => Empty(x.Id, x.Name, inventory.GetValueOrDefault(x.Id)));
        var types = new List<StatisticsRow>();
        using var command = Command(StatisticsSql, null, ("$community", grid), ("$from", start), ("$to", end), ("$today", Today));
        using var rows = command.ExecuteReader();
        while (rows.Read())
        {
            var axis = rows.GetString(0);
            var id = rows.GetString(1);
            var baseline = axis switch
            {
                "all" => total,
                "grid" => groups[id],
                _ => Empty(id, rows.GetString(2).Length == 0 ? "未分类" : rows.GetString(2), default)
            };
            var result = baseline with
            {
                CheckedPlaces = rows.GetInt32(3), CheckedTemporary = rows.GetInt32(4), CheckedDisabled = rows.GetInt32(5),
                Inspections = rows.GetInt32(6), Incomplete = rows.GetInt32(7),
                Issues = rows.GetInt32(8), Closed = rows.GetInt32(9), Awaiting = rows.GetInt32(10),
                Overdue = rows.GetInt32(11), Repeated = rows.GetInt32(12), Returned = rows.GetInt32(13)
            };
            if (axis == "all") total = result;
            else if (axis == "grid") groups[id] = result;
            else types.Add(result);
        }
        return new(start, end, total, grids.Select(x => groups[x.Id]).ToArray(), types.OrderBy(x => x.Name, StringComparer.Ordinal).ToArray());
    }
}
