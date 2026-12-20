import type { AccuracyEvaluation } from '../types/api'
import { dimensions, featureBreakdown } from './modelInputs'

export const metrics = {
  oa: '总体准确率 OA',
  group: '地块等权 OA',
  kappa: '一致性系数 Kappa',
  macro: '宏平均 F1',
  precision: '查准率',
  recall: '查全率',
  f1: '单类 F1',
  inputs: '输入维度',
}
export type Metric = keyof typeof metrics
export type ClassMetric = 'precision' | 'recall' | 'f1'
export const percent = (value?: number | null) =>
  value == null ? '未提供' : (value * 100).toFixed(2) + '%'
const count = (n: number) => n.toLocaleString('zh-CN')
const sum = (values: number[]) => values.reduce((s, n) => s + n, 0)

type Explanation = { meaning: string; formula: string; example: string; result: string; note?: string }

// 展示值沿用离线评价结果，算例用原始计数，避免用已经四舍五入的百分数反推。
export function explain(row: AccuracyEvaluation, key: Metric, index: number, label: string): Explanation {
  const n = row.sample_count
  const matrix = row.confusion_matrix
  const missing = '本批次未提供计算明细'
  switch (key) {
    case 'inputs':
      return {
        meaning: '模型为每个像元或地块读取多少个特征。维度越多，准确率未必越高。',
        formula: '输入维度 = 进入分类器的特征列数，不含地类标签和编号',
        example: row.feature_names ? featureBreakdown(row.feature_names) : missing,
        result: dimensions(row),
        note: row.meta_features ? '这里统计基础模型的输入，融合层单独使用 ' + row.meta_features.length + ' 个类别概率。' : undefined,
      }
    case 'oa': {
      const hits = matrix?.map((line, i) => line[i])
      return {
        meaning: '全部测试格子中有多少分对了？每格算一票，面积大的地块影响更大。',
        formula: '总体准确率 = 四类分对的格子总数 ÷ 全部测试格子数',
        example: hits ? `(${hits.map(count).join(' + ')}) ÷ ${count(n)} = ${count(sum(hits))} ÷ ${count(n)}` : missing,
        result: percent(row.oa),
        note: '分子中的四个数按建设用地、耕地、林草植被、水体排列，对应混淆矩阵的对角线。',
      }
    }
    case 'group':
      return {
        meaning: '每个地块组算一票。先在各组内算正确率，再求平均，避免大地块主导结果。',
        formula: '地块等权准确率 = 各组正确率之和 ÷ 测试地块组数',
        example: row.group_counts ? `${row.group_count} 组正确率之和 ${sum(row.group_counts.map(g => g.correct / g.total)).toFixed(5)} ÷ ${row.group_count}` : missing,
        result: percent(row.group_equal_oa),
      }
    case 'kappa': {
      // 随机一致率由真实类别与预测类别各自的边际比例计算。
      const products = matrix?.map((line, i) => sum(line) * sum(matrix.map(source => source[i])))
      const pe = products && n ? sum(products) / (n * n) : null
      return {
        meaning: '扣除按类别比例随机猜中带来的一致性后，预测与人工标注有多一致？1 表示完全一致，0 表示与随机水平相当。',
        formula: 'Kappa = (总体准确率 − 随机一致率) ÷ (1 − 随机一致率)',
        example: pe != null && row.oa != null ? `(${row.oa.toFixed(5)} − ${pe.toFixed(5)}) ÷ (1 − ${pe.toFixed(5)})` : missing,
        result: row.kappa?.toFixed(3) ?? '未定义',
        note: products && pe != null ? `随机一致率 = 各类「人工标注数 × 模型预测数」之和 ÷ 总格数² = ${count(sum(products))} ÷ ${count(n)}² ≈ ${percent(pe)}。` : undefined,
      }
    }
    case 'macro':
      return {
        meaning: '四种地类各占四分之一，水体等样本少的类别与大面积地类同等重要。',
        formula: '宏平均 F1 = (建设用地 F1 + 耕地 F1 + 林草植被 F1 + 水体 F1) ÷ 4',
        example: row.macro_f1 == null ? missing : `(${row.class_metrics.map(m => percent(m.f1)).join(' + ')}) ÷ 4`,
        result: percent(row.macro_f1),
      }
  }

  // 行总数是人工标注数，列总数是算法报出数，对角线是两者重合的数量。
  const value = row.class_metrics.find(m => m.class_id === index + 1)?.[key]
  const result = percent(value)
  const tp = matrix?.[index][index] ?? 0
  const actual = matrix && sum(matrix[index])
  const predicted = matrix && sum(matrix.map(line => line[index]))
  const note = actual && predicted != null
    ? `人工标注 ${count(actual)} 格，模型报出 ${count(predicted)} 格。其中认对 ${count(tp)} 格，误报 ${count(predicted - tp)} 格，漏报 ${count(actual - tp)} 格。`
    : undefined
  if (key === 'precision') return {
    meaning: `模型报出的${label}，有多少符合人工标注？误报越少，查准率通常越高。`,
    formula: '查准率 = 认对数 ÷ (认对数 + 误报数)',
    example: predicted ? `${count(tp)} ÷ (${count(tp)} + ${count(predicted - tp)})` : actual ? '模型没有报出该类，按项目口径记为 0' : missing,
    result, note,
  }
  if (key === 'recall') return {
    meaning: `人工标注的${label}中，模型找回了多少？漏报越少，查全率越高。`,
    formula: '查全率 = 认对数 ÷ (认对数 + 漏报数)',
    example: actual ? `${count(tp)} ÷ (${count(tp)} + ${count(actual - tp)})` : missing,
    result, note,
  }
  return {
    meaning: `${label}既要少误报，也要少漏报。F1 是查准率和查全率的调和平均值，两者都高时得分才高。`,
    formula: 'F1 = 2 × 认对数 ÷ (2 × 认对数 + 误报数 + 漏报数)',
    example: actual && predicted != null ? `2 × ${count(tp)} ÷ (2 × ${count(tp)} + ${count(predicted - tp)} + ${count(actual - tp)})` : missing,
    result, note,
  }
}
