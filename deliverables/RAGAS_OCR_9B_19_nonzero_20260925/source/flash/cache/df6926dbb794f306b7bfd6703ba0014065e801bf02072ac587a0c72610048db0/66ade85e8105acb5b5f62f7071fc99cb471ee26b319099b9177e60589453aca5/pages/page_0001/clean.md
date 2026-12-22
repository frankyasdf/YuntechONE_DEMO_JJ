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
