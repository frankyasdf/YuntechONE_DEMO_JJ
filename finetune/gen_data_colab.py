# Self-contained copy of finetune/gen_data.py for Colab (catalog ids, fault names, char pool and held-out set inlined).
import json, random, sys
from pathlib import Path
from pypinyin import Style, lazy_pinyin
class _C: pass
clf=_C(); clf.FAULT_ID_TO_NAME={"cooling_fan": "冷卻風扇故障", "power_control_pump": "動力控制系統電動水泵無作用", "battery_pump": "鋰離子電池組電動水泵無作用", "obc_overheat": "OBC溫度過高", "dc_converter_overheat": "DC轉換器溫度過高", "mcu_overheat": "MCU溫度過高", "drive_motor_overheat": "驅動馬達溫度過高", "battery_overheat": "電池組溫度過高", "brake_control": "煞車控制故障", "gear_selection": "入檔異常", "overcurrent": "電流過大", "drive_motor": "驅動馬達故障"}
TOOL_ID={"vehicle.engine.set": 0, "vehicle.battery.read": 1, "vehicle.light.flash.set": 2, "vehicle.light.high_beam.set": 3, "vehicle.light.low_beam.set": 4, "vehicle.sunroof.set": 5, "vehicle.window.left.set": 6, "vehicle.window.right.set": 7, "vehicle.window.all.set": 8, "audio.volume.set": 9, "climate.ac.set": 10, "climate.fan.set": 11, "navigation.start": 12, "voiceprint.register": 13, "voiceprint.delete": 14, "system.hidden_mode.activate": 15, "vehicle.turn_signal.set": 16, "vehicle.light.driving.set": 17, "vehicle.light.brake.set": 18}
HELD=set(["Battery temperature is too high", "DCDC過熱警告", "DC轉換器溫度太高要怎麼查", "Does this car support seat heating?", "Explain how an electric motor works", "How are you today?", "I can't shift into drive", "I didn't turn on the air conditioner", "MCU temperature warning, what should I check?", "MCU溫度太高", "My friend opened the sunroof last week", "OBC溫度太高怎麼辦", "Please don't open the window", "Tell me a joke", "The OBC temperature is too high", "The brakes are not responding", "The car has no power when I press the accelerator", "The radiator fan stopped spinning, how do I check it?", "What would happen if I turned off the headlights while driving?", "What's the capital of France?", "不要打開車窗", "今天天氣怎麼樣", "他說要把車燈關掉", "你好，請介紹一下你自己", "儀表顯示電流過高", "充電的時候車載充電機很燙", "冷卻風扇好像壞掉了", "冷卻風扇故障", "出現過電流警告要怎麼檢查", "剛剛的冷氣是誰開的", "動力控制水幫浦沒作用怎麼查", "動力控制系統的電動水泵不會動", "區動馬達過熱", "台灣最高的山是哪一座", "如果我打開遠燈會怎麼樣", "帮我关闭冷气", "帮我打开右边车框", "帮我打开右边车窗", "帮我调低音量", "帮我调低风量", "帮我调高音量", "帮我调高风料", "幫我取消靜音", "幫我想一個晚餐吃什麼", "幫我打開冷氣", "幫我打開天窗", "幫我打開左邊車窗", "幫我打開車框", "幫我打開車窗", "幫我調低份量", "幫我調高分量", "幫我開啟圓燈", "幫我開啟警燈", "幫我開啟遠燈", "幫我開啟靜音", "幫我關閉冷氣", "幫我關閉原燈", "幫我關閉右邊車框", "幫我關閉天窗", "幫我關閉左邊車框", "幫我關閉左邊車窗", "幫我關閉油邊車窗", "幫我關閉警燈", "幫我關閉車框", "幫我關閉車窗", "幫我關閉遠燈", "幫我關閉鏡燈", "我昨天把天窗打開了", "打不進倒車檔", "按我打開左邊側框", "排檔桿推到D檔沒反應", "放我开启景灯", "散熱風扇都不會轉要怎麼檢查", "煞車一場", "煞車控制異常怎麼查修", "煞車踩下去沒什麼作用", "现在帮我关闭冷气", "现在帮我关闭右边车框", "现在帮我关闭右边车窗", "现在帮我关闭天窗", "现在帮我关闭左边车窗", "现在帮我关闭车窗", "现在帮我关闭车筐", "现在帮我关闭远灯", "现在帮我关闭镜灯", "现在帮我取消静音", "现在帮我开启圆灯", "现在帮我开启紧灯", "现在帮我开启远灯", "现在帮我开启静灯", "现在帮我开启静音", "现在帮我打开冷气", "现在帮我打开右边车框", "现在帮我打开右边车窗", "现在帮我打开天窗", "现在帮我打开左边车框", "现在帮我打开左边车窗", "现在帮我打开车窗", "现在帮我打开车筐", "现在帮我调低分量", "现在帮我调低音药", "现在帮我调低音量", "现在帮我调低风量", "现在帮我调高份量", "现在帮我调高阴凉", "现在帮我调高音量", "现在帮我调高风量", "現在幫我關閉原燈", "胎壓警示燈一直亮", "說一個短短的故事", "請幫我開啟圓燈", "請幫我關閉原燈", "請幫我關閉天窗", "請幫我關閉景燈", "請幫我關閉鏡燈", "請把分量調高", "請把原燈開啟", "請把原燈關閉", "請把天窗關閉", "請把車框關閉", "請把遠燈關閉", "請把靜音取消", "請把靜音開啟", "講一個笑話給我聽", "謝謝你", "请帮我关闭冷气", "请帮我关闭冷静", "请帮我关闭右边车框", "请帮我关闭右边车窗", "请帮我关闭填窗", "请帮我关闭左边车框", "请帮我关闭左边车窗", "请帮我关闭车框", "请帮我关闭车窗", "请帮我关闭远灯", "请帮我取消静音", "请帮我开启远灯", "请帮我开启静灯", "请帮我开启静音", "请帮我打开冷气", "请帮我打开右边车框", "请帮我打开右边车窗", "请帮我打开天创", "请帮我打开天窗", "请帮我打开左边车框", "请帮我打开左边车窗", "请帮我打开车窗", "请帮我打开车筐", "请帮我调低分量", "请帮我调低尿", "请帮我调低音量", "请帮我调低风量", "请帮我调高份量", "请帮我调高音量", "请帮我调高风量", "请把份量调低", "请把冷机打开", "请把冷气关闭", "请把冷气打开", "请把冷记关闭", "请把右边车框关闭", "请把右边车框打开", "请把右边车窗关闭", "请把右边车窗打开", "请把天窗打开", "请把左边抽空关闭", "请把左边车框打开", "请把左边车窗关闭", "请把左边车窗打开", "请把晴灯开启", "请把车窗关闭", "请把车窗打开", "请把车筐打开", "请把远灯开启", "请把镜灯关闭", "请把镜灯开启", "请把静灯关闭", "请把静音取消", "请把静音开启", "请把音量调低", "请把音量调高", "请把风量调低", "请把风量调高", "車子踩油門都不會走", "車門鎖故障要怎麼檢查", "這個系統支援調整冷氣嗎", "這台車可以控制座椅加熱嗎", "鋰電池水泵沒有反應要怎麼修", "雨刷馬達故障怎麼查", "電動車跟油車哪個比較省錢", "電池組溫度過高要怎麼查", "電池組過熱要檢查哪裡", "電池那邊的電動水泵不會轉", "馬達很燙出現過熱警示", "驅動馬達溫度太高怎麼處理", "驅動馬達異常怎麼檢查", "麻烦你关闭冷气", "麻烦你关闭原灯", "麻烦你关闭右边车框", "麻烦你关闭天窗", "麻烦你关闭左边车框", "麻烦你关闭左边车窗", "麻烦你关闭油边车窗", "麻烦你关闭车框", "麻烦你关闭车窗", "麻烦你关闭远灯", "麻烦你关闭镜灯", "麻烦你取消静音", "麻烦你开启原灯", "麻烦你开启远灯", "麻烦你开启静灯", "麻烦你开启静音", "麻烦你打开冷气", "麻烦你打开右边车框", "麻烦你打开右边车窗", "麻烦你打开天窗", "麻烦你打开左边车框", "麻烦你打开左边车窗", "麻烦你打开车窗", "麻烦你打开车筐", "麻烦你调低分量", "麻烦你调低音量", "麻烦你调低风量", "麻烦你调高份量", "麻烦你调高音了", "麻烦你调高音量", "麻烦你调高风量", "麻煩你關閉天窗"])
POOL_BASE="一上下不且並主之事交人仍他代以件任但位低何作使例供依保修倍值停側備傳傷僅像儀允元充先入內全共其再冷准出分判別刪刮到制則前力功加動務包化區升即卸卻原參及取受口另只可右合同名否告和品員唯啟善單器回因固圈圍圖在地均型執報場填境壓壞外多大失如始姓子存安完定容實審寫寸將對導少尚尺展工左差已師帶常序度廠建式引彎形影待律後得從復必性情感態應成或截所扇扫扭拆拍括持指换授排接控措描提插換損搭據攝改放故效整數文料新斷方於施既日明是時暖暫曲更替最有期未本束果查核格案條楚業構標模機檔檢欄權次止正步毀比氣水求池油況法泵洩派流消液清測源溫漏濾火為無煞照熱燒片版物狀班現理瓶生產用由異當發的盒目直相真知短確碼示禁程空立站章端競符第等管箱範簽系紀約納級索終組結絕給統絲綠維線緣編縮繼續缺置義考背能腐自至致與般色若草處號蝕螺行表補裝製複要規觀角計訊記設許診註試該認誤調請證識警議讀變象貌負責貼資質賽超路踩車輸轉辨返述迴退送逐途通速造連進過達適重量鋰錄鍵鎚鏃鏗鐘鐵長門開間閱關防阻附限除隔際障險離零電需非面項須預頭題類顯風馬駕駛驅驗驟高鬆點"
rng = random.Random(20261207)

