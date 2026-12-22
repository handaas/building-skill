# 企业办公场所与园区空间分布分析（building-skill）

基于公开企业办公网点、异地办公图谱与商业楼宇载体数据，支持**全国异地办公与跨省扩张足迹（`footprint`）**、**企业网点穿透（`enterprise`）**、**单楼宇/产业园深度体检（`building`）**、**多楼宇横向对比（`building_compare`）**与**区域载体筛选（`region_scan`）**五种模式，按场景精准输出离线交互式空间看板 HTML、机构级可编辑 Word 专报（五模式全覆盖）、多工作表 Excel 台账（企业/单楼宇/区域筛选模式）与结构化 `data.json`。

## 核心能力

- **五种业务模式全覆盖与 Word 专报**：全部五种模式均原生产出离线交互式 HTML 看板与内嵌高清 2x 图谱的可编辑 Word 专报（`.docx`）；Word 采用独立 A4 报告封面（首页隐藏页眉页脚，采用场景插图）与中文字体使用微软雅黑，语言设为 `zh-CN`，顶部直出「数据洞察」，文末统一落位两个附录（「附录一：口径与边界」+「附录二：指标口径与专业术语注释」）。
- **司法风控时效双轨**：所有模式统一将公开司法涉诉按近 12 个月窗口切分为「当前存续 / 近12个月新增」与「12个月前历史陈案」，避免历史旧案扭曲当前履约与走访优先级判断。
- **企业真实布局与楼宇含金量**：结合多页办公明细、全资运营子公司基地、楼宇高企/专精特新密度、近三年迁入迁出轨迹与驻楼企业筛选名录，服务大客户走访、选址评估与招商决策。
- **模式专属精准交付与质量校验**：全套交付物由 `verify_gate.py` 内置交付校验项强校验（覆盖模式文件矩阵、Word 封面/字体/洞察/两个附录/图表嵌入数、HTML 内联 JS `node --check` 语法校验、0 空表格壳与 0 底层术语泄露）。

## 一句话安装

### 给智能体的一句话安装指引（旷湖 SKILL 平台）

将下方整段复制给你的 AI 智能体，仅替换最后一行的 Token 即可完成安装、配置并按需正式执行真实查询：

```text
请帮我安装并配置 building-skill：
1. 阅读并遵循本 Skill 的 SKILL.md 与 README.md，仓库地址按网络环境二选一：
   国外环境：https://github.com/handaas/building-skill
   国内环境：https://gitee.com/handaas/building-skill
   按当前环境规范安装到实际包含 SKILL.md 的目录；保留已有配置，不默认全局注册。
2. 使用旷湖 SKILL 平台在线 MCP：配置 BUILDING_MCP_URL（默认地址 https://mcp.handaas.com/building/building_bigdata，平台返回地址优先）；不部署本地 MCP，不索要 INTEGRATOR_ID / SECRET_ID / SECRET_KEY。
3. 将下方提供的完整 BUILDING_MCP_TOKEN 仅作为本 Skill 专属环境变量 BUILDING_MCP_TOKEN 注入运行 Python 的进程，不要配置或复用其他共享或跨 Skill 令牌变量；环境变量必须真正到达该进程，原样保留逗号等字符，不拆分、不解码、不放进 URL、不手动加 Bearer，不写入仓库、README、SKILL.md、示例配置、报告或终端历史，也不回显 Token 或原始鉴权错误。
4. 按本指引正式执行真实查询：使用 collect_data.py --build 按业务场景生成 离线交互 HTML 看板、Word 专报（.docx）、Excel 台账（.xlsx）、结构化 data.json，并通过 verify_gate.py 完成交付质量验收。安装依赖后在 Skill 目录运行 scripts/install_charts.py 校验离线 ECharts（隔离网络可用 --from-dir 指定本地资源目录），生成离线图表需要 Node.js，Word 高清图谱嵌入需本机可用 Chromium / Chrome / Edge。
5. 仅返回脱敏结果：安装目录、服务连接与工具元数据状态、真实查询数据范围与交付文件路径；缺少地址或 Token 时明确指出缺失项。

BUILDING_MCP_TOKEN：<在此粘贴本人在旷湖 SKILL 平台获取的 building-skill 专属完整 Token>
```

### 命令行手动安装与环境变量配置

