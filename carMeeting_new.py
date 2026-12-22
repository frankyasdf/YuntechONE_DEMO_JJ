from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException
import cv2
import time
import numpy as np
"""
sudo apt install chromium-browser
sudo apt-get install chromium-chromedriver
pip install selenium
pip install screeninfo
pip install opencv-python
"""

def read_bin_to_bool(file_path):
    with open(file_path, "rb") as f:
        first_byte = f.read(1)  # 只讀取第一個字節
    # 檢查第一個字節是否為 b"\x10"
    return first_byte == b"\x01"

def write_bool_to_bin(file_path, value: bool):
    with open(file_path, "wb") as f:
        f.write(b"\x01" if value else b"\x00")


meetingName = "yuntechtest912"
userName = "YunTech ONE"

googleAccount = "s97030@ltps.ylc.edu.tw"
googlePassword = "Stu610217"

chrome_options = Options()
# chrome_options.add_argument('--headless')
chrome_options.add_argument("--use-fake-ui-for-media-stream")
chrome_options.add_experimental_option("useAutomationExtension", False)
chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
prefs = {
    "profile.default_content_setting_values.media_stream_mic": 1,
    "profile.default_content_setting_values.media_stream_camera": 1,
}
chrome_options.add_experimental_option("prefs", prefs)

service = Service("/usr/bin/chromedriver")
driver = webdriver.Chrome(service=service, options=chrome_options)
driver.get("https://meet.jit.si/"+meetingName)

delay = 10

def safetyClick(method, itemName):
    item = driver.find_elements(By.ID if method=="id" else By.CLASS_NAME, itemName)
    if item:
        item[0].click()
        return True
    else:
        return False

print("input data ing...")
safetyClick("class", "chrome-extension-banner__close-container")
# driver.find_element(By.CLASS_NAME, "chrome-extension-banner__close-container").click()
driver.find_element(By.ID, "premeeting-name-input").send_keys(userName)
mediaControls = driver.find_elements(By.CLASS_NAME, "toolbox-button")
time.sleep(3)
for button in mediaControls:
    if button.get_attribute("aria-label") in ("Unmute microphone", "Stop camera"):
        button.click()
driver.find_element(By.CLASS_NAME, "primary").click()
print("submit")
# modal-dialog-ok-button
# time.sleep(4)
try:
    hoster = WebDriverWait(driver, delay).until(
      EC.presence_of_element_located((By.ID, "modal-dialog-ok-button"))
    )
    hoster.click()
    print("press i am the host")
except TimeoutException:
    print("i am the host did not show up")
# print(safetyClick("id", "modal-dialog-ok-button"))
time.sleep(3)
googleLogin = []
main_window = driver.current_window_handle
try:
    googleLogin = WebDriverWait(driver, delay).until(
      EC.presence_of_element_located((By.CLASS_NAME, "firebaseui-id-idp-button"))
    )
    googleLogin.click()
    print(googleLogin)
    print("press Google login")
except TimeoutException:
    print("Google login did not show up")
if googleLogin:
    # print("press Google")
    # time.sleep(5)
    # print("logging...")
    time.sleep(2)
    for handle in driver.window_handles:
        if handle != main_window:
            driver.switch_to.window(handle)
            break
    time.sleep(2)
    emailInput = driver.find_element(By.ID, "identifierId")
    emailInput.send_keys(googleAccount)
    emailInput.send_keys(Keys.ENTER)
    print("submit username")
    time.sleep(4)
    passwordInput = driver.find_element(By.NAME, "Passwd")
    passwordInput.send_keys(googlePassword)
    passwordInput.send_keys(Keys.ENTER)
    print("submit password")
    driver.switch_to.window(main_window)
    try:
        mainWindow = WebDriverWait(driver, delay).until(
        EC.presence_of_element_located((By.ID, "dominantSpeaker"))
        )
        print("in main screen")
    except TimeoutException:
        print("main screen did not show up")
    # time.sleep(5)
    # driver.switch_to.window(main_window)
try:
    chromeExt = WebDriverWait(driver, delay).until(
    EC.presence_of_element_located((By.CLASS_NAME, "chrome-extension-banner__close-container"))
    )
    chromeExt.click()
    print("delete chromeExt")
except TimeoutException:
    print("delete chromeExt did not show up")
    # safetyClick("class", "chrome-extension-banner__close-container")

# driver.set_window_size(1936, 687)
driver.fullscreen_window()
print("start!")
lastCameraState = None
bottomToolBar = driver.find_element(By.ID, "new-toolbox")
driver.execute_script(f"arguments[0].className = 'new-toolbox visible';", bottomToolBar)
time.sleep(0.8)
mediaControls = driver.find_elements(By.CLASS_NAME, "toolbox-button")

for button in mediaControls:

    # "Enter tile view" "進入平鋪顯示模式"
    print(button.get_attribute("aria-label"))
    
    if button.get_attribute("aria-label") == "Enter tile view":
        print("click split")
        button.click()
time.sleep(1)        
for button in mediaControls:

    # "Enter tile view" "進入平鋪顯示模式"
    print(button.get_attribute("aria-label"))
    
    if button.get_attribute("aria-label") == "Enter tile view":
        print("click split")
        button.click()
last_tile_view_time = 0  

while True:
    print(f"Checking camera status at {time.time()}") 
    time.sleep(0.5)

    camera_status = read_bin_to_bool("./IMS_YOLOV5AGX/build/output/meeting.bin")
    
    if lastCameraState != camera_status:
        print(f"!!! Camera state changed to: {camera_status}")
        lastCameraState = camera_status

        try:
            bottomToolBar = WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.ID, "new-toolbox"))
            )
            driver.execute_script("arguments[0].className = 'new-toolbox visible';", bottomToolBar)
            time.sleep(0.8)

            mediaControls = WebDriverWait(driver, 10).until(
                EC.presence_of_all_elements_located((By.CLASS_NAME, "toolbox-button"))
            )

            mode = "Start camera" if camera_status else "Stop camera"

            for button in mediaControls:
                if button.get_attribute("aria-label") == mode:
                    try:
                        WebDriverWait(driver, 5).until(EC.element_to_be_clickable(button))
                        button.click()
                    except: 
                        print("直接點擊失敗，改用 JS 點擊")
                        driver.execute_script("arguments[0].click();", button)

                    print("camera open" if camera_status else "camera off")
                    break  # 一個就夠，跳出
            driver.execute_script("arguments[0].className = 'new-toolbox';", bottomToolBar)

        except Exception as e:
            print("切換攝影機時發生錯誤:", e)

    # 每 60 秒點一次 tile view
    if time.time() - last_tile_view_time >= 60:
        try:
            bottomToolBar = driver.find_element(By.ID, "new-toolbox")
            driver.execute_script("arguments[0].className = 'new-toolbox visible';", bottomToolBar)
            time.sleep(0.8)

            mediaControls = driver.find_elements(By.CLASS_NAME, "toolbox-button")
            for button in mediaControls:
                if button.get_attribute("aria-label") == "Enter tile view":
                    print("click split")
                    try:
                        button.click()
                    except:
                        driver.execute_script("arguments[0].click();", button)
                    break

            driver.execute_script("arguments[0].className = 'new-toolbox';", bottomToolBar)
            last_tile_view_time = time.time()
        except Exception as e:
            print("Tile view update error:", e)

