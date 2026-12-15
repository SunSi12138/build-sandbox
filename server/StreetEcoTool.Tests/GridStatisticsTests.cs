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
}
