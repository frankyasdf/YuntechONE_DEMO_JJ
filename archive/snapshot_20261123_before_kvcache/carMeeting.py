from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.service import Service
import cv2
import time
import numpy as np
from screeninfo import get_monitors

meetingName = "yuntechtest912"
userName = "YunTech ONE"

googleAccount = "yuntechonescreen@gmail.com"
googlePassword = "@ES912soc123"

chrome_options = Options()
chrome_options.add_argument('--headless')
# chrome_options.add_argument("--use-fake-ui-for-media-stream")
chrome_options.add_argument("--start-fullscreen")
chrome_options.add_argument("--disable-gpu")
prefs = {
    "profile.default_content_setting_values.media_stream_mic": 1,
    "profile.default_content_setting_values.media_stream_camera": 2,
}
chrome_options.add_experimental_option("prefs", prefs)

service = Service("/usr/bin/chromedriver")
driver = webdriver.Chrome(service=service, options=chrome_options)
driver.get("https://meet.jit.si/"+meetingName)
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
    if button.get_attribute("aria-label") in ("取消靜音", "停用網路攝影機"):
        button.click()
driver.find_element(By.CLASS_NAME, "primary").click()
print("submit")
time.sleep(4)
print(safetyClick("id", "modal-dialog-ok-button"))
time.sleep(3)
googleLogin = driver.find_elements(By.CLASS_NAME, "firebaseui-id-idp-button")
if googleLogin:
    main_window = driver.current_window_handle
    googleLogin[0].click()
    print("press Google")
    time.sleep(5)
    print("logging...")
    for handle in driver.window_handles:
        if handle != main_window:
            driver.switch_to.window(handle)
            break
    emailInput = driver.find_element(By.ID, "identifierId")
    emailInput.send_keys(googleAccount)
    emailInput.send_keys(Keys.ENTER)
    print("submit username")
    time.sleep(5)
    passwordInput = driver.find_element(By.NAME, "Passwd")
    passwordInput.send_keys(googlePassword)
    passwordInput.send_keys(Keys.ENTER)
    print("submit password")
    time.sleep(5)
    driver.switch_to.window(main_window)
    safetyClick("class", "chrome-extension-banner__close-container")

monitor = get_monitors()[0]
driver.set_window_size(monitor.width+16, monitor.height+147)
#driver.set_window_size(1936, 687)
#driver.maximize_window()
print("start!")
try:
    cv2.namedWindow('Online meeting', flags=cv2.WINDOW_GUI_NORMAL)
    cv2.setWindowProperty("Online meeting", cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
    while True:
        screenshot = driver.get_screenshot_as_png()
        
        nparr = np.frombuffer(screenshot, np.uint8)
        img_np = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        
        cv2.imshow("Online meeting", img_np)

        if cv2.waitKey(1) & 0xFF == ord('q'):
            break
finally:
    driver.quit()
    cv2.destroyAllWindows()