# ---------------------------------------------------------------- text noise
S2T = str.maketrans("车灯关开窗调风声凉档请帮气钮转灭启闭让个这么吗时问题动电过热机马达后边侧远仪表显示检查应该怎样办处理没响剎刹",
                    "車燈關開窗調風聲涼檔請幫氣鈕轉滅啟閉讓個這麼嗎時問題動電過熱機馬達後邊側遠儀表顯示檢查應該怎樣辦處理沒響煞煞")
T2S = {v: k for k, v in zip("车灯关开调风声凉档请帮气转启闭让个这么吗时问题动电过热机马达后边侧远检查应该怎样办处理没响",
                            "車燈關開調風聲涼檔請幫氣轉啟閉讓個這麼嗎時問題動電過熱機馬達後邊側遠檢查應該怎樣辦處理沒響")}


def to_simplified(text: str) -> str:
    return "".join(T2S.get(c, c) for c in text)


# Common CJK chars used as the homophone pool (from the repair manual text + catalog).
def _char_pool() -> list[str]:
    chars = set(POOL_BASE)
    chars.update("車窗天燈遠近音量風冷氣空調引擎電池導航方向煞行直執閃靜分份陰原圓緣元院怨願源園員援"
                 "警井景境靜淨敬競鏡頸匡框礦況曠填田甜恬添創窗床闖傳串床瘡")
    return sorted(chars)


