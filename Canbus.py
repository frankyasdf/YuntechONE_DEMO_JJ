import time
import can
import threading
from Screen_control import screencontrol
from playsound import playsound
import os


class CANbus_Control:
    """HMI CAN sender using the same frame format as voice control.

    All AGX control frames use standard identifiers and fill unused bytes with
    0x88, matching ``can_skill_executor_all_v2.py``.
    """

    FILL_BYTE = 0x88

    def __init__(self, canbus_mode=True):
        self.canbus_mode = canbus_mode
        self.channel = 'can0'
        self.socketcan = 'socketcan'
        self.bus = None
        self.screencontrol = screencontrol(linux_mode=canbus_mode)
        self.dashboard = True
        self.ims_stats_path = "./IMS_YOLOV5AGX/build/output/meeting.bin"
        self.miniled_status = None
        if self.canbus_mode:
            self.bus = can.interface.Bus(channel=self.channel, interface=self.socketcan)

    @staticmethod
    def _send_with_log(bus, msg):
        """Print the exact frame before sending it on the HMI CAN bus."""
        payload = bytes(msg.data).hex().upper()
        frame_type = "extended" if msg.is_extended_id else "standard"
        print(
            f"[HMI/CAN TX] CAN frame: {msg.arbitration_id:X}#{payload} "
            f"({frame_type})",
            flush=True,
        )
        return bus.send(msg)
        
    def write_bool_to_bin(self, file_path, value: bool):
        with open(file_path, "wb") as f:
            f.write(b"\x01" if value else b"\x00")

    def read_bin_to_bool(self, file_path):
        with open(file_path, "rb") as f:
            first_byte = f.read(1)  # 只讀取第一個字節
        # 檢查第一個字節是否為 b"\x10"
        return first_byte == b"\x01"

    def canbus_window_top(self, window_top):
        if self.canbus_mode and self.bus is not None:
            level = max(0, min(5, int(window_top) - 1))
            msg = can.Message(
                arbitration_id=0x341,
                data=[level] + [self.FILL_BYTE] * 7,
                is_extended_id=False,
            )
            try:
                self._send_with_log(self.bus, msg)
            except can.CanError as e:
                print(f"Error sending message: {e}")
            time.sleep(0.1)
        else:
            pass

    def send_can_frame(self, can_id: int, data: list):
        if self.bus:
            try:
                # 確保 data 列表長度不超過 8，且元素為 int (CAN 數據長度最大為 8 bytes)
                if len(data) > 8:
                    data = data[:8]
                data = [int(x) for x in data] # 確保數據是整數類型

                msg = can.Message(arbitration_id=can_id,
                                  data=data,
                                  is_extended_id=False) # 通常 CAN ID 0x121 是標準 ID
                self._send_with_log(self.bus, msg)
                print(f"CAN 訊息已發送: ID={hex(can_id)}, Data={data}")
                return True
            except Exception as e:
                print(f"發送 CAN 訊息失敗: {e}")
                return False
        else:
            print("CANbus 未初始化或不可用，無法發送訊息。")
            return False
            
            
                   
    def canbus_window_all(self, window_all):
        if self.canbus_mode and self.bus is not None:
            if window_all==0:#全關
                value = 0x01
            else:#全開
                value = 0x00
            msg = can.Message(
                arbitration_id=0x342,
                data=[value] + [self.FILL_BYTE] * 7,
                is_extended_id=False,
            )
            try:
                self._send_with_log(self.bus, msg)
            except can.CanError as e:
                print(f"Error sending message: {e}")
            time.sleep(0.1)
        else:
            pass
        
    def canbus_window_left(self, window_left):
        if self.canbus_mode and self.bus is not None:
            if window_left==0:#left_down
                value = 0x01
            else:#left_up
                value = 0x00
            msg = can.Message(
                arbitration_id=0x342,
                data=[self.FILL_BYTE, value] + [self.FILL_BYTE] * 6,
                is_extended_id=False,
            )
            try:
                self._send_with_log(self.bus, msg)
            except can.CanError as e:
                print(f"Error sending message: {e}")
            time.sleep(0.1)
        else:
            pass
        
    def canbus_window_right(self, window_right):
        if self.canbus_mode and self.bus is not None:
            if window_right==0:#right_down
                value = 0x01
            else:#right_up
                value = 0x00
            msg = can.Message(
                arbitration_id=0x342,
                data=[self.FILL_BYTE, self.FILL_BYTE, value]
                     + [self.FILL_BYTE] * 5,
                is_extended_id=False,
            )
            try:
                self._send_with_log(self.bus, msg)
            except can.CanError as e:
                print(f"Error sending message: {e}")
            time.sleep(0.1)
        else:
            pass
        
    def canbus_low_light(self, low_light):
        if self.canbus_mode and self.bus is not None:
            value = 0x01 if low_light else 0x00
            msg = can.Message(
                arbitration_id=0x302,
                data=[value] + [self.FILL_BYTE] * 7,
                is_extended_id=False,
            )
            try:
                self._send_with_log(self.bus, msg)
            except can.CanError as e:
                print(f"Error sending message: {e}")
            time.sleep(0.1)
        else:
            pass
        
    def canbus_flash_light(self, flash_light):
        if self.canbus_mode and self.bus is not None:
            value = 0x02 if flash_light else 0x00
            msg = can.Message(
                arbitration_id=0x302,
                data=[value] + [self.FILL_BYTE] * 7,
                is_extended_id=False,
            )
            try:
                self._send_with_log(self.bus, msg)
            except can.CanError as e:
                print(f"Error sending message: {e}")
            time.sleep(0.1)
        else:
            pass
        
    def canbus_far_light(self, far_light):
        if self.canbus_mode and self.bus is not None:
            value = 0x03 if far_light else 0x00
            msg = can.Message(
                arbitration_id=0x302,
                data=[value] + [self.FILL_BYTE] * 7,
                is_extended_id=False,
            )
            try:
                self._send_with_log(self.bus, msg)
            except can.CanError as e:
                print(f"Error sending message: {e}")
            time.sleep(0.1)
        else:
            pass

    def canbus_driving_light(self, enabled):
        """行車／直行燈：與方向燈共用 0x303，開啟值為 0x02。"""
        if not self.canbus_mode or self.bus is None:
            return False
        value = 0x02 if bool(enabled) else 0x01
        msg = can.Message(
            arbitration_id=0x303,
            data=[value] + [self.FILL_BYTE] * 7,
            is_extended_id=False,
        )
        try:
            self._send_with_log(self.bus, msg)
            time.sleep(0.1)
            return True
        except can.CanError as exc:
            print(f"行車燈 CAN 發送失敗：{exc}", flush=True)
            return False

    def canbus_brake_light(self, enabled):
        """煞車燈：與方向燈共用 0x303，開啟值為 0x06。"""
        if not self.canbus_mode or self.bus is None:
            return False
        value = 0x06 if bool(enabled) else 0x01
        msg = can.Message(
            arbitration_id=0x303,
            data=[value] + [self.FILL_BYTE] * 7,
            is_extended_id=False,
        )
        try:
            self._send_with_log(self.bus, msg)
            time.sleep(0.1)
            return True
        except can.CanError as exc:
            print(f"煞車燈 CAN 發送失敗：{exc}", flush=True)
            return False

    def canbus_turn_signal(self, side):
        """啟動指定側方向燈；使用 Standard CAN frame。"""
        normalized = str(side or "").strip().lower()
        values = {"left": 0x05, "right": 0x04, "off": 0x01}
        if normalized not in values:
            raise ValueError(f"不支援的方向燈側別：{side!r}")
        if not self.canbus_mode or self.bus is None:
            return False

        msg = can.Message(
            arbitration_id=0x303,
            data=[values[normalized], 0x88, 0x88, 0x88,
                  0x88, 0x88, 0x88, 0x88],
            is_extended_id=False,
        )
        try:
            self._send_with_log(self.bus, msg)
            print(
                "成功發送方向燈 CAN："
                f"303#{values[normalized]:02X}88888888888888",
                flush=True,
            )
            time.sleep(0.1)
            return True
        except can.CanError as exc:
            print(f"方向燈 CAN 發送失敗：{exc}", flush=True)
            return False