```bash
python3 -m pip install -r building-skill/requirements.txt
python3 building-skill/scripts/install_charts.py

# （可选）配置远程在线 MCP 服务地址与专属令牌；未配置时自动连接本地 handaas-mcp-server
export BUILDING_MCP_URL="https://mcp.handaas.com/building/building_bigdata"
export BUILDING_MCP_TOKEN="<你的专属令牌>"
```

独立检出时从 Skill 根目录运行同一组命令，路径去掉前面的 `building-skill/` 前缀即可。隔离网络可用 `python3 scripts/install_charts.py --from-dir <本地图表资源目录>` 校验并安装 ECharts 及许可证；图表生成和成品查看均支持离线。

> **令牌安全提示**：专属 `BUILDING_MCP_TOKEN` 由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，**切勿提交到 Git 代码仓库、写入 URL、日志或对话记录中**；如发生泄露请立即轮换。

## 运行环境与接入说明

- **运行依赖**：Python 3.10+（核心依赖见 [requirements.txt](requirements.txt)）；Node.js（推荐当前 LTS，用于本地 ECharts 静态 SVG 预渲染及 HTML 内联脚本校验；查看已生成成品无需 Node.js）；Word 专报依赖 `python-docx` 与 `Pillow`（本地生成 A4 场景封面插图），2x 高清图表通过 Playwright Chromium 或本机 Chrome / Edge 确定性软件渲染；若尚未安装浏览器，可执行 `python3 -m playwright install chromium`。
- **远程在线接入（推荐）**：在运行 Python 的进程中注入 `BUILDING_MCP_URL` 与 `BUILDING_MCP_TOKEN`；客户端直接读取进程环境变量，不从 Skill 目录配置文件读取密钥。接入后可运行 `python3 scripts/validate_config.py --allow-placeholders` 与 `python3 scripts/mcp_client.py ping` 核验连通与工具元数据。
- **本地 STDIO 联调（可选）**：未配置远程 URL 时，通过 `scripts/mcp_server_wrapper.py` 自动拉起相邻仓库 `handaas-mcp-server` 下的专属服务；网关凭据保留在服务端 `.env` 中（可用 `HANDAAS_MCP_SERVER_ROOT` 与 `HANDAAS_UNIFIED_ENV` 指定路径），本 Skill 不读取、不复制、不打印密钥。
- **查询边界与质量口径**：传入 `--dry-run` 仅使用离线样例验证链路、不消耗接口额度；省略 `--dry-run` 且连接配置就绪时将发起真实业务查询。所有示例命令中的 `output/` 路径均为本机输出目录，不包含在远端 Git 仓库中；`data.json` 在 `data_source.quality_report` 中分列章节覆盖率（`section_coverage_pct`）、各范围明细覆盖（`detail_coverage`）与字段完整率（`field_completeness`），并在 `data_source.call_usage` 记录调用统计与 `BILLING_UNKNOWN` 保护状态；分页与断点环境变量支持 `HANDAAS_TAIL_PAGES`（0–10，调整满足条件时的尾页补采上限）、`HANDAAS_STRATIFIED_PAGES=1`（超百页大样本场景按位置分段抽样）、`HANDAAS_CHECKPOINT_BATCH`（同自然日同条件复用已校验分页断点，存放在本机 `output/.page-checkpoints/`）。
- **Word 跨平台版式与零截断门禁**：Word 专报采用场景化 A4 全出血封面、跨平台无衬线字体回退链（`微软雅黑` → `PingFang SC` / `Noto Sans CJK SC`，避免 macOS/Linux 字体变形）与分句完整性保护；每次构建由 `scripts/verify_gate.py` 自动核验文件组合、图文一致、括号闭合、无截断残尾与零内部工程术语泄露。

## 快速上手

### 1. 环境检查与离线样例验通（不消耗接口额度）

```bash
python3 building-skill/scripts/validate_config.py --allow-placeholders
python3 building-skill/scripts/collect_data.py \
  --mode footprint \
  --enterprise "示例科技集团有限公司" \
  --dry-run \
  --output-dir building-skill/output/dry_demo \
  --build
```

### 2. 真实查询示例