POOL = _char_pool()


def _syl(c: str) -> str:
    return lazy_pinyin(c, style=Style.NORMAL)[0]


def _near(a: str, b: str) -> bool:
    if a == b:
        return True
    for x, y in [("eng", "en"), ("ing", "in"), ("ang", "an"), ("zh", "z"), ("ch", "c"), ("sh", "s"),
                 ("f", "h"), ("l", "n"), ("uang", "ang"), ("ian", "uan")]:
        if a.replace(x, y) == b.replace(x, y):
            return True
    return False


HOMO: dict[str, list[str]] = {}
for ch in POOL:
    HOMO.setdefault(_syl(ch), []).append(ch)


def near_sound(word: str, p: float = 0.6) -> str:
    """Replace one or two chars of a target noun with same/near-pinyin chars (Whisper-style)."""
    out = list(word)
    idx = [i for i, c in enumerate(word) if "一" <= c <= "鿿"]
    if not idx:
        return word
    for i in rng.sample(idx, k=1 if len(idx) < 3 or rng.random() < 0.7 else 2):
        s = _syl(word[i])
        cands = [c for key, cs in HOMO.items() if _near(key, s) for c in cs if c != word[i]]
        if cands and rng.random() < p:
            out[i] = rng.choice(cands)
    return "".join(out)


EN_TYPOS = {"window": ["windo", "winter", "widow"], "windows": ["windos", "widows"], "sunroof": ["sun roof", "sound roof", "soundloof"],
            "high beams": ["height beans", "high beans", "hi beams"], "low beams": ["low beans", "lo beams"],
            "headlights": ["head lights", "headlines"], "volume": ["volumn", "valium"], "fan": ["fun", "fen"],
            "air conditioner": ["air conditioning", "air condition"], "turn signal": ["turns signal", "turn singal"]}


def en_noise(text: str) -> str:
    for k, vs in EN_TYPOS.items():
        if k in text and rng.random() < 0.5:
            return text.replace(k, rng.choice(vs), 1)
    return text


# ---------------------------------------------------------------- control spec
ZH_ON = ["打開", "開啟", "開", "啟動"]
ZH_OFF = ["關閉", "關掉", "關上", "關"]
ZH_PRE = ["", "", "請", "幫我", "請幫我", "麻煩你", "麻煩幫我", "現在幫我", "可以幫我", "我要", "我想要"]
ZH_SUF = ["", "", "", "一下", "吧", "謝謝"]
EN_PRE = ["", "", "Please ", "Can you ", "Could you ", "Would you ", "Hey, ", "I want to ", "Let's "]
EN_SUF = ["", "", "", " please", " for me", " now"]

