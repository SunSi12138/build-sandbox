using Xunit;

namespace StreetEcoTool.Tests;

public sealed class CommunityPhotoPairTests
{
    [Fact]
    public void OnlyOriginalSitePhotosCanBePairedAndFailedBatchesAreAtomic()
    {
        using var env = new V2Environment();
        using var store = env.Open();
        var point = env.CreatePoint(store);
        string Upload(string phase) => store.UploadPhoto(WordExporterTests.Jpeg(120, 80), phase).Id;
        var first = Upload("site");
        var second = Upload("site");
        var shared = Upload("site");
        var inspection = store.CreateInspection(new(point.Id, Store.Today, "检查人", "issues",
            Issues: [new("一", "清理", Store.Today, PhotoIds: [first]), new("二", "清理", Store.Today, PhotoIds: [second])],
            PhotoIds: [shared]));
        var issue = inspection.Issues.Single(x => x.Description == "一");
        var other = inspection.Issues.Single(x => x.Description == "二");
        var progress = Upload("site");
        var changed = store.OperateIssue(issue.Id, new("progress", Store.Today, "跟进", PhotoIds: [progress], Revision: issue.Revision));
        Assert.True(changed.Photos.Single(x => x.Id == progress).IsOperation);
        Assert.False(changed.Photos.Single(x => x.Id == first).IsOperation);
        var revision = changed.Issue.Revision;
        var after = Upload("after");
        var extra = Upload("after");
        var otherAfter = Upload("after");
        foreach (var invalid in new[] { second, progress, after })
        {
            Assert.Throws<ApiException>(() => store.RecordInspectionFeedback(inspection.Inspection.Id, new(Store.Today, [
                new(other.Id, "已整改", [otherAfter], other.Revision, [new(otherAfter, second)]),
                new(issue.Id, "已整改", [after], revision, [new(after, invalid)])
            ])));
            Assert.Empty(store.GetIssueDetail(other.Id).Actions);
            Assert.Equal("pending", store.GetIssueDetail(issue.Id).Issue.Status);
        }
        Assert.Throws<ApiException>(() => store.RecordFeedback(issue.Id,
            new(Store.Today, "重复", [after, extra], revision, [new(after, first), new(extra, first)])));
        Assert.Throws<ApiException>(() => store.RecordFeedback(issue.Id,
            new(Store.Today, "重复", [after], revision, [new(after, first), new(after, shared)])));
        var result = store.RecordFeedback(issue.Id, new(Store.Today, "反馈", [extra, after], revision, [new(after, shared)]));
        var photos = Assert.Single(result.Actions).Photos;
        Assert.Equal(shared, photos.Single(x => x.Id == after).SitePhotoId);
        Assert.Null(photos.Single(x => x.Id == extra).SitePhotoId);
        var review = Upload("review");
        var closed = store.ReviewAndClose(issue.Id, new(Store.Today, "通过", [review], result.Issue.Revision, [new(review, shared)]));
        Assert.Equal(shared, Assert.Single(closed.Actions[1].Photos).SitePhotoId);
        var reopened = store.ReturnIssue(issue.Id, new("继续整改", closed.Issue.Revision));
        var next = Upload("after");
        var secondRound = store.RecordFeedback(issue.Id, new(Store.Today, "补充", [next], reopened.Issue.Revision, [new(next, shared)]));
        Assert.Equal(3, secondRound.Photos.Count(photo => photo.SitePhotoId == shared));
        Assert.Equal(4, secondRound.Actions.Length);
        V2Environment.AssertForeignKeys(store.DatabasePath);
    }
}
