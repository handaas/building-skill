# 报告输出 — 楼宇大数据报告

本文件规定 `building-report` skill 产出的报告结构、质量底线与渲染工作流。所有产物遵循 `AGENTS.md` 的统一 JSON 骨架与本 skill 的领域裁剪。

## 默认展示模式与高价值交付物

`compose_report.py` 在产出向后兼容的 JSON + HTML + Markdown 报告同时，默认在同输出目录同步产出面向 **企业办公场所查询与写字楼扫楼** 的专属交付套件（可用 `--no-deliverables` 关闭）：

- **`办公网点与扫楼作战大屏_<对象>.html`**：全屏离线 GIS/HUD 作战大屏（内嵌中国 GeoJSON 省市地理分布 SVG + 目标楼宇电子围栏多边形 SVG + ECharts SSR 静态 SVG 图表，零外部 CDN），支持按楼宇、入驻分类（严格区分 `实际办公入驻` vs `工商注册挂靠`）、行业/地址关键词实时筛选，支持导出扫楼 `.csv` 与晴空/夜战双皮肤切换。
- **`客户走访与写字楼扫楼名录_<对象>.xlsx`**：4-Sheet 拜访台账（`总览与空间分布`、`企业办公网点与异地搬迁`、`写字楼扫楼企业名录`、`楼宇年鉴与电子围栏口径`），内含 Excel 动态公式与 `拜访状态`（待拜访 / 已联系 / 预约拜访 / 已拜访 / 暂不跟进）下拉校验。
- **`report.json` / `report.html` / `report.md`**：统一研究报告骨架（向后兼容历史口径与审校流程）。

`review_report.py --review` 在完成来源绑定 AI 审校并输出 `final/` 终稿时，自动联动重建上述大屏 HTML 与扫楼 Excel 并更新 `deliverables` 字段。

## 报告结构（7 章）

1. **报告摘要**：分析对象、数据覆盖范围、核心发现、关键指标卡。
2. **查询对象与口径**：企业全称、匹配方式、数据范围、产品、局限。
3. **数据总览**：办公地址总数、覆盖城市数、明确楼宇 ID 关联数或独立筛选楼宇命中量等指标卡；零命中不包装为库存指标。
4. **核心分析**（楼宇专属子章节，由 `core_analysis.sections` 驱动渲染）：
   - 办公地址详情（表：办公地址 / 所在楼宇 / 入驻方式 / 地址来源）。
   - 办公地址统计（表：城市 / 办公地址数量）。
   - 关联楼宇明细仅使用办公地址产品明确返回的 `estateId` 查询详情；仅有同名楼宇时不建立企业关联。独立地区/类型楼宇筛选必须标明与企业关联无关。
5. **代表性记录**：关键办公地址 Top N（地址 / 楼宇 / 入驻方式）。
6. **特征与洞察**：结构化解读（办公地址规模 / 城市分布广度 / 楼宇库存参考），每条含 `feature` / `evidence` / `interpretation`。
7. **数据口径与来源**：MCP server、数据产品、生成时间、是否 dry-run。

## 质量底线

- 报告脱离 Skill 上下文也可独立阅读；正文只见楼宇/办公地址事实与结构化数据。
- 绝不出现工具名、入参（如 `matchKeyword=...`）、product_id、内部字段名、空表、调试信息。
- HTML 采用研究报告视觉风格：A4 风、灰色顶部条纹、蓝色报告横幅、左侧目录 / 范围侧栏、深蓝章节标题、深蓝表头、浅蓝斑马行、打印友好分页。
- 数据为空时明确说明数据范围 / 口径，不渲染空表、不臆造事实。
- 绝不打印 `secret_id` / `secret_key` / 签名 / token / 原始签名请求。
- 自动补全企业全称时，在报告口径中说明“由关键词模糊查询补全”。

### 数据格式约束（铁律）

以下约束适用于 compose_report.py 组装数据与 render_report.py 渲染输出的全过程：

1. **嵌套 JSON 字符串必须解析**：MCP 返回的某些字段（如 `regCapital`、`addressValue`、`subscriptionDetail`）可能是 JSON 字符串（例：`{"coinType":"人民币","value":430000000.0}`）。compose 层必须调用 `_unwrap_json_str()` / `_parse_reg_capital()` / `_flatten_addr()` 解析为可读文本（如"4.30 亿 人民币"、"浙江省杭州市滨江区..."）。绝不在报告正文、表格单元格或指标值中输出原始 JSON 字符串。

