from playsound import playsound
import os

class Sound_Player:
    def __init__(self, sound_path="./UI2/sound/"):
        self.sound_path = sound_path
        self.sounds = {}      # 中文 / 預設音檔
        self.sounds_en = {}   # 英文音檔，檔名規則：xxx(en).mp3
        self.default_language = "zh"
        self.load_sounds()

    def set_default_language(self, language="zh"):
        """
        設定預設播放語言。
        language="en" 時會優先播放英文音檔；找不到英文音檔時自動退回中文音檔。
        """
        self.default_language = "en" if str(language).lower().startswith("en") else "zh"

    def load_sounds(self):
        """
        加載音效檔案路徑
        """
        sound_files = {
            "9999": "detected.mp3",
            "8888": "recognize_fail.mp3",
            "7777": "say_again.mp3",
            "6666": "egg.mp3",
            "2222": "Voiceprint_registration_over.mp3",
            "2220": "register_start.mp3",
            "2221": "register_bad.mp3",
            "2223": "register_restart.mp3",
            "2224": "register_ask.mp3",
            "2225": "register_Delete.mp3",
            "2226": "register_no-person.mp3",
            "2227": "register_cant-detect.mp3",
            "2228": "register_cant-detect_over.mp3",
            "2229": "Voiceprint_register_over_number_4.mp3",
            "2230": "Voiceprint_register_over_number_5.mp3",
            "2231": "Voiceprint_register_over_number_6.mp3",
            
            "0000": "thank_you.mp3",
            
            "4000": "drive_gate.mp3",
            "4001": "drive_gate_ok.mp3",
            "4002": "drive_listen_fail.mp3",

            "4010": "drive_Engineering_Hall.mp3",
            "4011": "drive_Engineering_Hall_ok.mp3",
            
            "4020": "drive_gym.mp3",
            "4021": "drive_gym_ok.mp3",

            "4030": "drive_Activity Center.mp3",
            "4031": "drive_Activity Center_ok.mp3",

            "4040": "drive_Design.mp3",
            "4041": "drive_Design_ok.mp3",
            
            "4050": "drive_Humanities.mp3",
            "4051": "drive_Humanities_ok.mp3",

            "4060": "drive_Management.mp3",
            "4061": "drive_Management_ok.mp3",
            
            "4070": "drive_Yuntai Hall.mp3",
            "4071": "drive_Yuntai Hall_ok.mp3",

            "5001": "meeting_on.mp3",
            "5002": "meeting_off.mp3",


            "5555": "No_Function.mp3",
            #"0000": "other.mp3",
            #"0100": "engine_off.mp3", 
            #"0101": "engine_on.mp3",
            "0300": "light_flash_off.mp3",
            "0301": "light_flash_on.mp3",
            "0400": "light_far_off.mp3",
            "0401": "light_far_on.mp3",
            "0500": "light_low_off.mp3",
            "0501": "light_low_on.mp3",
            "1200": "window_all_off.mp3",
            "1201": "window_all_on.mp3",
            "0600": "window_top_off.mp3",
            "0601": "window_top_on.mp3",
            "0602": "window_top_down.mp3",
            "0603": "window_top_up.mp3",
            "0700": "window_left_off.mp3",
            "0701": "window_left_on.mp3",
            "0702": "window_left_down.mp3",
            "0703": "window_left_up.mp3",
            "0800": "window_right_off.mp3",
            "0801": "window_right_on.mp3",
            "0802": "window_right_down.mp3",
            "0803": "window_right_up.mp3",
            "0902": "volume_down.mp3",
            "0903": "volume_up.mp3",
            "1002": "ac_down.mp3",
            "1003": "ac_up.mp3",
            "1102": "fan_down.mp3",
            "1103": "fan_up.mp3"
            
        }
        for key, file_name in sound_files.items():
            file_path = os.path.join(self.sound_path, file_name)
            base_name, ext = os.path.splitext(file_name)
            en_file_path = os.path.join(self.sound_path, f"{base_name}(en){ext}")

            if os.path.exists(file_path):
                print(f"載入中文/預設音效檔案: {file_path}")
                self.sounds[key] = file_path
            else:
                print(f"中文/預設音效檔案未找到: {file_path}")

            if os.path.exists(en_file_path):
                print(f"載入英文音效檔案: {en_file_path}")
                self.sounds_en[key] = en_file_path

    def play(self, predict, language=None):
        """
        根據預測值播放聲音。
        language="en" 時會優先播放對應英文音檔；找不到英文音檔時自動退回中文/預設音檔。
        """
        predict = str(predict)  # 統一轉成字串
        language = self.default_language if language is None else language

        if str(language).lower().startswith("en"):
            file_path = self.sounds_en.get(predict) or self.sounds.get(predict)
        else:
            file_path = self.sounds.get(predict)

        if file_path:
            playsound(file_path)
        else:
            print(f"未知的預測值或音檔不存在: {predict}")

if __name__ == "__main__":
    play_sound = Sound_Player(sound_path="./UI2/sound/")
    play_sound.play("12356")# 測試未知預測值
    play_sound.play("0300")
    play_sound.play("9999")
