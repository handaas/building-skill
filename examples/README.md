# building-skill：业务场景示例交付物

本目录与 [README.md](../README.md)、[PRODUCT_README.md](../PRODUCT_README.md) 中的业务场景一一对应，提供可直接打开查阅的最新完整交付物组合。

| 场景标题 | 模式 | 示例对象 | 快速查看交付物 |
| --- | --- | --- | --- |
| [西安软件园 vs 深圳湾科技生态园-二区 · 多楼宇/园区横向对标与选址模式](building_compare_xian_sz/README.md) | `building_compare` | 西安软件园 vs 深圳湾科技生态园-二区 | [HTML](building_compare_xian_sz/楼宇资产与园区走访看板_西安软件园_vs_深圳湾科技生态园-二区.html) · [Word](building_compare_xian_sz/多楼宇横向对标与选址专报_西安软件园_vs_深圳湾科技生态园-二区.docx) · [JSON](building_compare_xian_sz/data.json) |
| [华为技术有限公司 · 全国异地办公与跨省扩张足迹分析](building_footprint_huawei/README.md) | `footprint` | 华为技术有限公司 | [HTML](building_footprint_huawei/全国异地办公与跨省扩张看板_华为技术有限公司.html) · [Word](building_footprint_huawei/全国异地办公与跨省扩张专报_华为技术有限公司.docx) · [JSON](building_footprint_huawei/data.json) |
| [华为投资控股有限公司 楼宇大数据报告](building_huawei_holding/README.md) | `enterprise` | 华为投资控股有限公司 | [HTML](building_huawei_holding/办公网点与园区走访看板_华为投资控股有限公司.html) · [Word](building_huawei_holding/办公网点与园区布局专报_华为投资控股有限公司.docx) · [Excel](building_huawei_holding/客户走访与写字楼驻楼名录_华为投资控股有限公司.xlsx) · [JSON](building_huawei_holding/data.json) |
| [深圳湾科技生态园-二区 · 单楼宇/园区深度体检与走访模式](building_park_sz_bay/README.md) | `building` | 深圳湾科技生态园-二区 | [HTML](building_park_sz_bay/楼宇资产与园区走访看板_深圳湾科技生态园-二区.html) · [Word](building_park_sz_bay/单楼宇深度体检与走访专报_深圳湾科技生态园-二区.docx) · [Excel](building_park_sz_bay/楼宇资产与园区走访台账_深圳湾科技生态园-二区.xlsx) · [JSON](building_park_sz_bay/data.json) |
| [陕西省,西安市·产业园筛选 · 区域/商圈载体筛选与扫描模式](building_region_xian_parks/README.md) | `region_scan` | 陕西省,西安市·产业园筛选 | [HTML](building_region_xian_parks/楼宇资产与园区走访看板_陕西省,西安市·产业园筛选.html) · [Word](building_region_xian_parks/区域载体筛选与园区评估专报_陕西省,西安市·产业园筛选.docx) · [Excel](building_region_xian_parks/楼宇资产与园区走访台账_陕西省,西安市·产业园筛选.xlsx) · [JSON](building_region_xian_parks/data.json) |

## 说明与归档

- 场景元数据清单：[scenarios.json](scenarios.json)
- 以上示例均由实测数据按当前规范离线复编而成；各项指标口径、样本边界及局限详见各场景子目录 `README.md` 与报告文末「口径与边界」。
- 早期历史验收批次（2026-10-27）原始记录保留在本地 `test-records/live-replaced-20261027/`（仅本地审计留档，不随远端仓库发布）。
- 若场景包含 HTML 交互看板/报告，支持在浏览器中直接打开、离线交互筛选以及通过打印功能导出 PDF。
