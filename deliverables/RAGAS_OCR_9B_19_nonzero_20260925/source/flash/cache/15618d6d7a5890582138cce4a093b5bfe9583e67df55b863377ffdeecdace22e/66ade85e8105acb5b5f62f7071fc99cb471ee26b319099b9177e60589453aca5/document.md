---
document_id: "15618d6d7a5890582138cce4a093b5bfe9583e67df55b863377ffdeecdace22e"
source_file: "故障查修.pdf"
page_count: 10
ocr_model: "baidu/Unlimited-OCR"
ocr_config_hash: "66ade85e8105acb5b5f62f7071fc99cb471ee26b319099b9177e60589453aca5"
generated_at: "2026-09-24T03:18:17+00:00"
---

# 故障查修

## 第 1 頁

Treat all tabular layout as plain text with spacing.
故障查修
目錄
重要故障查修....2
故障查修步驟....2
冷卻風扇故障....2
動力控制系統冷卻風扇不作動或
持續作動....2
溫度過高 4
動力控制系統電動水泵無作用 4
鎚離子電池組電動水泵無作用 5
OBC溫度過高 7
DC轉換器溫度過高....7
MCU溫度過高....8
驅動馬達溫度過高 8
電池組溫度過高 8
煞車控制故障....9
電動真空泵無作用 9
入檔異常 9
儀表無顯示D或R檔且無法入D或R檔……9
電流過大....10
一般處置....10
高壓線束絕緣測試....10
驅動馬達故障....10
於D 檔時踩下油門但無動力輸出……10
1
2
3
4
5
6
7
8
9
10
11
12
13
14
15
16
17
18
19
20
21
22
23
24
25
26
27
28
29
30
31
32

## 第 2 頁

Treat all tabular layout as plain text with spacing.
故障查修
重要故障查修
重要故障查修
故障查修步驟
冷卻風扇故障
動力控制系統冷卻風扇不作動或持續作動
1 檢查溫度感知器(水箱出口側)電路是否短路到搭鐵
1. 將電源開關OFF。
2. 拆開VCU線束接頭F-120與溫度感知器(水箱出口側)線束接頭F-124。
3. 檢查溫度感知器(水箱出口側)與搭鐵之間電路的導通性。
<table><tr><td colspan="3">端子</td><td rowspan="2">導通性</td></tr><tr><td colspan="2">(+)</td><td rowspan="2">(-)</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td></td></tr><tr><td>F-124</td><td>1 (Y/R)</td><td>搭鐵</td><td>否</td></tr></table>
是或否
是 > 到2。
否 > 修理線束或接頭。
2 檢查溫度感知器(水箱出口側)電路是否短路到電源
1. 將電源開關OFF。
2. 拆開VCU線束接頭F-120與溫度感知器(水箱出口側)線束接頭F-124。
3. 檢查溫度感知器(水箱出口側)與搭鐵之間電路的電壓值。
<table><tr><td rowspan="3">狀態</td><td colspan="3">端子</td><td rowspan="3">電壓值(約)</td></tr><tr><td colspan="2">(+)</td><td rowspan="2">(-)</td></tr><tr><td>接頭</td><td>端子(綠色)</td></tr><tr><td>點火開關在任何狀態下</td><td>F-124</td><td>1 (Y/R)</td><td>搭鐵</td><td>電瓶電壓</td></tr></table>
OK或NG
OK ▶ 到3。
NG ▶ 修理線束或接頭。
3 檢查溫度感知器(水箱出口側)電路是否斷路
1. 將電源開關OFF。
2. 拆開VCU線束接頭F-120與溫度感知器(水箱出口側)線束接頭F-124。
3. 檢查溫度感知器(水箱出口側)之間電路的導通性。
<table><tr><td colspan="2">VCU</td><td colspan="2">溫度感知器(水箱出口側)</td><td rowspan="2">導通性</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td>接頭</td><td>端子(綠色)</td></tr><tr><td rowspan="2">F-120</td><td>B8 (Y/B)</td><td rowspan="2">F-124</td><td>2 (Y/B)</td><td rowspan="2">是</td></tr><tr><td>B35 (Y/R)</td><td>1 (Y/R)</td></tr></table>
OK或NG
OK ▶ 到4。
NG > 修理線束或接頭。
4 檢查溫度感知器(水箱出口側)
1. 將電源開關OFF。
2. 拆下溫度感知器(水箱出口側)
3. 檢查溫度感知器(水箱出口側)端子1與2之間的電阻值。
OK或NG
OK > 更換VCU。請參閱05-XX，“VCU的拆卸與安裝”。
NG > 更換溫度感知器(水箱出口側)。請參閱15-XX，“溫度感知器(水箱出口側)的拆卸與安裝”。
5 檢查保險絲
1. 檢查保險絲是否燒毀。
<table><tr><td>位置</td><td>編號</td><td>安倍</td><td>電源狀態</td></tr><tr><td rowspan="2">繼電器盒1</td><td>FL-01</td><td>20A</td><td>電瓶電源</td></tr><tr><td>FR-14</td><td>15A</td><td>電源開關ON</td></tr></table>
OK或NG
OK ➤ 到7。
NG > 如果保險絲燒斷，請檢查相關電路是否短路到搭鐵或其他原因。在更換新的保險絲之前，一定要消除故障原因。
6 檢查保險絲與風扇繼電器之間電路的導通性
1. 將電源開關OFF。
2. 拆開保險絲FL-01和FR-14與低速風扇繼電器和高速風扇繼電器。
3. 檢查繼電器盒1之間電路的導通性。
28-2

