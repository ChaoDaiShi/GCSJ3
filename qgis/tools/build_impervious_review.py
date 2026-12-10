"""用 QGIS Python 生成独立盲判工程，可附加同季节 Sentinel-2 参考图。"""

import argparse
from pathlib import Path

from qgis.core import (QgsApplication, QgsContrastEnhancement, QgsCoordinateReferenceSystem,
                       QgsMarkerSymbol, QgsMultiBandColorRenderer, QgsProject, QgsRasterLayer,
                       QgsRectangle, QgsReferencedRectangle, QgsVectorLayer)


def build(batch, sentinel=None):
    project = QgsProject.instance()
    project.clear()
    project.setTitle("新都不透水面｜独立人工判读")
    project.setCrs(QgsCoordinateReferenceSystem("EPSG:32648"))
    extent = None
    group = project.layerTreeRoot().addGroup("同季节影像")
    for name, file, bands in (
        ("1992-09-01 Landsat 5", batch/"landsat_sr_1992.tif", (3,2,1)),
        ("2021-07-31 Landsat 8", batch/"landsat_sr_2021.tif", (3,2,1)),
        ("2021-08-02 Sentinel-2（判读辅助）", sentinel, (1,2,3)),
    ):
        if file is None:
            continue
        layer = QgsRasterLayer(str(file), name)
        if not layer.isValid():
            raise ValueError(f"无法加载影像：{file}")
        source = layer.dataProvider()
        renderer = QgsMultiBandColorRenderer(source, *bands)
        if file != sentinel:
            for setter, band in zip((renderer.setRedContrastEnhancement, renderer.setGreenContrastEnhancement,
                                     renderer.setBlueContrastEnhancement), bands):
                contrast = QgsContrastEnhancement(source.dataType(band))
                contrast.setContrastEnhancementAlgorithm(QgsContrastEnhancement.StretchToMinimumMaximum)
                contrast.setMinimumValue(0.01)
                contrast.setMaximumValue(0.30)
                setter(contrast)
        layer.setRenderer(renderer)
        project.addMapLayer(layer, False)
        group.addLayer(layer).setItemVisibilityChecked(extent is None)
        if extent is None:
            extent = QgsRectangle(layer.extent())
    lists = project.layerTreeRoot().insertGroup(0, "点表：ref、cover、evidence")
    for name, layer_id, color in (
        ("独立留出主样本", "holdout_blind", "#f4bc3c"),
        ("1992 留出难例", "holdout_difficult_1992", "#e23982"),
        ("2021 留出难例", "holdout_difficult_2021", "#e23982"),
        ("1992 训练区难例", "training_difficult_1992", "#3acbef"),
        ("2021 训练区难例", "training_difficult_2021", "#3acbef"),
    ):
        layer = QgsVectorLayer(f"{batch/'review_points.gpkg'}|layername={layer_id}", name, "ogr")
        if not layer.isValid():
            raise ValueError(f"无法加载判读点：{layer_id}")
        layer.renderer().setSymbol(QgsMarkerSymbol.createSimple({"color": color, "size": "2"}))
        project.addMapLayer(layer, False)
        lists.addLayer(layer).setItemVisibilityChecked(layer_id == "holdout_blind")
    project.viewSettings().setDefaultViewExtent(
        QgsReferencedRectangle(extent, project.crs()))
    target = batch/"blind_review.qgz"
    if not project.write(str(target)):
        raise OSError(target)
    count = len(project.mapLayers())
    project.clear()
    if not project.read(str(target)) or sum(layer.isValid() for layer in project.mapLayers().values()) != count:
        raise ValueError(f"重开工程图层不完整：{target}")
    print(f"{target}: {count}/{count} valid layers")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("--sentinel", type=Path)
    args = parser.parse_args()
    app = QgsApplication([], False)
    app.initQgis()
    build(args.batch.resolve(), args.sentinel.resolve() if args.sentinel else None)
    QgsProject.instance().clear()
