using Xunit;

namespace StreetEcoTool.Tests;

public sealed class PhotoPairTests
{
    [Fact]
    public void SparsePairsStayWithTheirActionAndInvalidPairsRollBack()
    {
        using var env = new V2Environment();
        using var store = env.Open();
        var point = env.CreatePoint(store);
        string Upload(string phase) => store.UploadPhoto(WordExporterTests.Jpeg(120, 80), phase).Id;
        var a = Upload("site"); var b = Upload("site"); var c = Upload("site");
        var inspection = store.CreateTypedInspection(new(point.Id, Store.Today, "排查人", "issues",
            Issues: [new("一", "清理", Store.Today, PhotoIds: [a, b]), new("二", "清理", Store.Today, PhotoIds: [c])]));
        var issue = inspection.Issues.Single(item => item.Description == "一").Id;
        var after = Upload("after"); var extra = Upload("after");
        Assert.Throws<ApiException>(() => store.RecordFeedback(issue, new(Store.Today, "整改", [after], [new(after, c)])));
        Assert.Equal("pending", store.GetIssueDetail(issue).Issue.Status);
        var result = store.RecordFeedback(issue, new(Store.Today, "整改", [extra, after], [new(after, b)]));
        var action = Assert.Single(result.Actions);
        Assert.Equal(b, action.Photos.Single(photo => photo.Id == after).SitePhotoId);
        Assert.Null(action.Photos.Single(photo => photo.Id == extra).SitePhotoId);
        Assert.Throws<ApiException>(() => store.UpdateIssueAction(issue, action.Id,
            new(Store.Today, "重复", [extra, after], [new(extra, b), new(after, b)])));
        var edited = store.UpdateIssueAction(issue, action.Id, new(Store.Today, "调整", [after], [new(after, a)]));
        Assert.Equal(a, Assert.Single(edited.Actions[0].Photos).SitePhotoId);
        var review = Upload("review");
        var closed = store.ReviewAndClose(issue, new(Store.Today, "通过", [review], [new(review, a)]));
        Assert.Equal(a, Assert.Single(closed.Actions[1].Photos).SitePhotoId);
        V2Environment.AssertForeignKeys(store.DatabasePath);
    }
}
