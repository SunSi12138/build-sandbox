namespace StreetEcoTool;

public sealed partial class Store
{
    // Use a single bound parameter for an entire subtree, even for a very large grid.
    // UNION also terminates if imported data contains a cycle.
    private const string GridIdsSql = """
        (WITH RECURSIVE subtree(id) AS (
            SELECT id FROM communities WHERE id=$community
            UNION SELECT child.id FROM communities child JOIN subtree ON child.parent_id=subtree.id
        ) SELECT id FROM subtree)
        """;
    private const string PointGridFilter = "($community='' OR p.community_id IN " + GridIdsSql + ")";
    private const string InspectionGridFilter = "($community='' OR n.community_id IN " + GridIdsSql + ")";
    private const string CampaignGridFilter = "($community='' OR c.community_id IN " + GridIdsSql + ")";

    private CommunityDto[] IncludedGrids(string? communityId)
    {
        var grids = GetCommunities();
        if (string.IsNullOrEmpty(communityId)) return grids;
        using var command = Command("SELECT id FROM communities WHERE id IN " + GridIdsSql, null, ("$community", communityId));
        using var rows = command.ExecuteReader();
        var ids = new HashSet<string>(StringComparer.Ordinal);
        while (rows.Read()) ids.Add(rows.GetString(0));
        return grids.Where(x => ids.Contains(x.Id)).ToArray();
    }
}
