# WPK · PokerStars

## 导入与统计

「牌库管理与导入」→「新建 WPK / PokerStars 库」→ 选择文件或文件夹 →「开始导入」。库建好后可以继续追加。原试用窗口的独立牌库仍可单独查看，需要从原始牌谱重新导入分析库。已有 GG 数据保持独立。

| 来源 | 可识别的现金桌文本 |
| --- | --- |
| PKNG | WPK 人民币无限注德州，CNY 或 RMB，UTC |
| PMS | 美元符号现金桌，保留原文币种和时区。仅有 $ 时标为未声明币种 |
| PokerStars | 英文 Hand / Game 与 Zoom，无限注德州现金桌，美元、英镑及欧元 |

文件夹递归读取 TXT 和 ZIP，支持嵌套 ZIP。RAR 需先单独解压。导入预检只试读一部分。取消导入时会回滚未提交批次。锦标赛、奥马哈、其他语言及加密压缩包不在支持范围内。

八人 1/2/4 桌依次为 UTG、LJ、HJ、CO、BTN、SB、BB、ST。抓盲为强制投入，BB 有机会开池，ST 翻前最后行动。翻后顺序从 SB、BB、ST 开始。无人行动且记录能证实没有发牌或投入的空位保留物理位置，不计为弃牌。每手按大盲换算 BB，抽水按扣除退款后的贡献占比分摊。缺少抽水信息时不会反推平台实际费率。

盈利概览下方切换级别、位置、月份和平台。多币种统一用 BB。多人同时在桌时，赢率的分母按玩家手数。共享牌谱的 Dealt to 仅作底牌视角，需手动指定 Hero。快捷筛选与手动线路的机会数均以真实决策为基础。多次发牌按整手结算，回放可切换发牌分支。

统计卡区分无前注、统一前注、大盲单独缴纳的前注和短码全下造成的不等前注。大盲前注进入主池，不冲抵跟注。除大盲单独缴纳的情况外，缺失前注或金额不等且无法证明筹码用尽的记录留待核查。盲注以实际投入为准。

## 异常与修复记录

每条恢复记录须通过行动顺序、金额、筹码、牌面和结算检查。保留原文，修复用于重放和统计的副本。若有多个合法尺寸，等待相同玩家、牌局、动作、资金记录及兼容底牌的另一个完整视角。PKNG 八个数字玩家的跨视角时间容差最多为 24 小时，须核对物理顺序、起始筹码和桌号前缀。跨桌重号仅在可明确区分时作为独立手牌。

无法核对的原文可在「异常与修复记录」里查看，不进入分析。重复导入的相同异常会保留每次记录。相互冲突的同手视角暂停计入统计，同桌昵称合并冲突需解除对应合并后重试。

新导入的牌谱会自动检测。对已有的 WPK / PokerStars 牌库，打开「牌库管理与导入」→「异常与修复记录」。选择「只检测」可查看预计新增、合并和剩余的记录数。选择「修复可验证记录」会按原批次更新统计和索引。取消或失败会回滚本次修复。已成功处理的记录再次检测不会重复计算。检测只使用保存在库里的异常原文及同手视角，无法恢复从未保存进库的原文件。

PMS 的 Cash Drop 计入底池，不计入玩家出资。EV Cashout 使用桌面底池收支，保险转账不计入净赢。只有能核对每轮公共牌、获奖者和派彩金额的多次发牌才合并为一手。多个行动序列都成立时，原文继续隔离。

命令行用法见文末。

## English

Use **New WPK / PokerStars library** and choose TXT, a folder or ZIP. Import original files again when moving from the separate preview reader. The GG library stays independent. Only supported cash hands count. Extract RAR separately. No tournament or Omaha support.

The 8-handed live straddle order is UTG, LJ, HJ, CO, BTN, SB, BB, ST. At 1/2/4 one BB is 2. The straddle is a forced post. ST closes preflop and acts after SB and BB postflop. Rates use player hands, and rake is prorated by actual contributions after refunds. Set Hero manually for shared histories.

The HUD distinguishes no ante, uniform antes, a single big blind ante and a verified short all-in ante. A big blind ante goes into the main pot and does not reduce the call. Missing or inconsistent posts without sufficient evidence stay quarantined. Stakes follow actual posts.

**Issues & repairs** displays quarantined originals. A subsequent compatible export of the same hand can disambiguate a missing size. Only eight numeric PKNG seats with matching table prefix, relative seating, stacks, action, payouts and compatible cards allow recorder times up to 24 hours apart. Conflicting exports stay out of statistics. Multi-board all-ins count once and show all boards in replay.


New imports are checked automatically. For an existing cash library, open **Library management → Issues & repairs**. **Check only** runs the checks and rolls back the transaction. **Repair verified records** writes verified changes, updates the original batches and refreshes the indexes. Cancelling or failing rolls back the repair. A rerun skips resolved entries. The checker uses saved originals and alternate views in the library. It cannot recover files that were never saved.

A PMS cash drop increases the pot without increasing a player's contribution. EV Cashout results reflect pot awards and exclude external insurance transfers. Multiple runs require verifiable boards, winners and payouts. Ambiguous hands stay quarantined.

## 命令行 / Command line

关闭软件，在软件目录运行。用具体的牌库路径替换示例路径。第一行只检测，第二行写入修复。
Close the application. From its folder, replace the example path with your library path. The first command checks only. The second commits verified repairs.

~~~powershell
.\runtime\python.exe -B -X utf8 .\cash_repair.py "D:\Libraries\example.db"
.\runtime\python.exe -B -X utf8 .\cash_repair.py "D:\Libraries\example.db" --apply
~~~
