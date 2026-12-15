using Xunit;

namespace StreetEcoTool.Tests;

public sealed class NearbyPlacesTests
{
    [Fact]
    public void MatchesNameAddressAndExactRadiusWithoutBlockingOrIncludingTheSamePlace()
    {
        using var env = new V2Environment();
        using var store = env.Open();
        var existing = env.CreatePoint(store);
        PointDto Save(string name, string address, double? lon = null, double? lat = null) =>
            store.SavePoint(null, new(name, existing.CommunityId, existing.TypeId, address, Longitude: lon, Latitude: lat));

        var sameName = Save("商铺A", "东街");
        var sameAddress = Save("仓库", "西街");
        var near = Save("附近", "北街", 88, 29.000449);
        Save("稍远", "南街", 88, 29.000450);
        Save("同纬度", "远处", 89, 29);
        var match = store.FindNearbyPlaces(new(" 商铺a ", " 西街 ", 88, 29));
        Assert.Equal(3, match.Total);
        Assert.Equal(sameName.Id, Assert.Single(match.Items, x => x.SameName).Id);
        Assert.Equal(sameAddress.Id, Assert.Single(match.Items, x => x.SameAddress).Id);
        var nearby = Assert.Single(match.Items, x => x.DistanceMeters.HasValue);
        Assert.Equal(near.Id, nearby.Id);
        Assert.Equal(50, nearby.DistanceMeters);
        Assert.Empty(store.FindNearbyPlaces(new("商铺A", ExcludeId: sameName.Id)).Items);
        Assert.Empty(store.FindNearbyPlaces(new()).Items);
        Assert.Throws<ApiException>(() => store.FindNearbyPlaces(new(Longitude: 88)));

        // The warning is advisory. Saving a real second place with the same
        // name and address is still possible, and merged records disappear.
        var second = Save("商铺A", "东街");
        var before = store.FindNearbyPlaces(new("商铺A", "东街"));
        Assert.Equal(2, before.Total);
        store.MergePoints(new(second.Id, sameName.Id, second.Revision, sameName.Revision, "重复场所"));
        Assert.Equal(sameName.Id, Assert.Single(store.FindNearbyPlaces(new("商铺A", "东街")).Items).Id);
    }

    [Fact]
    public void StrongestMatchesAppearFirstAndResultSizeIsBounded()
    {
        using var env = new V2Environment();
        using var store = env.Open();
        var source = env.CreatePoint(store);
        for (var i = 0; i < 8; i++)
            store.SavePoint(null, new(source.Name, source.CommunityId, source.TypeId, "其他地址" + i));
        var result = store.FindNearbyPlaces(new(source.Name, source.Address));
        Assert.Equal(9, result.Total);
        Assert.Equal(5, result.Items.Length);
        Assert.Equal(source.Id, result.Items[0].Id);
        Assert.True(result.Items[0].SameName && result.Items[0].SameAddress);
    }
}