# ============================================================================== 

    def canbus_Gate(self,Gate):
        if self.canbus_mode and self.bus is not None:
            msg = can.Message(
                arbitration_id=0x201,
                data=[0x00] + [self.FILL_BYTE] * 7,
                is_extended_id=False,
            )
            try:
                self._send_with_log(self.bus, msg)
                print("成功發送 CAN 訊號：導航至大門口 (ID=0x201 00")
            except can.CanError as e:
                print(f"發送訊息時發生錯誤: {e}")
            time.sleep(0.1)
        else:
            pass  

    def canbus_Engineering_Hall(self,Engineering_Hall):
        if self.canbus_mode and self.bus is not None:
            msg = can.Message(
                arbitration_id=0x201,
                data=[0x01] + [self.FILL_BYTE] * 7,
                is_extended_id=False,
            )
            try:
                self._send_with_log(self.bus, msg)
                print("成功發送 CAN 訊號：導航至工程三館 (ID=0x201 01)")
            except can.CanError as e:
                print(f"發送訊息時發生錯誤: {e}")
            time.sleep(0.1)
        else:
            pass
        
    def canbus_Management(self,Management):
        if self.canbus_mode and self.bus is not None:
            msg = can.Message(
                arbitration_id=0x201,
                data=[0x02] + [self.FILL_BYTE] * 7,
                is_extended_id=False,
            )
            try:
                self._send_with_log(self.bus, msg)
                print("成功發送 CAN 訊號：導航至管理學院 (ID=0x201 02)")
            except can.CanError as e:
                print(f"發送訊息時發生錯誤: {e}")
            time.sleep(0.1)
        else:
            pass    
    
    def canbus_Design(self,Design):
        if self.canbus_mode and self.bus is not None:
            msg = can.Message(
                arbitration_id=0x201,
                data=[0x03] + [self.FILL_BYTE] * 7,
                is_extended_id=False,
            )
            try:
                self._send_with_log(self.bus, msg)
                print("成功發送 CAN 訊號：導航至設計學院(ID=0x201 03)")
            except can.CanError as e:
                print(f"發送訊息時發生錯誤: {e}")
            time.sleep(0.1)
        else:
            pass   

    def canbus_Humanities(self,Humanities):
        if self.canbus_mode and self.bus is not None:
            msg = can.Message(
                arbitration_id=0x201,
                data=[0x04] + [self.FILL_BYTE] * 7,
                is_extended_id=False,
            )
            try:
                self._send_with_log(self.bus, msg)
                print("成功發送 CAN 訊號：導航至人文學院(ID=0x201 04)")
            except can.CanError as e:
                print(f"發送訊息時發生錯誤: {e}")
            time.sleep(0.1)
        else:
            pass  

    def canbus_Yuntai_Hall(self,Yuntai_Hall):
        if self.canbus_mode and self.bus is not None:
            msg = can.Message(
                arbitration_id=0x201,
                data=[0x05] + [self.FILL_BYTE] * 7,
                is_extended_id=False,
            )
            try:
                self._send_with_log(self.bus, msg)
                print("成功發送 CAN 訊號：導航至雲泰聽(ID=0x201 05)")
            except can.CanError as e:
                print(f"發送訊息時發生錯誤: {e}")
            time.sleep(0.1)
        else:
            pass  

    def canbus_gym(self,gym):
        if self.canbus_mode and self.bus is not None:
            msg = can.Message(
                arbitration_id=0x201,
                data=[0x06] + [self.FILL_BYTE] * 7,
                is_extended_id=False,
            )
            try:
                self._send_with_log(self.bus, msg)
                print("成功發送 CAN 訊號：導航至體育館(ID=0x201 06)")
            except can.CanError as e:
                print(f"發送訊息時發生錯誤: {e}")
            time.sleep(0.1)
        else:
            pass  
    
    def canbus_Activity_Center(self,Activity_Center):
        if self.canbus_mode and self.bus is not None:
            msg = can.Message(
                arbitration_id=0x201,
                data=[0x07] + [self.FILL_BYTE] * 7,
                is_extended_id=False,
            )
            try:
                self._send_with_log(self.bus, msg)
                print("成功發送 CAN 訊號：導航至活動中心(ID=0x201 07)")
            except can.CanError as e:
                print(f"發送訊息時發生錯誤: {e}")
            time.sleep(0.1)
        else:
            pass  