## 第 3 頁

Treat all tabular layout as plain text with spacing.
故障查修
重要故障查修
<table><tr><td colspan="3">繼電器盒1</td><td rowspan="2">導通性</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td>接頭</td></tr><tr><td rowspan="4">F-43</td><td rowspan="2">1 (R)</td><td rowspan="2">72 (R)</td><td></td></tr><tr><td>86 (R)</td></tr><tr><td rowspan="2">F-43</td><td>71 (R/W)</td><td rowspan="2">是</td></tr><tr><td>85 (R/W)</td></tr><tr><td></td><td></td><td>103 (R/W)</td><td></td></tr></table>
OK或NG
OK > 到7。
NG > 修理線束或接頭。
7 檢查低速風扇繼電器與高速風扇繼電器
1. 將點火開關OFF。
2. 拆開低速風扇繼電器與高速風扇繼電器。
3. 供應12V電壓和搭鐵至繼電器的線圈側端子，檢查接點側端子之間是否有導通。
OK或NG
OK > 到8。
NG > 更换低速風扇繼電器或高速風扇繼電器。
8 檢查低速風扇繼電器與高速風扇繼電器電路是否短路到搭鐵
1. 將點火開關OFF。
2. 拆開VCU線束接頭F-120與低速風扇繼電器
和高速風扇繼電器。
3. 檢查繼電器盒1與搭鐵之間電路的導通性。
<table><tr><td colspan="3">端子</td><td rowspan="2">導通性</td></tr><tr><td colspan="2">(+)</td><td rowspan="2">(-)</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td></td></tr><tr><td rowspan="3">F-43</td><td>70 (G/Y)</td><td rowspan="3">搭鐵</td><td rowspan="3">否</td></tr><tr><td>84 (L/W)</td></tr><tr><td>102 (L/W)</td></tr></table>
OK或NG
OK ▶ 到9。
NG ▶ 修理線束或接頭。
9 檢查VCU與低速風扇繼電器和高速風扇繼電器之間電路的導通性
1. 將點火開關OFF。
2. 拆開VCU線束接頭F-120與低速風扇繼電器和高速風扇繼電器。
3. 檢查VCU與繼電器盒1之間電路的導通性。
<table><tr><td colspan="2">VCU</td><td colspan="2">繼電器盒1</td><td rowspan="2">導通性</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td>接頭</td><td>端子(綠色)</td></tr><tr><td rowspan="3">F-120</td><td rowspan="2">B20 (L/R)</td><td rowspan="3">F-43</td><td>70 (G/Y)</td><td rowspan="3">是</td></tr><tr><td>84 (L/W)</td></tr><tr><td>B42 (G/Y)</td><td>102 (L/W)</td></tr></table>
OK或NG
OK 到10。
NG > 修理線束或接頭。
10 檢查水箱風扇與低速風扇繼電器和高速風扇繼電器之間電路的導通性
1. 將點火開關OFF。
2. 拆開水箱風扇線束接頭F-26與低速風扇繼電器和高速風扇繼電器。
3. 檢查水箱風扇與繼電器盒1之間電路的導通性。
<table><tr><td colspan="2">水箱風扇</td><td colspan="2">繼電器盒1</td><td rowspan="2">導通性</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td>接頭</td><td>端子(綠色)</td></tr><tr><td rowspan="2">F-26</td><td>1 (W/G)</td><td rowspan="2">F-43</td><td>87 (W/G)</td><td rowspan="2">是</td></tr><tr><td>2 (G/W)</td><td>73 (G/W)</td></tr></table>
OK或NG
OK > 到11。
NG > 修理線束或接頭。
11 檢查水箱風扇的搭鐵電路
1. 將點火開關OFF。
2. 拆開水箱風扇線束接頭F-26。
3. 檢查水箱風扇與搭鐵之間電路的導通性。
<table><tr><td colspan="3">端子</td><td rowspan="2">導通性</td></tr><tr><td colspan="2">(+)</td><td rowspan="2">(-)</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td></td></tr><tr><td>F-26</td><td>3 (B)</td><td>搭鐵</td><td>是</td></tr></table>
OK或NG
OK ▶ 到12。
NG ▶ 修理線束或接頭。
12 檢查水箱風扇與高速風扇繼電器之間電路的導通性
1. 將點火開關OFF。
2. 拆開水箱風扇線束接頭F-26與高速風扇繼電器。
28-3
1
2
3
4
5
6
7
8
9
10
11
12
13
14
15
16
17
18
19
20
21
22
23
24
25
26
27
28
29
30
31
32

