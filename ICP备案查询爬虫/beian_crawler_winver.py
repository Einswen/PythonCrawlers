from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
import time
import random
import json
import os
import pandas as pd
from datetime import datetime, timedelta
import re
import base64
import requests
from hashlib import md5
from PIL import Image
from io import BytesIO
import platform  # 用于检测操作系统

# 目录结构定义
SRC_DIR = "src"
LOG_DIR = os.path.join(SRC_DIR, "logs")
DEBUG_DIR = os.path.join(SRC_DIR, "debug")
ERROR_DIR = os.path.join(SRC_DIR, "error")
CODE_DIR = os.path.join(SRC_DIR, "code")
OUTPUT_DIR = "output"
COOKIES_PATH = os.path.join(SRC_DIR, "beian_cookies.json")
# 代理相关路径
PROXY_PATH = os.path.join(SRC_DIR, "proxy.txt")
# 代理获取URL和认证信息
PROXY_URL = ""
PROXY_AUTH_KEY = ""
PROXY_AUTH_PWD = ""

# 确保目录结构存在
os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(DEBUG_DIR, exist_ok=True)
os.makedirs(ERROR_DIR, exist_ok=True)
os.makedirs(CODE_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)


class Logger:
    """日志记录工具类"""

    def __init__(self, log_dir=LOG_DIR):
        self.log_dir = log_dir
        self.log_filename = os.path.join(log_dir, f"crawler_{datetime.now().strftime('%Y%m%d')}.log")

    def log(self, message, level="INFO"):
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_entry = f"[{timestamp}] [{level}] {message}\n"
        print(log_entry.strip())
        with open(self.log_filename, "a", encoding="utf-8") as f:
            f.write(log_entry)

    def info(self, message):
        self.log(message, "INFO")

    def warning(self, message):
        self.log(message, "WARNING")

    def error(self, message):
        self.log(message, "ERROR")

    def debug(self, message):
        self.log(message, "DEBUG")


class ProxyManager:
    """代理管理类，负责获取、保存、加载和验证代理"""

    def __init__(self, logger, proxy_url=PROXY_URL, proxy_path=PROXY_PATH,
                 auth_key=PROXY_AUTH_KEY, auth_pwd=PROXY_AUTH_PWD):
        self.logger = logger
        self.proxy_url = proxy_url
        self.proxy_path = proxy_path
        self.auth_key = auth_key
        self.auth_pwd = auth_pwd
        self.current_proxy = None

    def get_proxy_from_url(self):
        """从URL获取代理"""
        try:
            self.logger.info(f"从URL获取代理: {self.proxy_url}")
            response = requests.get(self.proxy_url, timeout=10)
            if response.status_code == 200:
                proxy = response.text.strip()
                if proxy and ":" in proxy:
                    self.logger.info(f"成功获取代理: {proxy}")
                    return proxy
                else:
                    self.logger.error(f"获取的代理格式不正确: {proxy}")
            else:
                self.logger.error(f"获取代理失败，状态码: {response.status_code}")
        except Exception as e:
            self.logger.error(f"获取代理时发生错误: {str(e)}")
        return None

    def save_proxy_to_local(self, proxy):
        """将代理保存到本地文件"""
        try:
            os.makedirs(os.path.dirname(self.proxy_path), exist_ok=True)
            with open(self.proxy_path, "w", encoding="utf-8") as f:
                f.write(proxy)
            self.logger.info(f"代理已保存到本地: {self.proxy_path}")
            return True
        except Exception as e:
            self.logger.error(f"保存代理到本地失败: {str(e)}")
            return False

    def load_proxy_from_local(self):
        """从本地文件加载代理"""
        try:
            if os.path.exists(self.proxy_path) and os.path.getsize(self.proxy_path) > 0:
                with open(self.proxy_path, "r", encoding="utf-8") as f:
                    proxy = f.read().strip()
                if proxy and ":" in proxy:
                    self.logger.info(f"从本地加载代理: {proxy}")
                    return proxy
                else:
                    self.logger.warning(f"本地代理格式不正确: {proxy}")
            else:
                self.logger.info("本地代理文件不存在或为空")
        except Exception as e:
            self.logger.error(f"加载本地代理失败: {str(e)}")
        return None

    def verify_proxy(self, proxy):
        """验证代理是否可用"""
        if not proxy or ":" not in proxy:
            self.logger.warning("无效的代理格式，无法验证")
            return False

        try:
            self.logger.info(f"验证代理: {proxy}")
            proxy_url = f"http://{self.auth_key}:{self.auth_pwd}@{proxy}"
            proxies = {
                "http": proxy_url,
                "https": proxy_url
            }

            # 尝试访问一个可靠的网站来验证代理
            response = requests.get("https://www.baidu.com", proxies=proxies, timeout=10)
            if response.status_code == 200:
                self.logger.info(f"代理验证成功: {proxy}")
                return True
            else:
                self.logger.warning(f"代理验证失败，状态码: {response.status_code}")
                return False
        except Exception as e:
            self.logger.warning(f"代理验证失败: {str(e)}")
            return False

    def get_valid_proxy(self):
        """获取一个有效的代理，优先使用本地缓存，无效则从URL获取"""
        # 先尝试加载本地代理
        proxy = self.load_proxy_from_local()
        if proxy and self.verify_proxy(proxy):
            self.current_proxy = proxy
            return proxy

        # 本地代理无效，从URL获取新代理
        self.logger.info("本地代理无效或不存在，尝试从URL获取新代理")
        proxy = self.get_proxy_from_url()
        if proxy and self.verify_proxy(proxy):
            self.save_proxy_to_local(proxy)
            self.current_proxy = proxy
            return proxy

        self.logger.error("无法获取有效的代理")
        return None

    def get_proxy_auth_string(self):
        """获取代理认证的Base64编码字符串"""
        if not self.auth_key or not self.auth_pwd:
            return None
        auth_str = f"{self.auth_key}:{self.auth_pwd}"
        return base64.b64encode(auth_str.encode()).decode()


