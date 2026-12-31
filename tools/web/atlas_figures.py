"""可复现的图志组图。仅使用项目报告与 Landsat 反射率，不读取网页截图。"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap, LogNorm
from matplotlib.ticker import FuncFormatter
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from matplotlib.patches import Patch

from atlas_landsat import VEGETATION, MISSING
from atlas_surfaces import PALETTES, write_surfaces

# 论文图仅依赖项目自带的 Matplotlib，沿用图志的蓝、赭、绿配色。
BLUE, RED, GREEN, INK, PURPLE = "#28669B", "#BD593A", "#157760", "#163337", "#765989"
GRAY = "#47545b"
YEARS = (1992, 2021)
DPI = 400


def paper(height):
    return plt.figure(figsize=(7.3, height), layout="none")


def label(fig, letter, title, x, y):
    fig.text(x, y, letter, fontsize=12, weight="bold", va="center", ha="left")
    fig.text(x+.032, y-.001, title, fontsize=9.3, va="center", ha="left")


def clean(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(top=False, right=False, direction="out", length=3, width=.7, pad=3, labelsize=8)
    ax.spines[["bottom", "left"]].set_linewidth(.75)


def finish(fig, folder, name, raster_layers=()):
    # 曲面网格按位图嵌入，文字和坐标轴保持矢量。
    for layer in raster_layers:
        layer.set_rasterized(True)
    for ext in ("png", "pdf", "svg"):
        fig.savefig(folder / (name + "." + ext), dpi=DPI, pad_inches=.09,
                    bbox_inches="tight", facecolor="white")
    fig.savefig(folder / (name + "-preview.png"), dpi=119, pad_inches=.09, bbox_inches="tight")
    plt.close(fig)
    print(f"{name}: PNG / PDF / SVG", flush=True)


def window_indices(spectra):
    nir = spectra[:, :, :, 3]
    red = spectra[:, :, :, 2]
    good = np.isfinite(nir) & np.isfinite(red) & (nir + red > 0)
    ndvi = np.divide(nir-red, nir+red, where=good, out=np.full_like(nir, np.nan))
    valid = good.all(axis=-1)
    pair = ndvi[valid]
    return ndvi, pair


def landscape(atlas, ndvi, pair, folder):
    """上图保留各景自身缺测，下图仅按矩形窗口两期共同有效像元计算。"""
    fig = paper(6.62)
    cmap = LinearSegmentedColormap.from_list("canopy", VEGETATION, N=512)
    cmap.set_bad(tuple(v/255 for v in MISSING))
    s0 = atlas["scenes"][0]
    west, south, east, north = np.array(s0["bounds"]) / 1000
    x0, y0, *_ = next(t for t in atlas["geo"]["points"] if t[2] == "新都区")
    for i, (survey, x) in enumerate(zip(atlas["scenes"], [.044, .533])):
        date = survey["acquisition_date"].replace("-", ".")
        label(fig, "ab"[i], f"Landsat {5 if not i else 8}    {date}", x, .955)
        ax = fig.add_axes([x, .546, .437, .38])
        raster = ax.imshow(ndvi[:, :, i], cmap=cmap, vmin=-.2, vmax=.8, extent=(west, east, south, north),
                           interpolation="nearest", origin="upper")
        ax.set_axis_off()
        # 以历史地名点定位，绝不将 2008 地名点当作街镇行政面。
        xp, yp = x0/1000, y0/1000
        ax.scatter([xp], [yp], facecolors="none", edgecolors="black", linewidth=1.95, s=27)
        ax.scatter([xp], [yp], facecolors="none", edgecolors="white", linewidth=.84, s=23)
        ax.annotate("新都", (xp, yp), (xp-5, yp+6), fontsize=7.5, color="white", ha="center",
                    bbox=dict(fc="#122827", ec="none", pad=1.4, alpha=.89),
                    arrowprops=dict(arrowstyle="-", color="white", lw=.68, shrinkB=4))
        ax.plot([west+1.5,west+6.5], [south+1.62]*2, lw=3.4, color=INK, solid_capstyle="butt")
        ax.plot([west+1.5,west+6.5], [south+1.62]*2, lw=1.8, color="white", solid_capstyle="butt")
        ax.text(west+4, south+2.5, "5 km", ha="center", fontsize=7.5, color="white",
                bbox=dict(fc="#112322", ec="none", pad=.65, alpha=.8))
        ax.annotate("", xy=(east-2.3,north-2.9), xytext=(east-2.3,north-6.1),
                    arrowprops=dict(arrowstyle="-|>",fc="white",ec="black",lw=.6,mutation_scale=13))
        ax.text(east-2.3,north-2.6,"N",color="white",fontsize=7.5,ha="center",weight="bold",
                bbox=dict(fc="#102621",ec="none",pad=.5,alpha=.8))
    cb = fig.colorbar(raster, cax=fig.add_axes([.143, .498, .45, .015]), orientation="horizontal",
                      extend="both", ticks=np.arange(-.2,.81,.2))
    cb.outline.set_linewidth(.5)
    cb.ax.tick_params(labelsize=7.7, length=2.5, direction="out", pad=2)
    fig.text(.046,.502,"NDVI",fontsize=9,va="center")
    fig.legend(handles=[Patch(facecolor=np.array(MISSING)/255, label="质量掩膜或无效值")],
               loc="center left", bbox_to_anchor=(.655,.50), handlelength=1.1, fontsize=8)
    label(fig, "c", "同址像元的累积分布", .044, .410)
    label(fig, "d", "两次观测的联合分布", .533, .410)
    ax = fig.add_axes([.113,.105,.33,.259])
    clean(ax)
    domain = np.linspace(-.3,.9,501)
    for i, color in enumerate([BLUE, RED]):
        ordered = np.sort(pair[:,i])
        fraction = np.searchsorted(ordered, domain, side="right") * 100.0 / len(ordered)
        ax.plot(domain, fraction, color=color, lw=1.55, ls=["-","--"][i], label=str(YEARS[i]))
        ax.scatter(np.median(ordered),50,s=18,color=color,marker=["o","s"][i],zorder=4)
    ax.axhline(50, color="#9ba3a8", lw=.6, ls=":", zorder=0)
    ax.set(xlim=(-.30, .90), ylim=(0, 100), xticks=[-.2,0,.2,.4,.6,.8],
           yticks=[0,25,50,75,100], xlabel="NDVI", ylabel="累积比例 (%)")
    ax.legend(loc="upper left", borderaxespad=.3, handlelength=2.4, fontsize=8)
    ax = fig.add_axes([.594,.105,.262,.259])
    clean(ax)
    hist, edges_x, edges_y = np.histogram2d(*pair.T, bins=120, range=[[-.3,.9]]*2)
    colors = LinearSegmentedColormap.from_list("occurrence", ["#edf5fa","#9cc8d1","#4b9eac","#206486","#102549"])
    heat = ax.imshow(np.ma.masked_equal(hist.T,0), origin="lower", extent=(-.3,.9,-.3,.9), cmap=colors,
                     norm=LogNorm(vmin=1, vmax=hist.max()), interpolation="nearest")
    ax.plot([-.3,.9],[-.3,.9],ls="--",lw=.85,color="#a7472b")
    ticks = [-.2,0,.2,.4,.6,.8]
    ax.set(xticks=ticks,yticks=ticks,xlabel="1992 NDVI",ylabel="2021 NDVI")
    bar = fig.colorbar(heat, cax=fig.add_axes([.871,.105,.014,.259]))
    bar.outline.set_linewidth(.5)
    bar.ax.tick_params(labelsize=7.25,direction="out",length=2.3,pad=2)
    bar.ax.minorticks_off()
    bar.ax.set_title("像元数", fontsize=7.4, pad=5)
    fig.text(.044,.012, f"圆圈为 2008 年版新都地名点。窗口含邻区，共 {len(pair):,} 对像元。图 d 两轴 −0.30 至 0.90，步长 0.01，域外 {len(pair)-int(hist.sum()):,} 对。",fontsize=7.55)
    finish(fig, folder, "landsat-pair")
    return dict(pixels=len(pair), medians=np.median(pair,axis=0).tolist(),
                joint_range=[float(edges_x[0]),float(edges_y[-1])], joint_plotted=int(hist.sum()))


def _surface_quads(x, y, z, cmap, norm):
    """只有四个角都实际观测的格网才构面。面色编码四个顶点的均值。"""
    xyz = np.stack((*np.meshgrid(x, y), z), axis=-1)
    quads = np.stack((xyz[:-1, :-1], xyz[:-1, 1:], xyz[1:, 1:], xyz[1:, :-1]), axis=2)
    quads = quads[np.isfinite(quads[..., 2]).all(axis=2)]
    colors = cmap(norm(quads[..., 2].mean(axis=1)))
    return Poly3DCollection(quads, facecolors=colors, edgecolors=(1, 1, 1, .55),
                            linewidth=.24, antialiased=True, zsort="average")


def surface_plate(grid, folder):
    """曲面、等值投影和峰值剖面全部取自同一张网页网格表。"""
    spatial = grid["kind"] == "spatial"
    key = "decline" if spatial else "joint"
    x = np.asarray(grid["x"])
    y = np.asarray(grid["y"])
    z = np.asarray(grid["fields"][key], dtype=float)
    j, i = np.unravel_index(np.nanargmax(z), z.shape)
    peak = (x[i], y[j], z[j, i])
    low, high = (-.30, .60) if spatial else (0, 16000)
    ticks = np.linspace(low, high, 7 if spatial else 5)
    cmap = LinearSegmentedColormap.from_list(key, PALETTES[key], N=512)
    norm = mpl.colors.Normalize(low, high)
    muted = LinearSegmentedColormap.from_list("muted", .67*cmap(np.linspace(0,1,30))[:,:3]+.33)
    floor = low - .32*(high-low)
    levels = np.linspace(low, high, 19 if spatial else 17)
    title = "同址植被指数降幅" if spatial else "两期植被指数的联合频数"
    xtitle = "Easting (km)" if spatial else "1992 NDVI"
    ytitle = "Northing (km)" if spatial else "2021 NDVI"
    ztitle = "NDVI 降幅" if spatial else "像元数"
    xticks = [400,410,420,430] if spatial else [.1,.3,.5,.7]
    yticks = [3400,3410,3420] if spatial else [0,.2,.4,.6,.8]
    zfmt = FuncFormatter(lambda v, _: f"{v:.2f}".replace("-", "−") if spatial else f"{v/1000:g}k" if v else "0")
    fig = paper(5.57)
    label(fig, "a", title, .017, .955)
    label(fig, "b", "平面投影与剖面位置", .678, .955)
    label(fig, "c", "峰值格网所在剖面", .678, .456)

    ax = fig.add_axes([-.018,.162,.627,.707], projection="3d", computed_zorder=False)
    ax.set_proj_type("ortho")
    ax.view_init(elev=26 if spatial else 24, azim=-58 if spatial else -53)
    ax.set_box_aspect((1.54, 1.15, .86), zoom=1.105)
    ax.set(xlim=(x.min(),x.max()), ylim=(y.min(),y.max()), zlim=(floor,high),
           xticks=xticks, yticks=yticks, zticks=ticks[::2] if spatial else ticks)
    ax.zaxis.set_major_formatter(zfmt)
    ax.set_xlabel(xtitle, fontsize=8.5, labelpad=1.5)
    ax.set_ylabel(ytitle, fontsize=8.5, labelpad=2.2)
    ax.tick_params(axis="both", pad=0, labelsize=7.6, colors=INK)
    ax.tick_params(axis="z", pad=0, labelsize=7.35)
    for axis in (ax.xaxis, ax.yaxis, ax.zaxis):
        axis.pane.set_facecolor("white")
        axis.pane.set_edgecolor("#c8d3d9")
        axis._axinfo["grid"].update(color="#cedce4", linewidth=.44)
        axis.line.set(color="#42576b", linewidth=.66)
    projection = ax.contourf(x, y, z, levels=levels, zdir="z", offset=floor, cmap=muted,
                             norm=norm, corner_mask=False, zorder=1)
    ax.contour(x, y, z, levels=levels[1:-1:2], zdir="z", offset=floor, colors="#27445a",
               alpha=.53, linewidths=.36, corner_mask=False, zorder=2)
    mesh = _surface_quads(x, y, z, cmap, norm)
    mesh.set_zorder(4)
    ax.add_collection3d(mesh)
    ax.scatter(*peak, marker="D", s=20, c="#ffc34e", edgecolor=INK, lw=.7,
               depthshade=False, zorder=8)
    # 轴外共用色标，纵轴与右下剖面严格同尺度。
    fig.text(.031,.893,ztitle,fontsize=8.6,va="center")
    legend = fig.colorbar(mpl.cm.ScalarMappable(norm=norm, cmap=cmap),
                          cax=fig.add_axes([.149,.886,.327,.018]), orientation="horizontal", ticks=ticks)
    legend.ax.tick_params(labelsize=7.4, direction="out", length=2.5, pad=2, width=.55)
    legend.outline.set_visible(False)
    legend.ax.xaxis.set_major_formatter(zfmt)

    plan = fig.add_axes([.716,.616,.255,.278])
    clean(plan)
    plan.imshow(z, origin="lower", aspect="auto", interpolation="nearest", norm=norm, cmap=cmap,
                extent=(x[0]-(x[1]-x[0])/2, x[-1]+(x[1]-x[0])/2,
                        y[0]-(y[1]-y[0])/2, y[-1]+(y[1]-y[0])/2))
    plan.contour(x, y, z, levels=levels[1:-1:3], colors="#102c40", linewidths=.4,
                 alpha=.69, corner_mask=False)
    plan.set(xticks=xticks, yticks=yticks, xlabel=xtitle, ylabel=ytitle)
    plan.tick_params(labelsize=7.35)
    if spatial:
        plan.axhline(y[j], color="black", lw=1)
        plan.axhline(y[j], color="white", lw=.9, ls="--")
    else:
        plan.axvline(x[i], color="white", lw=.9, ls="--")
    plan.scatter(x[i], y[j], marker="D", s=20, c="#ffc34e", edgecolor=INK, lw=.7, zorder=3)

    profile = fig.add_axes([.716,.176,.255,.211])
    clean(profile)
    pos, values, peak_idx = (x, z[j,:], i) if spatial else (y, z[:,i], j)
    profile.set(xlim=(pos.min(),pos.max()), ylim=(low,high),
                xticks=xticks if spatial else yticks,
                yticks=ticks[::2] if spatial else ticks, xlabel=xtitle if spatial else ytitle)
    profile.tick_params(labelsize=7.35)
    profile.yaxis.set_major_formatter(zfmt)
    if spatial:
        profile.axhline(0, color=GRAY, lw=.55, ls="--")
    profile.fill_between(pos, values, 0, where=values>=0, color="#df955b" if spatial else "#6c83b1",
                         alpha=.29, linewidth=0, interpolate=True)
    if spatial:
        profile.fill_between(pos, values, 0, where=values<0, color="#88bbce", alpha=.6,
                             linewidth=0, interpolate=True)
    profile.plot(pos, values, color="#203f5e", lw=.93)
    profile.scatter(pos[peak_idx], peak[2], marker="D", s=21, c="#ffc34e", edgecolor=INK, lw=.7, zorder=4)
    peak_text = f"{peak[2]:+.3f}" if spatial else f"{int(peak[2]):,}"
    profile.annotate(peak_text, (pos[peak_idx], peak[2]), textcoords="offset points",
                     xytext=(-8,-3), fontsize=8.2, ha="right", color=INK)
    if spatial:
        caption = (f"1992 年减 2021 年，降幅按 600 m 方格取同址像元均值，正值表示 NDVI 下降。"
                   f"共 {grid['cells']:,} 格达到 70% 共同有效率，留白处不构面。\n"
                   f"菱形为最大降幅格。剖面固定北向 {y[j]:.2f} km，坐标系为 UTM 48N。窗口含邻区，曲面高度不代表地形。")
    else:
        caption = (f"两轴均以 {grid['resolution']:.2f} 分箱，显示范围内含 {grid['population']:,} 对同址像元，域外另有 {grid['outside']:,} 对。网面连接相邻箱心，零频数保留。\n"
                   f"菱形为最高频数组，中心为 ({x[i]:.2f}, {y[j]:.2f})。剖面固定 1992 年 NDVI 箱心为 {x[i]:.2f}，纵轴与色标的 k 表示千。")
    fig.text(.018,.018,caption, fontsize=7.85, linespacing=1.55)
    finish(fig, folder, "spatial-surface" if spatial else "joint-surface", raster_layers=[mesh, projection])


RANK_COLORS = ("#e87a3d", "#cf5849", "#b04461", "#924977", "#714f85",
               "#565689", "#466996", "#468298", "#95b9c0")
RANK_FIELDS = ("added_km2", "persistent_km2", "lost_km2", "net_km2", "annual_intensity_pct")


def towns_plate(stat, folder):
    """用环内降序软编码规模与强度，三元图突出新增、持续和转出三者构成。"""
    towns = sorted(stat["townships_summary"], key=lambda t: -t["net_km2"])
    values = np.array([[t[k] for k in RANK_FIELDS] for t in towns])
    fractions = values[:, :3] / values[:, :3].sum(axis=1, keepdims=True)
    if np.any(fractions[:, 0] < .5) or not np.allclose(fractions.sum(axis=1), 1):
        raise ValueError("三元图的 50% 顶角窗口未能覆盖所有街镇。")
    ranks = (values[:, None, :] < values[None, :, :]).sum(axis=1)
    colors = np.asarray(RANK_COLORS)
    sizes = np.linspace(96, 15, len(RANK_COLORS))
    fig = paper(4.08)
    label(fig, "a", "规模与强度的街镇排序", .017, .95)
    label(fig, "b", "涉及建设用地的转移构成", .53, .95)
    ring = fig.add_axes([-.004,.185,.511,.698], aspect="equal")
    ring.set(xlim=(-1.4,1.4), ylim=(-1.09,1.12))
    ring.set_axis_off()
    theta = (np.arange(len(towns))+.5)*2*np.pi/len(towns)
    vectors = np.c_[np.sin(theta), np.cos(theta)]
    radii = np.linspace(.30, .85, len(RANK_FIELDS))
    for (u,v), town in zip(vectors, towns):
        ring.plot([.24*u,.918*u],[.24*v,.918*v],color="#b4c5d3",lw=.53,zorder=0)
        name = town["name"]
        offset = .078*np.sign(u) if abs(u) > .95 else 0
        ring.text(1.109*u + offset, v, name, ha="center",va="center", fontsize=8.2,
                  color="#183e56", fontweight="bold" if name in ("大丰街道","新都街道") else "normal")
    for col, radius in enumerate(radii):
        ring.add_patch(plt.Circle((0,0), radius, ec="#becdd6", fc="none", lw=.5, zorder=1))
        ring.text(0,radius,"ABCDE"[col],color="#234962",va="center",ha="center",
                  fontsize=7.3,bbox=dict(facecolor="white", pad=.1, edgecolor="none"))
        ring.scatter(*(vectors*radius).T, s=sizes[ranks[:, col]], c=colors[ranks[:, col]],
                     edgecolor="#273e58", linewidth=.45, zorder=3)
    ring.text(0,.013,f"{len(towns)}",fontsize=15,fontweight="bold",color="#234962",ha="center")
    ring.text(0,-.119,"街镇",fontsize=7.7,color="#234962",ha="center")
    key = fig.add_axes([.011,.13,.472,.066])
    key.set(xlim=(0,10.35),ylim=(-.6,.7))
    key.set_axis_off()
    key.text(0,0,"名次",fontsize=8.3,va="center")
    for i, (size, color) in enumerate(zip(sizes, colors)):
        key.scatter(1.19+i,0,s=size,facecolor=color,edgecolor="#273e58",linewidth=.45)
        key.text(1.44+i,0,str(i+1),fontsize=7.3,va="center")
    # 用实际顶角窗口表示新增50%至100%，每个格线间隔10个百分点。
    tri = fig.add_axes([.506,.175,.485,.714], aspect="equal")
    tri.set(xlim=(-.729,.729),ylim=(-.137,.983))
    tri.set_axis_off()
    h = np.sqrt(3)/2
    vertices = np.asarray([[0,h],[-.5,0],[.5,0]])
    tri.add_patch(plt.Polygon(vertices, fc="#f5f8fa", ec="#3d5566", lw=.8))
    for k in range(3):
        a,b,c = np.roll(vertices,-k,axis=0)
        for part in (.2,.4,.6,.8):
            pt = a*part+b*(1-part)
            end = a*part+c*(1-part)
            tri.plot(*np.array([pt,end]).T,color="#b7c8d3",lw=.55)
            tpos = pt+np.asarray([(-.057,.011),(0,-.046),(.054,.012)])[k]
            tri.text(*tpos,str(round(50*part)+(50 if k==0 else 0)),
                     ha="center",va="center",color="#4b6374",fontsize=7.5,zorder=3,
                     bbox=dict(facecolor="white", edgecolor="none", pad=.28))
    for pos, txt in [((0,.945),"新增 100%"),((-.50,-.106),"持续 50%"),((.50,-.106),"转出 50%")]:
        tri.text(*pos,txt,fontsize=8.2,ha="center",va="center",color="#183c56",weight="bold")
    points=(fractions-np.array([.5,0,0])) @ vertices * 2
    # 沿 x 轴左右分组，按 y 排列地名。引线只改变标签排版，不移动实际坐标。
    for sign, members in ((-1,np.flatnonzero(points[:,0]<-.013)),(1,np.flatnonzero(points[:,0]>=-.013))):
        ordered = members[np.argsort(points[members,1])]
        rows = np.linspace(.205,.791,len(ordered))
        for p, lev in zip(ordered, rows):
            xy = points[p]
            label_x = sign*.521
            name = towns[p]["name"].removesuffix("街道").removesuffix("镇")
            tri.plot([xy[0],sign*.30,sign*.484],[xy[1],lev,lev],lw=.58,color="#49647b",zorder=2)
            tri.text(label_x,lev,name,fontsize=8.1,ha="left" if sign>0 else "right",va="center",
                     color="#162f44",zorder=3)
    tri.scatter(*points.T, s=22,c=colors[ranks[:,3]],edgecolor="#102d41",lw=.5,zorder=4)
    fig.text(.017,.074,"环内分别按数值降序排列。A 新增，B 持续，C 转出，D 净增，E 年均扩张强度。由新都街道起，沿净增名次顺时针读图。",fontsize=7.75)
    fig.text(.017,.019,"三元图放大新增占比 50% 至 100% 的顶角。三个分量的分母为新增、持续和转出之和，格线间隔 10 个百分点，颜色对应净增名次。",fontsize=7.65)
    finish(fig,folder,"townships")


def classification_plate(experiment, reports, folder):
    """对角线为各自 OA，其余格为列模型减行模型的同年、同网格精度差。"""
    fig = paper(7.7)
    grids = sorted((g for g in experiment["grids"] if g["meters"] == 30), key=lambda g: g["year"])
    fine = next(g for g in experiment["grids"] if g["meters"] == 15)
    names = ["SVM", "RF", "Stack", "+CRF"]
    limit = np.ceil(max(np.ptp(g["scores"]) for g in grids) / 5) * 5
    cmap = LinearSegmentedColormap.from_list("accuracy", ["#305a91","#83afc5","#f3f4ef","#eeaf76","#aa3e4e"])
    norm = mpl.colors.Normalize(-limit, limit)
    for j, g in enumerate(grids):
        scores = np.asarray(g["scores"])
        differences = scores[None, :] - scores[:, None]
        label(fig, "ab"[j], f"{g['year']} 年留出实验   30 m   n = {g['pixels']:,}", .037+j*.49, .954)
        ax = fig.add_axes([.109+j*.485,.654,.359,.262])
        ax.imshow(differences, cmap=cmap, norm=norm, interpolation="none", aspect="auto")
        ax.set(xticks=range(4), xticklabels=names, yticks=range(4), yticklabels=names)
        ax.tick_params(length=0, labelsize=8.1, pad=4)
        ax.spines[:].set_visible(False)
        for r,c in np.ndindex(4,4):
            value = differences[r,c]
            diag = r == c
            if diag:
                ax.add_patch(plt.Rectangle((c-.5,r-.5),1,1,facecolor="#203645",lw=0))
            text = f"{scores[r]:.2f}%" if diag else f"{value:+.2f}".replace("-", "−")
            ax.text(c,r,text,ha="center",va="center",fontsize=8.1,
                    color="white" if diag or abs(value)>.72*limit else INK,
                    weight="bold" if diag else "normal")
        for v in [.5,1.5,2.5]:
            ax.axhline(v,color="white",lw=1.3)
            ax.axvline(v,color="white",lw=1.3)
    legend = fig.colorbar(mpl.cm.ScalarMappable(norm=norm, cmap=cmap),
                          cax=fig.add_axes([.37,.583,.369,.014]),
                          orientation="horizontal",ticks=[-limit,-10,0,10,limit])
    legend.ax.tick_params(labelsize=7.65,direction="out",length=2.3,pad=2)
    legend.outline.set_visible(False)
    fig.text(.037,.59,"列减行的精度差（百分点）",fontsize=8.15,va="center")
    fig.text(.788,.59,"对角线为总体精度",fontsize=8.1,va="center")
    fig.text(.037,.517, f"Stack 为对象集成，+CRF 为集成后再做空间优化。另在 {fine['year']} 年 15 m 网格上，"
                         f"两者的总体精度分别为 {fine['scores'][2]:.2f}% 和 {fine['scores'][3]:.2f}%。",fontsize=7.75)

    for j,report in enumerate(reports):
        year=report["year"]
        start=.109+j*.485
        mat=np.array(report["matrix_final"])
        frac=mat / mat.sum(axis=1)[:,None]
        label(fig,"cd"[j],f"{year} 年原交付复核   n = {mat.sum():,}",.037+j*.49,.466)
        ax=fig.add_axes([start,.117,.359,.302])
        cmap=LinearSegmentedColormap.from_list("row",["#f5f7f8","#d4e3f2","#89b5dc","#33699d","#103960"])
        ax.imshow(frac,cmap=cmap,vmin=0,vmax=1,aspect="auto",interpolation="none")
        names=["建设","耕地","林草","水体"]
        ax.set(xticks=range(4),xticklabels=names,yticks=range(4),yticklabels=names,xlabel="预测类别",ylabel="参考类别")
        ax.tick_params(length=0,labelsize=8,pad=4)
        ax.spines[:].set_visible(False)
        for v in [.5,1.5,2.5]:
            ax.axhline(v,color="white",lw=1.3)
            ax.axvline(v,color="white",lw=1.3)
        for r,c in np.ndindex(4,4):
            val=mat[r,c]
            color="white" if frac[r,c]>.61 else INK if val else "#657078"
            text=f"{val:,}\n{frac[r,c]:.1%}" if val else "0"
            ax.text(c,r,text,ha="center",va="center",color=color,fontsize=7.8,linespacing=1.2)

    fig.text(.037,.016,"下排按参考类别逐行归一，格内给出像元数与行占比。原交付与上排实验使用不同的样本划分，精度不可直接相减。",fontsize=7.75)
    finish(fig,folder,"validation")


def render_figures(ctx, atlas, stage, private):
    """此批次的文字、比例与图形由同一数据派生。"""
    from matplotlib import font_manager
    installed = {font.name for font in font_manager.fontManager.ttflist}
    families = [name for name in ("Microsoft YaHei", "Noto Sans CJK SC", "SimHei", "PingFang SC") if name in installed]
    if not families:
        raise ValueError("请安装支持中文的制图字体")
    mpl.rcParams.update({"font.family":families, "font.size":8.8, "pdf.fonttype":42,
                         "svg.fonttype":"none", "axes.unicode_minus":False, "savefig.dpi":DPI})
    mpl.rcParams.update({"axes.labelsize":8.5, "svg.hashsalt":"xindu-atlas", "figure.constrained_layout.use":False})
    folder = stage / "figures"
    folder.mkdir(parents=True, exist_ok=True)
    spectra = np.load(private,mmap_mode="r",allow_pickle=False)
    ndvi, pair = window_indices(spectra)
    atlas["palettes"] = PALETTES
    grids = write_surfaces(ndvi, pair, atlas["scenes"][0], folder)
    cohort = landscape(atlas,ndvi,pair,folder)
    surface_plate(grids["spatial-600"], folder)
    surface_plate(grids["joint-20"], folder)
    stat = json.loads((ctx.reports / "analysis/statistics.json").read_text(encoding="utf-8"))
    towns_plate(stat,folder)
    reports = [json.loads((ctx.reports / f"accuracy/evaluation_{year}.json").read_text(encoding="utf-8"))
               for year in YEARS]
    classification_plate(atlas["experiments"],reports,folder)
    atlas["landsat"]["cohort"] = cohort
    atlas["plates"] = [
        {"id":"landsat-pair","label":"卫星观测与植被分布",
         "note":"两期同址影像、累积分布和联合分布。下排以矩形窗口内两期共同有效的像元为样本，包含部分邻区。"},
        {"id":"spatial-surface","label":"同址植被指数降幅曲面",
         "note":"以 600 m 格网展示 1992 年减 2021 年的平均 NDVI，限两期共同有效率达到 70% 的格网。剖面经过降幅最大的格网。"},
        {"id":"joint-surface","label":"两期植被指数联合频数曲面",
         "note":"以 0.02 为步长将同址像元分箱。曲面与等值投影标出主要集中区，剖面经过像元对数最多的分箱。"},
        {"id":"townships","label":"九个街镇的建设用地变化",
         "note":"五圈气泡比较街镇排名，三元图展示新增、持续和转出面积占三者之和的比例。"},
        {"id":"validation","label":"分类方法与地类混淆",
         "note":"上排按列减行对照同批留出实验的总体精度，下排复核原交付的两期混淆矩阵。两套精度使用不同样本。"},
    ]