## 第 4 頁

Treat all tabular layout as plain text with spacing.
故障查修
重要故障查修
3. 檢查水箱風扇與繼電器盒1之間電路的導通性。
<table><tr><td colspan="2">水箱風扇</td><td colspan="2">繼電器盒1</td><td rowspan="2">導通性</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td>接頭</td><td>端子(綠色)</td></tr><tr><td>F-26</td><td>4 (B)</td><td>F-43</td><td>105 (B)</td><td>是</td></tr></table>
OK或NG
OK ▶ 到13。
NG ▶ 修理線束或接頭。
13 檢查高速風扇繼電器的搭鐵電路
1. 將點火開關OFF。
2. 拆開高速風扇繼電器。
3. 檢查繼電器盒1與搭鐵之間電路的導通性。
<table><tr><td colspan="3">端子</td><td rowspan="2">導通性</td></tr><tr><td colspan="2">(+)</td><td rowspan="2">(-)</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td></td></tr><tr><td>F-43</td><td>104 (B)</td><td>搭鐵</td><td>是</td></tr></table>
OK或NG
OK  \( \rightarrow \)  更换水箱風扇。
NG > 修理線束或接頭。
溫度過高
動力控制系統電動水泵無作用
1 檢查保險絲
1. 檢查保險絲是否燒毀。
<table><tr><td>位置</td><td>編號</td><td>安倍</td><td>電源狀態</td></tr><tr><td rowspan="2">繼電器盒1</td><td>FR-01</td><td>25A</td><td>電瓶電源</td></tr><tr><td>FR-14</td><td>15A</td><td>電源開關ON</td></tr></table>
是或否
是 > 到2。
否 > 如果保險絲燒斷，請檢查相關電路是否短路到搭鐵或其他原因。在更換新的保險絲之前，一定要消除故障原因。
2 檢查電動水泵(水箱出口側)電源電路
1. 將電源開關ON。
2. 拆開電動水泵(水箱出口側)線束接頭F-123。
3. 檢查電動水泵(水箱出口側)與搭鐵之間電壓值。
<table><tr><td colspan="3">端子</td><td rowspan="2">電壓值(約)</td></tr><tr><td colspan="2">(+)</td><td rowspan="2">(-)</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td></td></tr><tr><td>F-123</td><td>1 (R)</td><td>搭鐵</td><td>電瓶電壓</td></tr></table>
OK或NG
OK ▶ 到7。
NG ▶ 到3。
3 檢查保險絲與電動水泵(水箱出口側)之間電路的導通性
1. 將電源開關OFF。
2. 拆開保險絲FR-14與電動水泵(水箱出口側)線束接頭F-123。
3. 檢查繼電器盒1與電動水泵(水箱出口側)之間電路的導通性。
<table><tr><td colspan="2">繼電器盒1</td><td colspan="2">電動水泵(水箱出口側)</td><td rowspan="2">導通性</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td>接頭</td><td>端子(綠色)</td></tr><tr><td>F-43</td><td>31 (R)</td><td>F-123</td><td>1 (R)</td><td>是</td></tr></table>
OK或NG
OK > 到4。
NG > 修理線束或接頭。
4 檢查保險絲與ECM主電源繼電器之間電路的導通性
1. 將電源開關OFF。
2. 拆開保險絲FR-01和FR-14與ECM主電源繼電器。
3. 檢查繼電器盒1之間電路的導通性。
<table><tr><td colspan="4">繼電器盒1</td><td rowspan="2">導通性</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td>接頭</td><td>端子(綠色)</td></tr><tr><td rowspan="2">F-43</td><td>9 (R)</td><td rowspan="2">F-43</td><td>61 (R)</td><td rowspan="2">是</td></tr><tr><td>60 (R)</td><td>59 (R)</td></tr></table>
OK或NG
OK ▶ 到5。
NG ▶ 修理線束或接頭。
5 檢查ECM主電源繼電器
1. 將點火開關OFF。
2. 拆開ECM主電源繼電器。
3. 供應12V電壓和搭鐵至繼電器的線圈側端子，檢查接點側端子之間是否有導通。
28-4

