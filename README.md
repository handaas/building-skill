# 企业办公场所与园区空间分布分析（building-skill）

基于公开企业办公网点与商业楼宇载体数据，支持企业办公布局分析、单楼宇/产业园深度体检、多楼宇横向对比与区域载体筛选四种模式，输出离线交互式空间看板 HTML、多工作表 Excel 走访名录、Markdown 摘要速报与结构化 `data.json`。

## 一句话安装

```bash
pip install -r building-skill/requirements.txt
# （可选）配置远程服务专属环境变量；未配置时自动连接本地 handaas-mcp-server
export BUILDING_MCP_URL="https://mcp.handaas.com/building/building_bigdata"
export BUILDING_MCP_TOKEN="<你的专属令牌>"
```

> **令牌安全提示**：专属 `BUILDING_MCP_TOKEN` 由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，**切勿提交到 Git 代码仓库、写入 URL、日志或对话记录中**；如发生泄露请立即轮换。

## 核心能力

- **四种分析模式自动路由**：支持企业全国网点分析、单楼宇/园区体检、多楼宇对比选址与区域载体筛选，可直接通过 `--query` 识别或用显式参数指定。
- **企业真实布局还原**：结合直属办公网点与全资运营子公司办公地址，区分实际办公与注册挂靠，识别招聘先导新址与异地办公线索。
- **楼宇含金量与迁移趋势**：解析高企/专精特新等榜单企业密度、资本与年限结构、硬件租金参数及近三年迁入迁出净流向。
- **驻楼名录与风控标讯核查**：隔离集团内部关联实体后输出可筛选、可导出 CSV 的驻楼企业走访名录，并按需核查重点驻楼企业的司法风险与招投标活跃度。

## 快速上手

### 1. 环境检查与离线样例验通（不消耗接口额度）

`--dry-run` 仅使用内置示例数据验证脚本与输出流程，不调用真实数据接口：

```bash
python3 building-skill/scripts/validate_config.py --allow-placeholders
python3 building-skill/scripts/collect_data.py \
  --enterprise "示例科技有限公司" \
  --dry-run \
  --output-dir building-skill/output/dry_demo \
  --build
```

### 2. 真实查询示例（含可选 PDF 导出）

```bash
# 按企业查询全国办公网点与驻楼名录
python3 building-skill/scripts/collect_data.py \
  --enterprise "<企业全称>" \
  --max-pages 1 \
  --output-dir building-skill/output/case_ent \
  --build --pdf

# 按单楼宇/园区深度体检
python3 building-skill/scripts/collect_data.py \
  --building "深圳湾科技生态园" \
  --max-pages 1 \
  --output-dir building-skill/output/case_bldg \
  --build

# 区域产业园筛选
python3 building-skill/scripts/collect_data.py \
  --address "广东省,深圳市" \
  --property-type 产业园 \
  --output-dir building-skill/output/case_region \
  --build
```

### 3. 基于已有 `data.json` 编译与质量复检

```bash
python3 building-skill/scripts/build_deliverables.py \
  --input building-skill/output/case_ent/data.json \
  --output-dir building-skill/output/case_ent \
  --pdf

python3 building-skill/scripts/verify_gate.py --dir building-skill/output/case_ent
```

## 交付物清单

| 文件 | 用途 |
| --- | --- |
| `办公网点与园区走访看板_<主体>.html` / `楼宇资产与园区走访看板_<主体>.html` | 离线交互式空间看板（内嵌 SVG 图表、筛选表、CSV 导出与 A4 打印样式） |
| `客户走访与写字楼驻楼名录_<主体>.xlsx` / `楼宇资产与园区走访台账_<主体>.xlsx` | 多工作表 Excel 台账（含走访进度下拉校验、楼宇结构与风控标讯核查） |
| `办公空间与园区速报_<主体>.md` / `楼宇资产速报_<主体>.md` | 精简 Markdown 摘要速报 |
| `data.json` | 清洗后的结构化数据与 `quality_report` 覆盖统计 |
| 同名 `.pdf`（可选 `--pdf`） | 由同一份 HTML 看板导出的 A4 PDF |