```bash
# 全国异地办公与跨省扩张足迹专项（HTML看板 + Word专报 + data.json）
python3 building-skill/scripts/collect_data.py \
  --mode footprint \
  --enterprise "<企业全称>" \
  --max-pages 6 \
  --output-dir building-skill/output/case_footprint \
  --build

# 按企业查询全国办公网点、全资子公司穿透与同楼宇走访名录（HTML + Word + Excel + data.json）
python3 building-skill/scripts/collect_data.py \
  --enterprise "<企业全称>" \
  --max-pages 6 \
  --output-dir building-skill/output/case_ent \
  --build

# 单楼宇/园区深度体检（HTML + Word + Excel + data.json）
python3 building-skill/scripts/collect_data.py \
  --building "深圳湾科技生态园-二区" \
  --max-pages 6 \
  --output-dir building-skill/output/case_bldg \
  --build

# 多楼宇横向对比与选址（HTML + Word + data.json）
python3 building-skill/scripts/collect_data.py \
  --building "西安软件园,深圳湾科技生态园-二区" \
  --max-pages 6 \
  --output-dir building-skill/output/case_compare \
  --build

# 区域产业园筛选（HTML + Word + Excel + data.json）
python3 building-skill/scripts/collect_data.py \
  --address "陕西省,西安市" \
  --property-type 产业园 \
  --max-pages 6 \
  --output-dir building-skill/output/case_region \
  --build
```

### 3. 基于已有 `data.json` 编译与质量复检

```bash
python3 building-skill/scripts/build_deliverables.py \
  --input building-skill/output/case_footprint/data.json \
  --output-dir building-skill/output/case_footprint

python3 building-skill/scripts/verify_gate.py building-skill/output/case_footprint
```

驻楼名录可用 `HANDAAS_STRATIFIED_PAGES=1` 启用分层取页。名录至少有 100 个结果页、本次预算至少 3 页且每个分段至少覆盖 3 页时，按来源返回顺序分段取页。园区与楼宇筛选条件保持不变，报告按本次取得的驻楼样本解读。

## 模式专属交付物清单

**HTML 阅读顺序**　园区比较并列显示租金与单位，物业费单列。单园区走访区分累计入驻与实际办公，区域筛选区分在册总量和入选名单。办公地点分布按省市汇总，集团办公网络单列全资子公司新增地址。走访名录在初始页面、清空筛选后和完整导出时应有相同条数。

| 模式 | HTML 看板 | Word 专报（`.docx`） | Excel 台账（`.xlsx`） | 结构化数据 |
| --- | --- | --- | --- | --- |
| `building_compare`（多楼宇对比） | `楼宇资产与园区走访看板_<主体>.html` | `多楼宇横向对标与选址专报_<主体>.docx` | 不输出 | `data.json` |
| `footprint`（全国异地扩张足迹） | `全国异地办公与跨省扩张看板_<主体>.html` | `全国异地办公与跨省扩张专报_<主体>.docx` | 不输出 | `data.json` |
| `enterprise`（企业办公网点） | `办公网点与园区走访看板_<主体>.html` | `办公网点与园区布局专报_<主体>.docx` | `客户走访与写字楼驻楼名录_<主体>.xlsx` | `data.json` |
| `building`（单楼宇体检） | `楼宇资产与园区走访看板_<主体>.html` | `单楼宇深度体检与走访专报_<主体>.docx` | `楼宇资产与园区走访台账_<主体>.xlsx` | `data.json` |
| `region_scan`（区域载体筛选） | `楼宇资产与园区走访看板_<主体>.html` | `区域载体筛选与园区评估专报_<主体>.docx` | `楼宇资产与园区走访台账_<主体>.xlsx` | `data.json` |

> 注：默认不再产出独立 `.md` 或 `.pdf` 文件（`building_compare` 与 `footprint` 模式亦不产出 `.xlsx`）；交互式 HTML 看板保留原生 `@media print` A4 打印能力，可在浏览器中直接打印或另存 PDF。

### 快速查看示例交付物

全部业务场景示例成品已整理在 [examples/README.md](examples/README.md)，点击下方链接可直接快速查看：