## 第 5 頁

Treat all tabular layout as plain text with spacing.
故障查修
重要故障查修
OK或NG
OK ▶ 到6。
NG ▶ ECM主電源繼電器。
6 檢查VCU與ECM主電源繼電器之間電路的導通性
1. 將點火開關OFF。
2. 拆開VCU線束接頭F-119與ECM主電源繼電器。
3. 檢查VCU與ECM主電源繼電器之間電路的導通性。
<table><tr><td colspan="2">VCU</td><td colspan="2">繼電器盒1</td><td rowspan="2">導通性</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td>接頭</td><td>端子(綠色)</td></tr><tr><td>F-119</td><td>A17 (G)</td><td>F-43</td><td>58 (G)</td><td>是</td></tr></table>
OK或NG
OK > 更換VCU。請參閱05-XX，“VCU的拆卸與安裝”。
NG > 修理線束或接頭。
7 檢查電動水泵(水箱出口側)的搭鐵電路
1. 將點火開關OFF。
2. 拆開電動水泵(水箱出口側)線束接頭 F-123。
3. 檢查電動水泵(水箱出口側)與搭鐵之間電路的導通性。
<table><tr><td colspan="3">端子</td><td rowspan="2">導通性</td></tr><tr><td colspan="2">(+)</td><td rowspan="2">(-)</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td></td></tr><tr><td>F-123</td><td>3 (B)</td><td>搭鐵</td><td>是</td></tr></table>
OK或NG
OK > 到8。
NG > 修理線束或接頭。
8 檢查電動水泵(水箱出口側)控制訊號
1. 電動水泵(水箱出口側)作動時。
2. 從電動水泵(水箱出口側)線束接頭F-123背後量測與搭鐵之間的訊號。
<table><tr><td colspan="2">端子</td><td rowspan="2">(一)</td><td rowspan="2">參考值</td></tr><tr><td>(+)</td><td rowspan="2">端子(綠色)</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td></td></tr><tr><td>F-123</td><td>3 (B)</td><td>搭鐵</td><td><img></td></tr></table>
OK或NG
OK > 更換電動水泵(水箱出口側)。請參閱15-XX，“電動水泵(水箱出口側)的拆卸與安裝”。
NG > 到9。
9 檢查VCU與電動水泵(水箱出口側)之間電路的導通性
1. 將點火開關OFF。
2. 拆開VCU線束接頭F-119與電動水泵(水箱出口側)線束接頭F-123。
3. 檢查VCU與電動水泵(水箱出口側)之間電路的導通性。
<table><tr><td colspan="2">VCU</td><td colspan="2">電動水泵(水箱出口側)</td><td rowspan="2">導通性</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td>接頭</td><td>端子(綠色)</td></tr><tr><td>F-119</td><td>A1 (G/Y)</td><td>F-123</td><td>2 (G/Y)</td><td>是</td></tr></table>
OK或NG
OK > 更換VCU。請參閱05-XX，“VCU的拆卸與安裝”。
NG > 修理線束或接頭。
鏗離子電池組電動水泵無作用
1 檢查保險絲
1. 檢查保險絲是否燒毀。
<table><tr><td>位置</td><td>編號</td><td>安倍</td><td>電源狀態</td></tr><tr><td rowspan="2">繼電器盒1</td><td>FR-01</td><td>25A</td><td>電瓶電源</td></tr><tr><td>FR-15</td><td>15A</td><td>電源開關ON</td></tr></table>
是或否
是 > 到2。
否 > 如果保險絲燒斷，請檢查相關電路是否短路到搭鐵或其他原因。在更換新的保險絲之前，一定要消除故障原因。
28-5
1
2
3
4
5
6
7
8
9
10
11
12
13
14
15
16
17
18
19
20
21
22
23
24
25
26
27
28
29
30
31
32

