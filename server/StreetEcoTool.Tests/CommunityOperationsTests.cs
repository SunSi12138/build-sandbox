using Xunit;

namespace StreetEcoTool.Tests;

public sealed class CommunityOperationsTests
{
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
