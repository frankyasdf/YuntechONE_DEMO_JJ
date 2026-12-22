import subprocess
import platform

class VolumeControl:
    def __init__(self, linux_mode=True):
        self.linux_mode = linux_mode
        # 預設輸出設備與輸入設備
        self.device_index = "@DEFAULT_SINK@"
        self.source_index = "@DEFAULT_SOURCE@"
        
    def get_running_device_index(self):
        if self.linux_mode:
            # 使用 pactl 獲取所有音頻設備信息
            result = subprocess.run(['pactl', 'list', 'short', 'sinks'], capture_output=True, text=True)
            # 遍歷輸出，查找處於 RUNNING 狀態的設備
            for line in result.stdout.splitlines():
                if 'RUNNING' in line:
                    # 從輸出中提取設備索引，假設索引是行的第一個數字
                    device_index = line.split('\t')[0]
                    return device_index
            return None
        
    def get_volume(self):
        if self.linux_mode:
            # 獲取當前音頻設備的音量
            result = subprocess.run(['pactl', 'get-sink-volume', self.device_index], capture_output=True, text=True)
            volume = result.stdout.split()[1].split('%')[0]
            return int(volume)
        
    def set_volume(self, volume_level):
        if self.linux_mode:
            # 使用預設輸出設備 @DEFAULT_SINK@
            self.device_index = "@DEFAULT_SINK@"
            if self.device_index:
                # 先取消靜音（如果設備處於靜音狀態）
                subprocess.run(['pactl', 'set-sink-mute', self.device_index, '0'])
                # 使用 pactl 設置音量
                subprocess.run(['pactl', 'set-sink-volume', self.device_index, f'{volume_level}%'])
                print(f"音量已設定為 {volume_level}%，設備 {self.device_index}")
            else:
                print("未找到正在運行的音頻設備。")
                
    def mute(self):
        if self.linux_mode:
            # 使用預設輸出設備 @DEFAULT_SINK@
            self.device_index = "@DEFAULT_SINK@"
            if self.device_index:
                subprocess.run(['pactl', 'set-sink-mute', self.device_index, '1'])
                print(f"設備 {self.device_index} 已靜音")
                
    def set_capture_volume(self, volume_level):
        if self.linux_mode:
            # 使用預設錄音設備 @DEFAULT_SOURCE@
            self.source_index = "@DEFAULT_SOURCE@"
            if self.source_index:
                # 先取消靜音（如果設備處於靜音狀態）
                subprocess.run(['pactl', 'set-source-mute', self.source_index, '0'])
                # 使用 pactl 設置錄音音量
                subprocess.run(['pactl', 'set-source-volume', self.source_index, f'{volume_level}%'])
                print(f"錄音音量已設定為 {volume_level}%，設備 {self.source_index}")
            else:
                print("未找到正在運行的錄音設備。")

if __name__ == "__main__":
    linux_mode = True if platform.system() == "Linux" else False
    volume_control = VolumeControl(linux_mode=linux_mode)
    
    # 設定播放音量為 20%
    volume_control.set_volume(20)
    
    # 設定錄音音量為 100%
    volume_control.set_capture_volume(100)

