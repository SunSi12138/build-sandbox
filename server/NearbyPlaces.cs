using System.Text.Json.Serialization;

namespace StreetEcoTool;

public sealed record NearbyPlacesRequest(string? Name = null, string? Address = null, double? Longitude = null,
    double? Latitude = null, string? ExcludeId = null);
public sealed record NearbyPlaceMatch(string Id, string Name, string Address, string CommunityName, bool Disabled,
    bool Temporary, bool SameName, bool SameAddress, int? DistanceMeters);
public sealed record NearbyPlacesResult(int Total, NearbyPlaceMatch[] Items);

[JsonSourceGenerationOptions(PropertyNamingPolicy = JsonKnownNamingPolicy.CamelCase)]
[JsonSerializable(typeof(NearbyPlacesRequest))]
[JsonSerializable(typeof(NearbyPlacesResult))]
public partial class NearbyPlacesJsonContext : JsonSerializerContext;

public sealed partial class Store
{
    private const double NearbyRadiusMeters = 50;
    private const double MeanEarthRadiusMeters = 6_371_008.8;
    private const double RadiansPerDegree = Math.PI / 180;

    private static double PlaceDistanceMeters(double lon, double lat, double otherLon, double otherLat)
    {
        var y = Math.Sin((lat - otherLat) * RadiansPerDegree / 2);
        var x = Math.Sin((lon - otherLon) * RadiansPerDegree / 2);
        var a = y * y + x * x * Math.Cos(lat * RadiansPerDegree) * Math.Cos(otherLat * RadiansPerDegree);
        return 2 * MeanEarthRadiusMeters * Math.Asin(Math.Sqrt(Math.Clamp(a, 0, 1)));
    }

    public NearbyPlacesResult FindNearbyPlaces(NearbyPlacesRequest request)
    {
        var name = Text(request.Name, "场所名称", 200);
        var address = Text(request.Address, "详细地址", 1000);
        var excludeId = Text(request.ExcludeId, "场所编号", 100);
        var (lon, lat) = ValidateCoordinates(request.Longitude, request.Latitude);
        if (name.Length == 0 && address.Length == 0 && lat is null) return new(0, []);

        // Latitude gives an indexable candidate band at all longitudes. Check
        // the exact spherical distance before rounding the display value.
        const double latitudeDelta = NearbyRadiusMeters / MeanEarthRadiusMeters / RadiansPerDegree;
        var matches = new List<NearbyPlaceMatch>();
        lock (_gate)
        {
            using var command = Command("""
                SELECT p.id,p.name,p.address,c.name,p.disabled,p.temporary,p.longitude,p.latitude,
                    p.name=$name COLLATE NOCASE,p.address=$address COLLATE NOCASE
                FROM points p JOIN communities c ON c.id=p.community_id
                WHERE p.rowid IN (
                    SELECT rowid FROM points WHERE name=$name COLLATE NOCASE
                    UNION ALL SELECT rowid FROM points WHERE address=$address COLLATE NOCASE
                    UNION ALL SELECT rowid FROM points WHERE latitude BETWEEN $min AND $max
                )
                    AND p.id<>$exclude
                    AND NOT EXISTS (SELECT 1 FROM community_records r WHERE r.kind='point-merge' AND r.parent_id=p.id);
                """, null, ("$name", name), ("$address", address), ("$exclude", excludeId),
                ("$min", lat - latitudeDelta), ("$max", lat + latitudeDelta));
            using var rows = command.ExecuteReader();
            while (rows.Read())
            {
                var sameName = name.Length > 0 && rows.GetBoolean(8);
                var sameAddress = address.Length > 0 && rows.GetBoolean(9);
                int? distance = null;
                if (lon.HasValue && lat.HasValue && !rows.IsDBNull(6) && !rows.IsDBNull(7))
                {
                    var meters = PlaceDistanceMeters(lon.Value, lat.Value, rows.GetDouble(6), rows.GetDouble(7));
                    if (meters <= NearbyRadiusMeters) distance = (int)Math.Round(meters);
                }
                if (!sameName && !sameAddress && distance is null) continue;
                matches.Add(new(rows.GetString(0), rows.GetString(1), rows.GetString(2), rows.GetString(3),
                    rows.GetBoolean(4), rows.GetBoolean(5), sameName, sameAddress, distance));
            }
        }
        var items = matches.OrderByDescending(x => x.SameName && x.SameAddress)
            .ThenByDescending(x => x.SameName || x.SameAddress)
            .ThenBy(x => x.DistanceMeters ?? int.MaxValue)
            .ThenBy(x => x.Disabled).ThenBy(x => x.Id, StringComparer.Ordinal).Take(5).ToArray();
        return new(matches.Count, items);
    }

    public void MapNearbyPlaces(WebApplication app)
    {
        RequestDelegate nearby = async context => await Api.Write(context,
            FindNearbyPlaces(await Api.Read(context, NearbyPlacesJsonContext.Default.NearbyPlacesRequest)),
            NearbyPlacesJsonContext.Default.NearbyPlacesResult);
        app.MapPost("/api/points/nearby", nearby);
    }
}