# (skill, arg-dict, zh verbs, zh nouns, canonical zh n, en phrases, canonical en n)
CONTROL = []


def add(skill, args, zh_verbs, zh_nouns, zh_n, en_phr, en_n):
    CONTROL.append((skill, args, zh_verbs, zh_nouns, zh_n, en_phr, en_n))


for on, zh_v, en_v, word in [(True, ZH_ON, ["turn on", "switch on", "open"], "開啟"),
                             (False, ZH_OFF, ["turn off", "switch off", "close"], "關閉")]:
    add("vehicle.light.high_beam.set", {"enabled": on}, zh_v, ["遠燈", "遠光燈", "遠光"], f"{word}遠燈",
        [f"{v} the high beams" for v in en_v], f"Turn {'on' if on else 'off'} the high beams")
    add("vehicle.light.low_beam.set", {"enabled": on}, zh_v, ["近燈", "近光燈", "車燈", "大燈", "頭燈"], f"{word}近燈",
        [f"{v} the {n}" for v in en_v for n in ["low beams", "headlights", "headlight"]],
        f"Turn {'on' if on else 'off'} the low beams")
    add("vehicle.light.driving.set", {"enabled": on}, zh_v, ["行車燈", "直行燈", "執行燈"], f"{word}行車燈",
        [f"{v} the driving light" for v in en_v], f"Turn {'on' if on else 'off'} the driving light")
    add("vehicle.light.brake.set", {"enabled": on}, zh_v, ["煞車燈", "剎車燈"], f"{word}煞車燈",
        [f"{v} the brake light" for v in en_v], f"Turn {'on' if on else 'off'} the brake light")
    add("vehicle.engine.set", {"enabled": on}, (["啟動", "發動", "打開"] if on else ["關閉", "熄火", "關掉"]), ["引擎", "車子"],
        "啟動引擎" if on else "關閉引擎", [("start" if on else "turn off") + " the engine", ("start" if on else "stop") + " the car"],
        "Start the engine" if on else "Turn off the engine")
    add("vehicle.light.flash.set", {"enabled": on}, (["閃", "開始閃"] if on else ["停止閃", "不要再閃"]), ["遠燈", "燈"],
        "閃五次遠燈" if on else "停止閃燈", ["flash the high beams" if on else "stop flashing the lights"],
        "Flash the high beams" if on else "Stop flashing the lights")

for act, zh_v, en_v, word in [("open", ZH_ON[:3] + ["拉開", "降下"], ["open", "roll down"], "打開"),
                              ("close", ZH_OFF + ["升起", "拉上"], ["close", "roll up", "shut"], "關閉")]:
    add("vehicle.window.all.set", {"action": act}, zh_v, ["車窗", "窗戶", "全部車窗", "所有車窗"], f"{word}全部車窗",
        [f"{v} the {n}" for v in en_v for n in ["window", "windows", "all windows"]], f"{act.capitalize()} all windows")
    add("vehicle.window.left.set", {"action": act}, zh_v, ["左車窗", "左邊車窗", "左側車窗", "駕駛座車窗"], f"{word}左車窗",
        [f"{v} the {n}" for v in en_v for n in ["left window", "driver side window"]], f"{act.capitalize()} the left window")
    add("vehicle.window.right.set", {"action": act}, zh_v, ["右車窗", "右邊車窗", "右側車窗", "副駕駛座車窗"], f"{word}右車窗",
        [f"{v} the {n}" for v in en_v for n in ["right window", "passenger side window"]], f"{act.capitalize()} the right window")
    add("vehicle.sunroof.set", {"action": act}, zh_v[:4], ["天窗"], f"{word}天窗",
        [f"{v} the sunroof" for v in en_v[:1] + ["slide " + ("open" if act == "open" else "close")]],
        f"{act.capitalize()} the sunroof")

for act, zh_v, zh_n_, en_p, en_n in [
    ("mute", ["開啟靜音", "靜音", "切成靜音"], "開啟靜音", ["mute the audio", "mute"], "Mute the audio"),
    ("unmute", ["取消靜音", "關閉靜音", "解除靜音"], "取消靜音", ["unmute the audio", "unmute"], "Unmute the audio"),
    ("increase", ["調高音量", "音量調大", "大聲一點", "提高音量", "把音量調高"], "提高音量", ["turn up the volume", "increase the volume", "louder"], "Turn up the volume"),
    ("decrease", ["調低音量", "音量調小", "小聲一點", "降低音量", "把音量調低"], "降低音量", ["turn down the volume", "decrease the volume", "quieter"], "Turn down the volume")]:
    add("audio.volume.set", {"action": act}, zh_v, [], zh_n_, en_p, en_n)