## 第 6 頁

Treat all tabular layout as plain text with spacing.
故障查修
重要故障查修
2 檢查電動水泵(錐離子電池組入口側)電源電路
1. 將電源開關ON。
2. 拆開電動水泵(錐離子電池組入口側)線束接頭F-113。
3. 檢查電動水泵(錐離子電池組入口側)與搭鐵之間電壓值。
<table><tr><td colspan="3">端子</td><td rowspan="2">電壓值(約)</td></tr><tr><td colspan="2">(+)</td><td rowspan="2">(-)</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td></td></tr><tr><td>F-113</td><td>1 (R)</td><td>搭鐵</td><td>電瓶電壓</td></tr></table>
OK或NG
OK > 到7。
NG > 到3。
3 檢查保險絲與電動水泵(鏃離子電池組入口側)之間電路的導通性
1. 將電源開關OFF。
2. 拆開保險絲FR-15與電動水泵(鏃離子電池組入口側)線束接頭F-113。
3. 檢查繼電器盒1與電動水泵(鏃離子電池組入口側)之間電路的導通性。
<table><tr><td colspan="2">繼電器盒1</td><td colspan="2">電動水泵(鏃離子電池組入口側)</td><td rowspan="2">導通性</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td>接頭</td><td>端子(綠色)</td></tr><tr><td>F-43</td><td>32 (R)</td><td>F-113</td><td>1 (R)</td><td>是</td></tr></table>
OK或NG
OK ▶ 到4。
NG > 修理線束或接頭。
4 檢查保險絲與ECM主電源繼電器之間電路的導通性
1. 將電源開關OFF。
2. 拆開保險絲FR-01和FR-15與ECM主電源繼電器。
3. 檢查繼電器盒1之間電路的導通性。
<table><tr><td colspan="4">繼電器盒1</td><td rowspan="2">導通性</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td>接頭</td><td>端子(綠色)</td></tr><tr><td rowspan="2">F-43</td><td>9 (R)</td><td rowspan="2">F-43</td><td>61 (R)</td><td rowspan="2">是</td></tr><tr><td>60 (R)</td><td>59 (R)</td></tr></table>
OK或NG
OK > 到5。
NG > 修理線束或接頭。
5 檢查ECM主電源繼電器
1. 將點火開關OFF。
2. 拆開ECM主電源繼電器。
3. 供應12V電壓和搭鐵至繼電器的線圈側端子，檢查接點側端子之間是否有導通。
OK或NG
OK > 到6。
NG > ECM主電源繼電器。
6 檢查VCU與ECM主電源繼電器之間電路的導通性
1. 將點火開關OFF。
2. 拆開VCU線束接頭F-119與ECM主電源繼電器。
3. 檢查VCU與ECM主電源繼電器之間電路的導通性。
<table><tr><td colspan="2">VCU</td><td colspan="2">繼電器盒1</td><td rowspan="2">導通性</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td>接頭</td><td>端子(綠色)</td></tr><tr><td>F-119</td><td>A17 (G)</td><td>F-43</td><td>58 (G)</td><td>是</td></tr></table>
OK或NG
OK > 更換VCU。請參閱05-XX，“VCU的拆卸與安裝”。
NG > 修理線束或接頭。
7 檢查電動水泵(鏃離子電池組入口側)的搭鐵電路
1. 將點火開關OFF。
2. 拆開電動水泵(鏃離子電池組入口側)線束接頭F-113。
3. 檢查電動水泵(鏃離子電池組入口側)與搭鐵之間電路的導通性。
<table><tr><td colspan="3">端子</td><td rowspan="2">導通性</td></tr><tr><td colspan="2">(+)</td><td rowspan="2">(-)</td></tr><tr><td>接頭</td><td>端子(線色)</td><td></td></tr><tr><td>F-113</td><td>3 (B)</td><td>搭鐵</td><td>是</td></tr></table>
OK或NG
OK > 到8。
NG > 修理線束或接頭。
28-6

