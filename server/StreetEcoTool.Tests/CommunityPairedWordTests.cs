using System.Globalization;
using System.IO.Compression;
using System.Xml.Linq;
using Xunit;

namespace StreetEcoTool.Tests;

public sealed class CommunityPairedWordTests
{
    private static readonly XNamespace W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";
    private static readonly XNamespace R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";

    [Fact]
    public void ExportsKeepSparsePairsSupplementalPhotosAndBackdatedRoundsSeparate()
    {
        using var env = new V2Environment();
        using var store = env.Open();
        var point = env.CreatePoint(store);
        var today = Store.Today;
        var yesterday = DateOnly.ParseExact(today, "yyyy-MM-dd", CultureInfo.InvariantCulture)
            .AddDays(-1).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
        string Upload(string phase) => store.UploadPhoto(WordExporterTests.Jpeg(120, 80), phase).Id;
        var first = Upload("site");
        var second = Upload("site");
        var shared = Upload("site");
        var inspection = store.CreateInspection(new(point.Id, yesterday, "检查人", "issues",
            Issues: [new("问题", "清理", today, PhotoIds: [first, second])], PhotoIds: [shared]));
        var issue = Assert.Single(inspection.Issues);
        var extra = Upload("after");
        var after = Upload("after");
        var result = store.RecordFeedback(issue.Id, new(today, "初次", [extra, after], issue.Revision, [new(after, second)]));
        var returned = store.ReturnIssue(issue.Id, new("继续", result.Issue.Revision));
        var next = Upload("after");
        var secondRound = store.RecordFeedback(issue.Id, new(yesterday, "补录", [next], returned.Issue.Revision, [new(next, shared)]));
        var review = Upload("review");
        store.ReviewAndClose(issue.Id, new(today, "通过", [review], secondRound.Issue.Revision, [new(review, shared)]));

        var id = inspection.Inspection.Id;
        CheckDocument(store.ExportRectificationWord(id), true, today, yesterday);
        CheckDocument(store.ExportLedgerWord(yesterday, today, includePhotos: true), true, today, yesterday);
        CheckDocument(store.ExportInspectionWord(id, false), false, today, yesterday);
    }

    private static void CheckDocument(WordDownload file, bool showEmptyCell, string today, string yesterday)
    {
        using var archive = ZipFile.OpenRead(file.FilePath);
        using var stream = archive.GetEntry("word/document.xml")!.Open();
        var document = XDocument.Load(stream);
        var tables = document.Descendants(W + "tbl").ToArray();
        XElement Comparison(string heading) => Assert.Single(tables, table =>
            table.Value.Contains(heading, StringComparison.Ordinal) && table.Value.Contains("整改前", StringComparison.Ordinal));
        static XElement[] PhotoRows(XElement table) => table.Elements(W + "tr")
            .Where(row => row.Descendants(W + "drawing").Any()).ToArray();
        static string FirstPhoto(XElement row) => row.Descendants().Attributes(R + "embed").First().Value;

        var first = PhotoRows(Comparison("第 1 次反馈 · " + today));
        if (showEmptyCell)
        {
            Assert.Equal(2, first.Length);
            Assert.Empty(first[0].Elements(W + "tc").Last().Descendants(W + "drawing"));
        }
        Assert.Equal(2, first[^1].Descendants(W + "drawing").Count());
        var supplement = Assert.Single(tables, table => table.Value.Contains("补充照片", StringComparison.Ordinal));
        Assert.Single(supplement.Descendants(W + "drawing"));
        var next = Assert.Single(PhotoRows(Comparison("第 2 次反馈 · " + yesterday)));
        var review = Assert.Single(PhotoRows(Comparison("第 1 次复查 · " + today)));
        Assert.Equal(2, next.Descendants(W + "drawing").Count());
        Assert.Equal(2, review.Descendants(W + "drawing").Count());
        Assert.Equal(FirstPhoto(next), FirstPhoto(review));
        Assert.NotEqual(FirstPhoto(first[^1]), FirstPhoto(next));
    }
}