for act, zh_v, zh_n_, en_p, en_n in [
    ("on", ["開冷氣", "打開冷氣", "開啟空調", "開啟冷氣"], "開啟冷氣", ["turn on the AC", "turn on the air conditioner"], "Turn on the AC"),
    ("off", ["關冷氣", "關閉冷氣", "關閉空調", "把冷氣關掉"], "關閉冷氣", ["turn off the AC", "turn off the air conditioner"], "Turn off the AC"),
    ("increase", ["溫度調高", "調高溫度", "好冷", "有點冷", "太冷了", "冷氣調暖一點"], "調高溫度", ["raise the temperature", "it's too cold", "make it warmer"], "Raise the temperature"),
    ("decrease", ["溫度調低", "調低溫度", "好熱", "有點熱", "太熱了", "冷氣開強一點"], "調低溫度", ["lower the temperature", "it's too hot", "make it cooler"], "Lower the temperature")]:
    add("climate.ac.set", {"action": act}, zh_v, [], zh_n_, en_p, en_n)

for act, zh_v, zh_n_, en_p, en_n in [
    ("increase", ["風量調大", "提高風量", "風開大一點", "車裡好悶", "有點悶", "把風量調高"], "提高風量", ["increase the fan speed", "it's stuffy in here", "more air"], "Increase the fan speed"),
    ("decrease", ["風量調小", "降低風量", "風小一點", "把風量調低"], "降低風量", ["decrease the fan speed", "less air"], "Decrease the fan speed"),
    ("minimum", ["風量最小", "風量調到最小"], "風量最小", ["set fan speed to minimum"], "Set fan speed to minimum"),
    ("maximum", ["風量最大", "風量調到最大", "風開到最強"], "風量最大", ["set fan speed to maximum", "max fan"], "Set fan speed to maximum")]:
    add("climate.fan.set", {"action": act}, zh_v, [], zh_n_, en_p, en_n)

for side, zh_v, zh_n_, en_p, en_n in [
    ("left", ["打左方向燈", "開左轉燈", "打開左邊方向燈", "左轉方向燈"], "開啟左方向燈", ["turn on the left turn signal", "left indicator on"], "Turn on the left turn signal"),
    ("right", ["打右方向燈", "開右轉燈", "打開右邊方向燈", "右轉方向燈"], "開啟右方向燈", ["turn on the right turn signal", "right indicator on"], "Turn on the right turn signal"),
    ("off", ["關閉方向燈", "關掉轉向燈", "方向燈關掉"], "關閉方向燈", ["turn off the turn signal", "cancel the indicator"], "Turn off the turn signal")]:
    add("vehicle.turn_signal.set", {"side": side}, zh_v, [], zh_n_, en_p, en_n)

NAV = {"gate": (["校門", "大門", "校門口"], "main gate"), "engineering_hall": (["工程館", "工程學院"], "engineering hall"),
       "gym": (["體育館"], "gym"), "activity_center": (["活動中心", "學生活動中心"], "activity center"),
       "design": (["設計學院", "設計館"], "design building"), "humanities": (["人文學院", "人文館"], "humanities building"),
       "management": (["管理學院", "管理館"], "management building"), "yuntai_hall": (["雲泰館"], "Yuntai hall"),
       "parking": (["停車場"], "parking lot")}
for dest, (zh_places, en_place) in NAV.items():
    add("navigation.start", {"destination": dest}, [f"導航到{p}" for p in zh_places] + [f"帶我去{p}" for p in zh_places] + [f"去{zh_places[0]}"],
        [], f"導航到{zh_places[0]}", [f"navigate to the {en_place}", f"take me to the {en_place}", f"directions to the {en_place}"],
        f"Navigate to the {en_place}")

add("vehicle.battery.read", {}, ["剩餘電量多少", "查詢電量", "電池還有多少電", "還剩多少電"], [], "查詢電量",
    ["battery level", "how much battery is left", "check the battery"], "Check the battery level")
add("voiceprint.register", {}, ["註冊聲紋", "新增我的聲音", "登錄我的聲紋"], [], "註冊聲紋", ["register my voiceprint", "add my voice profile"], "Register my voiceprint")
add("voiceprint.delete", {}, ["刪除聲紋", "移除我的聲音", "把我的聲紋刪掉"], [], "刪除聲紋", ["delete my voiceprint", "remove my voice profile"], "Delete my voiceprint")
add("system.hidden_mode.activate", {}, ["啟動隱藏模式", "開啟彩蛋", "打開隱藏模式"], [], "啟動隱藏模式", ["activate hidden mode", "enable the easter egg"], "Activate hidden mode")


