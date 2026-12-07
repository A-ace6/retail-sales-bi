# 零售企业销售经营分析与 Power BI 看板

一家跨国电子零售商的销售额由哪些品类贡献？5 月反弹主要来自订单量还是客单价？历史高价值客户中，哪些值得优先召回？本项目用 SQL 整合销售、商品、客户和门店四张表，用 Power BI 展示分析结果。样本是虚构零售企业的公开练习数据，观察期为 **2016-01-01 至 2021-02-20**。[Maven Analytics 数据说明](https://mavenanalytics.io/data-playground/global-electronics-retailer)

**[下载带数据的 Power BI 报表](powerbi/Retail.pbix?raw=true)** · [四页看板预览](docs/dashboard.md) · [项目 SQL](sql/retail.sql) · [汇总结果](results/overview.csv)

![Power BI 客户分层页，展示各客群人数、销售贡献及经营指标](docs/segments.png)

## 全期经营指标

| 销售明细 | 独立订单 | 购买客户 | 标价 GMV | 客单价 | 全期复购率 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 62,884 行 | 26,326 笔 | 11,887 人 | $55,755,479.59 | $2,117.89 | 61.18% |

GMV 用销售数量乘商品表美元标价计算。原始数据提供商品标价与单位成本，未提供实际折扣、退款和实收金额。复购率以观察期内至少下过两笔独立订单的 7,272 名客户为分子，在此期间购买过的客户为分母。[指标与建模说明](docs/method.md)

## 三项经营发现

**1. 电脑品类贡献约三分之一销售额。** Computers 的标价 GMV 为 $19,301,595.46，占全期 34.62%；第二名 Home Appliances 占 19.36%。电脑品类的估算毛利同样居首，约 $11.28M。可优先在电脑品类试验重点商品的陈列和备货，比较试验组与对照组的订单数、毛利额和缺货率。库存与曝光数据需另行采集。[品类明细](results/category_performance.csv)

**2. 2020 年 5 月的反弹来自订单量，客单价同期下降。** 选择样本中最近一个完整的 5 月。订单从 4 月的 80 笔回升到 455 笔，客单价从 $2,720.53 降至 $1,929.73。标价 GMV 环比增长 303.43%，但较上年同月仍低 44.93%。门店渠道贡献了约 79% 的环比增量。评估排班或预算时，应同时比较上月、上年同月和渠道订单量。数据无法判定促销或客流变化的原因。[月度趋势](results/monthly.csv) · [渠道拆解](results/may_channels.csv)

| 月份 | 订单 | 标价 GMV | 客单价 |
| --- | ---: | ---: | ---: |
| 2019-05 | 808 | $1,594,446.47 | $1,973.32 |
| 2020-04 | 80 | $217,642.10 | $2,720.53 |
| 2020-05 | 455 | $878,026.63 | $1,929.73 |

**3. 有 1,351 名高价值客户超过一年未下单。** 以 2021-02-21 为快照日，累计购买至少两次、累计标价金额达到全体购买客户第 80 百分位（$7,496.39）者，共 2,164 人，贡献 50.95% 的 GMV。其中 813 人近一年内下过单，另外 1,351 人历史贡献占全期 GMV 的 31.18%。后一组可用于召回试验，建议随机保留对照组，以 60 天增量复购率和扣除触达成本后的增量毛利评估效果。[客群汇总](results/segments.csv) · [高价值客户名单](results/high_value_customers.csv)

## 打开与复现

- **看成品**：用 Windows 版 Power BI Desktop 打开 [Retail.pbix](powerbi/Retail.pbix?raw=true)。四个页面已载入数据，可筛选年份、渠道或高价值运营组。直接在 GitHub 上可看[报表截图](docs/dashboard.md)。
- **改报表**：克隆或下载完整仓库，用 Power BI Desktop 打开 [Retail.pbip](powerbi/Retail.pbip)，首次打开点击“立即刷新”。报表工程内嵌由 SQL 结果生成的数据快照，可以离线刷新。
- **重算数据**：在仓库根目录执行以下命令。使用 Python 3.10+ 标准库及 SQLite，无第三方 Python 依赖。首次执行从 Maven 的公开存储下载并核验固定版本；已有 ZIP 时可离线运行。

```bash
python run.py
# 或使用同一版本的本地 ZIP
python run.py --zip "/path/to/Global Electronics Retailer.zip"
```

运行会生成本地数据库 `build/retail.sqlite`、更新 `results/` CSV 和质量报告，并生成 Power BI 可编辑工程。发布的 PBIX 为经过 Desktop 刷新后另存的快照。重新生成工程后，如需更新单文件成品，打开 PBIP、刷新并另存为 PBIX。

## 数据与核验

数据由 Maven Analytics 提供，来源页标注 Microsoft、Public Domain。来源 ZIP 的 SHA-256 固定在 [run.py](run.py)。项目只导入所需业务字段，客户名单保留样本客户编号。原始样本共五张业务表，分析使用其中四张；商品价格已统一为美元，无需使用汇率表。[数据来源与字段说明](https://mavenanalytics.io/data-playground/global-electronics-retailer)

订单行与商品、客户、门店关联后仍为 62,884 行。Python 直接从源 CSV 独立计算金额、人数及复购人数，SQL 再按订单、客户、品类和月份分别对账，金额核至美分。2021 年 2 月只覆盖至 20 日，月表已标记为非完整月份。[质量检查结果](results/quality.json)
