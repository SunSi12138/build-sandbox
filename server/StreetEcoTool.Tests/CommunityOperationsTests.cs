using Xunit;

namespace StreetEcoTool.Tests;

public sealed class CommunityOperationsTests
{
    [Fact]
    public async Task AttachmentsAndTagsSurviveFullRestore()
    {
        using var env = new V2Environment();
        using var store = env.Open();
        var p = env.CreatePoint(store);
        var tag = store.CreateTag("档案齐全");
        store.SaveTags("point", p.Id, new([tag.Id], 0));
        byte[] bytes = "社区档案"u8.ToArray();
        var file = store.SavePlaceFile(p.Id, "资料.txt", bytes);
        Assert.Throws<ApiException>(() => store.SavePlaceFile(p.Id, "资料.txt", []));
        Assert.Throws<ApiException>(() => store.GetPlaceFile("other", file.Id));
        Assert.Throws<ApiException>(() => store.DeletePoint(p.Id));
        using var input = File.OpenRead(store.CreateBackupZip());
        var preview = await store.PrepareRestoreAsync(input, CancellationToken.None);
        store.DeletePlaceFile(p.Id, file.Id);
        store.DeletePoint(p.Id);
        Assert.True(store.Restore(new(preview.Token, true)).Ok);
        Assert.Equal(tag, Assert.Single(store.RecordTags("point", p.Id).Tags));
        Assert.Equal(file, Assert.Single(store.ListPlaceFiles(p.Id)));
        Assert.Equal(bytes, store.GetPlaceFile(p.Id, file.Id).Content);
    }

    [Fact]
    public void TagAssociationsAreAtomicVersionedAndRemovedOnDelete()
    {
        using var env = new V2Environment();
        using var store = env.Open();
        var p = env.CreatePoint(store);
        var tag = store.CreateTag(" 商户 ");
        Assert.Equal(tag, store.CreateTag("商户"));
        var result = store.SaveTags("point", p.Id, new([tag.Id, tag.Id], 0));
        Assert.Single(result.Tags);
        Assert.Equal(p.Id, Assert.Single(store.TaggedRecords(tag.Id)).Id);
        Assert.Throws<ApiException>(() => store.SaveTags("point", p.Id, new([], 0)));
        Assert.Throws<ApiException>(() => store.SaveTags("point", p.Id, new(["unknown"], result.Revision)));
        Assert.Equal(tag, Assert.Single(store.RecordTags("point", p.Id).Tags));
        store.DeletePoint(p.Id);
        Assert.Empty(store.TaggedRecords(tag.Id));
        V2Environment.AssertForeignKeys(store.DatabasePath);
    }

    [Fact]
    public void StaleGridBatchRollsBackAllPlacesAndHistory()
    {
        using var env = new V2Environment();
        using var store = env.Open();
        var first = env.CreatePoint(store);
        var other = store.SavePoint(null, new("第二场所", first.CommunityId, first.TypeId, "测试地址"));
        var target = store.SaveCommunity(null, new("目标网格", ""));
        var firstItem = new GridTarget(first.Id, first.Revision);
        Assert.Throws<ApiException>(() => store.MovePlaces(new(target.Id, [firstItem, new(other.Id, -1)])));
        Assert.Equal(first.Revision, store.GetPoint(first.Id).Revision);
        Assert.Equal(first.CommunityId, store.GetPoint(first.Id).CommunityId);
        store.MovePlaces(new(target.Id, [firstItem, new(other.Id, other.Revision)]));
        Assert.Equal(target.Id, store.GetPoint(first.Id).CommunityId);
        Assert.Equal(target.Id, store.GetPoint(other.Id).CommunityId);
        Assert.Equal(first.Revision + 1, store.GetPoint(first.Id).Revision);
    }
}
