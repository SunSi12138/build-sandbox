using Xunit;

namespace StreetEcoTool.Tests;

public sealed class MapFeatureProjectionTests
{
    [Fact]
    public void MapTotalsCountVisitsOnceAndShapeWritesReturnTheLatestPointRevision()
    {
        using var environment = new V2Environment();
        using var store = environment.Open();
        var point = environment.CreatePoint(store);
        store.CreateInspection(new(point.Id, "2024-01-01", "测试人员", "issues", Issues:
            [new("问题甲", "整改甲", "2024-01-02"), new("问题乙", "整改乙", Store.Today)]));
        store.CreateInspection(new(point.Id, Store.Today, "测试人员", "incomplete", IncompleteReason: "未营业"));
        var revision = store.GetMapState().Features.SingleOrDefault(f => f.Id == point.Id)?.Revision ?? 0;
        var saved = store.SaveShape("point", point.Id, new(new("Point", [[88.9, 29.3]]), revision));
        var listed = store.GetMapState().Features.Single(f => f.Id == point.Id);
        foreach (var feature in new[] { saved, listed })
        {
            Assert.Equal(store.GetPoint(point.Id).Revision, feature.PointRevision);
            Assert.Equal(revision + 1, feature.Revision);
            Assert.Equal(2, feature.InspectionCount);
            Assert.Equal("2024-01-01", feature.LastInspectionDate);
            Assert.Equal(2, feature.IssueCount);
            Assert.Equal(2, feature.OpenIssues);
            Assert.Equal(1, feature.OverdueCount);
            Assert.Equal(0, feature.AwaitingReview);
            Assert.Equal(point.Address, feature.Address);
            Assert.Equal(point.TypeId, feature.TypeId);
        }
    }
}