class Chaojiying_Client(object):
    def __init__(self, username, password, soft_id, logger, proxy_manager=None):
        self.username = username
        password = password.encode('utf8')
        self.password = md5(password).hexdigest()
        self.soft_id = soft_id
        self.base_params = {
            'user': self.username,
            'pass2': self.password,
            'softid': self.soft_id,
        }
        self.headers = {
            'Connection': 'Keep-Alive',
            'User-Agent': 'Mozilla/4.0 (compatible; MSIE 8.0; Windows NT 5.1; Trident/4.0)',
        }
        self.recent_recognitions = {}
        self.logger = logger
        self.proxy_manager = proxy_manager  # 新增代理管理器
        # 检测操作系统
        self.os_type = platform.system()
        self.logger.debug(f"操作系统: {self.os_type}")

    def PostPic(self, im, codetype, img_type):
        """上传图片识别，针对Windows系统优化，支持代理"""
        params = {'codetype': codetype}
        params.update(self.base_params)

        # 针对Windows系统调整文件上传方式
        files = None
        try:
            # 尝试不同的文件上传方式，Windows可能需要显式指定文件名和内容类型
            if self.os_type == "Windows":
                files = {'userfile': ('captcha.jpg', im, 'image/jpeg')}
            else:
                files = {'userfile': ('captcha.jpg', im)}

            self.logger.debug(f"{img_type}图开始上传识别，操作系统: {self.os_type}")
            self.logger.debug(f"API请求参数: {params}")

            # 增加超时设置，Windows网络可能较慢
            timeout = 30 if self.os_type == "Windows" else 15

            # 对于Windows系统，添加连接适配器设置
            adapter = requests.adapters.HTTPAdapter(max_retries=3)
            session = requests.Session()
            session.mount('http://', adapter)
            session.mount('https://', adapter)

            # 如果有代理，配置代理
            proxies = None
            if self.proxy_manager and self.proxy_manager.current_proxy:
                proxy_url = f"http://{self.proxy_manager.auth_key}:{self.proxy_manager.auth_pwd}@{self.proxy_manager.current_proxy}"
                proxies = {
                    "http": proxy_url,
                    "https": proxy_url
                }
                self.logger.debug(f"使用代理进行验证码识别: {self.proxy_manager.current_proxy}")

            r = session.post(
                'http://upload.chaojiying.net/Upload/Processing.php',
                data=params,
                files=files,
                headers=self.headers,
                timeout=timeout,
                proxies=proxies  # 添加代理参数
            )

            # 记录响应状态
            self.logger.debug(f"{img_type}图API响应状态码: {r.status_code}")
            self.logger.debug(f"{img_type}图API响应内容: {r.text[:200]}...")  # 只显示前200字符

            # 检查响应内容是否为空
            if not r.text.strip():
                self.logger.error(f"{img_type}图API返回空响应")
                return {"err_no": -1, "err_str": "API返回空响应"}

            try:
                result = r.json()
            except json.JSONDecodeError as e:
                self.logger.error(f"{img_type}图API响应解析失败: {str(e)}, 响应内容: {r.text}")
                return {"err_no": -2, "err_str": f"响应解析失败: {str(e)}"}

            # 记录识别结果ID和时间
            if result.get('err_no') == 0 and 'pic_id' in result:
                self.recent_recognitions[img_type] = (result['pic_id'], datetime.now())
                self.logger.debug(f"{img_type}图识别成功，pic_id: {result['pic_id']}")
                self.logger.debug(f"{img_type}图识别结果: {result.get('pic_str', '无结果')}")
            else:
                self.logger.error(
                    f"{img_type}图识别失败: {result.get('err_str', '未知错误')}, 错误代码: {result.get('err_no')}")

            return result
        except requests.exceptions.Timeout:
            self.logger.error(f"{img_type}图识别请求超时")
            return {"err_no": -3, "err_str": "请求超时"}
        except requests.exceptions.ConnectionError:
            self.logger.error(f"{img_type}图识别请求连接错误，可能是网络问题或防火墙阻止")
            return {"err_no": -4, "err_str": "连接错误，检查网络或防火墙设置"}
        except Exception as e:
            self.logger.error(f"{img_type}图识别请求异常: {str(e)}")
            return {"err_no": -1, "err_str": str(e)}

    def ReportError(self, img_type):
        if img_type not in self.recent_recognitions:
            self.logger.warning(f"没有{img_type}图的识别记录，无法上报错误")
            return False

        pic_id, recognize_time = self.recent_recognitions[img_type]

        if datetime.now() - recognize_time > timedelta(minutes=3):
            self.logger.warning(f"{img_type}图识别记录已超过3分钟，无法上报错误")
            return False

        params = {
            'id': pic_id,
            'user': self.username,
            'pass2': self.password,
            'softid': self.soft_id
        }

        try:
            # 配置代理（如果有）
            proxies = None
            if self.proxy_manager and self.proxy_manager.current_proxy:
                proxy_url = f"http://{self.proxy_manager.auth_key}:{self.proxy_manager.auth_pwd}@{self.proxy_manager.current_proxy}"
                proxies = {
                    "http": proxy_url,
                    "https": proxy_url
                }

            r = requests.post(
                'https://upload.chaojiying.net/Upload/ReportError.php',
                data=params,
                headers=self.headers,
                timeout=15,
                proxies=proxies  # 添加代理参数
            )
            result = r.json()

            if result.get('err_no') == 0:
                self.logger.info(f"{img_type}图错误上报成功，pic_id: {pic_id}")
                del self.recent_recognitions[img_type]
                return True
            else:
                self.logger.error(f"{img_type}图错误上报失败: {result.get('err_str', '未知错误')}")
                return False
        except Exception as e:
            self.logger.error(f"{img_type}图错误上报发生异常: {str(e)}")
            return False


