from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError, Page
import time
import random
import json
import os
import requests
from datetime import datetime, timedelta
import pandas as pd

# 目录结构定义
SRC_DIR = "src"
LOG_DIR = os.path.join(SRC_DIR, "logs")
ERROR_DIR = os.path.join(SRC_DIR, "error")
OUTPUT_DIR = "output"
COOKIES_PATH = os.path.join(SRC_DIR, "ip_cookies.json")
PROXY_PATH = os.path.join(SRC_DIR, "current_proxy.txt")  # 保存当前代理的文件
EXCEL_PATH = "查询列表.xlsx"

# 代理相关配置
PROXY_API_URL = "https://exclusive.proxy.qg.net/replace?key=837A6259&num=1&area=&isp=0&format=txt&seq=\r\n&distinct=false&keep_alive=1440"
PROXY_AUTH_KEY = ""
PROXY_AUTH_PWD = ""

# 确保必要目录存在
os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(ERROR_DIR, exist_ok=True)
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


class TrademarkCrawler:
    def __init__(self, headless=False, use_proxy=True, cookie_ttl_days=7):
        # 初始化日志
        self.logger = Logger()
        self.logger.info("===== 程序启动 =====")

        # Cookie有效期设置（天）
        self.cookie_ttl_days = cookie_ttl_days

        # 核心配置 - 固定页面URL
        self.URLS = {
            "login": "https://cas.sbj.cnipa.gov.cn/cas/login?service=https://wcjs.sbj.cnipa.gov.cn/cas/login",
            "home": "https://wcjs.sbj.cnipa.gov.cn/home",
            "query": "https://wcjs.sbj.cnipa.gov.cn/sgtmi",  # 商标综合查询页
            "results": "https://wcjs.sbj.cnipa.gov.cn/list",  # 结果列表页
            "detail": "https://wcjs.sbj.cnipa.gov.cn/detail"  # 详情页
        }

        # 元素选择器 - 统一管理
        self.SELECTORS = {
            "login_username": '//input[@id="username"]',
            "login_password": '//input[@id="password"]',
            "login_submit": '//button[contains(@type, "submit")]',
            "query_tab": '//p[text()="商标综合查询"]',
            "reg_code_input": '(//input[contains(@class, "input") and @data-v-4a2105ca and @type="text"])[2]',
            "query_submit": '//input[@data-v-4a2105ca and @data-loading-text="查询" and @type="button" and @value="查询" and @class="bottona bottonb"]',
            "no_results": '//td[@data-v-1077e794="" and @colspan="7" and @align="center" and text()="没有检索到结果！"]',
            "first_result": '(//a[@data-v-1077e794 and @href="javascript:void(0);" and @title="点击查看" and @class="ng-binding" and .//img])[1]',
            "trademark_id": '//div[contains(text(), "商标号")]/following-sibling::div',
            "trademark_status": '//div[@data-v-3ede17ba and contains(@style, "float: left; margin-top: 20px;")]',
            "back_button": '//button[contains(text(), "返回")]'
        }

        # 状态管理
        self.state = {
            "current_page": None,
            "browser": None,
            "context": None,
            "page": None,
            "playwright": None,
            "use_proxy": use_proxy,
            "current_proxy": None,
            "timeout": 15000,  # 基础超时时间
            "retry_count": 3  # 基础重试次数
        }

        # 处理代理
        self._setup_proxy()

        # 初始化Playwright和浏览器
        self._init_playwright()

        # 尝试加载Cookies
        self._load_cookies()

    def _setup_proxy(self):
        """设置代理：先尝试加载本地代理，验证失败则获取新代理"""
        if not self.state["use_proxy"]:
            self.logger.info("未启用代理模式")
            return

        # 尝试加载本地代理
        proxy = self._load_proxy()
        if proxy:
            self.logger.info(f"成功加载本地代理: {proxy}")
            # 验证代理
            if self._verify_proxy(proxy):
                self.state["current_proxy"] = proxy
                self.logger.info("代理验证成功")
                return
            else:
                self.logger.warning("代理验证失败，尝试获取新代理")

        # 获取新代理
        new_proxy = self._fetch_new_proxy()
        if new_proxy:
            if self._verify_proxy(new_proxy):
                self.state["current_proxy"] = new_proxy
                self._save_proxy(new_proxy)
                self.logger.info(f"获取并保存新代理: {new_proxy}")
            else:
                self.logger.warning("新获取的代理验证失败，禁用代理")
                self.state["use_proxy"] = False
        else:
            self.logger.warning("无法获取新代理，将禁用代理")
            self.state["use_proxy"] = False

    def _load_proxy(self):
        """从本地文件加载代理"""
        try:
            if os.path.exists(PROXY_PATH):
                with open(PROXY_PATH, "r", encoding="utf-8") as f:
                    proxy = f.read().strip()
                    if proxy and ":" in proxy:
                        return proxy
            self.logger.info("本地代理文件不存在或内容无效")
            return None
        except Exception as e:
            self.logger.error(f"加载代理失败: {str(e)}")
            return None

    def _save_proxy(self, proxy):
        """将代理保存到本地文件"""
        try:
            with open(PROXY_PATH, "w", encoding="utf-8") as f:
                f.write(proxy)
            self.logger.info(f"代理已保存到 {PROXY_PATH}")
            return True
        except Exception as e:
            self.logger.error(f"保存代理失败: {str(e)}")
            return False

    def _fetch_new_proxy(self):
        """从API获取新代理"""
        try:
            self.logger.info(f"从API获取新代理: {PROXY_API_URL}")

            # 设置请求头，包含验证信息
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/139.0.0.0 Safari/537.36",
                "Authkey": PROXY_AUTH_KEY,
                "Authpwd": PROXY_AUTH_PWD
            }

            response = requests.get(PROXY_API_URL, headers=headers, timeout=10)
            if response.status_code == 200:
                proxy = response.text.strip()
                if proxy and ":" in proxy:
                    return proxy
                self.logger.warning(f"API返回无效代理: {proxy}")
            else:
                self.logger.error(f"获取代理失败，状态码: {response.status_code}")
            return None
        except Exception as e:
            self.logger.error(f"获取代理时发生错误: {str(e)}")
            return None

    def _verify_proxy(self, proxy):
        """验证代理是否有效"""
        try:
            self.logger.info(f"验证代理: {proxy}")

            # 使用代理访问一个简单的网站进行验证
            proxies = {
                "http": f"http://{PROXY_AUTH_KEY}:{PROXY_AUTH_PWD}@{proxy}",
                "https": f"https://{PROXY_AUTH_KEY}:{PROXY_AUTH_PWD}@{proxy}"
            }

            # 尝试访问百度验证代理有效性
            response = requests.get("https://www.baidu.com", proxies=proxies, timeout=10)
            return response.status_code == 200
        except Exception as e:
            self.logger.warning(f"代理验证失败: {str(e)}")
            return False

    def _init_playwright(self):
        """初始化Playwright和浏览器 - 固定流程"""
        try:
            # 启动Playwright
            self.state["playwright"] = sync_playwright().start()

            # 浏览器启动参数
            launch_args = [
                "--start-maximized",
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage"
            ]

            # 代理配置（如果启用）
            if self.state["use_proxy"] and self.state["current_proxy"]:
                # 构建代理字符串
                proxy_str = f"http://{PROXY_AUTH_KEY}:{PROXY_AUTH_PWD}@{self.state['current_proxy']}"
                launch_args.append(f"--proxy-server={self.state['current_proxy']}")
                self.logger.info(f"使用代理: {self.state['current_proxy']}")

            # 启动浏览器
            self.state["browser"] = self.state["playwright"].chromium.launch(
                headless=False,
                args=launch_args,
                ignore_default_args=["--enable-automation"]
            )

            # 创建上下文
            context_options = {
                "viewport": {"width": 1920, "height": 1080},
                "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/139.0.0.0 Safari/537.36",
                "java_script_enabled": True,
                "ignore_https_errors": True
            }

            # 代理认证（如果需要）
            if self.state["use_proxy"] and self.state["current_proxy"]:
                context_options["proxy"] = {
                    "server": f"http://{self.state['current_proxy']}",
                    "username": PROXY_AUTH_KEY,
                    "password": PROXY_AUTH_PWD
                }

            self.state["context"] = self.state["browser"].new_context(**context_options)

            # 隐藏自动化痕迹
            self.state["context"].add_init_script("""
                Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
                Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh']});
                delete window.chrome;
            """)

            # 创建单页面并设置链接在当前页打开
            self.state["page"] = self.state["context"].new_page()
            self.state["page"].on("response", lambda response: setattr(self, 'last_response', response))

            # 强制所有链接在当前页面打开
            self.state["page"].add_init_script("""
                // 拦截所有a标签点击事件
                document.addEventListener('click', function(e) {
                    const anchor = e.target.closest('a');
                    if (anchor && anchor.target === '_blank') {
                        anchor.target = '_self'; // 改为在当前页打开
                    }
                }, true);

                // 重写window.open方法，强制在当前页打开
                window.open = function(url) {
                    window.location.href = url;
                    return window;
                };
            """)

            self.logger.info("Playwright初始化完成（单标签页模式）")
            return True

        except Exception as e:
            self.logger.error(f"Playwright初始化失败: {str(e)}")
            self.close()
            return False

    def _save_cookies(self):
        """保存当前会话的Cookies到文件"""
        try:
            if not self.state["context"]:
                self.logger.error("无法保存Cookies，上下文不存在")
                return False

            # 获取当前Cookies
            cookies = self.state["context"].cookies()

            # 添加保存时间，用于过期检查
            cookie_data = {
                "saved_at": datetime.now().isoformat(),
                "cookies": cookies
            }

            # 保存到文件
            with open(COOKIES_PATH, "w", encoding="utf-8") as f:
                json.dump(cookie_data, f, ensure_ascii=False, indent=2)

            self.logger.info(f"Cookies已保存到 {COOKIES_PATH}")
            return True

        except Exception as e:
            self.logger.error(f"保存Cookies失败: {str(e)}")
            return False

    def _load_cookies(self):
        """从文件加载Cookies并应用到当前会话"""
        try:
            # 检查Cookies文件是否存在
            if not os.path.exists(COOKIES_PATH):
                self.logger.info("Cookies文件不存在，将使用新会话")
                return False

            # 读取Cookies数据
            with open(COOKIES_PATH, "r", encoding="utf-8") as f:
                cookie_data = json.load(f)

            # 检查Cookies是否过期
            saved_time = datetime.fromisoformat(cookie_data["saved_at"])
            if datetime.now() - saved_time > timedelta(days=self.cookie_ttl_days):
                self.logger.info(f"Cookies已过期（超过{self.cookie_ttl_days}天），将使用新会话")
                os.remove(COOKIES_PATH)  # 删除过期Cookies
                return False

            # 应用Cookies到上下文
            if self.state["context"] and cookie_data.get("cookies"):
                self.state["context"].add_cookies(cookie_data["cookies"])
                self.logger.info(f"已从 {COOKIES_PATH} 加载Cookies")
                return True

            self.logger.warning("无法应用Cookies，上下文未初始化")
            return False

        except Exception as e:
            self.logger.error(f"加载Cookies失败: {str(e)}")
            # 尝试删除损坏的Cookies文件
            if os.path.exists(COOKIES_PATH):
                try:
                    os.remove(COOKIES_PATH)
                    self.logger.info("已删除损坏的Cookies文件")
                except:
                    pass
            return False

    def _navigate_to(self, target_url, wait_for_load=True):
        """导航到指定URL - 统一导航逻辑"""
        if not self.state["page"] or self.state["page"].is_closed():
            self.logger.error("页面已关闭，无法导航")
            return False

        try:
            self.logger.info(f"导航到: {target_url}")
            # 根据wait_for_load参数决定是否等待页面完全加载
            if wait_for_load:
                self.state["page"].goto(target_url, wait_until="load")
            else:
                self.state["page"].goto(target_url, wait_until="commit")  # 只等待到导航提交

            # 更新当前页面状态
            self.state["current_page"] = target_url
            self.logger.info(f"成功导航到: {target_url}")
            return True

        except Exception as e:
            self.logger.error(f"导航失败: {str(e)}")
            # 尝试刷新
            try:
                self.state["page"].reload(timeout=self.state["timeout"])
                self.state["current_page"] = target_url
                return True
            except:
                return False

    def _find_element(self, selector, wait_time=None):
        """查找元素 - 统一元素查找逻辑"""
        if not self.state["page"] or self.state["page"].is_closed():
            self.logger.error("页面已关闭，无法查找元素")
            return None

        wait_time = wait_time or self.state["timeout"]

        try:
            self.logger.debug(f"查找元素: {selector}")
            element = self.state["page"].wait_for_selector(
                selector,
                timeout=wait_time,
                state="visible"
            )
            return element
        except PlaywrightTimeoutError:
            self.logger.warning(f"元素未找到: {selector}")
            return None
        except Exception as e:
            self.logger.error(f"查找元素出错: {str(e)}")
            return None

    def _click_element(self, selector, element_name=None):
        """点击元素 - 统一点击逻辑，增加点击成功日志"""
        # 为元素指定一个友好名称，便于日志阅读
        display_name = element_name if element_name else f"元素({selector})"

        element = self._find_element(selector)
        if not element:
            self.logger.warning(f"无法点击{display_name}，元素未找到")
            return False

        try:
            # 滚动到元素
            element.scroll_into_view_if_needed()
            time.sleep(random.uniform(0.3, 0.8))

            # 点击
            element.click(delay=random.randint(100, 200))
            self.logger.info(f"成功点击{display_name}")  # 增加点击成功日志
            time.sleep(random.uniform(0.5, 1.0))
            return True
        except Exception as e:
            self.logger.error(f"点击{display_name}失败: {str(e)}")
            return False

    def _fill_input(self, selector, value):
        """填写输入框 - 统一输入逻辑"""
        element = self._find_element(selector)
        if not element:
            return False

        try:
            # 清空并填写
            element.fill("")
            time.sleep(random.uniform(0.2, 0.5))

            # 模拟真实输入
            for char in str(value):
                element.type(char, delay=random.randint(50, 100))

            self.logger.debug(f"填写元素 {selector}: {value}")
            time.sleep(random.uniform(0.3, 0.6))
            return True
        except Exception as e:
            self.logger.error(f"填写元素失败: {str(e)}")
            return False

    def _check_page_status(self, target_page):
        """检查当前页面是否为目标页面"""
        if not self.state["page"] or self.state["page"].is_closed():
            return False

        current_url = self.state["page"].url
        return target_page in current_url

    def _reset_to_query_page(self):
        """重置到查询页面 - 固定重置流程"""
        self.logger.info("重置到查询页面")

        # 流程：首页 -> 综合查询
        if not self._check_page_status(self.URLS["home"]):
            # 返回主页时不检查加载状态
            if not self._navigate_to(self.URLS["home"], wait_for_load=False):
                self.logger.error("无法导航到首页")
                return False

        # 点击综合查询，增加元素名称参数
        if not self._click_element(self.SELECTORS["query_tab"], "综合查询标签"):
            self.logger.error("无法点击综合查询标签")
            return False

        # 验证是否到达查询页面
        if not self._check_page_status(self.URLS["query"]):
            self.logger.error("未到达查询页面")
            return False

        self.logger.info("成功重置到查询页面")
        return True

    def _check_no_results(self):
        """检查是否无结果 - 统一检查逻辑"""
        if not self._check_page_status(self.URLS["results"]):
            self.logger.error("不在结果页面，无法检查无结果状态")
            return False

        element = self._find_element(self.SELECTORS["no_results"], wait_time=5000)
        return element is not None

    # ------------------------------
    # 核心业务流程
    # ------------------------------
    def login(self):
        """登录流程 - 先尝试使用Cookies自动登录，失败则手动登录"""
        # 1. 尝试使用Cookies自动登录
        self.logger.info("尝试使用保存的Cookies自动登录...")
        if self._navigate_to(self.URLS["home"]):
            # 检查是否已登录（通过判断是否存在查询标签）
            if self._find_element(self.SELECTORS["query_tab"], wait_time=5000):
                self.logger.info("Cookies自动登录成功")
                return True

        self.logger.info("Cookies自动登录失败，需要手动登录")

        # 2. 导航到登录页
        if not self._navigate_to(self.URLS["login"]):
            return False

        # 3. 等待手动登录
        self.logger.info("请在浏览器中完成登录，登录后按Enter继续...")
        input("登录完成后按Enter继续...")

        # 4. 验证登录成功（导航到首页）
        if not self._navigate_to(self.URLS["home"]):
            self.logger.error("登录后无法导航到首页")
            return False

        # 5. 检查首页元素
        if not self._find_element(self.SELECTORS["query_tab"]):
            self.logger.error("首页未找到综合查询标签")
            return False

        # 6. 登录成功，保存Cookies
        self._save_cookies()

        self.logger.info("手动登录流程完成")
        return True

    def process_single_query(self, reg_code, signature, row_index):
        """处理单个查询 - 固定流程（单标签页模式）"""
        self.logger.info(f"处理查询: 注册号={reg_code}, 签名={signature}")

        # 重置到查询页面
        if not self._reset_to_query_page():
            self.logger.error("无法进入查询页面，跳过该查询")
            return False

        try:
            # 1. 填写注册号
            if not self._fill_input(self.SELECTORS["reg_code_input"], reg_code):
                self.logger.error("无法填写注册号")
                return False

            # 2. 提交查询并等待结果页面加载，增加元素名称参数
            if not self._click_element(self.SELECTORS["query_submit"], "查询提交按钮"):
                self.logger.error("无法提交查询")
                return False

            # 3. 检查结果状态
            if self._check_no_results():
                self.logger.info("查询无结果")
                self.update_query_status(row_index, 2)
                return True

            # 4. 有结果，点击第一个结果（在当前页打开），增加元素名称参数
            if not self._click_element(self.SELECTORS["first_result"], "第一个查询结果"):
                self.logger.error("无法点击第一个结果")
                return False
            
            time.sleep(1)#调节速度，如果出现频繁就调慢一点

            # 等待详情页面加载
            try:
                self.state["page"].wait_for_url(f"*{self.URLS['detail']}*", timeout=self.state["timeout"] * 2)
                self.state["current_page"] = self.URLS["detail"]
                self.logger.info("详情页面已在当前标签页加载")
            except PlaywrightTimeoutError:
                self.logger.error("详情页面加载超时")
                return False
            
            time.sleep(0.5)#调节速度，如果出现频繁就调慢一点
            
            # 5. 截图保存（使用签名命名）
            safe_signature = signature.replace(' ', '_').replace('/', '_').replace('\\', '_') \
                .replace(':', '_').replace('*', '_').replace('?', '_').replace('"', '_') \
                .replace('<', '_').replace('>', '_').replace('|', '_')

            if not safe_signature:
                safe_signature = f"unknown_{reg_code}"

            screenshot_path = os.path.join(OUTPUT_DIR, f"{safe_signature}.jpg")
            self.state["page"].screenshot(path=screenshot_path, full_page=True)
            self.logger.info(f"截图保存: {screenshot_path}")

            # 6. 更新状态为成功
            self.update_query_status(row_index, 1)

            # 7. 返回结果列表页，增加元素名称参数
            self.logger.info(f"查询处理完成: {reg_code}")
            return True

        except Exception as e:
            self.logger.error(f"处理查询出错: {str(e)}")
            return False

    # ------------------------------
    # Excel处理
    # ------------------------------
    def read_queries_from_excel(self):
        """读取Excel查询数据，自动跳过status=1的行（增强版）"""
        try:
            if not os.path.exists(EXCEL_PATH):
                self.logger.error(f"Excel文件不存在: {EXCEL_PATH}")
                return []

            df = pd.read_excel(EXCEL_PATH)

            # 确保status列存在
            if 'status' not in df.columns:
                self.logger.info("添加status列")
                df['status'] = ""
                df.to_excel(EXCEL_PATH, index=False)
                # 重新读取以确保数据一致性
                df = pd.read_excel(EXCEL_PATH)

            # 检查必要列
            required_cols = ['注册码', '签名']
            for col in required_cols:
                if col not in df.columns:
                    self.logger.error(f"Excel缺少必要列: {col}")
                    return []

            # 过滤已处理的记录（status=1）
            queries = []
            skipped_count = 0
            total_rows = len(df)

            self.logger.info(f"开始处理Excel，共{total_rows}行数据")

            for index, row in df.iterrows():
                # 处理状态，确保是字符串并去除空格，增强兼容性
                try:
                    # 尝试多种方式转换状态值
                    status = str(row['status']).strip() if pd.notna(row['status']) else ""
                    # 处理数字类型的1
                    if isinstance(row['status'], (int, float)) and row['status'] == 1:
                        status = "1"
                except:
                    status = ""

                # 详细日志，帮助调试
                self.logger.debug(f"行{index + 1} - 原始status值: {row['status']}, 转换后: {status}")

                # 跳过status=1的行（增强判断条件）
                if status in ["1", "1.0", "完成", "已处理"]:  # 增加常见可能的值
                    self.logger.info(f"跳过已处理记录: 行{index + 1} (status={status})")
                    skipped_count += 1
                    continue

                reg_code = str(row['注册码']).strip() if pd.notna(row['注册码']) else ""
                signature = str(row['签名']).strip() if pd.notna(row['签名']) else ""

                if reg_code:
                    queries.append({
                        'index': index,
                        'reg_code': reg_code,
                        'signature': signature
                    })
                else:
                    self.logger.warning(f"跳过空注册号: 行{index + 1}")

            self.logger.info(
                f"读取完成 - 待处理查询: {len(queries)} 条, 已跳过: {skipped_count} 条, 总记录: {total_rows} 条")
            return queries

        except Exception as e:
            self.logger.error(f"读取Excel失败: {str(e)}", exc_info=True)
            return []

    def update_query_status(self, row_index, status):
        """更新Excel中的查询状态"""
        try:
            if not os.path.exists(EXCEL_PATH):
                self.logger.error(f"Excel文件不存在: {EXCEL_PATH}")
                return False

            df = pd.read_excel(EXCEL_PATH)

            # 确保status列存在
            if 'status' not in df.columns:
                df['status'] = ""

            # 更新状态
            if 0 <= row_index < len(df):
                df.at[row_index, 'status'] = status
                df.to_excel(EXCEL_PATH, index=False)
                self.logger.info(f"更新状态: 行{row_index + 1} -> {status}")
                return True
            else:
                self.logger.error(f"无效行索引: {row_index}")
                return False

        except Exception as e:
            self.logger.error(f"更新状态失败: {str(e)}")
            return False

    # ------------------------------
    # 主流程控制
    # ------------------------------
    def run(self):
        """主运行流程"""
        try:
            # 1. 初始化检查
            if not self.state["playwright"] or not self.state["browser"]:
                self.logger.error("Playwright初始化失败")
                return

            # 2. 登录
            if not self.login():
                self.logger.error("登录失败，程序退出")
                return

            # 3. 读取查询数据
            queries = self.read_queries_from_excel()
            if not queries:
                self.logger.error("没有待处理查询，程序退出")
                return

            # 4. 处理查询
            total = len(queries)
            for i, query in enumerate(queries, 1):
                self.logger.info(f"\n===== 处理第 {i}/{total} 个查询 =====")
                reg_code = query['reg_code']
                signature = query['signature']
                row_index = query['index']

                # 尝试处理，最多重试2次
                success = False
                for retry in range(2):
                    if self.process_single_query(reg_code, signature, row_index):
                        success = True
                        break
                    else:
                        self.logger.warning(f"第 {retry + 1} 次处理失败，重试...")
                        time.sleep(3)

                if not success:
                    self.logger.error(f"查询 {reg_code} 处理失败")

            self.logger.info("\n===== 所有查询处理完成 =====")

        except Exception as e:
            self.logger.error(f"程序运行出错: {str(e)}")
        finally:
            self.close()

    def close(self):
        """资源释放 - 固定关闭流程"""
        self.logger.info("开始释放资源")

        # 关闭页面
        if self.state.get("page") and not self.state["page"].is_closed():
            try:
                self.state["page"].close()
                self.logger.info("页面已关闭")
            except Exception as e:
                self.logger.warning(f"关闭页面出错: {str(e)}")

        # 关闭上下文
        if self.state.get("context"):
            try:
                self.state["context"].close()
                self.logger.info("上下文已关闭")
            except Exception as e:
                self.logger.warning(f"关闭上下文出错: {str(e)}")

        # 关闭浏览器
        if self.state.get("browser"):
            try:
                self.state["browser"].close()
                self.logger.info("浏览器已关闭")
            except Exception as e:
                self.logger.warning(f"关闭浏览器出错: {str(e)}")

        # 关闭Playwright
        if self.state.get("playwright"):
            try:
                self.state["playwright"].stop()
                self.logger.info("Playwright已关闭")
            except Exception as e:
                self.logger.warning(f"关闭Playwright出错: {str(e)}")

        self.logger.info("===== 程序结束 =====")


# ------------------------------
# 程序入口
# ------------------------------
if __name__ == "__main__":
    # 配置
    USE_PROXY = True  # 是否使用代理
    COOKIE_TTL_DAYS = 7  # Cookie有效期（天）

    # 创建爬虫实例
    crawler = TrademarkCrawler(
        headless=False,
        use_proxy=USE_PROXY,
        cookie_ttl_days=COOKIE_TTL_DAYS
    )

    # 运行
    crawler.run()