def zh_phrase(verbs, nouns, noisy: bool) -> str:
    v = rng.choice(verbs)
    if not nouns:
        return near_sound(v, 0.5) if noisy else v
    n = rng.choice(nouns)
    if noisy:
        n = near_sound(n)
    form = rng.random()
    if form < 0.55:
        return f"{v}{n}"
    if form < 0.85:
        return f"把{n}{v}"
    return f"{n}{v}"


def make_control(spec, lang: str, noisy: bool):
    skill, args, zh_v, zh_nouns, zh_n, en_p, en_n = spec
    if lang == "zh":
        query = skill in {"vehicle.battery.read"}
        pre = "" if query else rng.choice(ZH_PRE)
        suf = "" if query else (rng.choice(["嗎", "嗎？", "好嗎？"]) if pre == "可以幫我" else rng.choice(ZH_SUF))
        body = zh_phrase(zh_v, zh_nouns, noisy)
        if suf == "一下" and "一" in body:
            suf = ""
        q = pre + body + suf
        if rng.random() < 0.25:
            q = to_simplified(q)
        n = zh_n
    else:
        p = rng.choice(en_p)
        if noisy:
            p = en_noise(p)
        pre = rng.choice(EN_PRE)
        q = pre + (p if pre else p[0].upper() + p[1:]) + rng.choice(EN_SUF) + ("?" if pre.startswith(("Can", "Could", "Would")) else "")
        n = en_n
    return q, {"k": "control", "n": n, "t": [{"i": TOOL_ID[skill], "a": args, "e": q}]}


def make_compound(lang: str):
    shared = [s for s in CONTROL if s[3] and s[0] in {"vehicle.window.all.set", "vehicle.sunroof.set", "vehicle.light.low_beam.set",
                                                       "vehicle.light.high_beam.set", "vehicle.window.left.set", "vehicle.window.right.set"}]
    on = rng.random() < 0.5
    pool = [s for s in shared if list(s[1].values())[0] in ((True, "open") if on else (False, "close"))]
    a, b = rng.sample(pool, 2)
    if a[0] == b[0] or ({a[0], b[0]} & {"vehicle.window.all.set"} and {a[0], b[0]} & {"vehicle.window.left.set", "vehicle.window.right.set"}):
        return None
    if lang == "zh":
        na, nb = rng.choice(a[3]), rng.choice(b[3])
        if rng.random() < 0.5:
            q = rng.choice(["", "請", "幫我"]) + f"把{na}{rng.choice(['跟', '和'])}{nb}都{rng.choice(['打開', '開起來'] if on else ['關起來', '關掉', '關閉'])}"
        else:
            q = rng.choice(["", "請", "幫我"]) + f"{rng.choice(['打開', '開啟'] if on else ['關閉', '關掉'])}{na}{rng.choice(['和', '跟', '以及'])}{nb}"
        n = f"{a[4]}和{b[4][2:]}"
    else:
        q = f"{'Open' if on else 'Close'} the {a[5][0].split('the ')[-1]} and the {b[5][0].split('the ')[-1]}"
        n = f"{a[6]} and {b[6][0].lower()}{b[6][1:]}"
    return q, {"k": "control", "n": n, "t": [{"i": TOOL_ID[s[0]], "a": s[1], "e": q} for s in (a, b)]}