## 第 7 頁

Treat all tabular layout as plain text with spacing.
故障查修
重要故障查修
8 檢查電動水泵(錐離子電池組入口側)控制訊號
1. 電動水泵(錐離子電池組入口側)作動時。
2. 從電動水泵(錐離子電池組入口側)線束接頭 F-113 背後量測與搭鐵之間的訊號。
<table><tr><td colspan="2">端子(+)</td><td rowspan="2">(-)</td><td rowspan="2">參考值</td></tr><tr><td>接頭</td><td>端子(綠色)</td></tr><tr><td>F-123</td><td>2 (G/Y)</td><td>搭鐵</td><td><img></td></tr></table>
OK或NG
OK > 更換電動水泵(錐離子電池組入口側)。
請參閱15-XX，“電動水泵(錐離子電池組入口側)的拆卸與安裝”。
NG > 到9。
9 檢查VCU與電動水泵(錐離子電池組入口側)之間電路的導通性
1. 將點火開關OFF。
2. 拆開VCU線束接頭F-119與電動水泵(錳離子電池組入口側)線束接頭F-113。
3. 檢查VCU與電動水泵(錐離子電池組入口側)之間電路的導通性。
<table><tr><td colspan="2">VCU</td><td colspan="2">電動水泵(錐離子電池組入口側)</td><td rowspan="2">導通性</td></tr><tr><td>接頭</td><td>端子(線色)</td><td>接頭</td><td>端子(線色)</td></tr><tr><td>F-119</td><td>A16 (L/Y)</td><td>F-113</td><td>2 (L/Y)</td><td>是</td></tr></table>
OK或NG
OK > 更換VCU。請參閱05-XX，“VCU的拆卸與安裝”。
NG > 修理線束或接頭。
OBC溫度過高
1 檢查接頭端子狀況
警告：
- 若要進行高壓電系統維修工作，請務必先執行系統斷電程序。請參閱3-XX，“維修前的斷電程序”。
1. 將電源開關OFF。
2. 拆開AC車上充電器線束接頭F-132、V-11和V-12。
3. 檢查AC車上充電器、AC充電插頭和AC充電設備充電線的端子是否有損壞、彎曲、退出或是腐蝕的現象。
是或否
是 > 修理線束或接頭。
否 > 到2。
2 檢查動力控制系統冷卻迴路狀況
1. 檢查動力控制系統冷卻迴路是否有洩漏。請參閱27-XX，“動力控制系統冷卻液位檢查”。
是或否
是 > 維修動力控制系統冷卻迴路。
否 > 到3。
3 檢查充電狀況
1. 使另一組AC充電設備進行充電狀況確認。
2. 連接診斷儀器到資料連結接頭。
3. 將電源開關ON，消除故障碼。
4. 將電源開關OFF，並等待數分鐘。
5. 將電源開關ON。
6. 使用診斷儀器再次讀取故障碼。
7. 檢查是否顯示相同的故障碼？
是或否
是 > 更換AC車上充電器。請參閱8-XX，“AC車上充電器的拆卸與安裝”。
否 > 更換原本的AC充電設備。
DC轉換器溫度過高
1 檢查接頭端子狀況
警告：
- 若要進行高壓電系統維修工作，請務必先執行系統斷電程序。請參閱3-XX，“維修前的斷電程序”。
1. 將電源開關OFF。
2. 拆開DC轉換器所有的線束接頭。
3. 檢查所有的線束接頭端子是否有損壞、彎曲、退出或是腐蝕的現象。
28-7
1
2
3
4
5
6
7
8
9
10
11
12
13
14
15
16
17
18
19
20
21
22
23
24
25
26
27
28
29
30
31
32

