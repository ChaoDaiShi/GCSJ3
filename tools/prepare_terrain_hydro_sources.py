from pathlib import Path
import json, hashlib, zipfile
import geopandas as gpd
import rasterio
from rasterio.merge import merge
from shapely.geometry import box
from pyproj import Transformer

root=Path(__file__).resolve().parents[1]
# records 登记原始下载的文件路径和 SHA-256，先核对文件内容，再派生分析输入。
records=json.loads((root/'reports/data/2026-11-19-terrain-hydro-downloads.json').read_text(encoding='utf-8'))
for item in records:
    with (root/item['path']).open('rb') as f:
        assert hashlib.file_digest(f,'sha256').hexdigest()==item['sha256']
dem_paths=sorted((root/'data/raw/dem/copernicus_glo30_2021').glob('*.tif'))
assert len(dem_paths)==2
ancillary=root/'data/processed/ancillary';ancillary.mkdir(parents=True,exist_ok=True)
source_meta=[]
# 将两个同坐标系的 DSM 瓦片拼接。source_meta 记录各瓦片实测的范围、像元角度、形状和缺测码。
datasets=[rasterio.open(p) for p in dem_paths]
try:
    for p,ds in zip(dem_paths,datasets):
        assert ds.crs.to_epsg()==4326 and ds.count==1 and ds.shape==(3600,3600)
        source_meta.append({'path':str(p.relative_to(root)),'horizontal_crs_observed':str(ds.crs),
                            'bounds':list(ds.bounds),'resolution_degrees':list(ds.res),
                            'shape':list(ds.shape),'nodata':ds.nodata,'tags':ds.tags()})
    data,transform=merge(datasets,nodata=-9999)
    profile=datasets[0].profile.copy()
    profile.update(height=data.shape[1],width=data.shape[2],transform=transform,nodata=-9999,
                   compress='deflate',predictor=3,tiled=True,blockxsize=256,blockysize=256)
    mosaic=ancillary/'copernicus_glo30_mosaic.tif'
    with rasterio.open(mosaic,'w',**profile) as output:output.write(data)
finally:
    for ds in datasets:ds.close()

archive=root/'data/raw/drivers/hydrorivers_v10_as/HydroRIVERS_v10_as_shp.zip'
# 使用亚洲河网归档。先按经纬度的外接框读取，再在米制投影中筛选与 30 km 外扩区相交的完整线。
extract=archive.parent/'original'
extract.mkdir(exist_ok=True)
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    for item in z.infolist():
        assert (extract/item.filename).resolve().is_relative_to(extract.resolve())
    z.extractall(extract)
shps=list(extract.rglob('HydroRIVERS_v10_as.shp'));assert len(shps)==1
grid=json.loads((root/'data/processed/grids/grid_30m.json').read_text(encoding='utf-8'))
buffer_m=30000
xmin,ymin,xmax,ymax=grid['bounds']
selection=(xmin-buffer_m,ymin-buffer_m,xmax+buffer_m,ymax+buffer_m)
geo_bounds=Transformer.from_crs(32648,4326,always_xy=True).transform_bounds(*selection,densify_pts=101)
rivers=gpd.read_file(shps[0],bbox=geo_bounds)
assert rivers.crs is not None and rivers.crs.to_epsg()==4326
river_source_crs=rivers.crs.to_wkt()
rivers=rivers.to_crs(32648)
rivers=rivers[rivers.intersects(box(*selection))].copy()
assert len(rivers)>0 and rivers.is_valid.all() and not rivers.is_empty.any()
assert rivers['HYRIV_ID'].is_unique
river_path=ancillary/'hydrorivers_v10_xindu_30km.gpkg'
rivers.to_file(river_path,layer='rivers',driver='GPKG')
provenance={
    # DSM 记录发布批次、观测时段、水平/高程参照和拼接路径。发布年份与地表观测年份分别记录。
    'dem':{'dataset':'Copernicus GLO-30 Public, AWS 2021 release','nominal_resolution':'1 arc-second (~30m)',
           'official_description':'https://registry.opendata.aws/copernicus-dem/',
           'provider_specification':'https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM',
           'source_observations':'Predominantly TanDEM-X 2011-2015; older auxiliary DEMs may fill gaps; per-pixel epoch not verified',
           'source_type':'DSM including vegetation, buildings and infrastructure; not bare-earth DTM',
           'horizontal_crs_documented':'EPSG:4326 (WGS84-G1150)',
           'vertical_datum_documented':'EGM2008 orthometric height, EPSG:3855; metres',
           'vertical_crs_encoded_in_geotiff':False,'observed_geotiffs':source_meta,
           'prepared_mosaic':str(mosaic.relative_to(root)),
           'license':'Copernicus GLO-30 free public licence; retain required attribution when distributing adapted data'},
    # 河网记录源坐标、筛选后的投影、河段数和资料限制。径流参考期用于理解模型来源。
    'rivers':{'dataset':'HydroRIVERS v1.0 Asia','official_description':'https://www.hydrosheds.org/products/hydrorivers',
              'technical_documentation':'https://data.hydrosheds.org/file/technical-documentation/HydroRIVERS_TechDoc_v10.pdf',
              'documentation_date':'2019-10','geometry_basis':'HydroSHEDS at 15 arc-seconds (~500m); SRTM-derived hydrography',
              'discharge_reference_period':'1971-2000 long-term modelled mean, not a survey year',
              'period_specific_survey_year':None,
              'inclusion_threshold':'Upstream catchment >=10 km2 or mean discharge >=0.1 m3/s',
              'horizontal_crs_observed':'EPSG:4326','original_crs_wkt':river_source_crs,
              'prepared_crs':'EPSG:32648','selection_buffer_m':buffer_m,'projected_selection_bounds':selection,
              'prepared_subset':str(river_path.relative_to(root)),'river_reaches':len(rivers),
              'subset_geometry_valid':True,'original_lines_preserved_after_spatial_selection':True,
              'license':'HydroSHEDS licence; free scientific/educational/commercial use with attribution',
              'limitations':'Regional modelled river centerlines; not a complete local irrigation/canal network'},
    'shared_static_covariates':True,'period_specific_source_verified':False,
    'downloads':records,
}
(root/'reports/data/2026-11-19-terrain-hydro-provenance.json').write_text(json.dumps(provenance,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'dem_tiles':len(dem_paths),'mosaic_shape':list(data.shape),'river_reaches':len(rivers),
                  'river_bounds_utm':rivers.total_bounds.tolist(),'river_columns':list(rivers.columns)},ensure_ascii=False),flush=True)
