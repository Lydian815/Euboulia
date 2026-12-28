# ZIP benchmarks

The free Windows x64 build was measured with a Ryzen 9 9955HX, 32 GB RAM and an NVMe drive. Each import used an empty library. Import includes decompression, parsing, deduplication and database writes. Build includes indexing, graphs, all-in EV and rake shares. Timings exclude ZIP preparation and UI rendering. CPU and RAM usage on the comparison slide include other applications. The 22M slide shows backend CPU and RAM. Disk activity covers the local volume.

External figures come from the [6.3M-hand test](https://bluffaces.com/articles/how-hand2note-4-speeds-up-game-analysis-tests-and-results/) and the [22M-hand test](https://www.vip-grinders.com/poker-tools/hand2note-review/). The measurements are from different machines and workloads. Exact timing boundaries and memory accounting differ or were not disclosed. The 22M reference reports 480 MB per million hands, compared with 673 MB here including indexes. Storage differences depend on configuration.

The separate 78,872,740-hand filter benchmark uses the median of five warm backend runs, excluding UI and rake calculations. A single day of position statistics took 3.97 ms, a month 27.48 ms and a 100–120 BB single-raised pot graph 2.18 s. First queries took 42.21 ms, 154.60 ms and 8.74 s respectively.

# Euboulia 免费版 · ZIP 导入和统计构建实测

## 630 万手跨机对照

本机整机 CPU 平均 14.0%，约 81 秒完成 630 万手导入与基础统计构建。对比公开高配机，导入吞吐约为 3.35 倍（180 ÷ 53.737），各自配置下构建吞吐约为 22.2 倍（600 ÷ 27.06），建库后磁盘少用约 92.5%（4.137 GB 对约 55 GB）。构建倍数受统计项目差异影响，不代表同一工作量下的引擎提速。

资源列依次为平均值与峰值。第一列为本机全程，后两列为 Bluffaces 同一测评的两台笔记本。该测评没有分别给出导入和构建阶段的负载。

| 项目 | Euboulia | 现有付费软件 · 高配 | 现有付费软件 · 普通 |
|---|---:|---:|---:|
| 处理器 | Ryzen 9 9955HX | i9-14900HX | i5-11300H |
| 安装内存 | 32 GB | 64 GB | 16 GB |
| CPU | 14.0% / 39.2% | 约 90% / 100% | 约 100% / 100% |
| 已用内存 GB | 16.4 / 17.9 | 约 59 / 60 | 约 14 / 16 |
| 磁盘活动 | 6.0% / 60.0% | 约 8% / 维护时约 60% | 约 8% / 峰值 100% |
| 纯导入 | 53.74 秒 | 约 180 秒 | 约 420 秒 |
| 统计构建 | 27.06 秒 | 约 600 秒 | 约 2,940 秒 |
| 至就绪 | 80.99 秒 | 约 900 秒 | 约 3,840 秒 |
| 牌库与索引 | 4.14 GB | 约 55 GB | 约 55 GB |

本机 CPU 和已用内存为整机值，磁盘为 E 盘逻辑卷，均含后台活动。公开测评没有明确进程范围、采样周期和测量起止点，列出原值便于参考。普通机的维护尖峰另记约 80%。两台对照机均启用超 13,000 项统计，另计数据库维护。免费版仅建基础统计。两边的牌谱、硬件及工作量存在差异。

## 本机导入与构建

使用 Windows x64 免费版，默认 16 个解析工作线程。读取本地 GG 现金桌记录，制作单层 ZIP，Deflate 6。两种规模各导入两次，每次新建空库。预检、源文件打包与桌面渲染时间另计。

| 牌量 | 测试 | 纯导入 | 手/秒 | 构建 | 总耗时 | 库含索引 | 净额留空 |
|---|---|---:|---:|---:|---:|---:|---:|
| 630 万 | 首轮 | 57.193 s | 110,153 | 30.55 s | 88.12 s | 4.137 GB | 348 |
| 630 万 | 资源复测 | 53.737 s | 117,238 | 27.06 s | 80.99 s | 4.137 GB | 348 |
| 2,200 万 | 首轮 | 202.464 s | 108,661 | 105.00 s | 307.73 s | 14.796 GB | 19,552 |
| 2,200 万 | 资源复测 | 206.346 s | 106,617 | 113.42 s | 320.08 s | 14.796 GB | 19,552 |

四次入库均无重复和解析错误。净额留空的手牌仍保留在库中。导入包括解压、解析、去重和提交。构建包括手牌索引、盈利曲线、全下权益和抽水分摊。总耗时包含阶段切换及收尾。

## 分阶段测量

每格为时间加权均值 / 采样峰值。后端内存取工作集。构建阶段资源从导入完成算到任务结束，含收尾。

| 牌量 | 阶段 | 后端 CPU | 整机 CPU | 后端 GB | 后端占物理内存 | 整机内存 | 磁盘活动 |
|---|---|---:|---:|---:|---:|---:|---:|
| 630 万 | 导入 | 6.3% / 14.0% | 12.1% / 39.2% | 1.33 / 1.76 | 4.0% / 5.3% | 50.2% / 53.5% | 8.3% / 60.0% |
| 630 万 | 构建 | 12.3% / 33.4% | 17.7% / 39.1% | 0.53 / 1.13 | 1.6% / 3.4% | 46.4% / 48.0% | 1.5% / 36.2% |
| 630 万 | 全程 | 8.3% / 33.4% | 14.0% / 39.2% | 1.06 / 1.76 | 3.2% / 5.3% | 48.9% / 53.5% | 6.0% / 60.0% |
| 2,200 万 | 导入 | 6.4% / 13.9% | 12.7% / 40.6% | 1.67 / 2.89 | 5.0% / 8.6% | 51.1% / 58.8% | 12.8% / 76.0% |
| 2,200 万 | 构建 | 12.2% / 46.4% | 19.5% / 67.4% | 0.89 / 4.33 | 2.7% / 12.9% | 46.6% / 54.2% | 2.0% / 71.9% |
| 2,200 万 | 全程 | 8.4% / 46.4% | 15.1% / 67.4% | 1.39 / 4.33 | 4.2% / 12.9% | 49.5% / 58.8% | 9.0% / 76.0% |

Windows 每约 0.5 秒采样。进程 CPU 来自 GetProcessTimes，按 32 个逻辑处理器合计 100% 折算。整机 CPU 来自 GetSystemTimes。工作集来自 GetProcessMemoryInfo。物理内存按 GlobalMemoryStatusEx 报告的可见容量计。磁盘活动按 Windows LogicalDisk 的 100% 减空闲时间计算。逻辑卷读写包含其他程序，可能命中系统缓存。采样峰值可能遗漏短时尖峰。

Windows 记录的后端主进程工作集峰值另为 1.90 GB 和 4.64 GB。该值覆盖进程生命周期，无法严格划分到各阶段。GB 使用十进制单位。

## 2,200 万手公开参考

VIP-Grinders 使用 Ryzen 7 台式机、32 GB 内存和 NVMe SSD。原文称导入均速约 9,200 手/秒，未公布 CPU、内存及磁盘活动比例，也没有说明纯导入计时是否包含构建。其范围分析与本机位置统计和曲线筛选的计算内容不同。

本机首轮导入为 108,661 手/秒，资源复测为 106,617 手/秒，约为公开测值的 11.6 倍。首轮与公开测值的比值约 11.8。不代表同机加速倍数。对方报告每百万手约 480 MB，本次本机含索引约 673 MB。两篇公开测评的存储口径差异很大，不能将某一组比例推广到其他配置。

## 输入与复核

- 630 万手，770 个 TXT，压缩后 0.900 GB，展开 7.243 GB。
- 2,200 万手，2,686 个 TXT，压缩后 3.453 GB，展开 27.113 GB。

## 2,200 万手建库后查询

免费版后端接口，首次执行后再测五次，后五次取中位数。全池与抽水查询可能读取预计算结果或复用缓存，未计界面绘制。

| 测项 | 首次 ms | 预热后 ms |
|---|---:|---:|
| 全池曲线及抽水 | 27.35 | 13.76 |
| 90–105 BB 位置 | 10.48 | 2.62 |
| 100–120 BB 单次加注底池位置 | 3.88 | 2.52 |
| SB 和 CO，未摊牌，52.5–122.5 BB，至少 5 人，3Bet 底池位置 | 2.91 | 2.62 |
| 100–120 BB 单次加注底池曲线 | 1595.05 | 475.05 |
| 同一曲线及抽水 | 659.38 | 511.98 |
