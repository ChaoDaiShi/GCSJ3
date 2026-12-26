"""将四份区划原包中用于新都区位对照的文件入库。仅登记参考资料。"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import subprocess
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
COUNTY = Path("raw/boundaries/county")
MAPS = Path("raw/reference_maps/vector")
HISTORY = COUNTY / "1990/1990年县级区划矢量数据"
CANDIDATE = COUNTY / "candidates/county_claimed_until_2008"
CITY = MAPS / "chengdu_2023_ruiduobao"
POINTS = MAPS / "admin_points_20080113"


def ingest(source: Path, data: Path, unrar: Path):
    records = []
    hashes = {}

    def store(archive, relative, content):
        target = data / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            if target.read_bytes() != content:
                raise ValueError(f"同名文件内容不同，保留原件：{target}")
        else:
            target.write_bytes(content)
        if archive not in hashes:
            hashes[archive] = hashlib.sha256(archive.read_bytes()).hexdigest()
        records.append([archive.name, hashes[archive], relative.as_posix(), len(content),
                        hashlib.sha256(content).hexdigest()])

    for pattern, folder, stem, suffixes in [
        ("1990年县级区划矢量数据.zip", HISTORY, "1990年县级区划矢量数据", "cpg dbf prj qmd shp shx"),
        ("成都市_510100_*.zip", CITY, "成都市_510100", "cpg dbf prj shp shx"),
        ("全国政区图-村级-point.zip", POINTS, "SiChuan", "kmz"),
    ]:
        archive, = source.glob(pattern)
        with ZipFile(archive, metadata_encoding="gb18030") as z:
            names = [f"{stem}.{ext}" for ext in suffixes.split()]
            if folder == CITY:
                names.append("说明.txt")
            for name in names:
                member, = (p for p in z.namelist() if Path(p).name == name)
                store(archive, folder / name, z.read(member))

    archive = source / "县级_截止08年_shp.rar"
    for ext in ("dbf", "prj", "sbn", "sbx", "shp", "shx"):
        name = f"counties_china.{ext}"
        # 同包有两套县界。只取含原始 .prj 的完整文件组，不混接坐标声明。
        member = f"{archive.stem}\\China counties\\{name}"
        payload = subprocess.run([str(unrar), "p", "-inul", "-p-", str(archive), member],
                                 capture_output=True, check=True).stdout
        store(archive, CANDIDATE / name, payload)

    csv_data = io.StringIO(newline="")
    out = csv.writer(csv_data)
    out.writerow(["archive", "archive_sha256", "file_path", "bytes", "file_sha256"])
    out.writerows(records)
    catalog = data / "catalog/atlas_sources.csv"
    catalog.parent.mkdir(parents=True, exist_ok=True)
    catalog.write_bytes(csv_data.getvalue().encode("utf-8-sig"))
    print(f"{len(hashes)} 个原包，{len(records)} 个参考文件。登记表 {catalog}")
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--unrar", type=Path, default=Path("UnRAR.exe"))
    args = parser.parse_args()
    ingest(args.source, args.data, args.unrar)