# ============================================================================== 

    def monitor_can_bus(self):
        if self.canbus_mode and self.bus is not None:
            try:
                print("開始檢測CANBUS...")
                while True:
                    msg = self.bus.recv(timeout=1)
                    self.dashboard = self.read_bin_to_bool(self.ims_stats_path)
                    if msg is None:
                        continue 
                    elif msg.arbitration_id == 0x121 and msg.data[0] == 0x01 :#and self.dashboard:
                        print("SWITCH TO ONLINE MEETING")
                        self.write_bool_to_bin(self.ims_stats_path, True)
                        self.screencontrol.switch_to_window("Yuntechtest 912 | Jitsi Meet - Chromium")
                        #self.dashboard = False
                    elif msg.arbitration_id == 0x121 and msg.data[0] == 0x00 :#and not self.dashboard:
                        print("SWITCH TO FULL SCREEN WINDOW")
                        self.write_bool_to_bin(self.ims_stats_path, False)
                        self.screencontrol.switch_to_window("FullScreenWindow")
                        #self.dashboard = True
                    elif msg.arbitration_id == 0x200 and msg.data[0] == 0x00 and self.miniled_status != "A" :
                        print("miniled_大門口")
                        self.miniled_status = "A"
                        playsound("./UI2/miniLED_sound/yuntech.mp3")
                    elif msg.arbitration_id == 0x200 and msg.data[0] == 0x01 and self.miniled_status != "B"  :
                        print("miniled_工程學院")
                        self.miniled_status = "B"
                        playsound("./UI2/miniLED_sound/engineer.mp3")
                    elif msg.arbitration_id == 0x200 and msg.data[0] == 0x02 and self.miniled_status != "C"  :
                        print("miniled_管理學院")
                        self.miniled_status = "C"
                        playsound("./UI2/miniLED_sound/manage.mp3")
                    elif msg.arbitration_id == 0x200 and msg.data[0] == 0x03 and self.miniled_status != "D"  :
                        print("miniled_設計學院")
                        self.miniled_status = "D"
                        playsound("./UI2/miniLED_sound/design.mp3")
                    elif msg.arbitration_id == 0x200 and msg.data[0] == 0x04 and self.miniled_status != "E"  :
                        print("miniled_人文學院")
                        self.miniled_status = "E"
                        playsound("./UI2/miniLED_sound/humanities.mp3")
                    elif msg.arbitration_id == 0x200 and msg.data[0] == 0x05 and self.miniled_status != "F"  :
                        print("miniled_產學大樓")
                        self.miniled_status = "F"
                        playsound("./UI2/miniLED_sound/studyWork.mp3")
                    elif msg.arbitration_id == 0x200 and msg.data[0] == 0x06 and self.miniled_status != "G"  :
                        print("miniled_體育館")
                        self.miniled_status = "G"
                        playsound("./UI2/miniLED_sound/stadium.mp3")
                    elif msg.arbitration_id == 0x200 and msg.data[0] == 0x07 and self.miniled_status != "H"  :
                        print("miniled_活動中心")
                        self.miniled_status = "H"
                        playsound("./UI2/miniLED_sound/activityCenter.mp3")
            except Exception as e:
                print(f"CANBUS 檢測錯誤：{e}")
            
    def __del__(self):
        if self.canbus_mode and self.bus is not None:
            self.bus.shutdown()
        else:
            pass
               
