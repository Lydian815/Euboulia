# Euboulia · 良谋

[**Download for Windows x64 · 下载 Windows 版**](https://github.com/Lydian815/Euboulia/releases/latest/download/Euboulia-Win64.zip) · [Mac · Apple Silicon](https://github.com/Lydian815/Euboulia/releases/latest/download/Euboulia-macOS-arm64.zip) · [Mac · Intel](https://github.com/Lydian815/Euboulia/releases/latest/download/Euboulia-macOS-x86_64.zip) · [简体中文](#中文说明) · [Release files](https://github.com/Lydian815/Euboulia/releases/latest) · [GPL-3.0](LICENSE)

![Euboulia free poker tracker](posters/en/00-cover.png)

Euboulia 1.2.0 is a local poker review tool for Windows x64 and macOS 15 or later. It supports GG, WPK (PKNG and PMS) and English PokerStars no-limit Hold’em cash game histories, profit graphs, all-in EV, player and group statistics, hand replay and CSV export.

Free to use, with no subscription or sign-in. The application runs locally and keeps your hand histories on your PC.

## GG tournaments in 1.2.0

Choose **CASH** or **MTT** on launch. Use the menu below either card to select a library or create one. The sidebar’s **CASH ⇄ MTT** button returns to this screen. Each mode remembers its most recent library. For your first tournament, click **MTT** to create a dedicated GG library. Choose an English GG no-limit Hold’em tournament hand history (TXT), a ZIP or a folder, then import. Keep cash games in their existing libraries. Payout summaries alone do not contain playable hands.

Choose **Warm sand**, **Pine mist**, **Soft rose**, **Midnight blue**, **Graphite violet** or **Carbon black** on the opening screen or in **Settings → Appearance**. The app remembers your choice.

- **Tournament overview** groups hands by event and blind level. Drill down to review positions, starting stacks, chip results, BB and all-in chip EV. Use the same filters for hands, quick filters and line analysis.
- **MTT HUD** is free and works on imported hands. Compare open shoves, reshoves, calls and folds facing shoves by starting stack and position. Hover for the count and eligible opportunities.
- Each hand uses its own big blind. Incomplete all-in EV stays unknown. Chips and chip EV cannot determine prizes, buy-ins, bounties, ROI or ICM.

Choose English (default), Simplified or Traditional Chinese, French, German, Spanish, Russian, Brazilian Portuguese, Japanese or Italian in the guide or settings. New translations combine manually reviewed poker terms with machine translation. Some messages fall back to English. Names and original histories stay unchanged.

## macOS

Download the ZIP for your processor, extract it and drag **Euboulia.app** to Applications. Opening it starts the local service and opens the interface in your default browser. The runtime is included. The app uses an ad hoc signature and has not been notarized by Apple. Gatekeeper may block the first launch. Verify the archive against the release checksums before deciding whether to allow it in **System Settings → Privacy & Security**.

Quit Euboulia before backing up ~/Library/Application Support/Euboulia. On macOS use **Check for updates** to find a new release, quit the app and replace the application bundle. To build locally on a Mac with Xcode Command Line Tools and Homebrew, run `bash tools/package-macos.sh`. The build verifies a pinned CPython archive, compiles the native libraries, packages the app and runs tests on a relocated copy.

## Windows

1. Extract `Euboulia-Win64.zip` into a writable folder and run `Euboulia.exe`. Microsoft Edge WebView2 Runtime is required.
2. Choose a game mode on launch. The guide starts in English by default. Use **Next**, the chapter list or the arrow keys. Press Esc to dismiss it. Reopen **Getting started** above **Libraries & Import** at any time.
3. Select **Libraries & Import** to load a GG folder or a single file. Folders can contain just ZIPs. All subfolders, nested ZIPs, TXT files and UTF-8 CSV files with a full hand in each `raw` cell are read in one batch. Extract RAR files first.
4. Select **Player Stats Popup** to review the current filters, or click a name in **Players & Groups** to open an individual report.

Choose your language in the guide or change **Settings → Interface language**. The preference applies to all libraries. Back up the entire `local` directory with the app closed. Keep that directory private.

## Table-aware HUD

**Player Stats Popup** separates the table limit in the header from the number actually dealt in. A table listed as 8-max can have seven players. The card shows the room, posted stakes, ante, live straddle and positions. Select a table type to filter this card, then click **All tables** or right-click the selection to clear it. Counts on the table selector refer to distinct hands.

The preflop report counts full opens of any size, with 3-bet opportunities only when raising is legal. Forced posts do not count as voluntary action. On short tables the position list follows the occupied seats. For verified vacant seats on WPK, the physical layout is preserved. WPK and PokerStars showdown indicators include multiway flops. GG showdown indicators use heads-up single-raised and 3-bet pots.

## WPK and PokerStars

In **Library management → New WPK / PokerStars library**, choose a TXT file, ZIP archive or folder. Auto detection can mix PKNG, PMS and PokerStars cash hands in one library. RAR files need to be unpacked separately. Keep GG histories in a GG library. Select your own screen name as Hero when importing shared histories.

- Review stakes, positions, months and rooms under the profit chart. Select a row to filter the current view. The totals use player hands for rates, and each hand's own big blind for currency conversion.
- In a 1/2/4 game one BB is 2. ST posts 2 BB. A forced blind does not count as VPIP, an open or a raise. Multi-board all-ins count once. Step through each runout in the replay.
- Open **Issues & repairs** to review quarantined records. An uncertain action stays out of results. A compatible complete view of the same hand can supply a missing bet size on a later import. Original texts stay local.
- See [format and analysis notes](CASH-FORMATS.md). The published GG benchmarks cover the GG storage engine only.

## Updates and quick index

On Windows, open **Check for updates** in the sidebar. The app checks the public GitHub release daily by default. Disable this in the same panel for offline use. Only a user-initiated install downloads the Windows release. Checks do not send hands or statistics. The installer checks GitHub's SHA-256 digest, keeps the local library, backs up replaced files and restarts. Users of 1.0.0 and 1.0.1 must upgrade manually once. Close the old app first, back up its complete `local` folder, extract the new build to a separate writable folder and copy `local` next to `Euboulia.exe`.

Imports automatically build a compact action index. In 1.0.3, even a duplicate-only import checks for interrupted indexing. Missing indexes are rebuilt automatically. If only the quick index is missing, existing stats are reused. If you stop a repair, the hands stay in the library. Reimport the same file or choose **Build stats index** to resume. For an existing database, use **Libraries & Import → Build quick index**. For an interrupted import that already committed the hands, start with **Build stats index**. No need to import those hands again. Index size is shown after the build. A test library of 78.87 million hands needed 1.33 GB of extra disk space. Your data and available memory affect size and speed. Loading cold files can take longer than subsequent queries.

## Line Analysis and replay

After the first import that adds hands and finishes indexing, an 11-chapter walkthrough opens. Revisit it under **Getting started → 2 · Review**. Duplicate-only imports and index rebuilds do not start it.

Choose **Line Analysis → Quick filters** for 42 presets or save a combination of your own. Try BB vs BTN, then select 3-Bet to see how often you reraised a direct open. The direct-open filter accepts all open sizes unless you specify one. GG quick filters require six players dealt in and exclude antes, straddles and cash drops. WPK and PokerStars quick filters support 2–9 players and count decisions after forced posts. Postflop requires a raised pot and two players entering the flop. Choose **All** for the first decision on that street. A facing size switches this to the response to the first bet. IP/OOP follows postflop order relative to the identified opponent. Stack bands and preset ranges exclude the upper endpoint. Custom size ranges include both endpoints. Use **Run query** above one million hands. Large, uncached searches can take time while histories are decoded.

### Manual lines in 1.0.4

Choose **Manual lines → X-XC33-D75 → Run analysis**. Both players check the flop. The opener bets 25–40% on the turn after a check, the caller calls, then leads for 65–85% on the river. The sample observes the caller's turn hand at step 4, counts action profit (AP) from step 5 and tests the river lead at step 6. You can edit the ranges, choose different steps and save the line.

- When a line includes actions after the target, results default to **Full line**. If the opener bets 12 times in 115 opportunities and BB calls 4 times, target frequency is 12/115 and completion is 4/12. The full report shows the opener’s profit on those 4 hands. Switch to **Target action** to study all 12 bets. An exact ending excludes any later decision. Removing the last step clears that setting.
- **Check filters** runs additional queries only on demand. Compare the target player’s decisions step by step, with all intervening actions enforced, then compare sizes. Open any row to replay up to 40 examples. Closing the drawer cancels remaining work.
- Right-click an active global filter or quick filter to remove it. In Manual lines, right-click a step number to remove the step, or a size button to clear just that step’s extra filters. Global position filters also affect Player stats, including totals. Use **Show all positions** to remove that restriction. Bet vs Miss counts in-position bets after a missed c-bet. Each previous street must have a c-bet called without a raise.
- **Target action** tests what the selected player does at an eligible decision. **Full line** also checks subsequent steps against the same opportunities. Earlier steps constrain eligibility. Target sizes and all-in conditions constrain hits. The observer can pick any step up to the target. The AP start must belong to the target actor and be no later than the target. AP adds that player's contributions before the start step back to whole-hand net. Net and all-in EV stay on a whole-hand basis.
- **Cross table** accepts two distinct axes. Choose a metric such as AP per settled hit, frequency or EV. Click a cell to inspect its hands. **Hand profile** places each hand in one category. Weak pair includes pairs below top pair and pocket pairs below the highest board card. **Made hand detail** separates overpairs, 1.5P, middle pairs and top-pair kickers ranked among non-board ranks. Cross it with **Direct draws** for pairs with draws. Air has no made pair, ace high or direct straight/flush draw. It can still have equity. Unknown cards stay separate. The example uses revealed hands, which can introduce selection bias.
- **Connected** means at least three consecutive ranks. **Straight-heavy** requires at least 32 legal two-card combinations making a straight, counting each combination once. Five-rank density counts distinct ranks in the fullest straight window. Compare the target to the previous street with **Target runout**. Priority goes to the third or later card of a suit, then a paired rank, new straight possibilities and finally a brick. **Straight change** records simultaneous straight changes independently. Board and draw tags may overlap.
- **Sizing** accepts inclusive decimal intervals. Any interval within each field can match. All fields must pass. Raise sizes use the total raised to, divided by the prior highest wager, the big blind or the pot immediately before acting. Remaining SPR uses the actor's stack and pot after the action. The change in percentage points compares with the last bet or raise on the immediately preceding street. A checked-through street has no comparison. All-in uses the recorded flag.

Expand **Hand list** or select a row label to inspect hands. A line hit opens at the target action. From **Hands**, click a hand and select **Table replay**. Use Space to play or pause, arrow keys to step, or drag the timeline. Only cards recorded as dealt are shown before settlement. Existing libraries can rebuild the stats index. Query time depends on line, scope and index coverage.

## Performance

The measurements below were taken with version 1.0.0, before the additional line index.

The monitored 6.3 million hand ZIP import took 53.74 s on a Ryzen 9 9955HX laptop with 32 GB RAM. Basic statistics took 27.06 s to build. The backend averaged 8.3% CPU and 1.06 GB of RAM during the run.

[![Resource use and speed](posters/en/01-resources.png)](posters/en/01-resources.png)

[22M hands](posters/en/02-zip.png) · [Free and open source](posters/en/03-free.png) · [78.87M hands and filters](posters/en/04-filters.png)

The comparisons use separate published runs, different hands and different statistics. The 6.3M reference enabled over 13,000 stats. Build ratios reflect that difference. See the [benchmark notes](posters/Benchmarks.md) for timings, scope and references.

## Building Euboulia

To build from source, use the matching [`Euboulia-Dependencies-Win64.zip`](https://github.com/Lydian815/Euboulia/releases/download/v1.2.0/Euboulia-Dependencies-Win64.zip) alongside the source folder. The PowerShell commands below require Visual Studio 2022 with MSVC x64, the Windows SDK and the .NET Framework 4.x C# compiler.

## 中文说明

[**下载 Windows x64 免安装版**](https://github.com/Lydian815/Euboulia/releases/latest/download/Euboulia-Win64.zip) · [Mac · Apple Silicon](https://github.com/Lydian815/Euboulia/releases/latest/download/Euboulia-macOS-arm64.zip) · [Mac · Intel](https://github.com/Lydian815/Euboulia/releases/latest/download/Euboulia-macOS-x86_64.zip) · [性能对比](posters/zh/01-resources.png) · [2,200 万手实测](posters/zh/02-zip.png) · [大库筛选](posters/zh/04-filters.png)

![免费使用，开放源码](posters/zh/03-free.png)

面向 Windows x64 与 macOS 15 及以上版本的本地扑克复盘工具，当前版本为 1.2.0。支持 Hero、单个玩家、手动分组和全体合计，可查看累计盈利曲线、位置表现、手牌明细、收藏和 CSV 导出。

### 1.2.0 赛事复盘

启动时先选 **CASH（现金桌）** 或 **MTT（多桌锦标赛）**。卡片下方可选择或新建牌库，每种模式会记住最近打开的牌库。左侧 **CASH ⇄ MTT** 可返回选择页。首次点击 **MTT** 会新建独立的赛事库，选择 GG 英文无限注德州扑克锦标赛 TXT、ZIP 或文件夹，确认导入。现金桌仍使用原牌库。仅含获奖结果的赛事摘要缺少逐手行动，无法用于复盘。

启动页右上角和**设置 → 外观**均可切换主题。浅色有暖砂、雾松绿、浅玫瑰，暗色有深夜蓝、石墨紫、炭灰黑。重启后保留上次选择。

- **赛事概览** 可以按赛事、盲注级别、位置和起始筹码深度查看净筹码、BB 和全下筹码 EV。选中赛事或级别后，可以继续看手牌、快捷筛选和线路分析。
- **免费 MTT HUD** 基于已导入的手牌，按起始深度与位置拆解开推、再推、跟推和面对推弃牌。悬停可看命中数与机会数。
- 每手按当时大盲换算。无法可靠计算的全下 EV 保留未知。筹码结果不能推算实际奖金、买入、赏金、ROI 或 ICM。

支持英语、简体中文、繁体中文、法语、德语、西班牙语、俄语、巴西葡萄牙语、日语及意大利语。新增译文结合人工校对的扑克术语与机器翻译，部分提示会回退至英文。

首次启动默认显示英文。点击教程右上角的语言菜单可直接切换语言，继续浏览当前章节。也可在左下角 **Settings → Interface language** 选择「简体中文」，点击 **Save settings** 保存。

教程介绍导入、筛选、盈利曲线、玩家统计和手牌回放。点击章节或用左右方向键切换，按 Esc 可退出。关闭后不再自动弹出，随时可点左下角「牌库管理与导入」上方的「使用教程」重看。教程里的图例为示意，不会写入示例牌谱。

点击左侧「设置」选择界面语言，保存后刷新当前页。语言偏好保存在本机 `local/language.txt`，适用于所有牌库。玩家名、分组名和原始牌谱保持原样。

**Mac 安装**　按芯片选择 Apple Silicon 或 Intel 压缩包。解压后将 Euboulia.app 拖入「应用程序」，双击后会在默认浏览器打开本机界面。软件内置运行环境，使用本地签名，未经 Apple 公证，首次打开可能被系统拦截。请先核对发行页 SHA-256 校验值，再决定是否在「系统设置 → 隐私与安全性」允许打开。Mac 版可检查更新，需退出应用后手动替换应用程序。牌库在 `~/Library/Application Support/Euboulia`，备份前请退出应用。

**Windows 安装**　将 `Euboulia-Win64.zip` 完整解压到有写入权限的目录，双击 `Euboulia.exe`。系统需要 Microsoft Edge WebView2 运行时。应用使用本机回环地址，牌库、缓存和窗口配置保存在同级 `local` 文件夹。备份时请退出应用再复制整个文件夹。请勿将使用过的目录当作安装包分发。

进入「牌库管理与导入」，选择文件或目录，检查来源名称后开始导入。普通 GG 库支持 GG 英文 `Poker Hand #` 格式的无限注德州扑克现金桌牌谱。文件夹里只有多个 ZIP 也可以直接导入。系统会递归读取子目录、嵌套 ZIP、TXT 和 CSV，整批共用一个手数上限。RAR 需先解压。CSV 使用 UTF-8，每行的 `raw` 存放整手原文，`account_ids` 可选。来源名称只用于区分数据，修改名称不会转换牌谱格式。

左侧点击「玩家统计 Popup」打开独立统计页，可直接切换 Hero、全体合计、分组合计或搜索玩家。日期和牌局筛选与盈利概览共用。

统计卡会分别显示标称桌型和实际发牌人数，例如 8-max 实发 7 人。混合桌型按平台、盲注、前注、抓盲及位置分开。卡片手数按牌局计，点选桌型只筛选当前统计卡。点「全部桌型」或右键清除选择。

翻前统计覆盖各种尺寸的完整开池。3Bet 只计有加注权的机会。前注和抓盲不算主动入池。WPK 经核实的空位保留物理位置，缺席者不计机会。WPK 和 PokerStars 的摊牌相关指标包含多人底池，GG 采用翻后单挑的单次加注池和 3Bet 底池。

Windows 版左下角「检查更新」默认每日向 GitHub 查询一次公开版信息，可关闭。不会上传牌谱或统计，确认安装时才下载 Windows 包，核对 GitHub 的 SHA-256 摘要、保留本地牌库、备份被替换的文件并重启。1.0.0 和 1.0.1 需要先手动升级一次。关闭旧版并备份整个 `local` 目录，解压新版至新的可写目录，首次启动前将 `local` 复制到新版 `Euboulia.exe` 旁。

导入后自动构建快捷筛选索引。1.0.3 起，即使全部手牌重复，也会核对索引并自动补建缺失项。只缺快捷索引时复用已有统计。中途停止会保留手牌，重新导入同一份牌谱或点「补建统计索引」即可继续。旧库在「牌库管理与导入 → 补建快捷索引」启用。若上次已入库但构建中断，先点「补建统计索引」，无需重导已入库的手牌。界面显示实际索引大小。7,887 万手样本额外占用约 1.33 GB，具体大小因牌谱而异，冷盘首次读取可能比后续查询慢。

首次成功新增手牌并完成统计后，自动进入 11 节复盘教学。在左下角「使用教程 → 2 · 导入后」随时重看。仅导入重复手牌或补建索引不会触发。

打开「线路分析 → 快捷筛选」，可使用 42 个预设，也能保存自己的组合。例如选 BB 对 BTN 再点 3-Bet，查看直接面对开池时再加注的频率。快捷筛选默认不限开池尺寸。GG 快捷筛选限六人发牌，排除前注、抓盲和额外注入底池。WPK 和 PokerStars 快捷筛选支持 2 至 9 人桌，按强制投入后的实际决策统计。翻后须翻前有加注且单挑进入翻牌。「全部」按本街首次决策，若指定面对下注尺寸则看对首次下注的回应。IP/OOP 以关键对手的翻后行动顺序判断。筹码和预设区间含下限、不含上限，自定义尺寸区间包含两端。超过一百万手时配好条件再点「查询」。大库首次查询可能需要读取大量牌谱，请留出解码时间。

### WPK 和 PokerStars

在「牌库管理与导入」点「新建 WPK / PokerStars 库」，选文件、文件夹或 ZIP。自动识别允许混合导入 PKNG、PMS 以及 PokerStars 英文无限注德州现金桌。RAR 需单独解压。多人视角的牌谱需在盈利概览设置自己的 Hero。

曲线下方可以按级别、位置、月份或平台看明细。点击某一行筛选相同范围。1/2/4 的 1 BB 按 2 计算，ST 为 2 BB。强制抓盲不计入主动入池、开池或再加注。多次发牌按一手计入盈利，回放可查看各板。

导入页的「异常与修复记录」保留无法确认的牌谱，供查看原文。遇到缺失尺寸，后续导入同手的完整视角可自动复核。[查看详细说明](CASH-FORMATS.md)。本页中 GG 库的索引大小与速度数据仅适用于 GG 牌库。

### 1.0.4 手动线路

打开「手动线路 → X-XC33-D75 → 运行分析」。翻牌双方过牌，转牌过牌后面对开池者下注 25%–40%，跟注后在河牌领打 65%–85%。默认在第 4 步观察跟注者的转牌牌力，从第 5 步跟注起算动作收益（AP），第 6 步判断是否命中河牌领打。可编辑尺寸和节点并保存线路。

- 目标后还有动作时默认看**完整线路**。例如开池者有 115 次下注机会，12 次按设定尺寸下注，BB 跟注 4 次。目标频率为 12/115，完整线路完成率为 4/12，收益只算开池者被跟注的 4 手。切换「目标动作」可查看全部 12 手。严格结束要求末步后无人再行动。移除末步会取消严格结束。
- 点击**逐步核查**才会额外查询。逐步查看目标玩家的每次决策，中间对手的动作仍须匹配。可以比较放宽尺寸后的样本，展开每行最多回放 40 手。关闭面板可取消后续核查。
- 右键已选的全局或快捷筛选可移除单项。右键手动线路序号可移除步骤，右键尺寸按钮可清除本步附加条件。全局位置会限制玩家统计的合计，点击「查看全部位置」可解除。Bet vs Miss 统计有位置的跟注者在对手放弃持续下注并过牌后下注的频率，此前各街的持续下注必须均被跟注且未遭加注。
- **目标动作与完整线路**使用同一机会数。目标前的条件决定能否进入样本，目标步的尺寸和全下条件决定是否命中，完整线路还会核对后续步骤。观察步可选目标或更早的任一步。收益起算步须为目标玩家本人，且不晚于目标步。AP 等于整手净盈利加回起算步之前该玩家已投入的筹码。净盈利和 All-in EV 始终按整手计算。
- **交叉表**可选两个不同维度，切换每次命中 AP、命中频率或 EV 等指标，点格子查看对应手牌。「牌力与听牌」每手只归一类，弱对合并低于顶对的个人一对与非超对口袋对。「成牌细分」区分超对档位、1.5P、中对和顶对踢脚等。踢脚按未在牌面出现的点数排序。要查带听牌的一对，可交叉「直接听牌」。空气指未成对、非 A 高且没有直接顺花听牌的高牌，仍可能有胜率。未知底牌单列。示例使用复盘已知底牌，事后亮牌存在选择偏差。
- **连张**要求至少三个连续点数。**顺子密集**要求至少 32 种合法的两张底牌组合能成顺，每种只计一次。五张窗口密度取任意顺子窗口内已有的最多不同点数。目标街与上一街比较，依次按同花完成（某花色第 3 张及以后）、公共牌成对、新增成顺可能、砖牌归类。若有多种变化，「目标街顺子变化」可独立查看。牌面与听牌多值标签会重叠。
- **尺寸**支持小数和多个含两端的区间，同一指标满足任一区间即可，不同指标须同时满足。加注倍数、BB 和底池百分比均使用本街加注到的总额，分母分别为当时最高下注额、大盲和行动前底池。剩余 SPR 使用行动后本人剩余筹码除以行动后底池。尺寸变化按百分点与上一街最后一次下注或加注比较，上一街全程过牌则不匹配。全下以牌谱标记为准。

点行名或展开「手牌明细」可定位到目标动作。也可在「手牌记录」打开逐街牌谱，点「牌桌回放」。空格暂停或播放，左右键逐步回放，支持拖动进度、跳街和调速。结算前仅展示牌谱明确记录为发给玩家的底牌。

进入「玩家与分组」，点击名字打开该玩家的全库统计，点「盈利曲线」可切换到该玩家的概览。在「盈利概览」点「玩家统计」则沿用当前玩家、分组和筛选条件。悬停或点击数字查看定义与样本，可按导入批次查看。老牌库若缺少索引，在「牌库管理与导入」中补建统计索引。

宣传图的基准测试使用 1.0.0 版，当时尚未加入线路索引。

## 统计口径

- **翻前行动** 的 VPIP 和 PFR 按有对应决策的玩家手计算。直接面对开池的 3Bet、Cold Call 和盲位防守覆盖 2 至 9 人桌的完整开池，排除已有跟注者的情况。无法再加注时不计 3Bet 机会，仍可统计弃牌和跟注。
- **翻后数据和行动线** 统计单挑单次加注底池（SRP）与单挑 3Bet 底池（3BP），排除翻前全下、挤压和多人底池。W$SD 和 WWSF 按已结算且净盈利大于零计胜。行动线各街的频率以前序行动吻合、当街有对应决策机会为分母。下方底池切换只影响翻后表和行动线，顶部保留合计。

- **手数/小时** 使用当前筛选范围内每手的开始时间。同一手只计一次，多桌共用时间轴。相邻两手间隔超过 15 分钟时分场，累计各场首手至末手的秒数。没有时间跨度的场次同时排除手数和时长，无法计时时显示「—」。点击数字可看计时手牌、有效时长和场次。多人范围显示合计速度。
- **净盈利** 与摊牌、非摊牌赢率按已知结算玩家手计算。金额无法核平的手牌保留原文，净额留空。All-in EV 赢率仅使用 EV 已知玩家手。切换 BB 或 USD 不改变每百手费率。
- **分摊抽水** 按扣除未跟注退款后的个人出资占整桌出资比例分摊 Rake 和 Jackpot（Extra）。不把 Cash Drop 计入玩家出资。换算为 BB 后按入选玩家手统计每百手费用，包含零出资玩家手。缺失金额标注为已知小计。净盈利已反映抽水，无需再次扣除。

## 从源码构建

使用 Windows PowerShell、Visual Studio 2022 的 MSVC x64 C++ 工具和 Windows SDK，以及系统 .NET Framework 4.x 的 C# 编译器。仓库不跟踪运行库、预编译依赖、构建输出和个人数据。将配套的 [`Euboulia-Dependencies-Win64.zip`](https://github.com/Lydian815/Euboulia/releases/download/v1.2.0/Euboulia-Dependencies-Win64.zip) 放在源码根目录的上一级，在含 `Build.ps1` 的根目录执行以下命令。

```powershell
Expand-Archive -LiteralPath ..\Euboulia-Dependencies-Win64.zip -DestinationPath .
powershell -NoProfile -ExecutionPolicy Bypass -File .\Build.ps1 -Package
.\out\Euboulia\runtime\python.exe -B -X utf8 tests\fee_shares.py
.\out\Euboulia\runtime\python.exe -B -X utf8 tests\pace.py
.\out\Euboulia\runtime\python.exe -B -X utf8 tests\player_card.py
.\out\Euboulia\runtime\python.exe -B -X utf8 tests\line_cards_test.py
.\out\Euboulia\runtime\python.exe -B -X utf8 tests\line_sizes_test.py --native .\out\Euboulia
.\out\Euboulia\runtime\python.exe -B -X utf8 tests\line_differential.py --hands 100000
.\out\Euboulia\runtime\python.exe -B -X utf8 tests\line_differential.py --hands 1000 --lines 128
```

依赖包展开为 `deps/`，包括便携 Python 3.14、WebView2 组件、SQLite 头文件、Zstandard 头文件及静态库。第三方许可文件随依赖和运行包保留。测试使用合成数据。构建结果在 `out/` 下，请从干净的源码目录构建发行包。


## License · 许可

Copyright © Lydian815. Euboulia is distributed under the [GNU General Public License version 3](LICENSE) (GPL-3.0-only), without warranty. Third-party components retain their own licenses.

本项目采用 [GNU GPL 第 3 版](LICENSE)。你可以按许可证使用、修改和再发布本项目。第三方组件保留各自的许可。
