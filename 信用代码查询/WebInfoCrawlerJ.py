from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError, ElementHandle
import time
import random
import json
import os
import requests
import pandas as pd  # 用于读取Excel文件
from datetime import datetime, timedelta
from hashlib import md5
from openai import OpenAI  # 保持使用OpenAI客户端，但更换配置

# 目录结构定义（保持不变）
SRC_DIR = "src"
LOG_DIR = os.path.join(SRC_DIR, "logs")
ERROR_DIR = os.path.join(SRC_DIR, "error")
OUTPUT_DIR = "output"
COOKIES_PATH = os.path.join(SRC_DIR, "cookies.json")
PROXY_POOL_PATH = os.path.join(SRC_DIR, "proxy_pool.json")
CODE_DIR = os.path.join(SRC_DIR, "code")
DEBUG_DIR = os.path.join(SRC_DIR, "debug")

# 确保必要目录存在（保持不变）
os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(ERROR_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(CODE_DIR, exist_ok=True)
os.makedirs(DEBUG_DIR, exist_ok=True)

# 代理IP池 - 根据用户提供的表格添加
PROXY_POOL = [
    {"ip": "210.51.27.169:50000", "username": "3m9tbk", "password": "nfbbnuxh"},
    {"ip": "42.243.148.35:50005", "username": "7d0uhb", "password": "iwa3qlsm"},
    {"ip": "182.151.49.103:50004", "username": "f54y1w", "password": "6j336o43"},
    {"ip": "125.39.174.114:50000", "username": "e5jwcm", "password": "bdf4d7yk"},
    {"ip": "122.246.0.181:55040", "username": "8fik6t", "password": "sz7e78tm"}
]


# 超级鹰验证码识别客户端（保持不变）
class Chaojiying_Client(object):
    def __init__(self, username, password, soft_id, logger):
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
        self.recent_recognitions = {}  # {图片类型: (pic_id, 识别时间)}
        self.logger = logger

    def PostPic(self, im, codetype, img_type):
        """上传图片识别，记录pic_id和时间"""
        params = {'codetype': codetype}
        params.update(self.base_params)
        files = {'userfile': ('captcha.jpg', im)}
        try:
            r = requests.post(
                'http://upload.chaojiying.net/Upload/Processing.php',
                data=params,
                files=files,
                headers=self.headers
            )
            result = r.json()

            if result.get('err_no') == 0 and 'pic_id' in result:
                self.recent_recognitions[img_type] = (result['pic_id'], datetime.now())
                self.logger.debug(f"{img_type}图识别成功，pic_id: {result['pic_id']}")
            else:
                self.logger.error(f"{img_type}图识别失败: {result.get('err_str', '未知错误')}")

            return result
        except Exception as e:
            self.logger.error(f"{img_type}图识别请求异常: {str(e)}")
            return {"err_no": -1, "err_str": str(e)}

    def ReportError(self, img_type):
        """上报错误识别结果"""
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
            r = requests.post(
                'https://upload.chaojiying.net/Upload/ReportError.php',
                data=params,
                headers=self.headers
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


# 更换为新的AI API客户端
class AIClient:
    """人工智能API客户端，用于文本排序，基于新的API配置"""

    # API基础配置
    BASE_CONFIG = {
        "model": "deepseek-v3",
        "api_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "max_tokens": 1000,
        "temperature": 0.01,
        "retries": 3,
        "timeout": 10.0,
    }

    def __init__(self, api_key, logger):
        self.logger = logger
        self.config = self.BASE_CONFIG.copy()
        self.config["api_key"] = api_key

        # 初始化OpenAI客户端，使用新的API地址
        self.client = OpenAI(
            api_key=self.config["api_key"],
            base_url=self.config["api_url"],
            timeout=self.config["timeout"]
        )
        self.logger.info(f"已初始化AI API客户端，模型: {self.config['model']}")

    def sort_text(self, scrambled_texts):
        """将打乱的文本按正常语序排序"""
        try:
            prompt = (f"请将以下打乱的汉字按正常的中文语序重新排列，组成一个有意义的词语或短语。"
                      f"只需返回排序后的结果，不要添加任何解释或额外内容。打乱的汉字是：{','.join(scrambled_texts)}")

            self.logger.debug(f"向AI发送排序请求: {prompt}")

            response = self.client.chat.completions.create(
                model=self.config["model"],
                messages=[
                    {"role": "system", "content": "你是一个中文文本排序助手，能够将打乱的汉字按正确语序排列。"},
                    {"role": "user", "content": prompt}
                ],
                temperature=self.config["temperature"],
                max_tokens=self.config["max_tokens"],
                stream=False
            )

            sorted_text = response.choices[0].message.content.strip()
            self.logger.info(f"AI返回的排序结果: {sorted_text}")

            # 验证返回结果是否仅包含原始字符
            for char in sorted_text:
                if char not in scrambled_texts:
                    self.logger.warning(f"排序结果包含额外字符: {char}")
                    sorted_text = ''.join([c for c in sorted_text if c in scrambled_texts])

            return sorted_text
        except Exception as e:
            self.logger.error(f"调用AI API时发生错误: {str(e)}")
            return None


# Logger类（保持不变）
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


class CodsCrawler:
    def __init__(self, headless=True, use_proxy=False, proxy_pool=None,
                 chaojiying_user=None, chaojiying_pwd=None, soft_id="96001", codetype=9800,
                 ai_api_key=None):
        # 初始化日志
        self.logger = Logger()
        self.logger.info("===== 程序启动 =====")

        # 跟踪登录状态
        self.login_completed = False

        # 账号池相关
        self.accounts = []  # 存储账号池
        self.accounts_df = None  # 账号池DataFrame
        self.current_account_index = 0  # 当前使用的账号索引

        # 代理相关设置
        self.use_proxy = use_proxy
        self.proxy_pool = proxy_pool if proxy_pool else PROXY_POOL
        self.current_proxy_index = 0
        self.current_proxy = self.proxy_pool[self.current_proxy_index] if self.use_proxy and self.proxy_pool else None
        self.search_count = 0  # 跟踪搜索次数，用于代理切换

        # 每N次搜索更换一次代理
        self.PROXY_SWITCH_INTERVAL = 5

        # 目标网站配置
        self.base_url = "https://www.cods.org.cn"
        self.target_url = "https://www.cods.org.cn/gscx/"  # 目标页面URL（搜索页面）

        # 验证码配置（保持不变）
        self.captcha_counter = 0
        self.current_captcha_result = ""
        self.captcha_valid = True
        self.captcha_positions = {}
        self.geetest_ready = False
        self.captcha_selectors = {
            "container": '//div[@class="geetest_item_wrap"]',  # 验证码容器
            "image": '//img[@class="geetest_item_img"]',  # 验证码图片选择器
            "refresh": '//a[@class="geetest_refresh"]',  # 刷新按钮
            "verify_button": '//div[@class="geetest_commit"]',  # 验证按钮
            "confirm_tip": '//div[@class="geetest_commit_tip"]',  # 确认按钮
            "wait_message": '//p[@id="wait"]'  # 加载提示元素
        }

        # 频繁查询提示选择器（精确匹配用户提供的p标签）
        # 频繁查询或账号违规提示选择器（匹配两种可能的提示文本）
        self.frequent_query_selector = '''//p[text()="您的信息查询过于频繁，系统将暂停为您提供服务，请明日再试。" 
                                          or text()="系统识别该账号存在违规操作，帐户已被禁用。可通过账号关联手机号进行验证，自助申请解封，解封后请您正常使用查询平台（自助解封每日限一次）。"]'''
        # 更新退出登录相关选择器，只保留有效的备用选择器
        self.logout_selectors = {
            "user_menu": '//button[@type="button" and @class="btn btn-link dropdown-toggle" and @data-toggle="dropdown"]',
            # 只保留备用选择器，因为主选择器无效
            "logout_link": '//a[contains(@href, "outLogin") and contains(., "退出")]',
            # 新增确认按钮选择器
            "confirm_button": '//button[contains(@class, "swal2-confirm") and contains(@class, "swal2-styled") and contains(., "确认")]'
        }

        # 【核心修改1：合并登录选择器】统一使用自动登录选择器，包含原login_selectors必要元素
        self.auto_login_selectors = {
            # 原auto_login_selectors元素
            "phone_input": '//input[@type="text" and @name="user_name" and @id="user_name" and @class="ipt_1"]',
            "password_input": '//input[@type="password" and @name="user_power" and @id="user_pswd" and @class="ipt_1"]',
            "verify_button": '//div[@class="geetest_radar_btn"]',  # 验证按钮
            "captcha_image": '//img[@class="geetest_item_img"]',  # 登录验证码图片

            # 原login_selectors合并过来的元素
            "login_form": '//form[contains(@id, "login")]',  # 登录表单
            "post_login_element": '//strong[contains(text(), "0.")]'  # 登录成功标识
        }

        # 搜索结果相关选择器 - 针对提供的<a>标签优化
        self.result_selectors = {
            # 精确匹配提供的<a>标签结构
            "first_result": '//a[@href="javascript:void(0)" and @onclick="toModleDetail(this);" and starts-with(@title, "/latest/detail?") and .//h3[@class="secretfont"]]',
            "result_container": '//div[contains(@class, "result-list")]'  # 保留定义但不使用
        }

        # 搜索框和按钮选择器（保持不变）
        self.search_selectors = {
            "search_box": '//input[@id="checkContent" and @class="form-control"]',
            "search_button": '//button[@id="checkBtn" and @class="searchBtn"]'
        }

        # 其他初始化代码（保持不变）
        self.chaojiying = None
        self.chaojiying_codetype = codetype
        if chaojiying_user and chaojiying_pwd:
            self.chaojiying = Chaojiying_Client(chaojiying_user, chaojiying_pwd, soft_id, self.logger)
            self.logger.info("已初始化超级鹰验证码识别客户端")
        else:
            self.logger.warning("未提供超级鹰账号信息，将使用手动处理模式")

        # 初始化AI客户端（使用新的AIClient）
        self.ai_client = None
        if ai_api_key:
            self.ai_client = AIClient(ai_api_key, self.logger)
        else:
            self.logger.warning("未提供AI API密钥，无法进行文本排序")

        # 登录账号密码（从账号池获取）
        self.login_phone = None
        self.login_password = None

        self.user_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36"

        self.playwright = sync_playwright().start()
        self.browser = self._launch_browser(headless)

        # 初始化浏览器上下文
        self.context = self._create_browser_context()
        self.page = self.context.new_page()

        # 移除阻止新窗口的JavaScript注入
        self.context.add_init_script("""
            // 仅保留隐藏自动化痕迹的代码
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh']});
            delete window.chrome;
        """)

        self.context.set_default_navigation_timeout(60000)  # 默认超时时间

        # 移除链接重写和弹窗拦截的调用
        self.navigation_in_progress = False
        self.page.on("framenavigated", self._handle_navigation)

        # 监听新页面事件
        self.new_pages = []
        self.context.on("page", self._handle_new_page)

    def read_accounts_from_excel(self, file_path="account.xlsx", sheet_name="Sheet1"):
        """从Excel文件读取账号池"""
        try:
            self.logger.info(f"尝试从Excel文件读取账号池: {file_path}")

            if not os.path.exists(file_path):
                self.logger.error(f"账号文件不存在: {file_path}")
                self.logger.error("请在当前目录创建account.xlsx文件，表头为'账号', '密码', '状态'")
                return False

            # 读取Excel文件
            self.accounts_df = pd.read_excel(file_path, sheet_name=sheet_name)

            # 检查必要的列是否存在
            required_columns = ["账号", "密码"]
            for col in required_columns:
                if col not in self.accounts_df.columns:
                    self.logger.error(f"账号文件中未找到必要的列: {col}")
                    return False

            # 检查并添加状态列
            if "状态" not in self.accounts_df.columns:
                self.logger.info("账号文件中未找到状态列，将自动创建并初始化为0")
                self.accounts_df["状态"] = 0

            # 处理状态为空的情况，默认为0
            self.accounts_df["状态"] = self.accounts_df["状态"].fillna(0)

            # 转换状态列为整数
            self.accounts_df["状态"] = self.accounts_df["状态"].astype(int)

            # 提取有效账号
            self.accounts = []
            for index, row in self.accounts_df.iterrows():
                phone = row["账号"]
                password = row["密码"]
                status = row["状态"]

                if pd.notna(phone) and pd.notna(password):
                    self.accounts.append({
                        "index": index,
                        "phone": str(phone).strip(),
                        "password": str(password).strip(),
                        "status": status
                    })
                else:
                    self.logger.warning(f"账号行 {index + 1} 中存在空值，已跳过")

            self.logger.info(f"成功从Excel读取 {len(self.accounts)} 个账号")
            return True

        except Exception as e:
            self.logger.error(f"读取账号文件时出错: {str(e)}")
            return False

    def get_next_available_account(self):
        """获取下一个可用账号（状态为0）"""
        if not self.accounts:
            self.logger.error("账号池为空，无法获取可用账号")
            return False

        # 从当前索引开始查找可用账号
        start_index = self.current_account_index
        while True:
            account = self.accounts[self.current_account_index]
            if account["status"] == 0:
                self.login_phone = account["phone"]
                self.login_password = account["password"]
                self.logger.info(f"使用账号: {self.login_phone}")
                return True

            # 移动到下一个账号
            self.current_account_index = (self.current_account_index + 1) % len(self.accounts)

            # 如果回到起点，说明没有可用账号
            if self.current_account_index == start_index:
                self.logger.error("没有可用账号（状态为0）")
                return False

    def mark_account_as_unavailable(self):
        """将当前账号标记为不可用（状态设为1）"""
        if not self.accounts or self.current_account_index < 0 or self.current_account_index >= len(self.accounts):
            self.logger.error("无法标记账号状态，账号池或索引无效")
            return False

        current_account = self.accounts[self.current_account_index]
        self.accounts_df.at[current_account["index"], "状态"] = 1
        self.accounts[self.current_account_index]["status"] = 1
        self.logger.info(f"账号 {current_account['phone']} 已标记为不可用")
        return self.save_accounts_to_excel()

    def save_accounts_to_excel(self, file_path="account.xlsx", sheet_name="Sheet1"):
        """保存更新后的账号状态"""
        if self.accounts_df is None:
            self.logger.error("没有账号数据可保存")
            return False

        try:
            # 创建临时文件
            temp_file = f"{os.path.splitext(file_path)[0]}.tmp.xlsx"
            self.accounts_df.to_excel(temp_file, sheet_name=sheet_name, index=False, engine='openpyxl')

            # 替换原始文件
            if os.path.exists(temp_file):
                if os.path.exists(file_path):
                    os.remove(file_path)
                os.rename(temp_file, file_path)
                self.logger.info(f"已更新并保存账号文件: {file_path}")
                return True
            else:
                self.logger.error("临时文件创建失败，未能保存账号状态")
                return False

        except Exception as e:
            self.logger.error(f"保存账号文件时出错: {str(e)}")
            return False

    # 优化频繁查询检测方法，确保在验证码通过后执行
    def check_and_handle_frequent_query(self):
        """在验证码通过后检测是否出现查询过于频繁提示，如果是则执行退出登录再重新登录"""
        try:
            # 检查是否出现频繁查询提示
            frequent_element = self._safe_query_selector(f"xpath={self.frequent_query_selector}", timeout=3000)
            if frequent_element:
                self.logger.warning("检测到查询过于频繁提示，开始执行退出登录流程")

                # 将当前账号标记为不可用
                self.mark_account_as_unavailable()

                # 执行自动退出登录
                if self.auto_logout():
                    self.logger.info("成功退出登录，尝试重新访问查询界面")

                    # 重新访问目标页面
                    if self.visit_target_page():
                        self.login_completed = False # 重置登录状态，因为已退出登录
                        # 获取下一个可用账号
                        if not self.get_next_available_account():
                            self.logger.error("没有可用账号，无法继续")
                            return False





                    else:
                        self.logger.error("无法重新访问目标页面")
                        return False
                else:
                    self.logger.error("自动退出登录失败")
                    return False
            return True
        except Exception as e:
            self.logger.error(f"处理频繁查询提示时出错: {str(e)}")
            return False

    # 优化自动退出登录方法，只使用有效选择器并增加确认步骤
    def auto_logout(self):
        """自动执行退出登录流程：点击右上角用户按钮 → 点击退出链接 → 点击确认按钮"""
        try:
            self.logger.info("开始执行自动退出登录")

            # 点击右上角用户菜单按钮
            user_menu = self._safe_query_selector(f"xpath={self.logout_selectors['user_menu']}", timeout=10000)
            if not user_menu:
                self.logger.error("未找到右上角用户菜单按钮")
                return False

            if not self._ensure_element_visible(user_menu):
                self.logger.warning("用户菜单按钮不可见，尝试直接点击")

            # 尝试点击用户菜单
            try:
                user_menu.click()
            except:
                self.logger.warning("常规点击失败，尝试JavaScript点击")
                self.page.evaluate("element => element.click()", user_menu)

            time.sleep(2)  # 等待下拉菜单展开

            # 点击退出链接（只使用备用选择器）
            logout_link = self._safe_query_selector(f"xpath={self.logout_selectors['logout_link']}", timeout=10000)
            if not logout_link:
                self.logger.error("未找到退出登录链接")
                # 保存页面截图用于调试
                screenshot_path = os.path.join(ERROR_DIR, f"logout_link_not_found_{datetime.now().timestamp()}.jpg")
                self.page.screenshot(path=screenshot_path)
                self.logger.error(f"已保存截图到 {screenshot_path} 供调试")
                return False

            if not self._ensure_element_visible(logout_link):
                self.logger.warning("退出登录链接不可见，尝试直接点击")

            # 尝试点击退出链接
            try:
                logout_link.click()
            except:
                self.logger.warning("常规点击失败，尝试JavaScript点击")
                self.page.evaluate("element => element.click()", logout_link)

            time.sleep(2)  # 等待确认对话框弹出

            # 点击确认按钮
            confirm_button = self._safe_query_selector(f"xpath={self.logout_selectors['confirm_button']}",
                                                       timeout=10000)
            if not confirm_button:
                self.logger.error("未找到退出确认按钮")
                # 保存页面截图用于调试
                screenshot_path = os.path.join(ERROR_DIR, f"confirm_button_not_found_{datetime.now().timestamp()}.jpg")
                self.page.screenshot(path=screenshot_path)
                self.logger.error(f"已保存截图到 {screenshot_path} 供调试")
                return False

            if not self._ensure_element_visible(confirm_button):
                self.logger.warning("确认按钮不可见，尝试直接点击")

            # 尝试点击确认按钮
            try:
                confirm_button.click()
            except:
                self.logger.warning("常规点击失败，尝试JavaScript点击")
                self.page.evaluate("element => element.click()", confirm_button)

            time.sleep(3)  # 等待退出完成

            # 确认登录状态已重置
            self.login_completed = False
            self.logger.info("自动退出登录成功（包含确认步骤）")
            return True

        except Exception as e:
            self.logger.error(f"自动退出登录失败: {str(e)}")
            # 保存错误截图
            screenshot_path = os.path.join(ERROR_DIR, f"logout_error_{datetime.now().timestamp()}.jpg")
            self.page.screenshot(path=screenshot_path)
            return False

    # 优化自动登录方法，使用用户提供的精确选择器和流程
    def auto_login(self):
        """自动执行登录流程：先检查登录状态 → 填写账号密码 → 点击验证按钮 → 处理验证码 → 完成登录"""
        try:
            # 首先检查是否已经登录
            if self.login_completed:
                self.logger.info("已处于登录状态，无需重复执行登录流程")
                return True

            # 【修改点1：使用合并后的选择器】检查是否存在登录成功标识（双重验证）
            post_login_element = self._safe_query_selector(f"xpath={self.auto_login_selectors['post_login_element']}",
                                                           timeout=3000)
            if post_login_element:
                self.logger.info("检测到登录成功标识，确认已登录状态")
                self.login_completed = True
                return True

            self.logger.info("开始执行自动登录")

            # 检查是否已提供登录信息
            if not self.login_phone or not self.login_password:
                self.logger.error("未提供登录手机号或密码，无法自动登录")
                return False

            # 【修改点2：使用合并后的选择器】等待登录表单出现
            login_form = self._safe_query_selector(f"xpath={self.auto_login_selectors['login_form']}", timeout=10000)
            if not login_form:
                self.logger.error("未找到登录表单，无法执行自动登录")
                return False

            # 填写手机号（使用用户提供的选择器）
            phone_input = self._safe_query_selector(f"xpath={self.auto_login_selectors['phone_input']}", timeout=5000)
            if not phone_input:
                self.logger.error("未找到手机号输入框")
                return False

            phone_input.click()
            phone_input.fill("")  # 清空输入框
            phone_input.fill(self.login_phone)
            time.sleep(0.5)

            # 填写密码（使用用户提供的选择器）
            password_input = self._safe_query_selector(f"xpath={self.auto_login_selectors['password_input']}",
                                                       timeout=5000)
            if not password_input:
                self.logger.error("未找到密码输入框")
                return False

            password_input.click()
            password_input.fill("")  # 清空输入框
            password_input.fill(self.login_password)
            time.sleep(0.5)

            # 点击验证按钮（使用用户提供的选择器）
            verify_button = self._safe_query_selector(f"xpath={self.auto_login_selectors['verify_button']}",
                                                      timeout=5000)
            if not verify_button:
                self.logger.error("未找到验证按钮")
                return False

            verify_button.click()
            time.sleep(2)  # 等待验证码弹出

            # 处理登录验证码（复用现有验证码处理逻辑）
            self.logger.info("处理登录验证码")
            if not self.handle_captcha_with_retry():
                self.logger.error("登录验证码处理失败")
                return False

            # 等待登录完成
            time.sleep(3)

            # 【修改点3：使用合并后的选择器】检查登录是否成功
            post_login_element = self._safe_query_selector(f"xpath={self.auto_login_selectors['post_login_element']}",
                                                           timeout=10000)
            if post_login_element:
                self.logger.info("自动登录成功")
                self.login_completed = True
                # 保存登录状态
                self.save_cookies_to_file()
                return True
            else:
                self.logger.error("未检测到登录成功标识")
                self.login_completed = False
                return False

        except Exception as e:
            self.logger.error(f"自动登录失败: {str(e)}")
            self.login_completed = False
            return False

    def _create_browser_context(self):
        """创建浏览器上下文，应用当前代理设置"""
        context_options = {
            "user_agent": self.user_agent,
            "viewport": {"width": 1920, "height": 1080},
        }

        if self.use_proxy and self.current_proxy:
            proxy_url = f"http://{self.current_proxy['ip']}"
            self.logger.info(f"使用代理: {proxy_url}")

            context_options["proxy"] = {
                "server": proxy_url,
                "username": self.current_proxy["username"],
                "password": self.current_proxy["password"]
            }

        return self.browser.new_context(**context_options)

    def _switch_proxy(self):
        """切换到下一个代理"""
        if not self.use_proxy or not self.proxy_pool:
            return False

        # 切换到下一个代理
        self.current_proxy_index = (self.current_proxy_index + 1) % len(self.proxy_pool)
        self.current_proxy = self.proxy_pool[self.current_proxy_index]
        self.logger.info(f"切换代理，当前代理: {self.current_proxy['ip']}")

        # 关闭当前上下文并创建新的上下文
        try:
            self.context.close()
            self.context = self._create_browser_context()
            self.page = self.context.new_page()

            # 重新加载Cookies
            self.load_cookies_from_file()

            # 重新访问目标页面
            return self.visit_target_page()
        except Exception as e:
            self.logger.error(f"切换代理时出错: {e}")
            return False

    def _check_and_switch_proxy(self):
        """检查是否需要切换代理"""
        self.search_count += 1
        self.logger.info(f"当前搜索次数: {self.search_count}")

        if self.search_count % self.PROXY_SWITCH_INTERVAL == 0:
            self.logger.info(f"已完成{self.PROXY_SWITCH_INTERVAL}次搜索，准备切换代理...")
            return self._switch_proxy()
        return True

    def _handle_new_page(self, page):
        """处理新页面事件，记录新窗口信息"""
        self.logger.info(f"检测到新页面弹出: {page.url}")
        self.new_pages.append(page)
        # 打印新页面标题
        page.wait_for_load_state()
        title = page.title()
        self.logger.info(f"新页面标题: {title[:50]}")



    def _handle_navigation(self, frame):
        """处理页面导航事件，更新状态（保持不变）"""
        if frame == self.page.main_frame:
            self.logger.debug("检测到页面导航开始")
            self.navigation_in_progress = True
            try:
                self.page.wait_for_load_state("load", timeout=60000)
                self.logger.debug("页面导航完成")
            except PlaywrightTimeoutError:
                self.logger.warning("页面导航超时")
            finally:
                self.navigation_in_progress = False

    def _wait_for_navigation_complete(self):
        """等待导航完成，返回是否成功（保持不变）"""
        try:
            if self.navigation_in_progress:
                self.logger.debug("等待导航完成...")
                self.page.wait_for_load_state("networkidle", timeout=60000)
                self.navigation_in_progress = False
                return True
            return True
        except PlaywrightTimeoutError:
            self.logger.error("等待导航超时")
            return False

    def _safe_query_selector(self, selector, timeout=30000):
        """安全的查询元素方法，带超时机制（保持不变）"""
        start_time = time.time()

        while time.time() - start_time < timeout / 1000:
            if not self._wait_for_navigation_complete():
                time.sleep(0.5)
                continue

            try:
                element = self.page.query_selector(selector)
                if element:
                    return element
            except Exception as e:
                self.logger.warning(f"查询元素时出错: {e}")

            time.sleep(0.5)

        self.logger.warning(f"超时未找到元素: {selector}")
        return None

    # 增强版：确保元素可见（保持不变）
    def _ensure_element_visible(self, element: ElementHandle):
        """确保元素完全可见，处理可能的遮挡"""
        try:
            self.logger.debug("确保元素可见...")

            # 尝试多种滚动方式
            for _ in range(5):
                # 首先滚动到元素位置
                self.page.evaluate("""
                    (element) => {
                        element.scrollIntoView({
                            behavior: 'auto',
                            block: 'center',
                            inline: 'center'
                        });
                    }
                """, element)

                time.sleep(0.3)

                # 检查元素是否在视口中
                is_visible = self.page.evaluate("""
                    (element) => {
                        const rect = element.getBoundingClientRect();
                        return (
                            rect.top >= 0 &&
                            rect.left >= 0 &&
                            rect.bottom <= (window.innerHeight || document.documentElement.clientHeight) &&
                            rect.right <= (window.innerWidth || document.documentElement.clientWidth)
                        );
                    }
                """, element)

                if is_visible:
                    break

                # 尝试调整页面
                self.page.evaluate("window.scrollBy(0, -200)")
                time.sleep(1)

            # 检查是否有覆盖层
            has_overlay = self.page.evaluate("""
                () => {
                    const overlays = document.querySelectorAll('div[style*="fixed"]:not([style*="display: none"])');
                    return overlays.length > 0;
                }
            """)

            if has_overlay:
                self.logger.warning("检测到可能的覆盖层，尝试隐藏")
                # 尝试隐藏覆盖层
                self.page.evaluate("""
                    () => {
                        const overlays = document.querySelectorAll('div[style*="fixed"]:not([style*="display: none"])');
                        overlays.forEach(overlay => {
                            overlay.style.display = 'none';
                        });
                    }
                """)
                time.sleep(2)

            # 强制元素可见（通过CSS）
            self.page.evaluate("""
                (element) => {
                    element.style.display = 'block !important';
                    element.style.visibility = 'visible !important';
                    element.style.opacity = '1 !important';
                    element.style.zIndex = '9999 !important';
                    element.style.pointerEvents = 'auto !important';
                }
            """, element)

            time.sleep(2)

            return True
        except Exception as e:
            self.logger.error(f"确保元素可见时出错: {e}")
            return False

    # 优化点击逻辑，适配onclick事件
    def _click_element(self, element: ElementHandle):
        """优化点击方法，只保留触发onclick事件和URL提取方式"""
        original_url = self.page.url
        click_success = False

        try:
            self.logger.debug("执行优化版点击...")
            self._ensure_element_visible(element)

            # 直接尝试触发onclick事件
            self.logger.debug("尝试触发onclick事件...")
            onclick_attr = self.page.evaluate("element => element.getAttribute('onclick')", element)
            self.logger.debug(f"元素onclick属性: {onclick_attr}")

            if onclick_attr and "toModleDetail" in onclick_attr:
                # 直接执行onclick函数
                self.page.evaluate("element => { element.onclick(); }", element)
                time.sleep(random.uniform(1.5, 2.5))
                self.wait_for_login_complete()#早上的自动登录检测 与8.28晚上更新
                if self.page.url != original_url or len(self.new_pages) > 0:
                    click_success = True

            # 如果onclick失败，尝试从title属性提取URL并访问
            if not click_success:
                self.logger.debug("尝试从title属性提取URL...")
                title_attr = self.page.evaluate("element => element.getAttribute('title')", element)
                if title_attr and title_attr.startswith("/latest/detail?"):
                    target_url = f"{self.base_url}{title_attr}"
                    self.logger.info(f"尝试直接访问提取的URL: {target_url}")
                    self.page.goto(target_url, timeout=30000)
                    time.sleep(2)
                    click_success = self.page.url != original_url

            return click_success
        except Exception as e:
            self.logger.warning(f"点击处理失败: {e}")
            return False

    def _launch_browser(self, headless):
        """启动浏览器（保持不变）"""
        launch_args = [
            "--no-sandbox",
            "--disable-dev-shm-usage",
            f"--user-agent={self.user_agent}",
            "--disable-blink-features=AutomationControlled",
            "--disable-extensions",
            "--disable-infobars"
        ]

        return self.playwright.chromium.launch(
            headless=headless,
            args=launch_args,
            ignore_default_args=["--enable-automation"],
            slow_mo=100
        )

    # 验证码处理相关方法（保持不变，用于处理登录和搜索的验证码）
    def _save_captcha_image(self):
        """保存验证码图片"""
        try:
            time.sleep(1)

            captcha_selector = self.captcha_selectors["container"]
            captcha_element = self._safe_query_selector(f"xpath={captcha_selector}", timeout=5000)

            if not captcha_element:
                self.logger.warning("未找到验证码元素，保存整个页面截图")
                full_page_screenshot = os.path.join(CODE_DIR,
                                                    f"full_page_with_captcha_{datetime.now().timestamp()}.png")
                self.page.screenshot(path=full_page_screenshot)
                return full_page_screenshot

            timestamp = datetime.now().timestamp()
            captcha_path = os.path.join(CODE_DIR, f"captcha_element_{timestamp}.png")
            captcha_element.screenshot(path=captcha_path)
            self.logger.info(f"验证码元素截图已保存至: {captcha_path}")

            return captcha_path

        except Exception as e:
            self.logger.error(f"保存验证码失败: {str(e)}")
            fallback_screenshot = os.path.join(CODE_DIR, f"fallback_screenshot_{datetime.now().timestamp()}.png")
            self.page.screenshot(path=fallback_screenshot)
            return fallback_screenshot

    def refresh_captcha(self):
        """刷新验证码"""
        try:
            self.logger.info("尝试刷新验证码...")
            refresh_btn = self._safe_query_selector(f"xpath={self.captcha_selectors['refresh']}", timeout=3000)
            if not refresh_btn:
                self.logger.warning("未找到验证码刷新按钮")
                return False

            refresh_btn.click()
            time.sleep(0.5)
            self.logger.info("验证码已刷新")
            return True
        except Exception as e:
            self.logger.error(f"刷新验证码失败: {e}")
            return False

    def _parse_captcha_result(self, result_str):
        """解析验证码结果"""
        try:
            self.logger.debug(f"解析验证码结果: {result_str}")
            items = result_str.split('|')
            texts = []
            positions = {}

            for item in items:
                parts = item.split(',')
                if len(parts) >= 3:
                    text = parts[0].strip()
                    x = int(parts[1].strip())
                    y = int(parts[2].strip())
                    texts.append(text)
                    positions[text] = (x, y)

            self.logger.debug(f"解析得到文字: {texts}")
            self.captcha_positions = positions
            return texts, positions
        except Exception as e:
            self.logger.error(f"解析验证码结果失败: {e}")
            return [], {}

    def auto_click_captcha(self):
        """自动点击验证码（同时适用于搜索和登录场景）"""
        try:
            if not self.current_captcha_result:
                self.logger.error("没有验证码识别结果，无法自动点击")
                return False

            texts, positions = self._parse_captcha_result(self.current_captcha_result)
            if not texts or not positions:
                self.logger.error("验证码结果解析失败，无法自动点击")
                return False

            # 使用新的AI客户端客户端进行文本排序
            if not self.ai_client:
                self.logger.warning("没有AI客户端，使用原始顺序点击")
                sorted_texts = texts
            else:
                sorted_text = self.ai_client.sort_text(texts)
                if not sorted_text:
                    self.logger.warning("AI排序失败，使用原始顺序点击")
                    sorted_texts = texts
                else:
                    sorted_texts = list(sorted_text)

            self.logger.info(f"按以下顺序点击验证码: {''.join(sorted_texts)}")

            # 【修改点4：统一使用合并后的验证码选择器】
            captcha_image = self._safe_query_selector(f"xpath={self.auto_login_selectors['captcha_image']}")
            if not captcha_image:
                captcha_image = self._safe_query_selector(f"xpath={self.captcha_selectors['image']}")

            if not captcha_image:
                self.logger.error("未找到验证码图片元素")
                return False

            bounding_box = captcha_image.bounding_box()
            if not bounding_box:
                self.logger.error("无法获取验证码图片的位置信息")
                return False

            img_x, img_y = bounding_box["x"], bounding_box["y"]

            for text in sorted_texts:
                if text not in positions:
                    self.logger.warning(f"未找到文字 '{text}' 的坐标，跳过")
                    continue

                x, y = positions[text]
                final_x = img_x + x
                final_y = img_y + y

                self.page.mouse.click(final_x, final_y)
                time.sleep(0.3)

            confirm_button = self._safe_query_selector(f"xpath={self.captcha_selectors['confirm_tip']}")
            if confirm_button:
                confirm_button.click()
                time.sleep(1)
                return True
            else:
                self.logger.warning("未找到验证码确认按钮")
                return False

        except Exception as e:
            self.logger.error(f"自动点击验证码失败: {e}")
            return False

    def _force_geetest_load(self):
        """强制加载极验验证码"""
        try:
            self.logger.info("尝试强制加载极验验证码...")

            try:
                wait_element = self.page.wait_for_selector(
                    f"xpath={self.captcha_selectors['wait_message']}",
                    timeout=2000,
                    state="visible"
                )
                if wait_element:
                    self.page.evaluate("""
                        () => {
                            const waitEl = document.getElementById('wait');
                            if (waitEl) waitEl.style.display = 'none';
                        }
                    """)
            except PlaywrightTimeoutError:
                pass

            has_geetest = self.page.evaluate("typeof window.Geetest !== 'undefined'")
            if not has_geetest:
                self.logger.info("极验脚本未加载，尝试手动注入...")
                self.page.add_script_tag(
                    url="https://static.geetest.com/static/js/geetest.0.0.0.js",
                    type="text/javascript"
                )
                time.sleep(1)

            return True
        except Exception as e:
            self.logger.error(f"强制加载验证码失败: {e}")
            return False

    def handle_captcha_with_retry(self, max_retries=3):
        """带重试逻辑的验证码处理（同时适用于搜索和登录场景）"""
        for retry in range(max_retries):
            self.logger.info(f"\n----- 验证码处理重试 {retry + 1}/{max_retries} -----")

            try:
                # 检查验证码是否存在
                captcha_container = self._safe_query_selector(f"xpath={self.captcha_selectors['container']}",
                                                              timeout=5000)
                if not captcha_container:
                    self.logger.info("验证码已消失，验证成功")
                    return True

                # 处理"正在加载"状态
                try:
                    wait_element = self.page.wait_for_selector(
                        f"xpath={self.captcha_selectors['wait_message']}",
                        timeout=1000,
                        state="visible"
                    )
                    if wait_element:
                        self.page.evaluate("""
                            () => {
                                const waitEl = document.getElementById('wait');
                                if (waitEl) waitEl.style.display = 'none';
                            }
                        """)
                except PlaywrightTimeoutError:
                    pass

                # 确保极验验证码加载
                if not self._force_geetest_load():
                    self.logger.warning("强制加载验证码失败")
                    continue

                # 保存验证码图片
                captcha_path = self._save_captcha_image()
                if not captcha_path or not os.path.exists(captcha_path):
                    self.logger.warning("验证码图片保存失败，重试...")
                    continue

                self.current_captcha_result = ""
                self.captcha_valid = True
                self.captcha_positions = {}

                recognition_success = False
                if self.chaojiying:
                    try:
                        with open(captcha_path, 'rb') as f:
                            img_bytes = f.read()

                        chaojiying_json = self.chaojiying.PostPic(img_bytes, self.chaojiying_codetype, "captcha")
                        if chaojiying_json['err_no'] == 0:
                            self.current_captcha_result = chaojiying_json['pic_str']
                            self.logger.info(f"验证码识别成功: {self.current_captcha_result}")
                            recognition_success = True

                            if self.auto_click_captcha():
                                self.logger.info("验证码自动点击完成")
                                time.sleep(1)

                                # 检查验证码是否仍然存在
                                if not self._safe_query_selector(f"xpath={self.captcha_selectors['container']}",
                                                                 timeout=3000):
                                    return True
                                else:
                                    self.logger.warning("验证码仍然存在，验证可能失败")
                                    self.captcha_valid = False
                            else:
                                self.logger.error("验证码自动点击失败")
                                self.captcha_valid = False
                        else:
                            self.logger.error(f"验证码识别失败: {chaojiying_json['err_str']}")
                            self.captcha_valid = False
                    except Exception as e:
                        self.logger.error(f"验证码处理出错: {e}")
                        self.captcha_valid = False
                else:
                    self.logger.info(f"验证码图片已保存至: {captcha_path}")
                    self.current_captcha_result = input("请输入验证码识别结果（格式x1,y1|x2,y2）: ").strip()
                    recognition_success = bool(self.current_captcha_result)
                    if recognition_success and self.auto_click_captcha():
                        self.logger.info("验证码手动输入并点击完成")
                        # 检查验证码是否仍然存在
                        if not self._safe_query_selector(f"xpath={self.captcha_selectors['container']}", timeout=3000):
                            return True

                # 识别失败且不是最后一次重试，上报错误
                if not recognition_success and retry < max_retries - 1 and self.chaojiying:
                    self.chaojiying.ReportError("captcha")

                # 等待验证码自动刷新留出时间
                self.logger.info("等待验证码自动刷新...")
                time.sleep(2)

            except Exception as e:
                self.logger.error(f"验证码处理循环出错: {e}")
                if retry < max_retries - 1:
                    continue

        self.logger.error(f"已达最大重试次数({max_retries})，验证码处理失败")
        if self.chaojiying:
            self.chaojiying.ReportError("captcha")
        return False

    def check_and_handle_captcha(self):
        """检查并处理验证码"""
        if self._safe_query_selector(f"xpath={self.captcha_selectors['container']}"):
            self.logger.info("检测到验证码，开始自动处理...")
            return self.handle_captcha_with_retry()
        else:
            self.logger.info("未检测到验证码")
            return True

    def wait_for_login_complete(self, max_wait_time=300):
        """优化登录等待逻辑：仅当检测到登录窗口时才执行自动登录"""
        # 如果已经登录，直接返回成功
        # 【修改点5：使用合并后的选择器】检查是否出现登录界面
        login_form = self._safe_query_selector(f"xpath={self.auto_login_selectors['login_form']}", timeout=1000)
        if login_form:
            self.logger.info("检测到登录窗口，需要进行登录")

            # 如果已配置自动登录信息，使用自动登录
            if self.login_phone and self.login_password:
                return self.auto_login()
            else:
                # 否则等待手动登录
                self.logger.info("请手动完成登录...")
                start_time = time.time()
                while time.time() - start_time < max_wait_time:
                    # 【修改点6：使用合并后的选择器】检查登录是否完成
                    login_form_exists = self._safe_query_selector(f"xpath={self.auto_login_selectors['login_form']}",
                                                                  timeout=2000)
                    post_login_element = self._safe_query_selector(
                        f"xpath={self.auto_login_selectors['post_login_element']}",
                        timeout=2000)

                    if not login_form_exists or post_login_element:
                        self.login_completed = True
                        self.save_cookies_to_file()
                        return True

                    elapsed = int(time.time() - start_time)
                    remaining = int(max_wait_time - elapsed)
                    self.logger.info(f"等待登录中... 已等待{elapsed}秒，剩余{remaining}秒")
                    time.sleep(1)

                self.logger.error(f"超过最大等待时间({max_wait_time}秒)，登录未完成")
                return False
        else:
            # 未检测到登录界面，认为当前状态有效
            self.logger.info("未检测到登录窗口，继续执行操作")

            return True

    # 【核心优化】搜索结果处理方法：移除对result-list的等待
    def handle_search_results(self, keyword, company_name):
        """处理搜索结果：使用公司名称命名截图，改进特殊字符处理"""
        try:
            self.logger.info("开始处理搜索结果...")
            original_url = self.page.url
            self.new_pages.clear()  # 清空新页面记录

            # 主动等待结果出现，最多10秒
            first_result = None
            start_time = time.time()

            while time.time() - start_time < 10 and not first_result:
                first_result = self._safe_query_selector(f"xpath={self.result_selectors['first_result']}", timeout=1000)
                if not first_result:
                    time.sleep(0.3)  # 短暂等待后重试

            if not first_result:
                self.logger.error("未找到第一条搜索结果")
                screenshot_path = os.path.join(ERROR_DIR, f"no_first_result_{datetime.now().timestamp()}.jpg")
                self.page.screenshot(path=screenshot_path)
                return False

            # 获取结果标题
            title_element = first_result.query_selector("h3.secretfont")
            result_title = title_element.text_content().strip() if title_element else "未知标题"
            self.logger.info(f"找到第一条结果: {result_title}")

            # 确保元素可见并点击
            self._ensure_element_visible(first_result)
            self.logger.info("点击第一条结果...")
            click_success = self._click_element(first_result)
            self.wait_for_login_complete()

            if not click_success:
                self.logger.error("无法点击第一条结果，所有方法均失败")
                return False

            time.sleep(0.5)

            # 处理新页面
            if len(self.new_pages) > 0:
                self.logger.info(f"检测到{len(self.new_pages)}个新页面，切换到新页面")
                self.page = self.new_pages[0]

            # 等待详情页面加载
            if not self._wait_for_navigation_complete():
                self.logger.warning("详情页面加载未完成，继续执行")

            # 改进：处理文件名中的特殊字符，保留更多合法字符
            # 允许的特殊字符列表，可根据需要扩展
            allowed_chars = r'_-.()（）[]【】,、，;；'
            safe_company_name = ''.join([
                c for c in company_name
                if c.isalnum() or c in allowed_chars or c.isspace()
            ])
            # 替换空格为下划线，避免文件名中出现空格
            safe_company_name = safe_company_name.replace(' ', '_')
            # 移除连续的特殊字符
            while '__' in safe_company_name:
                safe_company_name = safe_company_name.replace('__', '_')

            # 保存截图
            detail_screenshot = os.path.join(OUTPUT_DIR, f"{safe_company_name}.jpg")
            self.page.screenshot(path=detail_screenshot, full_page=True, timeout=60000)
            self.logger.info(f"详情页面截图已保存至: {detail_screenshot}")

            return True

        except Exception as e:
            self.logger.error(f"处理搜索结果时出错: {e}")
            screenshot_path = os.path.join(ERROR_DIR, f"result_error_{datetime.now().timestamp()}.jpg")
            self.page.screenshot(path=screenshot_path, timeout=60000)
            return False

    # 其他方法保持不变
    def return_to_search_page(self):
        """返回搜索页面，确保下一次搜索能正常进行"""
        try:
            self.logger.info(f"返回搜索页面: {self.target_url}")

            # 如果当前在新页面，先关闭新页面
            if len(self.new_pages) > 0:
                for page in self.new_pages:
                    if not page.is_closed():
                        page.close()
                self.new_pages.clear()
                # 切换回原始页面
                self.page = self.context.pages[0]

            # 先尝试使用浏览器返回按钮
            if self.page.url != self.target_url:
                try:
                    self.page.go_back(timeout=30000)
                    time.sleep(2)
                except Exception as e:
                    self.logger.warning(f"使用返回按钮失败: {e}")

                # 如果返回后不是搜索页，直接导航过去
                if self.page.url != self.target_url:
                    try:
                        self.logger.info(f"直接导航到搜索页面: {self.target_url}")
                        self.page.goto(self.target_url, timeout=30000)
                        time.sleep(2)
                    except Exception as e:
                        self.logger.error(f"直接导航失败: {e}")
                        # 尝试清除缓存后再导航
                        try:
                            self.logger.info("清除缓存后尝试导航")
                            self.context.clear_cookies()
                            self.page.goto(self.target_url, timeout=30000)
                            time.sleep(2)
                        except Exception as e2:
                            self.logger.error(f"清除缓存后导航仍失败: {e2}")

            # 确保页面加载完成
            if not self._wait_for_navigation_complete():
                self.logger.warning("返回搜索页面后导航未完成")

            # 验证是否在搜索页面（检查搜索框是否存在）
            search_box = self._safe_query_selector(f"xpath={self.search_selectors['search_box']}", timeout=15000)
            if not search_box:
                self.logger.warning("返回搜索页面后未找到搜索框，尝试重新加载")
                try:
                    self.page.reload(timeout=30000)
                    time.sleep(3)
                    search_box = self._safe_query_selector(f"xpath={self.search_selectors['search_box']}",
                                                           timeout=15000)
                except Exception as e:
                    self.logger.error(f"重新加载页面失败: {e}")

                if not search_box:
                    self.logger.error("无法返回有效搜索页面")
                    return False

            self.logger.info("已成功返回搜索页面")
            return True
        except Exception as e:
            self.logger.error(f"返回搜索页面失败: {e}")
            return False

    def visit_target_page(self):
        """访问目标页面"""
        max_attempts = 3
        for attempt in range(max_attempts):
            try:
                self.logger.info(f"正在访问目标页面: {self.target_url} (尝试 {attempt + 1}/{max_attempts})")
                self.page.goto(self.target_url)

                if not self._wait_for_navigation_complete():
                    self.logger.warning("目标页面导航未完成")
                    continue

                time.sleep(0.3)

                # 修复last_response属性不存在的问题
                if hasattr(self, 'last_response') and self.last_response and self.last_response.status in [403, 521]:
                    self.logger.warning(f"目标页面访问被拦截，状态码: {self.last_response.status}")
                    return False

                # 【核心优化点2：移除此处的频繁查询检测，只在search_on_target中执行】

                if not self._safe_query_selector("body"):
                    self.logger.error("目标页面未正确加载")
                    continue

                self.logger.info("目标页面加载完成")
                return True
            except Exception as e:
                self.logger.error(f"目标页面访问失败: {e}")
                if attempt < max_attempts - 1:
                    continue
                return False
        return False

    def search_on_target(self, keyword, company_name):
        """在目标页面执行搜索操作，接收征信代码和公司名称参数"""
        try:
            self.logger.info(f"在目标页面搜索征信代码: {keyword}，对应公司: {company_name}")

            # 查找搜索框
            search_box = self._safe_query_selector(f"xpath={self.search_selectors['search_box']}")
            if not search_box:
                self.logger.error("未找到搜索框元素")
                screenshot_path = os.path.join(ERROR_DIR, f"search_box_not_found_{datetime.now().timestamp()}.jpg")
                self.page.screenshot(path=screenshot_path, timeout=60000)
                return False

            # 输入搜索关键词
            search_box.click()
            search_box.fill("")  # 清空输入框
            search_box.fill(keyword)
            time.sleep(0.5)

            # 点击搜索按钮
            search_button = self._safe_query_selector(f"xpath={self.search_selectors['search_button']}")
            if not search_button:
                self.logger.error("未找到搜索按钮元素")
                screenshot_path = os.path.join(ERROR_DIR, f"search_btn_not_found_{datetime.now().timestamp()}.jpg")
                self.page.screenshot(path=screenshot_path, timeout=60000)
                return False

            search_button.click()
            time.sleep(1)

            # 处理验证码
            if not self.check_and_handle_captcha():
                self.logger.error("验证码处理失败，搜索中断")
                return False

            # 【核心优化点3：验证码通过后检测频繁查询提示（唯一触发点）】
            if not self.check_and_handle_frequent_query():
                self.logger.error("处理频繁查询提示失败，搜索中断")
                return False

            # 【核心优化点4：验证码通过后执行登录检测（唯一触发点）】
            if not self.wait_for_login_complete():
                self.logger.error("登录未完成，无法继续")
                return False

            time.sleep(random.uniform(1, 1.5))

            # 等待页面响应
            if not self._wait_for_navigation_complete():
                self.logger.warning("搜索后导航未完成")
                return False

            # 处理搜索结果，传入公司名称用于命名
            if not self.handle_search_results(keyword, company_name):
                self.logger.warning("处理搜索结果失败，继续下一个关键词")



            self.logger.info(f"搜索操作完成: {keyword} -> {company_name}")

            # 检查是否需要切换代理
            self._check_and_switch_proxy()

            return True

        except Exception as e:
            self.logger.error(f"搜索操作失败: {e}")
            screenshot_path = os.path.join(ERROR_DIR, f"search_error_{datetime.now().timestamp()}.jpg")
            self.page.screenshot(path=screenshot_path, timeout=60000)
            return False

    def read_queries_from_excel(self, file_path="queries.xlsx", sheet_name="Sheet1"):
        """从Excel文件读取查询数据，只处理Status为0或空的记录"""
        try:
            self.logger.info(f"尝试从Excel文件读取查询内容: {file_path}")

            if not os.path.exists(file_path):
                self.logger.error(f"Excel文件不存在: {file_path}")
                self.logger.error("请在当前目录创建queries.xlsx文件，其中包含需要查询的公司信息")
                return [], None

            # 读取Excel文件
            df = pd.read_excel(file_path, sheet_name=sheet_name)

            # 检查必要的列是否存在
            required_columns = ["公司名称", "征信代码"]
            for col in required_columns:
                if col not in df.columns:
                    self.logger.error(f"Excel文件中未找到必要的列: {col}")
                    return [], None

            # 检查并添加Status列
            if "Status" not in df.columns:
                self.logger.info("Excel文件中未找到Status列，将自动创建并初始化为空")
                df["Status"] = ""

            # 提取数据，只处理Status为0或空的记录
            queries = []
            for index, row in df.iterrows():
                # 检查状态，只处理状态为0或空的记录
                status = row["Status"]
                if pd.notna(status) and str(status).strip() not in ["", "0", "0.0"]:
                    self.logger.info(f"行 {index + 1} 状态为 {status}，跳过处理")
                    continue

                company_name = row["公司名称"]
                credit_code = row["征信代码"]

                # 确保这两个字段不为空
                if pd.notna(company_name) and pd.notna(credit_code):
                    queries.append({
                        "index": index,
                        "company_name": str(company_name).strip(),
                        "credit_code": str(credit_code).strip()
                    })
                else:
                    self.logger.warning(f"行 {index + 1} 中存在空值，已跳过")

            self.logger.info(f"成功从Excel读取 {len(queries)} 条待处理查询数据")
            return queries, df

        except Exception as e:
            self.logger.error(f"读取Excel文件时出错: {str(e)}")
            self.logger.info("请确保已安装pandas和openpyxl库，可使用命令安装: pip install pandas openpyxl")
            return [], None

    def save_updated_excel(self, df, file_path="queries.xlsx", sheet_name="Sheet1"):
        """保存更新后的Excel文件，包含Status信息"""
        try:
            # 创建一个临时文件，避免覆盖原始文件时出错
            temp_file = f"{os.path.splitext(file_path)[0]}.tmp.xlsx"
            df.to_excel(temp_file, sheet_name=sheet_name, index=False, engine='openpyxl')

            # 如果临时文件保存成功，替换原始文件
            if os.path.exists(temp_file):
                if os.path.exists(file_path):
                    os.remove(file_path)
                os.rename(temp_file, file_path)
                self.logger.info(f"已更新并保存Excel文件: {file_path}")
                return True
            else:
                self.logger.error("临时文件创建失败，未能保存更新")
                return False

        except Exception as e:
            self.logger.error(f"保存Excel文件时出错: {str(e)}")
            return False

    # Cookie管理方法（保持不变）
    def get_cookies(self):
        return self.context.cookies()

    def save_cookies_to_file(self, file_path=COOKIES_PATH):
        self.cookies = self.get_cookies()
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(self.cookies, f, ensure_ascii=False, indent=4)
        self.logger.info(f"Cookies已保存到: {file_path}")
        # 保存cookies时认为登录状态有效
        self.login_completed = True

    def load_cookies_from_file(self, file_path=COOKIES_PATH):
        if os.path.exists(file_path):
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    self.cookies = json.load(f)
                self.context.add_cookies(self.cookies)
                self.logger.info(f"已加载Cookies: {file_path}")
                # 如果加载了cookies，认为登录已完成
                self.login_completed = True
                return True
            except Exception as e:
                self.logger.error(f"加载Cookies失败: {e}")
        self.logger.warning("未找到Cookies文件，将使用新会话")
        self.login_completed = False
        return False

    def close(self):
        """关闭爬虫资源"""
        self.browser.close()
        self.playwright.stop()
        self.logger.info("浏览器已关闭")
        self.logger.info("===== 程序结束 =====")


if __name__ == "__main__":
    # 配置参数
    USE_PROXY = False  # 根据需要启用代理
    CHAOJIYING_USER = ""
    CHAOJIYING_PWD = ""
    SOFT_ID = ""
    CODE_TYPE = 

    AI_API_KEY = ""  # API密钥
    

    # 初始化爬虫实例
    crawler = CodsCrawler(
        headless=False,  # 保持False以便观察窗口行为
        use_proxy=USE_PROXY,
        proxy_pool=PROXY_POOL,
        chaojiying_user=CHAOJIYING_USER,
        chaojiying_pwd=CHAOJIYING_PWD,
        soft_id=SOFT_ID,
        codetype=CODE_TYPE,
        ai_api_key=AI_API_KEY
    )

    try:
        # 读取账号池（从Excel文件）
        if not crawler.read_accounts_from_excel():
            crawler.logger.error("无法读取账号池，程序退出")
            exit(1)

        # 获取第一个可用账号
        if not crawler.get_next_available_account():
            crawler.logger.error("没有可用账号，程序退出")
            exit(1)

        # 加载Cookies（如果有）
        crawler.load_cookies_from_file()

        # 访问目标页面
        if not crawler.visit_target_page():
            crawler.logger.error("无法访问目标页面，程序退出")
            exit(1)

        # 从Excel读取查询数据（只会处理Status为0或空的记录）
        queries, df = crawler.read_queries_from_excel()

        # 检查查询数据
        if not queries or df is None:
            crawler.logger.warning("未从Excel文件读取到有效数据，程序退出")
            exit(1)

        # 遍历查询
        for i, query in enumerate(queries):
            company_name = query["company_name"]
            credit_code = query["credit_code"]
            row_index = query["index"]

            crawler.logger.info(f"\n===== 开始搜索 {i + 1}/{len(queries)}: {credit_code} -> {company_name} =====")

            # 执行搜索
            success = crawler.search_on_target(credit_code, company_name)

            # 更新查询状态
            df.at[row_index, "Status"] = 1 if success else 0
            crawler.save_updated_excel(df)  # 每次查询后保存状态

            # 控制查询速度
            time.sleep(random.uniform(0.5, 1))

            # 返回搜索页面（如果不是最后一个查询）
            if i < len(queries) - 1:
                if not crawler.return_to_search_page():
                    crawler.logger.warning("无法返回搜索页面，尝试重新访问")
                    if not crawler.visit_target_page():
                        crawler.logger.error("重新访问目标页面失败，程序退出")
                        exit(1)

            # 随机延迟，避免过于频繁
            time.sleep(random.uniform(1, 2))

        # 最终保存状态和Cookies
        crawler.save_updated_excel(df)
        crawler.save_cookies_to_file()

    except Exception as e:
        crawler.logger.error(f"程序运行出错: {e}")
        # 出错时保存已更新的状态
        if 'df' in locals() and df is not None:
            crawler.save_updated_excel(df)
        # 保存账号状态
        crawler.save_accounts_to_excel()
    finally:
        crawler.close()
