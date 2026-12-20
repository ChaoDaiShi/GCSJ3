export const defaultLandModel = 'object_extra_trees'

export const landModelNames: Record<string, string> = {
  object_mlp: '神经网络（MLP）', object_knn: 'K 近邻（KNN）', object_logistic: '多项逻辑回归',
  object_extra_trees: 'ExtraTrees（极端随机树）',
  svm_6band: '像元 SVM', rf_indices: '像元 RF', object_rf: '对象随机森林',
  object_lightgbm: '对象 LightGBM', object_catboost: '对象 CatBoost',
  stacking_before_crf: '对象 Stacking', obia_stacking: 'Stacking + DenseCRF',
}

// 选择框保留英文缩写，正文只使用简短名称。
export function displayName(name: string) {
  return name.split('（')[0]
}

export function modelPrinciple(id: string) {
  if (id.includes('mlp')) return '从已标注样本中学习波段、指数等特征怎样组合可以区分地类，再用学到的规律判断新样本。'
  if (id.includes('knn')) return '按波段、指数等特征找出最像的 7 个已标注样本，让它们投票。特征越相似，票的分量越大。'
  if (id.includes('logistic')) return '学习每个特征对各地类的影响，把特征加权后换算成各类的概率。'
  if (id === 'svm_6band') return '用六个波段区分地类，在特征空间中寻找一条让不同类别尽量分开的边界。'
  if (id === 'E_agreement') return '光谱 RF、邻域 RF 和 XGBoost 都达到阈值且同类才赋类。'
  if (id.includes('stacking')) return '先让随机森林、LightGBM 和 CatBoost 分别判断，再用逻辑回归综合三者的预测。'
    + (id === 'obia_stacking' ? '最后结合邻近格子的位置和光谱相似度调整分类。' : '')
  if (id.includes('extra_trees')) return '每棵树都用全部训练样本，随机挑选特征和候选分界值，再选出最能区分地类的分界。最后综合 240 棵树的判断。'
  if (id.includes('catboost')) return '使用对称树逐轮修正多分类预测。'
  if (id.includes('lightgbm')) return '梯度提升树优先分裂能降低损失的叶节点。'
  if (id.includes('xgboost')) return '逐轮加入决策树，降低前面各轮的预测损失。'
  if (id.includes('rf_patch')) return '同类内每个斑块等权，斑块内再按样本数均分权重。'
  if (id.includes('rf')) return '随机抽取样本和候选特征，综合多棵决策树的类别概率。'
  return ''
}

const labels: Record<string, string> = {
  blue: '蓝光', green: '绿光', red: '红光', nir: '近红外', swir1: '短波红外 1', swir2: '短波红外 2',
  ndvi: '植被指数', savi: '土壤调节植被指数', mndwi: '改进水体指数', ndbi: '建筑指数',
  ui: '城市指数', bsi: '裸土指数', ibi: '组合建筑指数',
  glcm_contrast: '纹理对比度', glcm_variance: '纹理方差', glcm_entropy: '纹理熵',
  elevation_m: '高程', slope_deg: '坡度', twi: '地形湿度指数', river_distance_m: '距河流距离',
}

export function featureLabel(field: string): string {
  const texture = field.match(/^(.+)_(mean|std)(3)?$/)
  if (texture) {
    const window = texture[3] ? '3×3' : '5×5'
    return featureLabel(texture[1]) + ' ' + window + (texture[2] === 'mean' ? ' 均值' : ' 标准差')
  }
  return labels[field] ?? field
}

export type ModelInput = {
  feature_names?: string[]
  meta_features?: string[]
  crf_bands?: string[]
  member_dims?: number[]
  raster_path?: string
}

export function dimensions(input?: ModelInput) {
  if (input?.member_dims?.length) return input.member_dims.join(' / ') + ' 维'
  return input?.feature_names?.length ? input.feature_names.length + ' 维' : '—'
}

export function featureBreakdown(fields: string[]) {
  const counts = new Map<string, number>()
  for (const field of fields) {
    let group = '其他特征'
    if (/^(blue|green|red|nir|swir1|swir2)$/.test(field)) group = '波段'
    else if (/^(ndvi|savi|mndwi|ndbi|ui|bsi|ibi)$/.test(field)) group = '指数'
    else if (/^(elevation_m|slope_deg|twi|river_distance_m)$/.test(field)) group = '地形水文'
    else if (field.startsWith('glcm_')) group = '纹理'
    else if (/_(mean|std)3?$/.test(field)) group = '邻域统计'
    counts.set(group, (counts.get(group) ?? 0) + 1)
  }
  return Array.from(counts, ([name, n]) => n + ' ' + name).join(' + ')
}
