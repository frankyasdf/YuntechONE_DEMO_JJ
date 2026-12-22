---
document_id: "df6926dbb794f306b7bfd6703ba0014065e801bf02072ac587a0c72610048db0"
source_file: "PCB異常處理SOP_v1.pdf"
page_count: 4
ocr_model: "baidu/Unlimited-OCR"
ocr_config_hash: "66ade85e8105acb5b5f62f7071fc99cb471ee26b319099b9177e60589453aca5"
generated_at: "2026-09-24T02:39:43+00:00"
---

# PCB異常處理SOP_v1

## 第 1 頁

Treat all tabular layout as plain text with spacing.
PCB 影像檢測異常處理 SOP
<table><tr><td>文件編號</td><td>PCB-SOP-001</td><td>版本</td><td>1.0</td></tr><tr><td>生效日期</td><td>2026-08-12</td><td>文件狀態</td><td>競賽展示/待現場審核</td></tr><tr><td>適用設備</td><td>EAC-4000 PCB 影像檢測站</td><td>負責單位</td><td>製造/品保/設備</td></tr></table>
1. 目的與適用範圍
本程序規範 PCB 影像檢測系統判定為 NG 後的隔離、確認、修復、複驗、回報與結案方式。適用於 MQTT 事件類型 pcb_defect，包括缺少螺絲與尚未分類的外觀異常。
重要：影像模型與 LLM 僅提供異常定位及 SOP 建議。是否可修復、是否放行及最終結案，必須由授權人員依現場實物確認。
2. 系統輸入資料
<table><tr><td>欄位</td><td>用途</td><td>範例</td></tr><tr><td>event_id</td><td>事件唯一識別與重複過濾</td><td>EAC-4000-PCB-01-PCB_0001-...</td></tr><tr><td>board_id /pcb_id</td><td>PCB 識別</td><td>PCB_0001</td></tr><tr><td>missing_items</td><td>缺失零件與數量</td><td>screw x3</td></tr><tr><td>defect_types</td><td>異常類型</td><td>missing_screw</td></tr><tr><td>defects[].position_zh</td><td>異常位置</td><td>右上、左下、左側</td></tr><tr><td>evidence.image_url / image_path</td><td>辨識證據影像</td><td>PCB_0001_NG.jpg</td></tr><tr><td>detected_at</td><td>異常發生時間</td><td>ISO 8601 時間</td></tr></table>
3. 風險分級與處置時限
<table><tr><td>等級</td><td>判定條件</td><td>立即措施</td><td>接單/處理時限</td></tr><tr><td>重大Critical</td><td>固定、接地、安全或結構用螺絲缺失;多處缺失;異常位置或功能無法確認</td><td>禁止流入下一站、隔離PCB、通知品保與線長</td><td>5分鐘接單;15分鐘開始處理</td></tr></table>

## 第 2 頁

Treat all tabular layout as plain text with spacing.
<table><tr><td>警告 Warning</td><td>非安全關鍵外觀異常;可明確定位且有核准返修方式</td><td>隔離單片 PCB,依返修規範處理</td><td>10 分鐘接單;30 分鐘開始處理</td></tr><tr><td>資訊 Info</td><td>複驗確認為誤報且實物符合規格</td><td>記錄誤報證據,交由授權人員放行</td><td>當班完成</td></tr></table>
預設原則：缺少螺絲 missing_screw 一律先以 Critical 處理；在完成實物確認與複驗前不得放行。
4. SOP PCB-SOP-001-A：缺少螺絲
4.1 自動建立派工所需內容
- 標題：PCB 缺少固定螺絲
- 負責單位：製造線維修；品保共同驗證
- 風險：Critical
- 派工描述：帶入PCB編號、缺失數量、位置、發生時間及證據影像
4.2 現場處理步驟
1. 停止該 PCB 流入下一製程，貼附「待處理」識別並放入隔離區。
2. 核對派工單的 PCB 編號、缺失數量與位置；若實物不一致，記錄差異並通知品保。
3. 拍攝返修前照片，照片須能辨識 PCB 全貌與缺失位置。
4. 確認螺絲料號、尺寸、扭力及防鬆要求符合該產品的工程規格；規格不明時禁止自行補裝。
5. 依核准作業規範補裝螺絲。不得使用替代規格，不得造成 PCB 刮傷、變形或元件受損。
6. 拍攝返修後照片，逐一確認缺失位置已完成。
7. 重新送入影像檢測；結果必須為 OK，並由品保進行外觀確認。
8. 上傳證據與復驗結果，交由授權人員驗證結案。
4.3 必填回報證據
<table><tr><td>項目</td><td>要求</td></tr><tr><td>處理人員</td><td>姓名或工號</td></tr><tr><td>返修前照片</td><td>PCB 全貌與缺失位置清楚可辨</td></tr><tr><td>使用物料</td><td>螺絲料號與數量</td></tr><tr><td>返修後照片</td><td>所有處理位置清楚可辨</td></tr><tr><td>複驗結果</td><td>影像檢測 OK,附複驗事件或截圖</td></tr><tr><td>處理備註</td><td>實際原因、處理方式及任何差異</td></tr></table>

