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

    [Fact]
    public void CoverageDeduplicatesCompletedRegularPlacesAndSeparatesDisabledAndTemporary()
    {
        using var env = new V2Environment();
        using var store = env.Open();
        var place = env.CreatePoint(store);
        var inactive = store.SavePoint(null, new("已停用", place.CommunityId, place.TypeId, "地址"));
        var unfinished = store.SavePoint(null, new("未完成", place.CommunityId, place.TypeId, "地址"));
        foreach (var id in new[] { place.Id, place.Id, inactive.Id })
            store.CreateInspection(new(id, Store.Today, "张三", "normal"));
        store.SetPointDisabled(inactive.Id, new(true, store.GetPoint(inactive.Id).Revision));
        store.CreateInspection(new(unfinished.Id, Store.Today, "张三", "incomplete", IncompleteReason: "未开门"));
        store.CreateInspection(new(null, Store.Today, "张三", "normal", NewPoint: new("临时", place.CommunityId, place.TypeId, "地址")));
        var summary = store.GetStatistics(Store.Today, Store.Today, place.CommunityId);
        Assert.Equal(5, summary.Total.Inspections);
        Assert.Equal(1, summary.Total.Incomplete);
        Assert.Equal(2, summary.Total.Places);
        Assert.Equal(1, summary.Total.CheckedPlaces);
        Assert.Equal("50%", summary.Total.Coverage);
        Assert.Equal(1, summary.Total.TemporaryPlaces);
        Assert.Equal(1, summary.Total.CheckedTemporary);
        Assert.Equal(1, summary.Total.DisabledPlaces);
        Assert.Equal(1, summary.Total.CheckedDisabled);
        Assert.Equal("—", Assert.Single(summary.Types).Coverage);
    }

    [Fact]
    public void RepeatedFeedbackAndReturnsCountOncePerIssue()
    {
        using var env = new V2Environment();
        using var store = env.Open();
        var place = env.CreatePoint(store);
        var inspection = store.CreateInspection(new(place.Id, Store.Today, "张三", "issues",
            Issues: [new("占道", "清理", Store.Today), new("堆积", "清理", Store.Today)]));
        var id = inspection.Issues[0].Id;
        for (int i = 0; i < 3; i++)
        {
            if (i > 0) store.ReturnIssue(id, new("继续清理", store.GetIssue(id).Revision));
            store.RecordFeedback(id, new(Store.Today, "已清理", Revision: store.GetIssue(id).Revision));
        }
        var total = store.GetStatistics(Store.Today, Store.Today, "").Total;
        Assert.Equal(1, total.Inspections);
        Assert.Equal(2, total.Issues);
        Assert.Equal(1, total.Awaiting);
        Assert.Equal(1, total.Pending);
        Assert.Equal(1, total.Returned);
        Assert.Equal(1, total.Repeated);
    }

    [Fact]
    public void WorkReportLimitsOpenAndRecurringFindingsToTheRequestedPeriodAndGrid()
    {
        using var env = new V2Environment();
        using var store = env.Open();
        var place = env.CreatePoint(store);
        var other = store.SaveCommunity(null, new("其他网格", ""));
        var outside = store.SavePoint(null, new("外部场所", other.Id, place.TypeId, "地址"));
        foreach (var id in new[] { place.Id, place.Id, outside.Id, outside.Id })
            store.CreateInspection(new(id, Store.Today, "张三", "issues", Issues: [new("堆积", "清理", Store.Today)]));
        var query = new ReportQuery("work", Store.Today, Store.Today, place.CommunityId);
        var report = store.GetReport(query);
        var sections = Assert.IsType<ReportSection[]>(report.Sections);
        Assert.Equal(2, sections.Single(x => x.Title.StartsWith("未完成整改", StringComparison.Ordinal)).Rows.Length);
        var repeat = Assert.Single(sections.Single(x => x.Title.StartsWith("重复发现", StringComparison.Ordinal)).Rows);
        Assert.Equal(place.Name, repeat[0]);
        Assert.Equal("2", repeat[3]);
        Assert.All(report.Rows, row => Assert.Equal(report.Headers.Length, row.Length));
        Assert.DoesNotContain(report.Rows, row => row.Contains(outside.Name));
        var empty = store.GetReport(query with { From = "2010-01-01", To = "2010-01-01" });
        Assert.Empty(empty.Sections!.Last().Rows);
        Assert.Throws<ApiException>(() => store.GetReport(query with { Ids = [place.Id] }));
    }

    [Fact]
    public void ReportPreviewPaginatesAfterFilteringAndExportsAcrossPages()
    {
        using var env = new V2Environment();
        using var store = env.Open();
        var place = env.CreatePoint(store);
        foreach (var inspector in new[] { "甲", "甲", "乙", "甲" })
            store.CreateInspection(new(place.Id, Store.Today, inspector, "issues", Issues: [new("堆积", "清理", Store.Today)]));
        var query = new ReportQuery("inspections", Search: "甲", PageSize: 2);
        var first = store.GetReport(query);
        var second = store.GetReport(query with { Page = 2 });
        Assert.Equal(3, first.Total);
        Assert.Equal(2, first.Rows.Length);
        Assert.Single(second.Rows);
        Assert.Equal(2, store.GetReport(query with { Page = 10 }).Page);
        var selected = new[] { first.Rows[0][0], second.Rows[0][0] };
        var export = store.GetReport(query with { PageSize = 0, Ids = selected });
        Assert.Equal(selected, export.Rows.Select(row => row[0]).ToArray());
        var issues = store.GetReport(new("issues", Status: "pending", Page: 2, PageSize: 3));
        Assert.Equal(4, issues.Total);
        Assert.Single(issues.Rows);
    }

    [Fact]
    public void DashboardKeepsFullCountsButCapsSamplesAndHonorsReferenceDate()
    {
        using var env = new V2Environment();
        using var store = env.Open();
        var place = env.CreatePoint(store);
        for (int i = 0; i < 9; i++)
        {
            store.SavePoint(null, new($"周查{i}", place.CommunityId, place.TypeId, "地址", Frequency: "weekly"));
            store.CreateInspection(new(place.Id, Store.Today, "张三", "issues", Issues: [new("堆积", "清理", Store.Today)]));
        }
        var dashboard = store.GetDashboard();
        Assert.Equal(9, dashboard.DueSoon.Count);
        Assert.Equal(8, dashboard.DueSoon.Items.Length);
        Assert.Equal(5, dashboard.Todos!.Length);
        Assert.Equal(store.ListPoints(new(Missed: true)).Total, dashboard.MissedInspections.Count);
        Assert.Equal(5, dashboard.MissedInspections.Items.Length);
        var tomorrow = DateOnly.ParseExact(Store.Today, "yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture).AddDays(1);
        Assert.Equal(9, store.GetDashboard(tomorrow).Overdue.Count);
    }

    [Fact]
    public void PlanReportRequiresMatchingTypeAndCompleteInspectionAndDeduplicatesPlaces()
    {
        using var env = new V2Environment();
        using var store = env.Open();
        var place = env.CreatePoint(store);
        var type = store.ListCommunityRecords("inspection-type")[0].Id;
        var other = store.ListCommunityRecords("inspection-type")[1].Id;
        using var body = System.Text.Json.JsonDocument.Parse($$"""
            {"inspector":"张三","from":"{{Store.Today}}","to":"{{Store.Today}}","typeId":"{{type}}","pointIds":["{{place.Id}}","{{place.Id}}"]}
            """);
        var plan = store.SaveCommunityRecord("plan", null, new("", "周查安排", body.RootElement));
        var query = new ReportQuery("plans", PlanId: plan.Id);
        store.CreateInspection(new(place.Id, Store.Today, "张三", "normal", InspectionTypeId: other));
        store.CreateInspection(new(place.Id, Store.Today, "张三", "incomplete", InspectionTypeId: type, IncompleteReason: "未开门"));
        Assert.Equal("待检查", Assert.Single(store.GetReport(query).Rows)[8]);
        Assert.Empty(store.GetPlanCompletions());
        store.CreateInspection(new(place.Id, Store.Today, "张三", "normal", InspectionTypeId: type));
        Assert.Empty(store.GetReport(query with { Status = "pending" }).Rows);
        Assert.Equal(Store.Today, Assert.Single(store.GetReport(query with { Status = "completed" }).Rows)[9]);
        Assert.Equal(new PlanCompletion(plan.Id, place.Id, Store.Today), Assert.Single(store.GetPlanCompletions()));
    }
}