| 示例场景 | 模式 | 快速查看 |
| --- | --- | --- |
| 西安软件园 vs 深圳湾科技生态园-二区 · 多楼宇/园区横向对标与选址模式 | `building_compare` | [HTML](examples/building_compare_xian_sz/楼宇资产与园区走访看板_西安软件园_vs_深圳湾科技生态园-二区.html) · [Word](examples/building_compare_xian_sz/多楼宇横向对标与选址专报_西安软件园_vs_深圳湾科技生态园-二区.docx) · [JSON](examples/building_compare_xian_sz/data.json) · [说明](examples/building_compare_xian_sz/README.md) |
| 华为技术有限公司 · 全国异地办公与跨省扩张足迹分析 | `footprint` | [HTML](examples/building_footprint_huawei/全国异地办公与跨省扩张看板_华为技术有限公司.html) · [Word](examples/building_footprint_huawei/全国异地办公与跨省扩张专报_华为技术有限公司.docx) · [JSON](examples/building_footprint_huawei/data.json) · [说明](examples/building_footprint_huawei/README.md) |
| 华为投资控股有限公司 楼宇大数据报告 | `enterprise` | [HTML](examples/building_huawei_holding/办公网点与园区走访看板_华为投资控股有限公司.html) · [Word](examples/building_huawei_holding/办公网点与园区布局专报_华为投资控股有限公司.docx) · [Excel](examples/building_huawei_holding/客户走访与写字楼驻楼名录_华为投资控股有限公司.xlsx) · [JSON](examples/building_huawei_holding/data.json) · [说明](examples/building_huawei_holding/README.md) |
| 深圳湾科技生态园-二区 · 单楼宇/园区深度体检与走访模式 | `building` | [HTML](examples/building_park_sz_bay/楼宇资产与园区走访看板_深圳湾科技生态园-二区.html) · [Word](examples/building_park_sz_bay/单楼宇深度体检与走访专报_深圳湾科技生态园-二区.docx) · [Excel](examples/building_park_sz_bay/楼宇资产与园区走访台账_深圳湾科技生态园-二区.xlsx) · [JSON](examples/building_park_sz_bay/data.json) · [说明](examples/building_park_sz_bay/README.md) |
| 陕西省,西安市·产业园筛选 · 区域/商圈载体筛选与扫描模式 | `region_scan` | [HTML](examples/building_region_xian_parks/楼宇资产与园区走访看板_陕西省,西安市·产业园筛选.html) · [Word](examples/building_region_xian_parks/区域载体筛选与园区评估专报_陕西省,西安市·产业园筛选.docx) · [Excel](examples/building_region_xian_parks/楼宇资产与园区走访台账_陕西省,西安市·产业园筛选.xlsx) · [JSON](examples/building_region_xian_parks/data.json) · [说明](examples/building_region_xian_parks/README.md) |

## 目录结构与延伸阅读

```text
building-skill/
├── README.md                      # 安装、配置与使用指南
├── PRODUCT_README.md              # 面向业务用户的产品介绍与场景说明
├── SKILL.md                       # 智能体使用契约、场景路由与写作规范
├── requirements.txt               # 本 Skill 独立运行依赖
├── agents/openai.yaml             # 智能体元数据定义
├── assets/config.example.json     # 脱敏示例配置
├── examples/                      # 业务场景示例交付物与说明（见 examples/README.md）
├── references/
│   ├── deliverable-spec.md        # 交付物规范与数据口径
│   └── mcp-tools-reference.md     # MCP 工具参考 — building-mcp-server
└── scripts/
    ├── collect_data.py            # 数据采集、清洗、建模与 data.json 生成
    ├── build_deliverables.py      # 按场景清单离线编译交付物
    ├── verify_gate.py             # 交付物结构、图文、零截断与防泄露门禁
    ├── install_charts.py          # 离线 ECharts 校验与安装
    ├── mcp_client.py              # 专属单域 MCP 客户端
    ├── validate_config.py         # 环境与配置自检
    └── mcp_server_wrapper.py      # 本地 STDIO 服务安全启动器
```

- [使用流程、意图路由与执行契约（SKILL.md）](SKILL.md)
- [产品介绍与业务场景说明（PRODUCT_README.md）](PRODUCT_README.md)
- [业务场景示例交付物总览（examples/README.md）](examples/README.md)
- [`building-skill` 交付物规范与数据口径](references/deliverable-spec.md)
- [MCP 工具参考 — building-mcp-server](references/mcp-tools-reference.md)