# ---------------------------------------------------------------- repair spec
REPAIR_SYN = {
    "cooling_fan": (["冷卻風扇", "散熱風扇", "水箱風扇", "風扇"], ["不轉", "不會轉", "沒作用", "故障", "壞了", "一直轉不停"], ["cooling fan", "radiator fan"]),
    "power_control_pump": (["動力控制系統電動水泵", "動力控制水泵", "動力系統水幫浦"], ["沒作用", "不運轉", "故障", "不會動"], ["power control pump", "powertrain coolant pump"]),
    "battery_pump": (["鋰離子電池組電動水泵", "電池水泵", "電池冷卻水泵", "電池組水幫浦"], ["沒作用", "不運轉", "故障", "沒反應"], ["battery pump", "battery coolant pump"]),
    "obc_overheat": (["OBC", "車載充電器", "車載充電機", "充電器"], ["溫度過高", "過熱", "很燙", "溫度太高"], ["OBC", "onboard charger"]),
    "dc_converter_overheat": (["DC轉換器", "DCDC", "直流轉換器"], ["溫度過高", "過熱", "溫度太高"], ["DC converter", "DC-DC converter"]),
    "mcu_overheat": (["MCU", "馬達控制器"], ["溫度過高", "過熱", "溫度太高"], ["MCU", "motor controller"]),
    "drive_motor_overheat": (["驅動馬達", "馬達"], ["溫度過高", "過熱", "很燙"], ["drive motor", "motor"]),
    "battery_overheat": (["電池組", "電池", "鋰電池"], ["溫度過高", "過熱", "溫度太高"], ["battery pack", "battery"]),
    "brake_control": (["煞車", "剎車", "煞車控制"], ["故障", "失效", "沒反應", "異常", "踩了沒作用"], ["brakes", "brake control"]),
    "gear_selection": (["檔位", "D檔", "R檔", "倒車檔", "排檔"], ["進不去", "打不進去", "異常", "失敗", "入檔失敗"], ["gear", "drive gear", "reverse gear"]),
    "overcurrent": (["電流", "系統電流"], ["過大", "過高", "異常", "太大"], ["current", "system current"]),
    "drive_motor": (["驅動馬達", "車子", "動力"], ["故障", "沒有動力", "踩油門不會走", "異常"], ["drive motor", "car"]),
}
EN_FAULT = {"cooling_fan": ["is not working", "stopped spinning"], "power_control_pump": ["is not working", "failed"],
            "battery_pump": ["is not working", "failed"], "obc_overheat": ["is overheating", "temperature is too high"],
            "dc_converter_overheat": ["is overheating", "temperature is too high"], "mcu_overheat": ["is overheating", "temperature is too high"],
            "drive_motor_overheat": ["is overheating", "temperature is too high"], "battery_overheat": ["is overheating", "temperature is too high"],
            "brake_control": ["are not responding", "failed"], "gear_selection": ["won't engage", "cannot be selected"],
            "overcurrent": ["is too high", "fault detected"], "drive_motor": ["has no power", "failed"]}
REPAIR_ASK_ZH = ["", "", "怎麼查", "要怎麼檢查", "怎麼辦", "要檢查哪裡", "怎麼修", "查修步驟", "，該怎麼處理"]
REPAIR_PRE_ZH = ["", "", "儀表顯示", "出現", "我的車", "請問"]
REPAIR_ASK_EN = ["", ", how do I check it?", ", what should I do?", ". How to troubleshoot?"]
UNKNOWN_FAULT = (["空調壓縮機", "音響", "後視鏡", "座椅", "儀表板", "充電口蓋", "喇叭", "倒車雷達"], ["故障", "壞了", "沒反應", "異常"])


def make_repair(fid: str, lang: str, noisy: bool):
    if lang == "zh":
        parts, states, _ = REPAIR_SYN[fid]
        part = rng.choice(parts)
        if noisy:
            part = near_sound(part, 0.5)
        q = rng.choice(REPAIR_PRE_ZH) + part + rng.choice(states) + rng.choice(REPAIR_ASK_ZH)
        if rng.random() < 0.2:
            q = to_simplified(q)
    else:
        q = "The " + rng.choice(REPAIR_SYN[fid][2]) + " " + rng.choice(EN_FAULT[fid]) + rng.choice(REPAIR_ASK_EN)
    return q, {"k": "repair", "f": fid, "n": clf.FAULT_ID_TO_NAME[fid], "e": q, "t": []}


def make_unknown_repair():
    q = rng.choice(UNKNOWN_FAULT[0]) + rng.choice(UNKNOWN_FAULT[1]) + rng.choice(REPAIR_ASK_ZH[2:])
    return q, {"k": "repair", "f": "", "n": q, "e": q, "t": []}


# ---------------------------------------------------------------- other spec
CHAT_ZH = ["今天幾號", "現在幾點", "你叫什麼名字", "你是誰", "講個故事", "說個冷笑話", "推薦一首歌", "什麼是電動車",
           "電動車怎麼保養比較好", "附近有什麼好吃的", "明天會下雨嗎", "一加一等於多少", "台北到台中多遠", "你喜歡什麼顏色",
           "早安", "晚安", "你好", "辛苦了", "幫我想個生日禮物", "解釋一下什麼是人工智慧", "我今天好累", "雲林有什麼景點",
           "唱首歌給我聽", "最近有什麼新聞", "怎麼省電開車", "電池可以用幾年", "充電一次可以跑多遠"]
CHAT_EN = ["What time is it?", "Who are you?", "Tell me a story", "Recommend a song", "What is an electric vehicle?",
           "Good morning", "Thank you", "How far is Taipei from Taichung?", "What's the weather tomorrow?",
           "Explain machine learning simply", "I'm tired today", "How long does a battery last?", "What can you do?"]
