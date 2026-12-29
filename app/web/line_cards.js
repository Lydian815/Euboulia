import {english} from './i18n.js'

const L = (zh,en) => english ? en : zh
export const cardViews = {
 hand_profile:L('牌力与听牌','Hand profile'),
 hand_detail:L('成牌细分','Made hand detail'),
 draw_class:L('直接听牌','Direct draws'),
 runout:L('目标街变化','Target runout'),
 straight_run:L('最长连张','Longest run'),
 straight_density:L('五张窗口密度','Five-rank density'),
 straight_combos:L('可成顺组合数','Straight combos'),
 straight_change:L('目标街顺子变化','Straight change')
}
const names = {
 unknown:L('未知','Unknown'), two_pair:L('两对','Two pair'), straight:L('顺子','Straight'),
 flush:L('同花','Flush'), full_house:L('葫芦','Full house'), four_of_a_kind:L('四条','Four of a kind'),
 straight_flush:L('同花顺','Straight flush'),
 ace_high:L('A 高','Ace high'), king_high:L('K 高','King high'),
 low_high:L('Q 高及以下','Q high or lower'), air:L('空气','Air'),
 overpair:L('超对','Overpair'), overpair_aa:L('超对 · AA','Overpair · AA'),
 overpair_kk:L('超对 · KK','Overpair · KK'), overpair_qq:L('超对 · QQ','Overpair · QQ'),
 overpair_low:L('超对 · JJ 及以下','Overpair · JJ or lower'),
 pocket_second:L('1.5P · 次高口袋对','1.5P · Pocket below top'),
 pocket_third:L('2.5P · 第三档口袋对','2.5P · Pocket below second'),
 pocket_fourth:L('3.5P · 第四档口袋对','3.5P · Pocket below third'),
 pocket_fifth:L('4.5P · 第五档口袋对','4.5P · Pocket below fourth'),
 pocket_under:L('底口袋对','Underpair'),
 weak_pair:L('弱对','Weak pair'),
 tptk:L('TPTK · 顶对顶踢','TPTK'), tpsk:L('TPSK · 顶对二踢','TPSK'),
 tp3k:L('TP3K · 顶对三踢','TP3K'), tpwk:L('TPWK · 顶对弱踢','TPWK'),
 middle_pair:L('中对','Middle pair'), third_pair:L('第三对','Third pair'),
 fourth_pair:L('第四对','Fourth pair'), bottom_pair:L('底对','Bottom pair'),
 board_pair:L('公共对子','Board pair'), top_two:L('顶两对','Top two pair'),
 board_two_pair:L('公共两对','Two pair on board'),
 paired_plus_pair:L('对子面 + 手中配对','Paired board + pair'),
 paired_plus_pocket:L('对子面 + 口袋对','Paired board + pocket pair'),
 set:L('暗三条','Set'), trips:L('明三条','Trips'), trips_board:L('公共三条','Trips on board'),
 no_direct_draw:L('无直接顺花听牌','No direct draw'), flush_draw:L('同花听牌','Flush draw'),
 open_ended:L('两头顺','OESD'), double_gutshot:L('双卡顺','Double gutshot'),
 one_ended:L('单头顺','One-ended draw'), gutshot:L('卡顺','Gutshot'),
 combo_draw:L('顺花组合听牌','Combo draw'),
 disconnected:L('无连张','Disconnected'), semi_connected:L('两连张','Two consecutive'),
 connected:L('三连及以上','3+ consecutive'), four_connected:L('四连及以上','4+ consecutive'),
 straight_heavy:L('顺子密集 · ≥32 组合','Straight-heavy · ≥32 combos'),
 brick:L('砖牌','Brick'), board_paired:L('公共牌成对','Board paired'),
 flush_completed:L('同花完成','Flush completed'), straight_completed:L('顺子完成','Straight completed'),
 straight_unchanged:L('未新增成顺组合','No new straights'),
 straight_new:L('首次可成顺','First straight possible'),
 straight_more:L('新增成顺组合','More straight combos'),
 four_to_straight:L('首次一张可成顺','First one-card straight possible'),
 board_straight:L('公共牌成顺','Straight on board')
}
const strength = ('straight_flush four_of_a_kind full_house flush straight set trips trips_board three_of_a_kind '+
 'top_two two_pair paired_plus_pocket paired_plus_pair board_two_pair overpair overpair_aa overpair_kk overpair_qq '+
 'overpair_low tptk tpsk tp3k tpwk weak_pair pocket_second middle_pair pocket_third third_pair pocket_fourth fourth_pair '+
 'pocket_fifth bottom_pair pocket_under board_pair one_pair ace_high king_high low_high high_card air').split(' ')
const draws = 'combo_draw flush_draw open_ended double_gutshot gutshot one_ended backdoor_flush_draw backdoor_straight_draw no_direct_draw none'.split(' ')
const orders = {
 hand_profile:['air','gutshot','open_ended','flush_draw','weak_pair','double_gutshot','one_ended','combo_draw','ace_high',...strength], hand_detail:strength, made_hand:strength, draw_class:draws, draw:draws,
 runout:['brick','board_paired','flush_completed','straight_completed'],
 straight_change:['straight_unchanged','straight_new','straight_more','four_to_straight','board_straight']
}
const numeric = /^(run|density|straight_combos)_(\d+)$/
export function cardLabel(key) {
 if(Object.hasOwn(names,key))return names[key]
 const match = numeric.exec(key)
 if(!match)return undefined
 const [,kind,n] = match
 if(kind==='run')return n==='1'?L('无连张','No run'):L(n+' 连张',n+' consecutive')
 return kind==='density'?n+' / 5':L(n+' 组合',n+' combos')
}
export function cardOrder(group,key) {
 const match = numeric.exec(key)
 if(match)return Number(match[2])
 const order = orders[group]?.indexOf(key) ?? -1
 return order < 0 ? 9999 : order
}