## 第 3 頁

Treat all tabular layout as plain text with spacing.
4.4 結案條件
- 缺失螺絲均依核准規格完成補裝。
- 返修前後照片、物料資訊與處理人員資料完整。
- 重新影像檢測結果為 OK。
- 品保確認外觀、數量及位置正確。
- 授權驗證人員將派工單狀態改為「已結案」。
5. SOP PCB-SOP-001-B：未分類異常
1. 隔離 PCB，不得流入下一站。
2. 保存原始 ROI 影像與完整檢測結果。
3. 由品保比對產品圖面、檢驗規格與實物。
4. 能對應既有 SOP 時，改派至對應異常流程。
5. 無既有規範時升級給製程 / 品質工程師，不得由 LLM 自行編造處理方式。
6. 誤報處理
若現場確認實物正常，必須上傳清楚照片並記錄誤報原因。只有品保或指定驗證人員可將事件標記為誤報。誤報紀錄應納入模型改善統計，不得直接刪除原始事件。
7. 超時與升級
<table><tr><td>情境</td><td>升級措施</td></tr><tr><td>Critical 事件 5 分鐘未接單</td><td>通知線長與品保</td></tr><tr><td>15 分鐘未開始處理</td><td>升級通知製造主管</td></tr><tr><td>30 分鐘仍未完成或重測仍 NG</td><td>通知品質 / 製程工程師,維持隔離</td></tr><tr><td>同類異常連續 3 片</td><td>暫停該站放行,啟動製程異常調查</td></tr></table>
8. LLM 使用限制與結構化輸出
LLM 必須引用本文件的 SOP 編號，只能依檢索到的內容產生建議，不得補寫文件未定義的料號、扭力或安全規格。建議輸出欄位：
<table><tr><td>欄位</td><td>允許值 / 內容</td></tr><tr><td>should_dispatch</td><td>true / false</td></tr><tr><td>severity</td><td>critical / warning / info</td></tr></table>

## 第 4 頁

The output is an empty string.
<table><tr><td>sop_reference</td><td>PCB-SOP-001-A 或 PCB-SOP-001-B</td></tr><tr><td>department</td><td>文件定義的負責單位</td></tr><tr><td>actions</td><td>依 SOP 排序的處理步驟</td></tr><tr><td>required_evidence</td><td>本文件要求的回報證據</td></tr><tr><td>verification</td><td>結案條件</td></tr><tr><td>deadline_minutes</td><td>依風險分級設定</td></tr></table>
9. 文件核准
<table><tr><td>角色</td><td>姓名 / 簽章</td><td>日期</td></tr><tr><td>製造單位</td><td></td><td></td></tr><tr><td>品質單位</td><td></td><td></td></tr><tr><td>設備 / 資訊單位</td><td></td><td></td></tr></table>
本文件為第一版系統整合草案。正式上線前，螺絲料號、扭力、返修資格及放行權限必須由工廠權責單位確認。