NEG_ZH = ["不要", "別", "不用", "先不要", "不需要", "暫時不要"]
PAST_ZH = ["我昨天{v}了", "我剛剛已經{v}了", "上次{v}之後就壞了", "他昨天{v}了", "我早上{v}過了"]
REPORT_ZH = ["他說要{v}", "我朋友說要{v}", "老師叫我{v}", "她問我要不要{v}", "新聞說可以{v}"]
HYPO_ZH = ["如果{v}會怎樣", "{v}會不會比較耗電", "為什麼要{v}", "{v}有什麼用", "要是{v}會不會比較吵"]
SUPPORT_ZH = ["這台車可以{v}嗎？", "系統支不支援{v}", "你有辦法{v}嗎，我只是問問", "這個系統支援{v}嗎"]
NEG_EN = ["Don't {v}", "Please don't {v}", "No need to {v}", "Do not {v}"]
PAST_EN = ["I {vp} yesterday", "I already {vp}", "My friend {vp} last week", "Someone {vp} this morning"]
REPORT_EN = ["He said to {v}", "My friend told me to {v}", "She asked whether to {v}"]
HYPO_EN = ["What happens if I {v}?", "Why would I {v}?", "Is it bad to {v} while driving?"]
SUPPORT_EN = ["Does this car support the ability to {v}?", "Is it possible to {v} in this car? Just asking",
              "Does the system support commands to {v}?"]
EN_PAST = {"turn on": "turned on", "turn off": "turned off", "open": "opened", "close": "closed", "switch on": "switched on",
           "switch off": "switched off", "roll down": "rolled down", "roll up": "rolled up", "shut": "shut", "start": "started"}


def make_other(lang: str):
    r = rng.random()
    if r < 0.30:
        q = rng.choice(CHAT_ZH if lang == "zh" else CHAT_EN)
    else:
        spec = rng.choice([s for s in CONTROL if s[3] and s[0] not in {"vehicle.light.flash.set"}])  # verb + noun specs
        if lang == "zh":
            v = rng.choice(spec[2]) + rng.choice(spec[3])
            tmpl = rng.choice([[f"{n}{{v}}" for n in NEG_ZH], PAST_ZH, REPORT_ZH, HYPO_ZH, SUPPORT_ZH][int((r - 0.30) / 0.14) % 5])
            q = tmpl.format(v=v) if "{v}" in tmpl else tmpl
        else:
            p = rng.choice(spec[5])
            verb = next((k for k in sorted(EN_PAST, key=len, reverse=True) if p.startswith(k)), None)
            if verb is None:
                return None
            group = int((r - 0.30) / 0.14) % 5
            tmpl = rng.choice([NEG_EN, PAST_EN, REPORT_EN, HYPO_EN, SUPPORT_EN][group])
            q = tmpl.format(v=p, vp=EN_PAST[verb] + p[len(verb):])
    return q, {"k": "other", "n": q, "r": "", "t": []}


# ---------------------------------------------------------------- assemble
def main(n_total: int = 6000):
    held = HELD
    data, seen = [], set()

    def push(item, lang, tag):
        if not item:
            return
        q, y = item
        q = q.strip()
        if q in held or q in seen:
            return
        seen.add(q)
        data.append({"l": lang, "q": q, "y": y, "tag": tag})

    quotas = {"control": 0.50, "compound": 0.04, "repair": 0.20, "unknown_repair": 0.03, "other": 0.23}
    for tag, frac in quotas.items():
        target = int(n_total * frac)
        tries = 0
        start = len(data)
        while len(data) - start < target and tries < target * 20:
            tries += 1
            lang = "zh" if rng.random() < 0.72 else "en"
            noisy = rng.random() < 0.45
            if tag == "control":
                push(make_control(rng.choice(CONTROL), lang, noisy), lang, tag + ("_noisy" if noisy else ""))
            elif tag == "compound":
                push(make_compound(lang), lang, tag)
            elif tag == "repair":
                push(make_repair(rng.choice(list(REPAIR_SYN)), lang, noisy), lang, tag + ("_noisy" if noisy else ""))
            elif tag == "unknown_repair":
                push(make_unknown_repair(), "zh", tag)
            else:
                push(make_other(lang), lang, tag)
    rng.shuffle(data)
    out = Path("/content/train.jsonl")
    with out.open("w", encoding="utf-8") as f:
        for d in data:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    from collections import Counter
    print(len(data), Counter(d["tag"] for d in data), Counter(d["l"] for d in data))


main(6000)
