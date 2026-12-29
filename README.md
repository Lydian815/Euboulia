# Euboulia · 良谋

[**Download for Windows x64 · 下载 Windows 版**](https://github.com/Lydian815/Euboulia/releases/latest/download/Euboulia-Win64.zip) · [简体中文](#中文说明) · [Release files](https://github.com/Lydian815/Euboulia/releases/latest) · [GPL-3.0](LICENSE)

![Euboulia free poker tracker](posters/en/00-cover.png)

Euboulia is a local cash game review tool for Windows x64. It supports English GG no-limit Hold’em cash game histories, profit graphs, all-in EV, player and group statistics, hand replay and CSV export.

Free to use, with no subscription or sign-in. The application runs locally and keeps your hand histories on your PC.

## Getting started

1. Extract `Euboulia-Win64.zip` into a writable folder and run `Euboulia.exe`. Microsoft Edge WebView2 Runtime is required.
2. The first launch opens a five-step guide in English. Use **Next**, the chapter list or the arrow keys. Press Esc to dismiss it. Reopen **Getting started** above **Libraries & Import** at any time.
3. Select **Libraries & Import** to load a folder of TXT files, a ZIP archive or a UTF-8 CSV with one complete hand per row in the `raw` column.
4. Select **Player Stats Popup** to review the current filters, or click a name in **Players & Groups** to open an individual report.

Choose **简体中文** in the guide or change **Settings → Interface language**. The preference applies to all libraries. Back up the entire `local` directory with the app closed. Keep that directory private.

## Updates and quick index

Open **Check for updates** in the sidebar. The app checks the public GitHub release daily by default. Disable this in the same panel for offline use. Only a user-initiated install downloads the Windows release. Checks do not send hands or statistics. The installer checks GitHub's SHA-256 digest, keeps the local library, backs up replaced files and restarts. Users of 1.0.0 and 1.0.1 must upgrade manually once. Close the old app first, back up its complete `local` folder, extract the new build to a separate writable folder and copy `local` next to `Euboulia.exe`.

Imports automatically build a compact action index. In 1.0.3, even a duplicate-only import checks for interrupted indexing. Missing indexes are rebuilt automatically. If only the quick index is missing, existing stats are reused. If you stop a repair, the hands stay in the library. Reimport the same file or choose **Build stats index** to resume. For an existing database, use **Libraries & Import → Build quick index**. For an interrupted import that already committed the hands, start with **Build stats index**. No need to import those hands again. Index size is shown after the build. A test library of 78.87 million hands needed 1.33 GB of extra disk space. Your data and available memory affect size and speed. Loading cold files can take longer than subsequent queries.

## Line Analysis and replay

After the first import that adds hands and finishes indexing, an 11-chapter walkthrough opens. Revisit it under **Getting started → 2 · Review**. Duplicate-only imports and index rebuilds do not start it.

Choose **Line Analysis → Quick filters** for 42 presets or save a combination of your own. Try BB vs BTN, then select 3-Bet to see how often you reraised a direct open. The direct-open filter accepts all open sizes unless you specify one. The fixed player card uses its own open band of 2 to under 3.3 BB. Six players must be dealt in. Quick filters exclude antes, straddles and cash drops. Postflop requires a raised pot and two players entering the flop. Choose **All** for the first decision on that street. A facing size switches this to the response to the first bet. IP/OOP follows postflop order relative to the identified opponent. Stack bands and preset ranges exclude the upper endpoint. Custom size ranges include both endpoints. Use **Run query** above one million hands. Large, uncached searches can take time while histories are decoded.

In **Manual lines**, start with a heads-up single-raised pot or use **By position** to include preflop play. Set a target by clicking its step number. Bet limits are inclusive percentages of the pot before the bet. The selected player or group applies to the target actor. Use **Save line** to reuse the sequence.

**Target action** counts matches at the selected decision. **Full line** also checks the remaining steps against the same opportunities. Action profit adds the player's previous contributions back to net. EV differences use only hands with both values. The monthly graph, 13×13 range, hand strength and next action tabs use the complete filtered sample. Board and draw tags may overlap. Unknown hole cards stay separate. Including revealed cards introduces selection bias.

Expand **Hand list** or select a row label to inspect hands. A line hit opens at the target action. From **Hands**, click a hand and select **Table replay**. Use Space to play or pause, arrow keys to step, or drag the timeline. Only cards recorded as dealt are shown before settlement. Existing libraries can rebuild the stats index. Query time depends on line, scope and index coverage.

## Performance

The measurements below were taken with version 1.0.0, before the additional line index.

The monitored 6.3 million hand ZIP import took 53.74 s on a Ryzen 9 9955HX laptop with 32 GB RAM. Basic statistics took 27.06 s to build. The backend averaged 8.3% CPU and 1.06 GB of RAM during the run.

[![Resource use and speed](posters/en/01-resources.png)](posters/en/01-resources.png)

[22M hands](posters/en/02-zip.png) · [Free and open source](posters/en/03-free.png) · [78.87M hands and filters](posters/en/04-filters.png)

The comparisons use separate published runs, different hands and different statistics. The 6.3M reference enabled over 13,000 stats. Build ratios reflect that difference. See the [benchmark notes](posters/Benchmarks.md) for timings, scope and references.

## Building Euboulia

To build from source, use the matching [`Euboulia-Dependencies-Win64.zip`](https://github.com/Lydian815/Euboulia/releases/download/v1.0.0/Euboulia-Dependencies-Win64.zip) alongside the source folder. The PowerShell commands below require Visual Studio 2022 with MSVC x64, the Windows SDK and the .NET Framework 4.x C# compiler.

## 中文说明

[**下载 Windows x64 免安装版**](https://github.com/Lydian815/Euboulia/releases/latest/download/Euboulia-Win64.zip) · [性能对比](posters/zh/01-resources.png) · [2,200 万手实测](posters/zh/02-zip.png) · [大库筛选](posters/zh/04-filters.png)

![免费使用，开放源码](posters/zh/03-free.png)

面向 Windows x64 的本地现金桌复盘工具，当前版本为 1.0.3。支持 Hero、单个玩家、手动分组和全体合计，可查看累计盈利曲线、位置表现、手牌明细、收藏和 CSV 导出。

首次启动默认显示英文。点击教程右上角的「简体中文」可直接切换语言，继续浏览当前章节。也可在左下角 **Settings → Interface language** 选择「简体中文」，点击 **Save settings** 保存。

五步教程介绍导入、筛选、盈利曲线、玩家统计和手牌回放。点击章节或用左右方向键切换，按 Esc 可退出。关闭后不再自动弹出，随时可点左下角「牌库管理与导入」上方的「使用教程」重看。教程里的图例为示意，不会写入示例牌谱。

点击左侧「设置」选择简体中文或 English，保存后刷新当前页。语言偏好保存在本机 `local/language.txt`，适用于所有牌库。玩家名、分组名和原始牌谱保持原样。

将 `Euboulia-Win64.zip` 完整解压到有写入权限的目录，双击 `Euboulia.exe`。系统需要 Microsoft Edge WebView2 运行时。应用使用本机回环地址，牌库、缓存和窗口配置保存在同级 `local` 文件夹。备份时请退出应用再复制整个文件夹。请勿将使用过的目录当作安装包分发。

进入「牌库管理与导入」，选择文件或目录，检查来源名称后开始导入。当前支持 GG 英文 `Poker Hand #` 格式的无限注德州扑克现金桌牌谱。目录递归读取 TXT 和 CSV，也可以直接选择单个 ZIP 或嵌套 ZIP。CSV 使用 UTF-8，每行的 `raw` 存放整手原文，`account_ids` 可选。来源名称只用于区分数据，修改名称不会转换牌谱格式。

左侧点击「玩家统计 Popup」打开独立统计页，可直接切换 Hero、全体合计、分组合计或搜索玩家。日期和牌局筛选与盈利概览共用。

左下角「检查更新」默认每日向 GitHub 查询一次公开版信息，可关闭。不会上传牌谱或统计，确认安装时才下载 Windows 包，核对 GitHub 的 SHA-256 摘要、保留本地牌库、备份被替换的文件并重启。1.0.0 和 1.0.1 需要先手动升级一次。关闭旧版并备份整个 `local` 目录，解压新版至新的可写目录，首次启动前将 `local` 复制到新版 `Euboulia.exe` 旁。

导入后自动构建快捷筛选索引。1.0.3 起，即使全部手牌重复，也会核对索引并自动补建缺失项。只缺快捷索引时复用已有统计。中途停止会保留手牌，重新导入同一份牌谱或点「补建统计索引」即可继续。旧库在「牌库管理与导入 → 补建快捷索引」启用。若上次已入库但构建中断，先点「补建统计索引」，无需重导已入库的手牌。界面显示实际索引大小。7,887 万手样本额外占用约 1.33 GB，具体大小因牌谱而异，冷盘首次读取可能比后续查询慢。

首次成功新增手牌并完成统计后，自动进入 11 节复盘教学。在左下角「使用教程 → 2 · 导入后」随时重看。仅导入重复手牌或补建索引不会触发。

打开「线路分析 → 快捷筛选」，可使用 42 个预设，也能保存自己的组合。例如选 BB 对 BTN 再点 3-Bet，查看直接面对开池时再加注的频率。快捷筛选默认不限开池尺寸，固定玩家统计卡则使用 2 到不足 3.3 BB 的开池范围。限标准六人发牌，排除前注、抓盲和额外注入底池。翻后须翻前有加注且单挑进入翻牌。「全部」按本街首次决策，若指定面对下注尺寸则看对首次下注的回应。IP/OOP 以关键对手的翻后行动顺序判断。筹码和预设区间含下限、不含上限，自定义尺寸区间包含两端。超过一百万手时配好条件再点「查询」。大库首次查询可能需要读取大量牌谱，请留出解码时间。

在「手动线路」中选择单挑单次加注池或指定位置。点步骤序号指定目标，下注上下限按行动前底池的百分比填写，包含两个端点。右上角选择的玩家或组限定目标行动者。可保存线路，下次重新载入。

「目标动作」统计目标步是否命中，「完整线路」在相同机会中继续核对后续动作。动作收益等于整手净盈利加上目标动作前已投入的筹码。EV 差值仅使用两者都已知的手牌。盈亏曲线按月累计，翻前范围、牌力和下一步行动使用全部匹配样本。牌面和听牌标签可能重叠，事后亮牌存在选择偏差。实际查询时间取决于线路、筛选条件和索引覆盖情况。

点行名或展开「手牌明细」可定位到目标动作。也可在「手牌记录」打开逐街牌谱，点「牌桌回放」。空格暂停或播放，左右键逐步回放，支持拖动进度、跳街和调速。结算前仅展示牌谱明确记录为发给玩家的底牌。

进入「玩家与分组」，点击名字打开该玩家的全库统计，点「盈利曲线」可切换到该玩家的概览。在「盈利概览」点「玩家统计」则沿用当前玩家、分组和筛选条件。悬停或点击数字查看定义与样本，可按导入批次查看。老牌库若缺少索引，在「牌库管理与导入」中补建统计索引。

宣传图的基准测试使用 1.0.0 版，当时尚未加入线路索引。

## 统计口径

- **翻前行动** 的 VPIP 和 PFR 按有对应决策的玩家手计算。开池、防守和再加注表使用六人桌常规盲注样本。直接面对开池的 3Bet、Cold Call 和盲位防守限开池额为 2 BB 至不足 3.3 BB，排除已有跟注者的情况。
- **翻后数据和行动线** 统计单挑单次加注底池（SRP）与单挑 3Bet 底池（3BP），排除翻前全下、挤压和多人底池。W$SD 和 WWSF 按已结算且净盈利大于零计胜。行动线各街的频率以前序行动吻合、当街有对应决策机会为分母。下方底池切换只影响翻后表和行动线，顶部保留合计。

- **手数/小时** 使用当前筛选范围内每手的开始时间。同一手只计一次，多桌共用时间轴。相邻两手间隔超过 15 分钟时分场，累计各场首手至末手的秒数。没有时间跨度的场次同时排除手数和时长，无法计时时显示「—」。点击数字可看计时手牌、有效时长和场次。多人范围显示合计速度。
- **净盈利** 与摊牌、非摊牌赢率按已知结算玩家手计算。金额无法核平的手牌保留原文，净额留空。All-in EV 赢率仅使用 EV 已知玩家手。切换 BB 或 USD 不改变每百手费率。
- **分摊抽水** 按扣除未跟注退款后的个人出资占整桌出资比例分摊 Rake 和 Jackpot（Extra）。不把 Cash Drop 计入玩家出资。换算为 BB 后按入选玩家手统计每百手费用，包含零出资玩家手。缺失金额标注为已知小计。净盈利已反映抽水，无需再次扣除。

## 从源码构建

使用 Windows PowerShell、Visual Studio 2022 的 MSVC x64 C++ 工具和 Windows SDK，以及系统 .NET Framework 4.x 的 C# 编译器。仓库不跟踪运行库、预编译依赖、构建输出和个人数据。将配套的 [`Euboulia-Dependencies-Win64.zip`](https://github.com/Lydian815/Euboulia/releases/download/v1.0.0/Euboulia-Dependencies-Win64.zip) 放在源码根目录的上一级，在含 `Build.ps1` 的根目录执行以下命令。

```powershell
Expand-Archive -LiteralPath ..\Euboulia-Dependencies-Win64.zip -DestinationPath .
powershell -NoProfile -ExecutionPolicy Bypass -File .\Build.ps1 -Package
.\out\Euboulia\runtime\python.exe -B -X utf8 tests\fee_shares.py
.\out\Euboulia\runtime\python.exe -B -X utf8 tests\pace.py
.\out\Euboulia\runtime\python.exe -B -X utf8 tests\player_card.py
```

依赖包展开为 `deps/`，包括便携 Python 3.14、WebView2 组件、SQLite 头文件、Zstandard 头文件及静态库。第三方许可文件随依赖和运行包保留。测试使用合成数据。构建结果在 `out/` 下，请从干净的源码目录构建发行包。


## License · 许可

Copyright © Lydian815. Euboulia is distributed under the [GNU General Public License version 3](LICENSE) (GPL-3.0-only), without warranty. Third-party components retain their own licenses.

本项目采用 [GNU GPL 第 3 版](LICENSE)。你可以按许可证使用、修改和再发布本项目。第三方组件保留各自的许可。