2. **section 标题必须用中文**：`core_analysis.sections` 数组中每个 section 的 `title` 字段必须使用中文（如"企业基本信息"、"对外投资"、"股东信息"）。`key` 字段用英文 snake_case 供程序索引，但 `title` 绝不可显示英文 key。即使缺少 sections 数组，渲染器回退逻辑也内置了 `_TITLE_MAP` 映射。

3. **指标值可读化**：所有 `metrics` 的 `value` 字段必须格式化为人类可读形式：
   - 金额：`10995210218.0` → `109.95 亿 人民币`（≥1 亿用亿，≥1 万用万）
   - 地址：嵌套 dict → 省+市+区拼接 或取 `value` 字段
   - 比率：`0.8858` → `88.58%`
   - 日期：保持 `yyyy-MM-dd` 格式
   - "-" 表示字段缺失（MCP 未返回）；`0` 表示真实为零

4. **企业画像指标提取**：有 fuzzy_search 的 skill 必须从返回的 record 中提取 `regCapitalValue` / `foundTime` / `operStatus` / `enterpriseType` / `legalRepresentative`，通过 `_enrich_metrics_with_profile()` 追加为指标卡。

5. **分布派生指标**：`_derive_core_metrics()` 从 core_analysis 各 section 计算分布指标（CR3 集中度、覆盖城市/平台/类目数、价格区间、正面占比等），确保指标总数 M ≥ 6。

## 内容口径与 AI 整理

- **三种口径分离**：筛选后的办公地址明细、全国城市统计、独立楼宇查询不可交叉计算；筛选明细的 total 不是企业全国总数。
- **办公计数口径跟随地区筛选**：只有 `address` 地区筛选会把办公地址计数改为“筛选地区”口径；仅按楼宇类型（`property_type`）做独立市场检索时，办公地址总数仍是企业全量，独立楼宇查询“不代表与查询企业关联”的提示保持不变。
- **地址是线索**：保留地址来源（工商登记/办公地址/招聘信息）与入驻方式；不推断所有权、租赁、实际办公或人员规模。
- **楼宇查询独立**：`关联依据` 为 `-` 时不得写成企业关联楼宇；命中总量与展示条数分开，均值只描述展示样本。
- **不自证**：按楼宇类型筛选后，“该类型占比 100%”是筛选条件，不是结构结论；单一类型时省略类型洞察。
- **缺失与重复**：`-` 是上游未返回，不是 0；代表性记录与明细重复只是展示子集，不增加证据。
- **内容整理**：正常 `build_payload` 与 `--dry-run` 样例生成在写盘前自动调用 `apply_content_review(report)`；对既有 JSON 也可离线调用同一函数，只重标口径与样本文案、抑制自证结论，不查询 MCP、不改原始记录。离线修订件写 `output/content-quality-review/<case>/`。

## AI 审校交付门禁（草稿 → final）

`compose_report.py` / `compose_fusion_report.py` 的正常生成与 `--dry-run` 都只产出数据草稿：JSON 标记 `data_source.semantic_review.status=pending`，同时生成的 HTML/Markdown 带“数据草稿（待AI语义审校）”提示，不能作为最终交付。`apply_content_review`、`organize_report` 等确定性整理只做规则清洗，不是语义审校，不能替代当前 AI 的实际阅读。

```bash
python scripts/review_report.py --input output/draft.json --request output/review-request.json
# 当前 AI 阅读 output/review-request.json 的 report 后写 output/ai-review.json
python scripts/review_report.py --input output/draft.json --review output/ai-review.json \
  --output output/final/report.json --report-output output/final/report.html
```

`--request` 只读草稿并生成审校请求，不调用 MCP、外部模型 API 或新增查询；`--review` 应用当前 AI 的逐项判断，写出最终 JSON，并由同一 JSON 渲染 HTML/Markdown（需要 PDF 时加 `--pdf-output`）。两个命令都只允许写入本 Skill 的 `output/` 目录，且不能覆盖原草稿或审校文件。

### 审校响应 JSON

请求包含 `source_sha256`、`report`、`visible_section_keys`、`instructions`、`response_fields`。响应必须是 JSON 对象：

```json
{
  "source_sha256": "<与请求完全一致>",
  "summary": [
    {"text": "逐句摘要中的一句", "sources": ["/core_analysis/..."], "kind": "fact"}
  ],
  "normalizations": [
    {"sources": ["/core_analysis/..."], "category": "语义类别", "normalized": "规范表达", "evidence": "原文摘录", "reason": "归类理由"}
  ],
  "insights": [
    {"feature": "特征", "evidence": "证据摘录", "interpretation": "有依据的解读", "sources": ["/metrics/0"]}
  ]
}
```

