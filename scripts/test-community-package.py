import runpy
import tempfile
import unittest
import zipfile
from pathlib import Path

package = runpy.run_path(str(Path(__file__).with_name("package-community.py")))["package"]


class Packaging(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = Path(tmp.name)
        self.zip = self.app / "out.zip"

    def write(self, name):
        target = self.app / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"sample")

    def test_clean_without_tiles(self):
        for path in ("CommunityGIS.exe", "开始使用.txt", "wwwroot/index.html", "data/app.db",
                     "map-providers.local.json", "photos/private.jpg", "appsettings.json", "tiles/cache.db"):
            self.write(path)
        package(self.zip, app=self.app)
        with zipfile.ZipFile(self.zip) as archive:
            self.assertEqual(set(archive.namelist()), {"CommunityGIS/" + name for name in
                ("wwwroot/index.html", "CommunityGIS.exe", "开始使用.txt", "启动社区管理.cmd", "appsettings.json",
                 "tiles/satellite/", "tiles/labels/")})
            self.assertIn(b"127.0.0.1", archive.read("CommunityGIS/appsettings.json"))

    def test_standalone_map_pack(self):
        tiles = self.app / "tiles"
        self.write("tiles/config.json")
        with self.assertRaises(ValueError):
            package(self.zip, tiles=tiles)
        self.write("tiles/jlyh/12/34/56.jpg")
        self.write("tiles/base.pmtiles")
        package(self.zip, tiles=tiles)
        with zipfile.ZipFile(self.zip) as archive:
            self.assertEqual(set(archive.namelist()), {"CommunityGIS/tiles/satellite/12/34/56.jpg", "CommunityGIS/tiles/base.pmtiles"})


if __name__ == "__main__":
    unittest.main()
