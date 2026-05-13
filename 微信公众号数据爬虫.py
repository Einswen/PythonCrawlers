from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
from bs4 import BeautifulSoup
import pandas as pd
from datetime import datetime, date
import time
import re


class WeChatMPPlaywrightCrawler:
    def __init__(self, start_date, end_date):
        """
        初始化Playwright爬虫（恢复原始选择器+超出范围自动停止）
        :param start_date: 统计开始日期（格式：YYYY-MM-DD）
        :param end_date: 统计结束日期（格式：YYYY-MM-DD）
        """
        # 日期格式转换（统一为datetime对象）
        self.start_date = self.parse_date(start_date)
        self.end_date = self.parse_date(end_date)
        self.current_year = date.today().year  # 无年份时默认当前年份
        self.all_articles = []  # 存储所有符合条件的文章数据
        self.should_stop_crawl = False  # 停止爬取标志位
        self.playwright = None
        self.browser = None
        self.page = None

    @staticmethod
    def parse_date(date_str):
        """将字符串日期（YYYY-MM-DD）转换为datetime对象"""
        try:
            return datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            raise Exception(f"日期格式错误！请使用 YYYY-MM-DD 格式，当前输入：{date_str}")

    @staticmethod
    def clean_number(num_str):
        """清理数字字符串：去除逗号，转换为int"""
        if not num_str or not isinstance(num_str, str):
            return 0
        # 去除所有非数字字符（保留负号，但这里数据都是非负的）
        cleaned = re.sub(r"[^\d]", "", num_str.strip())
        return int(cleaned) if cleaned else 0

    def convert_page_date(self, date_text):
        """
        优化日期转换：支持两种格式
        1. YYYY年MM月DD日（如“2024年11月28日”）
        2. MM月DD日（如“11月16日”）
        跳过带星期几的日期
        """
        # 跳过包含“星期”的日期
        if "星期" in date_text:
            return None

        # 匹配“YYYY年MM月DD日”格式（优先）
        pattern1 = r"(\d{4})年(\d{1,2})月(\d{1,2})日"
        match1 = re.search(pattern1, date_text.strip())
        if match1:
            year = int(match1.group(1))
            month = int(match1.group(2))
            day = int(match1.group(3))
        else:
            # 匹配“MM月DD日”格式
            pattern2 = r"(\d{1,2})月(\d{1,2})日"
            match2 = re.search(pattern2, date_text.strip())
            if not match2:
                return None
            year = self.current_year  # 无年份时默认当前年份
            month = int(match2.group(1))
            day = int(match2.group(2))

        try:
            return datetime(year, month, day)
        except ValueError:
            print(f"日期转换失败：{date_text}")
            return None

    def is_date_in_range(self, article_date):
        """判断文章日期是否在目标时间范围内（超出则触发停止）"""
        if not article_date:
            return False
        # 核心：文章日期早于起始日期，触发停止
        if article_date < self.start_date:
            self.should_stop_crawl = True
            print(f"\n⚠️  检测到文章日期（{article_date.strftime('%Y-%m-%d')}）早于起始日期（{self.start_date.strftime('%Y-%m-%d')}）")
            print("📌 后续文章均超出时间范围，将自动停止爬取并保存数据...")
            return False
        return self.start_date <= article_date <= self.end_date

    def save_excel(self):
        """保存已采集数据到Excel"""
        if self.all_articles:
            df = pd.DataFrame(self.all_articles)
            columns_order = ["发布日期", "文章标题", "阅读数", "点赞数", "分享数", "推荐数", "评论数", "文章链接"]
            df = df[columns_order]

            excel_filename = f"公众号文章数据_{self.start_date.strftime('%Y%m%d')}_{self.end_date.strftime('%Y%m%d')}.xlsx"
            df.to_excel(excel_filename, index=False, engine="openpyxl")
            print(f"\n🎉 数据保存完成！共采集 {len(self.all_articles)} 条文章数据")
            print(f"📁 Excel文件已保存为：{excel_filename}")
            print("⚠️  注意：数据可能包含重复项，请在Excel中手动去重（推荐按「文章标题+发布日期」去重）")

            # 打印汇总信息
            total_view = df["阅读数"].sum()
            total_like = df["点赞数"].sum()
            total_share = df["分享数"].sum()
            total_recommend = df["推荐数"].sum()
            total_comment = df["评论数"].sum()
            print("\n" + "=" * 60)
            print(f"统计汇总（{self.start_date.strftime('%Y-%m-%d')} 至 {self.end_date.strftime('%Y-%m-%d')}）")
            print(f"总数据条数：{len(self.all_articles)} 条（含重复）")
            print(f"总阅读数：{total_view:,} 次")
            print(f"总点赞数：{total_like:,} 次")
            print(f"总分享数：{total_share:,} 次")
            print(f"总推荐数：{total_recommend:,} 次")
            print(f"总评论数：{total_comment:,} 条")
            print("=" * 60)
        else:
            print("\n⚠️  未采集到符合时间范围的文章数据，无需保存Excel文件！")

    def parse_single_page(self):
        """解析当前页面的文章数据（恢复原始选择器）"""
        if self.should_stop_crawl:
            return False

        try:
            # 等待页面核心元素加载完成
            self.page.wait_for_selector("a.weui-desktop-mass-appmsg__title", timeout=15000)
            time.sleep(1.5)
            print("页面核心元素加载完成，开始解析...")
        except PlaywrightTimeoutError:
            print("页面加载超时，未找到文章标题元素")
            return False

        # 获取页面HTML并解析
        page_source = self.page.content()
        soup = BeautifulSoup(page_source, "html.parser")

        # 【恢复原始选择器】和最初版本一致，不做任何过滤优化
        article_items = soup.find_all(
            lambda tag: tag.name == "div"
                        and tag.find("a", class_="weui-desktop-mass-appmsg__title")
                        and tag.find("em", class_="weui-desktop-mass__time")
                        and tag.find("div", class_="weui-desktop-mass-media__data-list")
        )

        if not article_items:
            print("当前页面未找到匹配的文章项，尝试备用选择器...")
            article_items = soup.find_all("div", class_=re.compile(r"weui-desktop-mass__item|weui-desktop-media__item"))

        print(f"当前页面找到 {len(article_items)} 个文章项")

        for idx, item in enumerate(article_items, 1):
            if self.should_stop_crawl:
                print(f"\n🛑 已触发停止条件，停止解析当前页面剩余文章...")
                break

            try:
                print(f"\n正在解析第 {idx} 个文章项...")
                # 1. 文章标题
                title_elem = item.find("a", class_="weui-desktop-mass-appmsg__title")
                title = title_elem.find("span").get_text(strip=True) if (title_elem and title_elem.find("span")) else "无标题"
                print(f"文章标题：{title}")

                # 2. 文章链接
                link = title_elem["href"] if (title_elem and "href" in title_elem.attrs) else "无链接"

                # 3. 发布日期
                date_elem = item.find("em", class_="weui-desktop-mass__time")
                date_text = date_elem.get_text(strip=True) if date_elem else ""
                print(f"原始发布日期：{date_text}")
                article_date = self.convert_page_date(date_text)
                if not article_date:
                    print(f"❌ 跳过：日期格式异常（{date_text}）")
                    continue
                date_str = article_date.strftime("%Y-%m-%d")
                print(f"转换后日期：{date_str}")

                # 4. 判断日期范围（超出则触发停止）
                if not self.is_date_in_range(article_date):
                    print(f"❌ 跳过：日期不在范围内（{date_str}）")
                    continue

                # 5. 阅读数
                data_list = item.find("div", class_="weui-desktop-mass-media__data-list")
                view_count = 0
                if data_list:
                    view_wrp = data_list.find("div", class_="weui-desktop-tooltip__wrp", string=re.compile("阅读人数"))
                    view_elem = view_wrp.find("div", class_="appmsg-view") if view_wrp else data_list.find("div", class_="appmsg-view")
                    if view_elem:
                        view_span = view_elem.find("span", class_="weui-desktop-mass-media__data__inner")
                        if view_span:
                            view_count = self.clean_number(view_span.get_text(strip=True))

                # 6. 点赞数
                like_count = 0
                if data_list:
                    like_elem = data_list.find("div", class_="appmsg-like")
                    if like_elem:
                        like_span = like_elem.find("span", class_="weui-desktop-mass-media__data__inner")
                        like_count = self.clean_number(like_span.get_text(strip=True)) if like_span else 0

                # 7. 分享数
                share_count = 0
                if data_list:
                    share_elem = data_list.find("div", class_="appmsg-share")
                    if share_elem:
                        share_span = share_elem.find("span", class_="weui-desktop-mass-media__data__inner")
                        share_count = self.clean_number(share_span.get_text(strip=True)) if share_span else 0

                # 8. 推荐数
                recommend_count = 0
                if data_list:
                    recommend_elem = data_list.find("div", class_="appmsg-haokan")
                    if recommend_elem:
                        recommend_span = recommend_elem.find("span", class_="weui-desktop-mass-media__data__inner")
                        recommend_count = self.clean_number(recommend_span.get_text(strip=True)) if recommend_span else 0

                # 9. 评论数（保留之前的修复，确保能正确读取）
                comment_count = 0
                if data_list:
                    comment_elem = data_list.find("span", class_="appmsg-comment")
                    if comment_elem:
                        js_comment_elem = comment_elem.find("span", class_="js_comment_info")
                        if js_comment_elem:
                            comment_link = js_comment_elem.find("span", class_="weui-desktop-link")
                            if comment_link:
                                comment_count = self.clean_number(comment_link.get_text(strip=True))
                            else:
                                comment_count = self.clean_number(js_comment_elem.get_text(strip=True))
                        else:
                            comment_link = comment_elem.find("span", class_="weui-desktop-link")
                            if comment_link:
                                comment_count = self.clean_number(comment_link.get_text(strip=True))

                # 打印解析结果
                print(f"解析结果：阅读={view_count}，点赞={like_count}，分享={share_count}，推荐={recommend_count}，评论={comment_count}")

                # 添加到结果集（不做去重，后续手动处理）
                article_data = {
                    "发布日期": date_str,
                    "文章标题": title,
                    "文章链接": link,
                    "阅读数": view_count,
                    "点赞数": like_count,
                    "分享数": share_count,
                    "推荐数": recommend_count,
                    "评论数": comment_count
                }
                self.all_articles.append(article_data)
                print(f"✅ 已采集：{date_str} - {title}")

            except Exception as e:
                print(f"解析第 {idx} 个文章项失败：{str(e)}")
                continue

        print(f"\n当前页面解析完成，累计采集文章数据：{len(self.all_articles)} 条")
        return True

    def click_next_page(self):
        """点击下一页按钮"""
        if self.should_stop_crawl:
            return False

        try:
            # 精准匹配下一页按钮
            next_btn = self.page.locator(
                'a.weui-desktop-btn.weui-desktop-btn_default.weui-desktop-btn_mini:has-text("下一页")'
            )
            next_btn.wait_for(state="visible", timeout=5000)

            if not next_btn.is_enabled():
                print("下一页按钮已禁用，已到达最后一页")
                return False

            # 滚动到按钮位置并点击
            self.page.evaluate("(elem) => { elem.scrollIntoView({block: 'center'}); }", next_btn.element_handle())
            time.sleep(0.8)
            print("点击下一页按钮...")
            next_btn.click()

            # 等待页面加载完成
            self.page.wait_for_load_state("networkidle", timeout=15000)
            time.sleep(1)
            return True
        except PlaywrightTimeoutError:
            print("未找到下一页按钮或按钮不可见，已到达最后一页")
            return False
        except Exception as e:
            print(f"点击下一页失败：{str(e)}")
            return False

    def run(self):
        """启动爬虫"""
        try:
            # 初始化Playwright和浏览器
            self.playwright = sync_playwright().start()
            self.browser = self.playwright.chromium.launch(
                headless=False,
                args=["--start-maximized"],
                slow_mo=100
            )
            self.page = self.browser.new_page()
            self.page.set_viewport_size({"width": 1920, "height": 1080})

            # 1. 打开登录页面
            login_url = "https://mp.weixin.qq.com/cgi-bin/appmsgpublish?sub=list&begin=0&count=10&token=217595070&lang=zh_CN"
            print(f"正在打开登录页面：{login_url}")
            self.page.goto(login_url, timeout=60000)

            # 2. 等待用户扫码登录
            print("\n⚠️  请在30秒内完成扫码登录！")
            print("⚠️  登录成功后，请手动导航到目标文章列表页")
            time.sleep(30)

            # 3. 等待用户确认
            input("\n✅ 请确认已导航到目标文章列表页，按回车键开始爬取...")

            # 4. 循环爬取
            page_num = 1
            while True:
                if self.should_stop_crawl:
                    break

                print(f"\n{'=' * 50}")
                print(f"正在爬取第 {page_num} 页")
                print(f"{'=' * 50}")

                if not self.parse_single_page():
                    break

                if not self.click_next_page():
                    break

                page_num += 1

            # 5. 保存数据
            print("\n" + "=" * 50)
            print("🛑 爬取停止，开始保存已采集数据...")
            self.save_excel()

        except Exception as e:
            print(f"\n❌ 爬虫运行失败：{str(e)}")
            import traceback
            traceback.print_exc()
            # 异常时也保存已采集数据
            print("\n⚠️  异常停止，尝试保存已采集的数据...")
            self.save_excel()
        finally:
            # 关闭浏览器
            if self.browser:
                self.browser.close()
            if self.playwright:
                self.playwright.stop()
            print("\n🔌 浏览器已关闭")


if __name__ == "__main__":
    # -------------------------- 配置参数（可修改） --------------------------
    START_DATE = "2024-11-01"  # 起始日期
    END_DATE = "2025-10-31"    # 结束日期
    # ------------------------------------------------------------------------------

    print("=" * 60)
    print("📱 微信公众号文章数据爬虫（简化版）")
    print("=" * 60)
    print(f"📅 爬取时间范围：{START_DATE} 至 {END_DATE}")
    print("⚠️  恢复原始选择器，数据可能含重复项，后续需手动去重")
    print("=" * 60)
    crawler = WeChatMPPlaywrightCrawler(
        start_date=START_DATE,
        end_date=END_DATE
    )
    crawler.run()