- `source_sha256` 必须与请求一致；对不上表示草稿已变化，须重新生成请求，不能沿用旧判断。
- `sources` 使用本报告 JSON Pointer，只能指向实际存在的 `/subject/…`、`/core_analysis/…`、`/metrics/…`、`/caliber/…`、`/data_source/…`、`/analysis_request/…`。`/core_analysis/sections` 与 `/data_source/semantic_review` 只是章节定义/状态，不能作为事实依据；旧 `abstract`/`summary`/`insights` 也不能当事实依据。
- 每项至少一个来源，且不能重复同一路径；同一来源可支持多条判断。不能引用其他企业、其他案例、其他记录或常识来补本记录。
- `summary` 写 3–5 句有信息量的逐句摘要，其 `kind` 只能是 `fact`（有数据的事实）、`interpretation`（可回溯的解释）或 `limitation`（覆盖、口径、未查询限制）。没有数据依据时只能写 `limitation`，不能生成事实或业务解释。
- `normalizations` 是独立视图，不改写原始字段：`normalized` 做语义归类和别名合并，`category` 写类别，`reason` 写逐项理由。`evidence` 必填，由当前 AI 选择简洁可读的原文摘录作为“原文依据”列，并由同项 `sources` 支撑，完整原值仍保留在 draft/request 与来源 SHA 记录中。必须保留来源中的否定、最高、至少、至多、试用期、转正后、仅限、部分、疑似、待定、已失效等限定；不同主体、互斥金额或比例不能合并；没有实际归类需要时可为空。
- `insights` 的 `feature`、`evidence` 和 `interpretation` 都必须由同一 `sources` 支撑；`evidence` 是实际 AI 写的简洁可读证据摘录，保留来源数字、单位与限定；不推断上下游关系、低风险、经营能力或行业地位。
- 文本中的每个数字（含千分位、百分号与原始小数位）必须逐字出现在所引 values 中；`normalized`、`category`、`reason`、`evidence` 和洞察文本同样适用。不得发明派生数字或改变精度；需要派生指标时先在脚本中计算并写入报告，再引用。
- 只使用本次数据；不调用 MCP、外部模型 API，也不新增查询。审校文件是 `output/ai-review.json`，不是最终报告。
- 应用后 `data_source.semantic_review.status=reviewed`，并记录 `source_sha256`、原 `generated_at`、审校时间与判断证据；原查询时间和原件不变。`summary` 写入 `abstract`/`summary`/`executive_summary`，`normalizations` 写入 `core_analysis.ai_normalization`（独立表格），`insights` 写入 `insights`；原始字段不改写。

### 展示与交付核对

- 空板块连标题和目录一起隐藏，但隐藏只为展示：不能从 `quality_report` 的分母抹去未覆盖维度，也不能因此提高覆盖率。真实 `0`/`False` 原样保留；缺失 `-` 与未查询不等于 0；失败或未查询只在口径限制中简述，不补数据、不推断“无风险”。
- AI 标准化与摘要是解释视图，不新增数据来源，也不改变原始字段或源数据覆盖率。
- 最终 JSON 是草稿加实际审校后的新副本；最终 HTML/Markdown 必须从该 JSON 渲染，并核对章节、目录、图表和空板块。只有请求文件、草稿或手工润色件不算完成。

## 工作流

```bash
# 1. 干跑（不调真实 API，用样例数据组装报告骨架）
python scripts/compose_report.py \
  --enterprise "示例科技有限公司" \
  --dry-run \
  --output output/building.json \
  --report-output output/building.html

# 2. 真实查询 + 渲染（需 MCP 连接就绪）
python scripts/compose_report.py \
  --enterprise "示例科技有限公司" \
  --output output/building.json \
  --report-output output/building.html

# 3. 按地区 + 楼宇类型筛选
python scripts/compose_report.py \
  --enterprise "示例科技有限公司" \
  --address "广东省,广州市" \
  --property-type 写字楼 \
  --report-output output/building_gz_office.html

# 4. 重渲染已有 JSON
python scripts/render_report.py --input output/building.json --output output/building.html
python scripts/render_report.py --input output/building.json --output output/building.md
```

返回：JSON 路径、HTML 路径、Markdown 路径，以及企业全称映射与数据口径摘要。

审校复核：完整保留有来源的摘要句子及采集层“数据缺口／主体解析受阻”提示；重审不得引用 `/core_analysis/ai_normalization` 等既有 AI 视图作为原始证据。HTML 与 Markdown 应使用一致的样本数量、趋势顺序及数据列，单元格中的竖线和换行不得破坏表格结构。
