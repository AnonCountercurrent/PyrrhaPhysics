"""Immutable normal map selections and offline mix jobs, in bind vertex and layer order."""
from dataclasses import dataclass

from .atlas_meta import (AtlasRef, Candidate, MixRef, atlas_info, candidates, catalog, current,
                         integer, names, require, write)
from .i18n import tr


def _number(v, lo, hi):
    return type(v) in (float, int) and lo <= v <= hi


@dataclass(frozen=True)
class Selection:
    """The first (Candidate, label) pair is neutral. Flatten region weights vertex first."""
    poses: tuple
    regions: tuple = ("All",)
    weights: tuple = ()
    allow_distinct_nodes: bool = False

    def __post_init__(self):
        poses = tuple((p, name) for p, name in self.poses)
        names((label for _, label in poses), 2, 65)
        regions = names(self.regions)
        weights = tuple(self.weights)
        require(type(self.allow_distinct_nodes) is bool, tr("请显式确认节点来源。"))
        require(all(isinstance(p, Candidate) for p, _ in poses), tr("请从工程选择已烘焙的帧。"))
        base = poses[0][0]
        seen = set()
        for p, _ in poses:
            key = p.id, integer(p.frame)
            require(key not in seen, tr("请勿重复添加同一帧。"))
            seen.add(key)
            require(p.project == base.project, tr("请在同一工程内选择烘焙批次。"))
            require(p.bits == 16 and not p.contested, tr("需要 RGB16 且扩边没有争用的贴图。"))
            require((p.layout, p.uv, p.width, p.height, p.green, p.padding, p.vertices) ==
                    (base.layout, base.uv, base.width, base.height, base.green, base.padding, base.vertices),
                    tr("绑定布局、UV 或贴图设置不一致。"))
            require(self.allow_distinct_nodes or p.nodes == base.nodes, tr("来源节点不同，请先确认对应关系。"))
        n = len(regions)
        require(len(weights) == (0 if n == 1 else n * base.vertices), tr("区域权重与顶点数不符。"))
        require(all(_number(w, 0, 1) for w in weights) and
                all(abs(sum(weights[i:i+n])-1) <= 1e-6 for i in range(0, len(weights), n)),
                tr("每个顶点的区域权重须非负且合计为 1。"))
        object.__setattr__(self, "poses", poses)
        object.__setattr__(self, "regions", regions)
        object.__setattr__(self, "weights", weights)

    @property
    def project(self):
        return self.poses[0][0].project

    def data(self):
        neutral, *layers = [entry.entry(label) for entry, label in self.poses]
        return dict(format="pyrrha.normalSelection", neutral=neutral, layers=layers,
                    regions=list(self.regions), weights=list(self.weights),
                    allowDistinctNodes=self.allow_distinct_nodes)

    def save(self):
        require(self.project == current(), tr("请切回原工程。"))
        batches = {}
        for item, label in self.poses:
            if item.id not in batches:
                batches[item.id] = {p.frame: p for p in candidates(self.project, item.id)}
            require(item == batches[item.id].get(item.frame), tr("烘焙批次已改变，请刷新候选列表。"))
        return write(self.project, "atlases", "selection.json", self.data(), 32)


@dataclass(frozen=True)
class Mix:
    """Pairs of increasing integer frame and region-by-layer table, excluding neutral."""
    atlas: AtlasRef
    samples: tuple

    def __post_init__(self):
        require(isinstance(self.atlas, AtlasRef), tr("请选择已核验的图层。"))
        samples = []
        for frame, table in self.samples:
            require(len(samples) < 4096 and (not samples or integer(frame) > samples[-1][0]),
                    tr("最多 4096 帧，帧号必须严格递增。"))
            rows = tuple(tuple(row) for row in table)
            require(len(rows) == len(self.atlas.regions), tr("区域数量不符。"))
            for row in rows:
                require(len(row) == len(self.atlas.poses)-1, tr("系数列不包括中立层。"))
                require(all(_number(v, -16, 16) for v in row) and sum(map(abs, row)) <= 16,
                        tr("每个区域的系数绝对值之和不能超过 16。"))
            samples.append((integer(frame), rows))
        require(samples, tr("请至少提供一帧。"))
        object.__setattr__(self, "samples", tuple(samples))

    @property
    def project(self):
        return self.atlas.project

    def data(self):
        return dict(format="pyrrha.normalMix", naming="sequence", atlasSha256=self.atlas.stamp,
                    neutral=self.atlas.poses[0], layers=list(self.atlas.poses[1:]),
                    regions=list(self.atlas.regions),
                    samples=[dict(frame=f, coefficients=[list(row) for row in table])
                             for f, table in self.samples])

    def save(self):
        require(self.project == current(), tr("请切回原工程。"))
        self.atlas.check()
        return write(self.project, "mixes", "mix.json", self.data(), 16, version=2)