if __name__ == '__main__':
    canbus = CANbus_Control(canbus_mode=True)
    canthread = threading.Thread(target=canbus.monitor_can_bus, daemon=True)
    canthread.start()
    try:
        while True:
            for i in range(1, 6):
                canbus.canbus_window_top(i)
                time.sleep(2)
            for i in range(1, 6):
                canbus.canbus_window_left(i)
                time.sleep(2)
            for i in range(1, 6):
                canbus.canbus_window_right(i)
                time.sleep(2)
            canbus.canbus_far_light(True)
            time.sleep(2)
            canbus.canbus_far_light(False)
            time.sleep(2)
            canbus.canbus_low_light(True)
            time.sleep(2)
            canbus.canbus_low_light(False)
            time.sleep(2)
            canbus.canbus_flash_light(True)
            time.sleep(2)
            canbus.canbus_flash_light(False)
            time.sleep(2)
            # ===============光達控車================
            canbus.canbus_Gate(True) 
            time.sleep(2)
            canbus.canbus_Engineering_Hall(True)
            time.sleep(2)
            canbus.canbus_Management(True)
            time.sleep(2)
            canbus.canbus_Design(True)
            time.sleep(2)
            canbus.canbus_Humanities(True)
            time.sleep(2)
            canbus.canbus_Yuntai_Hall(True)
            time.sleep(2)
            canbus.canbus_gym(True)
            time.sleep(2)
            canbus.canbus_Activity_Center(True)
            time.sleep(2)
            # ======================================

    except KeyboardInterrupt:
        pass