## 第 8 頁

Do not use special characters (e.g., `, `, `, `, `, `, `, `, `, `, `, `, `, `, `, `, `, `, `
故障查修
重要故障查修
是或否
是 ▶ 修理線束或接頭。
否 ▶ 到2。
2 檢查動力控制系統冷卻迴路狀況
1. 檢查動力控制系統冷卻迴路是否有洩漏。請參閱27-XX，“動力控制系統冷卻液位檢查”。
是或否
是 ▶ 維修動力控制系統冷卻迴路。
否 ▶ 更換DC轉換器。請參閱9-XX，“DC轉換器的拆卸與安裝”。
MCU溫度過高
1 檢查接頭端子狀況
警告：
- 若要進行高壓電系統維修工作，請務必先執行系統斷電程序。請參閱3-XX，“維修前的斷電程序”。
1. 將電源開關OFF。
2. 拆開MCU所有的線束接頭。
3. 檢查所有的線束接頭端子是否有損壞、彎曲、退出或是腐蝕的現象。
是或否
是 > 修理線束或接頭。
否 > 到2。
2 檢查動力控制系統冷卻迴路狀況
1. 檢查動力控制系統冷卻迴路是否有洩漏。請參閱27-XX，“動力控制系統冷卻液位檢查”。
是或否
是 > 維修動力控制系統冷卻迴路。
否 > 更換MCU。請參閱11-XX，“MCU的拆卸與安裝”。
驅動馬達溫度過高
1 檢查接頭端子狀況
警告：
- 若要進行高壓電系統維修工作，請務必先執行系統斷電程序。請參閱3-XX，“維修前的斷電程序”。
1. 將電源開關OFF。
2. 拆開驅動馬達所有的線束接頭。
3. 檢查所有的線束接頭端子是否有損壞、彎曲、退出或是腐蝕的現象。
是或否
是 > 修理線束或接頭。
否 > 到2。
2 檢查動力控制系統冷卻迴路狀況
1. 檢查動力控制系統冷卻迴路是否有洩漏。請參閱27-XX，“動力控制系統冷卻液位檢查”。
是或否
是 > 維修動力控制系統冷卻迴路。
否 > 更換驅動馬達。請參閱12-XX，“驅動馬達的拆卸與安裝”。
電池組溫度過高
1 檢查接頭端子狀況
警告：
- 若要進行高壓電系統維修工作，請務必先執行系統斷電程序。請參閱3-XX，“維修前的斷電程序”。
1. 將電源開關OFF。
2. 拆開電池組所有的線束接頭。
3. 檢查所有的線束接頭端子是否有損壞、彎曲、退出或是腐蝕的現象。
是或否
是 > 修理線束或接頭。
否 > 到2。
28-8

## 第 9 頁

Treat all tabular layout as plain text with spacing.
故障重修
重要故障查修
2 檢查鍵離子電池組冷卻迴路狀況
1. 檢查鍵離子電池組冷卻迴路是否有洩漏。請參閱27-XX，“鍵離子電池組冷卻液位檢查”。
是或否
是 > 維修銼離子電池組冷卻迴路。
否 > 更換銼離子電池組。請參閱07-XX，“鍵離子電池組的拆卸與安裝”。
煞車控制故障
電動真空泵無作用
1 檢查保險絲
1. 檢查保險絲是否燒毀。
<table><tr><td>位置</td><td>編號</td><td>安倍</td><td>電源狀態</td></tr><tr><td rowspan="2">繼電器盒1</td><td>FL-08</td><td>40A</td><td>電瓶電源</td></tr><tr><td>FM-21</td><td>10A</td><td>電瓶電源</td></tr></table>
是或否
是 > 到2。
否 > 如果保險絲燒斷，請檢查相關電路是否短路到搭鐵或其他原因。在更換新的保險絲之前，一定要消除故障原因。
2 檢查真空泵電源電路
1. 將電源開關ON。
2. 從EVP CU F-108背後量測與搭鐵之間的電壓值。
<table><tr><td colspan="3">端子</td><td rowspan="2">(一)電壓值(約)</td></tr><tr><td colspan="2">(+)</td><td rowspan="2">(-)</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td></td></tr><tr><td>F-108</td><td>B1 (G)</td><td>搭鐵</td><td>電瓶電壓</td></tr></table>
OK或NG
OK ▶ 更換EVP CU 。請參閱18-XX，“EVP CU 的拆卸與安裝”。
NG ▶ 到3。
3 檢查真空泵與EVP CU之間電路的導通性
1. 將點火開關OFF。
2. 拆開真空泵線束接頭F-111與EVP CU線束接頭F-108。
3. 檢查真空泵與EVP CU之間電路的導通性。
<table><tr><td colspan="2">真空泵</td><td colspan="2">EVP CU</td><td rowspan="2">導通性</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td>接頭</td><td>端子(綠色)</td></tr><tr><td rowspan="2">F-111</td><td>1 (G)</td><td rowspan="2">F-108</td><td>B3 (G)</td><td rowspan="2">是</td></tr><tr><td>2 (Y)</td><td>B1 (Y)</td></tr></table>
OK或NG
OK > 更換電動真空泵。請參閱18-XX，“電動真空泵的拆卸與安裝”。
NG > 修理線束或接頭。
入檔異常
儀表無顯示D或R檔且無法入D或R檔
1 檢查駕駛模式開關電源電路
1. 將電源開關OFF。
2. 拆開駕駛模式開關線束接頭I-143。
3. 將電源開關ON。
4. 檢查駕駛模式開關與搭鐵之間電路的電壓值。
<table><tr><td colspan="3">端子</td><td rowspan="2">電壓值(約)</td></tr><tr><td>(+)</td><td rowspan="2">(-)</td><td rowspan="2">( )</td></tr><tr><td>接頭</td><td>端子(綠色)</td></tr><tr><td rowspan="2">1-143</td><td>13 (GY/B)</td><td rowspan="2">搭鐵</td><td rowspan="2">電瓶電壓</td></tr><tr><td>15 (G/W)</td></tr></table>
OK或NG
OK > 更換駕駛模式開關。請參閱23-XX，“駕駛模式開關的拆卸與安裝”。
NG > 到2。
2 檢查VCU與駕駛模式開關之間電路的導通性
1. 將點火開關OFF。
2. 拆開VCU線束接頭F-119與駕駛模式開關線束接頭I-143。
3. 檢查VCU與駕駛模式開關之間電路的導通性。
<table><tr><td colspan="2">VCU</td><td colspan="2">駕駛模式開關</td><td rowspan="2">導通性</td></tr><tr><td>接頭</td><td>端子(綠色)</td><td>接頭</td><td>端子(綠色)</td></tr><tr><td rowspan="2">F-119</td><td>A11 (GY/B)</td><td rowspan="2">I-143</td><td>13 (GY/B)</td><td rowspan="2">是</td></tr><tr><td>A57 (G/W)</td><td>15 (G/W)</td></tr></table>
OK或NG
OK > 更換VCU。請參閱05-XX，“VCU的拆卸與安裝”。
NG > 修理線束或接頭。
28-9
1
2
3
4
5
6
7
8
9
10
11
12
13
14
15
16
17
18
19
20
21
22
23
24
25
26
27
28
29
30
31
32

## 第 10 頁

Treat all tabular layout as plain text with spacing.
故障查修
重要故障查修
電流過大
一般處置
高壓線束絕緣測試
驅動馬達
電池組
MCU
OBC
DC/DC
HV Junction BOX
暖氣 PTC 加熱器
電動壓縮機
驅動馬達故障
於D 檔時踩下油門但無動力輸出
28-10
