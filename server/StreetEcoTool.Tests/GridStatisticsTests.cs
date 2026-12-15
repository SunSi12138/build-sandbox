using Xunit;

namespace StreetEcoTool.Tests;

public sealed class GridStatisticsTests
{
    [Fact]
    public void GridFiltersIncludeAllDescendantsButExcludeOtherBranches()
    {
        using var env = new V2Environment();
        using var store = env.Open();
        var root = env.CreatePoint(store);
        var child = store.SaveCommunity(null, new("子网格", "", root.CommunityId));
        var leaf = store.SaveCommunity(null, new("三级网格", "", child.Id));
        var other = store.SaveCommunity(null, new("相邻网格", ""));
        foreach (var grid in new[] { leaf, other })
        {
            var point = store.SavePoint(null, new(grid.Name, grid.Id, root.TypeId, "测试地址"));
            store.CreateInspection(new(point.Id, Store.Today, "张三", "issues", Issues: [new("占道", "清理", Store.Today)]));
        }
        Assert.Equal(2, store.ListPoints(new(CommunityId: root.CommunityId)).Total);
        Assert.Single(store.ListPoints(new(CommunityId: child.Id)).Items);
        Assert.Single(store.ListInspections(new(CommunityId: root.CommunityId)).Items);
        Assert.Single(store.ListIssues(new(CommunityId: root.CommunityId)).Items);
        Assert.Single(store.GetLedgerIssues(Store.Today, Store.Today, root.CommunityId));
        var summary = store.GetStatistics(Store.Today, Store.Today, root.CommunityId);
        Assert.Equal(3, summary.Grids.Length);
        Assert.Equal(1, summary.Total.Inspections);
        Assert.Equal(1, summary.Grids.Sum(x => x.Inspections));
        foreach (var kind in new[] { "inspections", "issues", "places" })
        {
            var report = store.GetReport(new(kind, CommunityId: child.Id));
            Assert.Single(report.Rows);
            Assert.Contains(leaf.Name, report.Rows[0]);
            Assert.Empty(store.GetReport(new(kind, CommunityId: "unknown")).Rows);
        }
    }

    [Fact]
    public void SelectedPlacesIncludeTemporaryLocationsUnlessExplicitlyFiltered()
    {
        using var env = new V2Environment();
        using var store = env.Open();
        var place = env.CreatePoint(store);
        var inspection = store.CreateInspection(new(null, Store.Today, "张三", "normal",
            NewPoint: new("临时地点", place.CommunityId, place.TypeId, "测试地址")));
        var id = inspection.Inspection.PointId;
        Assert.Single(store.GetReport(new("places")).Rows);
        Assert.Equal(2, store.GetReport(new("places", Temporary: "all")).Rows.Length);
        var selected = Assert.Single(store.GetReport(new("places", Ids: [id])).Rows);
        Assert.Equal(id, selected[0]);
        Assert.Equal("临时", selected[^1]);
        Assert.Empty(store.GetReport(new("places", Ids: [id], Temporary: "false")).Rows);
    }
}