class BeianCrawler:
    def __init__(self, headless=False,
                 chaojiying_user=None, chaojiying_pwd=None,
                 soft_id="96001", a_codetype=9800, b_codetype=2004):
        self.logger = Logger()
        self.logger.info("===== 程序启动 =====")

        # 初始化代理管理器并获取有效代理
        self.proxy_manager = ProxyManager(self.logger)
        self.proxy = self.proxy_manager.get_valid_proxy()

        # 如果没有有效的代理，记录警告
        if not self.proxy:
            self.logger.warning("没有可用的代理，将不使用代理进行访问")

        self.playwright = sync_playwright().start()

        # 配置浏览器启动参数，添加代理设置
        launch_args = [
            "--start-maximized",
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
            "--disable-dev-shm-usage"
        ]

        # 如果有代理，添加代理参数
        proxy_options = None
        if self.proxy:
            proxy_server = f"http://{self.proxy}"
            launch_args.append(f"--proxy-server={proxy_server}")
            self.logger.info(f"使用代理服务器: {proxy_server}")

            # 准备代理认证信息
            proxy_auth = self.proxy_manager.get_proxy_auth_string()
            if proxy_auth:
                proxy_options = {
                    "server": proxy_server,
                    "username": self.proxy_manager.auth_key,
                    "password": self.proxy_manager.auth_pwd
                }

        self.browser = self.playwright.chromium.launch(
            headless=headless,
            args=launch_args,
            ignore_default_args=["--enable-automation"]
        )

        # 创建上下文时添加代理认证（如果需要）
        context_options = {
            "viewport": {"width": 1920, "height": 1080},
            "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36 Edg/139.0.0.0",
            "extra_http_headers": {
                "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
                "accept-encoding": "gzip, deflate, br, zstd",
                "accept-language": "zh-CN,zh;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6",
                "cache-control": "no-cache",
                "pragma": "no-cache",
                "referer": "https://beian.miit.gov.cn/",
                "sec-ch-ua": '"Not;A=Brand";v="99", "Microsoft Edge";v="139", "Chromium";v="139"',
                "sec-ch-ua-mobile": "?0",
                "sec-ch-ua-platform": '"Windows"',
                "sec-fetch-dest": "document",
                "sec-fetch-mode": "navigate",
                "sec-fetch-site": "same-origin",
                "upgrade-insecure-requests": "1"
            },
            "java_script_enabled": True,
            "ignore_https_errors": True
        }

        # 添加代理认证（如果有）
        if proxy_options:
            context_options["proxy"] = proxy_options

        self.context = self.browser.new_context(**context_options)

        self.context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh']});
        """)

        self.context.set_default_navigation_timeout(60000)
        self.page = self.context.new_page()
        self.wait_timeout = 15000
        self.cookies = None
        self.last_response = None
        self.page.on("response", lambda response: setattr(self, 'last_response', response))

        self.captcha_dir = CODE_DIR
        self.captcha_images = [
            {"prefix": "A", "selector": 'img#bgImg'},
            {"prefix": "B", "selector": 'img#sildeImg'}
        ]
        self.verify_button_selector = 'input.verify[value="点击校验"]'
        self.captcha_input_selector = 'input[placeholder*="验证码"]'
        self.captcha_modal_selector = 'div[style*="display: block"]'
        self.refresh_captcha_selector = 'img#getImg'

        self.captcha_counter = 0
        self.current_a_result = ""
        self.current_b_result = ""
        self.a_recognition_valid = True
        self.b_recognition_valid = True

        self.chaojiying = None
        self.a_codetype = a_codetype
        self.b_codetype = b_codetype
        if chaojiying_user and chaojiying_pwd:
            # 初始化超级鹰客户端时传入代理管理器
            self.chaojiying = Chaojiying_Client(chaojiying_user, chaojiying_pwd, soft_id, self.logger,
                                                self.proxy_manager)
            self.logger.info("已初始化超级鹰验证码识别客户端")
        else:
            self.logger.warning("未提供超级鹰账号信息，将使用手动输入模式")

        self.query_type_selectors = {
            "网站": 'label.el-radio:has(span.el-radio__label:text("网站"))',
            "APP": 'label.el-radio:has(span.el-radio__label:text("APP"))',
            "小程序": 'label.el-radio:has(span.el-radio__label:text("小程序"))',
            "快应用": 'label.el-radio:has(span.el-radio__label:text("快应用"))'
        }

        self.current_query_text = ""

    def _random_delay(self, min_sec=0.2, max_sec=0.5):
        time.sleep(random.uniform(min_sec, max_sec))

    def _simulate_mouse_movement(self, element_selector):
        try:
            self.page.mouse.move(
                x=random.randint(200, 500),
                y=random.randint(200, 500),
                steps=random.randint(3, 10)
            )
            self._random_delay(0.1, 0.3)

            element = self.page.wait_for_selector(element_selector)
            bounding_box = element.bounding_box()
            if bounding_box:
                self.page.mouse.move(
                    x=bounding_box["x"] + bounding_box["width"] / 2,
                    y=bounding_box["y"] + bounding_box["height"] / 2,
                    steps=random.randint(2, 5)
                )
            self._random_delay(0.1, 0.2)
        except Exception as e:
            self.logger.error(f"鼠标移动模拟失败: {e}")

    def handle_cloudflare_challenge(self):
        try:
            self.logger.info("检测到Cloudflare验证，等待完成...")
            self.page.wait_for_url("https://beian.miit.gov.cn/*", timeout=60000)
            self._random_delay(1, 2)
            self.logger.info("验证通过")
            return True
        except Exception as e:
            self.logger.error(f"验证处理失败: {e}")
            screenshot_path = os.path.join(ERROR_DIR, f"cloudflare_challenge_{datetime.now().timestamp()}.jpg")
            self.page.screenshot(path=screenshot_path)
            self.logger.error(f"错误截图保存至: {screenshot_path}")
            return False

    def save_captcha_images(self, query_text=None):
        saved_paths = []
        try:
            current_index = self.captcha_counter
            self.logger.info(f"\n开始处理第{current_index}组验证码图片")

            for img_info in self.captcha_images:
                prefix = img_info["prefix"]
                img_selector = img_info["selector"]
                self.logger.debug(f"开始处理{prefix}_{current_index}")

                try:
                    self.page.wait_for_selector(
                        img_selector,
                        timeout=8000,
                        state="visible"
                    )
                except PlaywrightTimeoutError:
                    self.logger.warning(f"未找到{prefix}对应的元素: {img_selector}")
                    continue

                img_src = self.page.evaluate(f'''
                    () => document.querySelector('{img_selector}').src
                ''')
                self.logger.debug(f"{prefix}的src: {img_src[:50]}...")

                # 改进base64数据提取
                base64_match = re.search(r'base64,(.+)$', img_src)
                if not base64_match:
                    self.logger.warning(f"{prefix}的src中未找到base64数据")
                    continue

                try:
                    img_bytes = base64.b64decode(base64_match.group(1))
                    img = Image.open(BytesIO(img_bytes))

                    if img.mode in ('RGBA', 'LA'):
                        background = Image.new(img.mode[:-1], img.size, (255, 255, 255))
                        background.paste(img, img.split()[-1])
                        img = background

                    # 对B图进行裁切处理：x=165到x=290，y坐标不变
                    if prefix == "B":
                        width, height = img.size
                        # 确保裁切范围在图片尺寸内
                        left = max(0, 165)
                        right = min(width, 290)

                        # 检查裁切范围有效性
                        if left >= right:
                            self.logger.warning(f"B图裁切范围无效: left={left}, right={right}, 图片宽度={width}")
                        else:
                            img = img.crop((left, 0, right, height))
                            self.logger.debug(f"B图已裁切: x从{left}到{right}, 保留宽度={right - left}px")

                    filename = f"{prefix}_{current_index}.jpg"
                    save_path = os.path.join(self.captcha_dir, filename)
                    # 确保目录存在
                    os.makedirs(os.path.dirname(save_path), exist_ok=True)
                    img.convert('RGB').save(save_path, "JPEG", quality=95)

                    self.logger.debug(f"{prefix}_{current_index}已保存: {save_path}")
                    # 验证文件是否正确保存
                    if not os.path.exists(save_path) or os.path.getsize(save_path) < 100:
                        self.logger.warning(
                            f"{prefix}_{current_index}保存可能不完整，文件大小: {os.path.getsize(save_path) if os.path.exists(save_path) else 0} bytes")
                    saved_paths.append(save_path)
                except Exception as e:
                    self.logger.error(f"{prefix}_{current_index}保存失败: {e}")
                    continue

            self.captcha_counter += 1
            return saved_paths

        except Exception as e:
            self.logger.error(f"验证码图片处理失败: {e}")
            self.captcha_counter += 1
            return saved_paths

    def auto_click_captcha(self):
        try:
            self.a_recognition_valid = True
            self.b_recognition_valid = True

            if not self.current_a_result:
                self.logger.warning("内存中未找到有效的A图识别结果")
                self.a_recognition_valid = False
                return False

            if not self.current_b_result:
                self.logger.warning("内存中未找到有效的B图识别结果")
                self.b_recognition_valid = False
                return False

            click_order = list(self.current_b_result)
            self.logger.debug(f"解析点击顺序: {click_order}")
            if len(click_order) < 2:
                self.logger.warning("点击顺序解析异常（长度不足）")
                self.b_recognition_valid = False
                return False

            position_map = {}
            for item in self.current_a_result.split("|"):
                parts = [p.strip() for p in item.split(",")]
                if len(parts) == 3 and parts[0] and parts[1].isdigit() and parts[2].isdigit():
                    position_map[parts[0]] = (int(parts[1]), int(parts[2]))

            self.logger.debug(f"文字-图片坐标映射: {position_map}")
            if not position_map:
                self.logger.warning("未解析到有效坐标")
                self.a_recognition_valid = False
                return False

            missing = [char for char in click_order if char not in position_map]
            if missing:
                self.logger.warning(f"缺少坐标的文字: {missing}")
                self.a_recognition_valid = False
                return False

            try:
                bg_img = self.page.wait_for_selector(
                    'img#bgImg',
                    timeout=8000,
                    state="visible"
                )
                self._random_delay(0.2, 0.4)

                bounding_box = None
                for _ in range(2):
                    bounding_box = bg_img.bounding_box()
                    if bounding_box:
                        break
                    self._random_delay(0.2)

                if not bounding_box:
                    self.logger.error("无法获取验证码图片位置信息")
                    screenshot_path = os.path.join(ERROR_DIR, f"captcha_position_error.jpg")
                    self.page.screenshot(path=screenshot_path)
                    self.logger.error(f"错误截图保存至: {screenshot_path}")
                    return False

                img_x, img_y = bounding_box["x"], bounding_box["y"]
                img_width, img_height = bounding_box["width"], bounding_box["height"]
                self.logger.debug(
                    f"验证码图片位置: 左上角({img_x:.2f}, {img_y:.2f}), 尺寸({img_width:.2f}x{img_height:.2f})")
            except Exception as e:
                self.logger.error(f"获取验证码图片位置失败: {e}")
                screenshot_path = os.path.join(ERROR_DIR, f"captcha_selector_error.jpg")
                self.page.screenshot(path=screenshot_path)
                self.logger.error(f"错误截图保存至: {screenshot_path}")
                return False

            self.page.mouse.move(
                img_x + img_width / 2 + random.randint(-50, 50),
                img_y + img_height / 2 + random.randint(-50, 50),
                steps=random.randint(5, 15)
            )
            self._random_delay(0.3, 0.5)

            for i, char in enumerate(click_order, 1):
                pic_x, pic_y = position_map[char]
                browser_x = img_x + pic_x
                browser_y = img_y + pic_y
                final_x = browser_x + random.uniform(-1.5, 1.5)
                final_y = browser_y + random.uniform(-1.5, 1.5)

                self.logger.debug(f"第{i}/{len(click_order)}步: 点击'{char}' "
                                  f"[图片坐标({pic_x},{pic_y}) → 浏览器坐标({browser_x:.2f},{browser_y:.2f})]")

                self.page.mouse.move(
                    final_x,
                    final_y,
                    steps=random.randint(3, 8)
                )
                self._random_delay(0.1, 0.3)

                self.page.mouse.click(
                    final_x,
                    final_y,
                    delay=random.randint(80, 150)
                )

                if i == len(click_order):
                    self._random_delay(0.5, 0.8)
                else:
                    self._random_delay(0.3, 0.5)

            self.logger.info("验证码顺序点击完成，等待验证...")
            return True

        except Exception as e:
            self.logger.error(f"自动点击过程出错: {e}")
            err_screenshot = os.path.join(ERROR_DIR, f"captcha_click_error.jpg")
            self.page.screenshot(path=err_screenshot)
            self.logger.error(f"错误截图已保存至: {err_screenshot}")
            self.a_recognition_valid = False
            self.b_recognition_valid = False
            return False

    def refresh_captcha(self):
        try:
            self.logger.info("尝试刷新验证码...")
            refresh_btn = self.page.wait_for_selector(
                self.refresh_captcha_selector,
                timeout=5000,
                state="visible"
            )
            self._simulate_mouse_movement(self.refresh_captcha_selector)
            refresh_btn.click(delay=random.randint(100, 200))
            self._random_delay(0.5, 0.8)
            self.logger.info("验证码已刷新")
            return True
        except Exception as e:
            self.logger.error(f"刷新验证码失败: {e}")
            return False

    def handle_captcha_with_retry(self, max_retries=3):
        """处理验证码并返回 (是否成功, 是否是验证码错误)"""
        for retry in range(max_retries):
            self.logger.info(f"\n----- 验证码处理重试 {retry + 1}/{max_retries} -----")
            saved_paths = self.save_captcha_images()
            if not saved_paths:
                self.logger.warning("图片保存失败，尝试刷新...")
                if not self.refresh_captcha():
                    continue
                else:
                    continue

            self.current_a_result = ""
            self.current_b_result = ""
            self.a_recognition_valid = True
            self.b_recognition_valid = True

            a_image_path = next((p for p in saved_paths if p.startswith(f"{self.captcha_dir}{os.sep}A_")), None)
            a_success = False
            if a_image_path and self.chaojiying:
                try:
                    # 验证文件存在且大小合理
                    if not os.path.exists(a_image_path):
                        self.logger.error(f"A图文件不存在: {a_image_path}")
                        self.a_recognition_valid = False
                        continue

                    file_size = os.path.getsize(a_image_path)
                    if file_size < 1024:  # 小于1KB的文件可能不完整
                        self.logger.error(f"A图文件可能不完整，大小: {file_size} bytes")
                        self.a_recognition_valid = False
                        continue

                    with open(a_image_path, 'rb') as f:
                        img_bytes = f.read()

                    self.logger.debug(f"开始识别A图，文件大小: {len(img_bytes)} bytes")
                    chaojiying_json = self.chaojiying.PostPic(img_bytes, self.a_codetype, "A")

                    # 详细处理API返回结果
                    if chaojiying_json.get('err_no') == 0:
                        self.current_a_result = chaojiying_json.get('pic_str', '')
                        if not self.current_a_result.strip():
                            self.logger.warning("A图识别结果为空")
                            self.a_recognition_valid = False
                        else:
                            self.logger.info(f"A图识别成功: {self.current_a_result}")
                            a_success = True
                    else:
                        self.logger.error(
                            f"A图识别失败: {chaojiying_json.get('err_str', '未知错误')}, 错误代码: {chaojiying_json.get('err_no')}")
                        # 针对常见错误给出建议
                        if chaojiying_json.get('err_no') == -4:
                            self.logger.warning("可能是防火墙阻止了请求，请检查Windows防火墙设置")
                        self.a_recognition_valid = False
                except Exception as e:
                    self.logger.error(f"A图处理出错: {e}")
                    self.a_recognition_valid = False

            b_image_path = next((p for p in saved_paths if p.startswith(f"{self.captcha_dir}{os.sep}B_")), None)
            b_success = False
            if b_image_path and self.chaojiying:
                try:
                    # 验证文件存在且大小合理
                    if not os.path.exists(b_image_path):
                        self.logger.error(f"B图文件不存在: {b_image_path}")
                        self.b_recognition_valid = False
                        continue

                    file_size = os.path.getsize(b_image_path)
                    if file_size < 1024:  # 小于1KB的文件可能不完整
                        self.logger.error(f"B图文件可能不完整，大小: {file_size} bytes")
                        self.b_recognition_valid = False
                        continue

                    with open(b_image_path, 'rb') as f:
                        img_bytes = f.read()

                    self.logger.debug(f"开始识别B图，文件大小: {len(img_bytes)} bytes")
                    chaojiying_json = self.chaojiying.PostPic(img_bytes, self.b_codetype, "B")

                    if chaojiying_json.get('err_no') == 0:
                        raw_result = chaojiying_json.get('pic_str', '')
                        self.current_b_result = re.sub(r'[^\u4e00-\u9fa50-9a-zA-Z]', '', raw_result)
                        if not self.current_b_result.strip():
                            self.logger.warning("B图识别结果为空")
                            self.b_recognition_valid = False
                        else:
                            self.logger.info(f"B图识别原始结果: {raw_result}")
                            self.logger.info(f"B图清理后结果: {self.current_b_result}")
                            b_success = True
                    else:
                        self.logger.error(
                            f"B图识别失败: {chaojiying_json.get('err_str', '未知错误')}, 错误代码: {chaojiying_json.get('err_no')}")
                        self.b_recognition_valid = False
                except Exception as e:
                    self.logger.error(f"B图处理出错: {e}")
                    self.b_recognition_valid = False

            self.logger.info("\n===== 识别结果汇总 =====")
            self.logger.info(f"A图识别结果: {self.current_a_result} (有效: {self.a_recognition_valid})")
            self.logger.info(f"B图识别结果: {self.current_b_result} (有效: {self.b_recognition_valid})")
            self.logger.info("=======================")

            click_success = self.auto_click_captcha()

            if not click_success and retry < max_retries - 1:
                if self.chaojiying:
                    if not self.a_recognition_valid or not a_success:
                        self.chaojiying.ReportError("A")
                    if not self.b_recognition_valid or not b_success:
                        self.chaojiying.ReportError("B")

            if click_success:
                try:
                    self.page.wait_for_selector(
                        self.captcha_modal_selector,
                        timeout=6000,
                        state="hidden"
                    )
                    self.logger.info("验证码验证成功")
                    return (True, False)  # 成功，不是验证码错误
                except:
                    self.logger.warning("验证未通过，准备刷新重试...")
                    if self.chaojiying:
                        self.chaojiying.ReportError("A")
                        self.chaojiying.ReportError("B")

                    if not self.refresh_captcha():
                        continue
            else:
                self.logger.warning("点击失败，准备刷新重试...")
                if not self.refresh_captcha():
                    continue

        # 记录特定错误信息，便于上层逻辑识别
        error_msg = f"已达最大重试次数({max_retries})，验证码处理失败"
        self.logger.error(error_msg)

        if self.chaojiying:
            self.chaojiying.ReportError("A")
            self.chaojiying.ReportError("B")
        return (False, True)  # 失败，是验证码错误

    def select_query_type(self, query_type):
        try:
            if query_type not in self.query_type_selectors:
                self.logger.warning(f"不支持的查询类型: {query_type}，默认使用'网站'")
                query_type = "网站"
            selector = self.query_type_selectors[query_type]

            # 等待遮罩层消失
            self.logger.debug("等待遮罩层消失...")
            self.page.wait_for_selector("div#shield", timeout=10000, state="hidden")

            self.page.wait_for_selector(selector, timeout=8000, state="visible")
            self._simulate_mouse_movement(selector)

            # 使用force=True强制点击（应对可能的遮挡）
            self.page.click(selector, delay=random.randint(100, 200), force=True)
            self._random_delay(0.2, 0.4)
            self.logger.info(f"已选择查询类型: {query_type}")
            return True
        except Exception as e:
            self.logger.error(f"选择查询类型失败: {e}")
            return False

    def input_query(self, query_text):
        # 检查查询内容是否为空
        if not query_text.strip():
            self.logger.warning("查询内容为空")
            return False

        try:
            input_selector = 'input.el-input__inner[placeholder="ICP备案查询：请输入单位名称或域名或备案号查询，请勿使用子域名或者带http://www等字符的网址查询"]'

            self.page.wait_for_load_state("load")
            self._random_delay(0.3, 0.5)

            self.logger.debug("使用选择器...")
            input_boxes = self.page.query_selector_all('input.el-input__inner')
            for i, box in enumerate(input_boxes):
                placeholder = box.get_attribute("placeholder") or ""
                if "ICP备案查询" in placeholder:
                    effective_selector = f'input.el-input__inner:nth-child({i + 1})'
                    break
            else:
                raise Exception("未找到ICP备案查询输入框")

            self.page.evaluate(f'''
                () => document.querySelector('{effective_selector}').scrollIntoView({{behavior: 'smooth'}})
            ''')
            self._random_delay(0.2, 0.4)

            self._simulate_mouse_movement(effective_selector)

            self.page.click(effective_selector, delay=random.randint(100, 200))
            self._random_delay(0.1, 0.2)

            self.page.keyboard.press("Control+A")
            self._random_delay(0.05, 0.1)
            self.page.keyboard.press("Delete")
            self._random_delay(0.1, 0.2)

            self.page.evaluate(f'''
                (selector) => {{
                    const input = document.querySelector(selector);
                    if (input) input.value = '';
                }}
            ''', effective_selector)
            self._random_delay(0.1, 0.2)

            self.page.type(effective_selector, query_text, delay=random.randint(30, 80))
            self._random_delay(0.2, 0.4)

            input_value = self.page.evaluate(f'''
                () => document.querySelector('{effective_selector}').value
            ''')
            if input_value.strip() != query_text.strip():
                self.logger.warning(f"输入验证警告: 预期[{query_text}]，实际[{input_value}]")

                self.page.click(effective_selector)
                self.page.keyboard.press("Control+A")
                self.page.keyboard.press("Delete")
                self._random_delay(0.1, 0.2)
                self.page.type(effective_selector, query_text, delay=random.randint(30, 80))

                input_value = self.page.evaluate(f'''
                    () => document.querySelector('{effective_selector}').value
                ''')
                if input_value.strip() != query_text.strip():
                    self.page.evaluate(f'''
                        (selector, text) => {{
                            const input = document.querySelector(selector);
                            if (input) input.value = text;
                        }}
                    ''', effective_selector, query_text)
                    input_value = self.page.evaluate(f'''
                        () => document.querySelector('{effective_selector}').value
                    ''')
                    if input_value.strip() != query_text.strip():
                        raise Exception(f"输入内容不一致")

            self.logger.info(f"已输入查询内容: {query_text}")
            self.current_query_text = query_text
            return True
        except Exception as e:
            self.logger.error(f"输入查询内容失败: {e}")
            screenshot_path = os.path.join(ERROR_DIR, f"input_error_{datetime.now().timestamp()}.jpg")
            self.page.screenshot(path=screenshot_path)
            self.logger.error(f"错误截图已保存至: {screenshot_path}")
            return False

    def click_search_button(self):
        try:
            search_selector = 'button.el-button.el-button--primary:has(i.el-icon-search)'
            self.page.wait_for_selector(search_selector, timeout=self.wait_timeout, state="visible")
            self.page.evaluate(f'''
                () => document.querySelector('{search_selector}').scrollIntoView()
            ''')
            self._random_delay(0.2, 0.4)
            self._simulate_mouse_movement(search_selector)
            self.page.click(search_selector, delay=random.randint(100, 200))
            self._random_delay(0.3, 0.7)
            self.logger.info("已点击搜索按钮，等待验证码弹窗...")
            return True
        except Exception as e:
            self.logger.error(f"点击搜索按钮失败: {e}")
            return False

    def get_screenshot_filename(self):
        try:
            if self.current_query_text:
                valid_name = re.sub(r'[\\/*?:"<>|]', "_", self.current_query_text)
                return f"{valid_name}.jpg"

            domain_label = self.page.query_selector('div:has-text("网站域名：")')
            if domain_label:
                domain_element = domain_label.locator('xpath=following-sibling::div[1]').first
                domain = domain_element.text_content().strip()
                if domain:
                    return f"{domain}.jpg"

            name_label = self.page.query_selector('div:has-text("服务名称：")')
            if name_label:
                name_element = name_label.locator('xpath=following-sibling::div[1]').first
                name = name_element.text_content().strip()
                if name:
                    return f"{name}.jpg"

            return f"unknown_{datetime.now().timestamp()}.jpg"
        except Exception as e:
            self.logger.error(f"获取截图文件名失败: {e}")
            return f"error_{datetime.now().timestamp()}.jpg"

    def click_detail_and_screenshot(self):
        try:
            self.page.wait_for_load_state("networkidle")
            self._random_delay(0.5, 0.8)

            detail_selector = 'button.el-button.el-button--primary.el-button--small:has(span:text("详情"))'
            self.page.wait_for_selector(detail_selector, timeout=8000, state="visible")
            self._simulate_mouse_movement(detail_selector)
            self.page.click(detail_selector, delay=random.randint(100, 200))
            self._random_delay(0.7, 1.0)

            filename = self.get_screenshot_filename()
            screenshot_path = os.path.join(OUTPUT_DIR, filename)

            self.page.screenshot(path=screenshot_path, full_page=True)
            self.logger.info(f"详情页截图已保存至: {screenshot_path}")

            self.page.go_back()
            self._random_delay(0.5, 0.8)
            return True
        except Exception as e:
            self.logger.error(f"点击详情并截图失败: {e}")
            err_screenshot = os.path.join(ERROR_DIR, f"detail_error_{datetime.now().timestamp()}.jpg")
            self.page.screenshot(path=err_screenshot)
            self.logger.error(f"错误截图已保存至: {err_screenshot}")
            return False

    def base_query(self, query_text, query_type):
        """执行基本查询并返回 (是否成功, 是否是验证码错误)"""
        if not self.select_query_type(query_type):
            return (False, False)  # 不是验证码错误

        if not self.input_query(query_text):
            return (False, False)  # 不是验证码错误

        if not self.click_search_button():
            return (False, False)  # 不是验证码错误

        captcha_result, is_captcha_error = self.handle_captcha_with_retry()
        if not captcha_result:
            return (False, is_captcha_error)

        return (self.click_detail_and_screenshot(), False)

    def create_example_excel(self, file_path):
        df = pd.DataFrame(columns=["查询内容", "查询类型", "status"])
        df.to_excel(file_path, index=False)
        self.logger.info(f"已创建示例文件: {file_path}，请填写内容后重新运行")

    def load_query_from_table(self, file_path):
        if not os.path.exists(file_path):
            self.create_example_excel(file_path)
            return None, None

        try:
            if file_path.endswith(('.xlsx', '.xls')):
                df = pd.read_excel(file_path)
            elif file_path.endswith('.csv'):
                df = pd.read_csv(file_path)
            else:
                self.logger.warning("不支持的文件格式，创建示例Excel")
                self.create_example_excel(file_path)
                return None, None

            required_cols = ["查询内容", "查询类型"]
            missing_cols = [col for col in required_cols if col not in df.columns]
            if missing_cols:
                self.logger.warning(f"表格缺少必要列: {missing_cols}，创建示例文件")
                self.create_example_excel(file_path)
                return None, None

            # 如果status列不存在，初始化为空值（NaN）
            if "status" not in df.columns:
                df["status"] = pd.NA
                self.logger.info("表格中添加status列，初始值为空")
                df.to_excel(file_path, index=False)
            else:
                # 将非数值型status转换为NaN
                df["status"] = pd.to_numeric(df["status"], errors='coerce')

            total_rows = len(df)
            # 过滤掉status为1或0的记录，只保留空值或其他状态的记录
            df = df[~df["status"].isin([0, 1])].copy()
            remaining_rows = len(df)
            self.logger.info(
                f"过滤掉{total_rows - remaining_rows}条已处理查询（status=0或1），剩余{remaining_rows}条待查询")

            # 移除查询内容为空的行
            df = df.dropna(subset=["查询内容"])
            if len(df) == 0:
                self.logger.warning("没有需要处理的查询内容（已全部处理或查询内容为空）")
                return None, df

            queries = []
            for _, row in df.iterrows():
                query_text = str(row["查询内容"]).strip()
                query_type = str(row["查询类型"]).strip() if pd.notna(row["查询类型"]) else ""
                queries.append({"text": query_text, "type": query_type})

            self.logger.info(f"从表格加载了{len(queries)}条待查询内容")
            return queries, df
        except Exception as e:
            self.logger.error(f"加载表格失败: {e}，创建示例文件")
            self.create_example_excel(file_path)
            return None, None

    def get_console_input(self):
        queries = []
        self.logger.info("\n===== 手动查询模式 =====")
        while True:
            query_text = input("请输入查询内容（空内容结束）: ").strip()
            if not query_text:
                if len(queries) == 0:
                    print("至少输入一条查询内容")
                    continue
                break
            query_type = input("请选择查询类型（网站/APP/小程序/快应用，默认空）: ").strip() or ""
            queries.append({"text": query_text, "type": query_type})
            self.logger.info(f"已添加（共{len(queries)}条，类型: {query_type or '空'}）")
        return queries

    def batch_query(self, file_path="queries.xlsx", delay_range=(1, 1.5)):
        queries, df = self.load_query_from_table(file_path)
        is_manual = False

        if not queries:
            queries = self.get_console_input()
            is_manual = True
            df = pd.DataFrame(queries)
            df["status"] = 0

        try:
            full_df = pd.read_excel(file_path) if not is_manual else df
        except:
            full_df = df

        if "status" not in full_df.columns:
            full_df["status"] = 0

        for i, query in enumerate(queries, 1):
            query_text = query["text"]
            query_type = query["type"]
            self.logger.info(f"\n----- 开始第{i}/{len(queries)}条查询 -----")
            self.logger.info(f"查询内容: {query_text}，查询类型: {query_type or '空'}")

            # 检查查询内容是否为空
            if not query_text.strip():
                self.logger.warning("查询内容为空，跳过此条")
                status = 0  # 内容为空标记为0
                success = False
                is_captcha_error = False
            else:
                # 执行查询，包含自动重试逻辑
                success, is_captcha_error = self.single_query(query_text, query_type)
                # 设置状态码：1=成功，2=验证码错误，0=其他错误
                status = 1 if success else 2 if is_captcha_error else 0

            if not is_manual:
                mask = full_df["查询内容"].astype(str).str.strip() == query_text.strip()
                if mask.any():
                    full_df.loc[mask, "status"] = status
                    try:
                        full_df.to_excel(file_path, index=False)
                        self.logger.info(f"已实时更新第{i}条查询状态至表格 (status={status})")
                    except Exception as e:
                        self.logger.error(f"保存表格失败: {e}")
                else:
                    self.logger.warning(f"未找到匹配的查询内容，无法更新状态")
            else:
                df.at[i - 1, "status"] = status
                self.logger.info(f"第{i}条查询状态: {'成功' if success else '失败'} (status={df.at[i - 1, 'status']})")

            if not success:
                self.logger.warning(f"第{i}条查询失败，继续下一条...")

            wait_time = random.uniform(*delay_range)
            self.logger.info(f"第{i}条查询完成，等待{wait_time:.2f}秒后继续...")
            time.sleep(wait_time)

        self.logger.info("\n所有待查询内容处理完成")
        return True

    def get_cookies(self):
        return self.context.cookies()

    def save_cookies_to_file(self, file_path=COOKIES_PATH):
        self.cookies = self.get_cookies()
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(self.cookies, f, ensure_ascii=False, indent=4)
        self.logger.info(f"Cookies已保存到: {file_path}")

    def load_cookies_from_file(self, file_path=COOKIES_PATH):
        if os.path.exists(file_path):
            with open(file_path, 'r', encoding='utf-8') as f:
                self.cookies = json.load(f)
            self.context.add_cookies(self.cookies)
            self.logger.info(f"已加载Cookies: {file_path}")
            return True
        return False

    def visit_homepage(self, max_retries=3):
        """访问首页，增加重试机制，提高可靠性"""
        for attempt in range(max_retries):
            try:
                self.last_response = None
                # 先尝试刷新当前页面
                if attempt > 0:
                    self.logger.info(f"尝试刷新页面 (第{attempt + 1}次)")
                    self.page.reload(timeout=30000)
                    self._random_delay(1, 2)
                    self.page.reload(timeout=30000)
                    self._random_delay(1, 2)
                    self.page.reload(timeout=30000)
                    self._random_delay(1, 2)  # 延长等待时间
                else:
                    self.page.goto("https://beian.miit.gov.cn/", timeout=30000)

                self._random_delay(1, 2)  # 延长等待时间

                # 检查是否需要Cloudflare验证
                if self.last_response and self.last_response.status == 521:
                    self.logger.warning("遇到521错误，尝试处理Cloudflare验证...")
                    if self.handle_cloudflare_challenge():
                        self._random_delay(1, 2)
                    else:
                        continue  # 验证失败，重试

                # 验证页面是否真正加载成功（检查关键元素）
                try:
                    self.page.wait_for_selector(
                        'input[placeholder*="ICP备案查询"]',
                        timeout=10000,
                        state="visible"
                    )
                    self.logger.info("首页加载成功并验证通过")
                    return True
                except PlaywrightTimeoutError:
                    self.logger.warning("首页关键元素未加载，可能加载不完整")
                    # 保存截图用于调试
                    screenshot_path = os.path.join(DEBUG_DIR, f"homepage_incomplete_{attempt}.jpg")
                    self.page.screenshot(path=screenshot_path)
                    continue

            except Exception as e:
                self.logger.error(f"访问首页失败 (第{attempt + 1}次): {e}")
                # 保存错误截图
                screenshot_path = os.path.join(ERROR_DIR, f"homepage_error_{attempt}.jpg")
                self.page.screenshot(path=screenshot_path)
                self._random_delay(2, 3)  # 失败后稍长时间等待

        # 如果多次尝试失败，尝试重新创建页面
        try:
            self.logger.info("多次尝试访问首页失败，尝试重新创建页面...")
            self.page.close()
            self.page = self.context.new_page()
            self._random_delay(1, 2)
            return self.visit_homepage(max_retries=1)  # 最后尝试一次
        except Exception as e:
            self.logger.error(f"重新创建页面失败: {e}")
            return False

    def single_query(self, query_text, query_type="网站"):
        """执行单个查询，增强错误恢复机制"""
        max_refresh_attempts = 3
        max_retries_msg = f"已达最大重试次数({3})，验证码处理失败"

        if not query_text.strip():
            self.logger.warning("查询内容为空，返回失败")
            return (False, False)

        for attempt in range(max_refresh_attempts + 1):
            if attempt > 0:
                self.logger.info(f"因验证码错误，尝试返回主页后重新查询 (第{attempt}次)")
                # 增加主页访问的重试机制

                if not self.visit_homepage(max_retries=2):
                    self.logger.error("多次尝试返回主页失败，尝试重建浏览器上下文...")
                    # 尝试重建浏览器上下文
                    try:
                        self.context.close()
                        self.context = self.browser.new_context(
                            viewport={"width": 1920, "height": 1080},
                            user_agent=self.page.context.user_agent,
                            extra_http_headers=self.page.context.extra_http_headers,
                            java_script_enabled=True,
                            ignore_https_errors=True
                        )
                        self.page = self.context.new_page()
                        self.logger.info("浏览器上下文重建成功")
                        if not self.visit_homepage():
                            self.logger.error("重建上下文后仍无法访问主页")
                            return (False, True)
                    except Exception as e:
                        self.logger.error(f"重建浏览器上下文失败: {e}")
                        return (False, True)

            # 以下为原有逻辑...
            if not query_type.strip():
                self.logger.info("查询类型为空，将依次尝试APP、小程序、快应用")
                for q_type in ["APP", "小程序", "快应用"]:
                    self.logger.info(f"尝试查询类型: {q_type}")
                    result, is_captcha_error = self.base_query(query_text, q_type)

                    if is_captcha_error:
                        self.logger.warning(f"检测到{max_retries_msg}，准备返回主页重试")
                        self.visit_homepage()
                    if result:
                        return (True, False)
                    if not is_captcha_error:
                        continue

                if is_captcha_error and attempt < max_refresh_attempts:
                    continue

                self.logger.warning("所有类型尝试完毕，均未查询到有效结果")
                return (False, is_captcha_error)
            else:
                result, is_captcha_error = self.base_query(query_text, query_type)

                if is_captcha_error:
                    self.logger.warning(f"检测到{max_retries_msg}，准备返回主页重试")
                    self.visit_homepage()

                if result or attempt >= max_refresh_attempts or not is_captcha_error:
                    return (result, is_captcha_error)

        return (False, True)

    def close(self):
        self.browser.close()
        self.playwright.stop()
        self.logger.info("爬虫已关闭")
        self.logger.info("===== 程序结束 =====")


if __name__ == "__main__":
    # 配置超级鹰账号信息（替换为实际信息）
    CHAOJIYING_USER = ""
    CHAOJIYING_PWD = ""
    SOFT_ID = ""  # 替换为你的软件ID
    A_CODE_TYPE =   # A图类型（文字坐标点选）
    B_CODE_TYPE =   # B图类型

    # 初始化爬虫
    crawler = BeianCrawler(
        headless=False,
        chaojiying_user=CHAOJIYING_USER,
        chaojiying_pwd=CHAOJIYING_PWD,
        soft_id=SOFT_ID,
        a_codetype=A_CODE_TYPE,
        b_codetype=B_CODE_TYPE
    )

    try:
        crawler.load_cookies_from_file()
        if not crawler.visit_homepage():
            crawler.logger.error("首页访问失败，程序退出")
            exit(1)

        # 执行批量查询
        crawler.batch_query(file_path="queries.xlsx")

        crawler.logger.info("\n所有操作完成，保持窗口打开5秒...")
        time.sleep(5)
    finally:
        crawler.save_cookies_to_file()
        crawler.close()
