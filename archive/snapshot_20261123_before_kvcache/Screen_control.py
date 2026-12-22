import subprocess
# 使用 wmctrl -l 獲取當前所有視窗

class screencontrol:
    def __init__(self, linux_mode=True):
        self.linux_mode = linux_mode
    def switch_to_window(self, window_title):
        if self.linux_mode:
            try:
                # 使用 wmctrl -l 獲取當前所有視窗
                result = subprocess.run(["wmctrl", "-l"], capture_output=True, text=True)
                windows = result.stdout.splitlines()

                # 搜尋目標視窗標題
                for window in windows:
                    if window_title in window:
                        # 擷取視窗 ID（位於每行的第一段文字）
                        window_id = window.split()[0]
                        # 切換到該視窗
                        subprocess.run(["wmctrl", "-i", "-a", window_id])
                        print(f"切換到視窗: {window_title}")
                        return
                
                print(f"未找到包含 '{window_title}' 的視窗")
            except Exception as e:
                print(f"發生錯誤: {e}")

if __name__ == "__main__":
    # 設定目標視窗標題
    screencontrol = screencontrol(linux_mode=True)
    screencontrol.switch_to_window("Online meeting")
    screencontrol.switch_to_window("FullScreenWindow")
    screencontrol.switch_to_window("Yuntechtest 912 | Jitsi Meet - Chromium")

