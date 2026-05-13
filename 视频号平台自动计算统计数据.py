from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
from datetime import datetime, timedelta
import time
import pandas as pd
import re

def parse_count(count_str):
    """转换数量字符串为数字（处理万、千等单位）"""
    if not count_str or count_str.strip() == '-':
        return 0
    count_str = count_str.strip().replace(',', '')  # 处理千分位逗号
    if '万' in count_str:
        return float(count_str.replace('万', '')) * 10000
    elif '千' in count_str:
        return float(count_str.replace('千', '')) * 1000
    try:
        return int(float(count_str))  # 兼容小数形式
    except:
        return 0

def safe_extract_text(locator, timeout=3000, fallback=""):
    """安全提取文本，带超时和重试"""
    for _ in range(2):  # 重试2次
        try:
            return locator.text_content(timeout=timeout).strip()
        except:
            time.sleep(0.2)
    return fallback

def extract_with_fallback(locator, timeout=3000, fallback=0):
    """提取数字并处理可能的错误"""
    text = safe_extract_text(locator, timeout=timeout, fallback="")
    return parse_count(text) if text else fallback

def parse_date_str(date_str):
    """智能解析日期字符串"""
    # 匹配各种日期格式
    patterns = [
        r'(\d{4})年(\d{1,2})月(\d{1,2})日\s*(\d{1,2}):(\d{1,2})',
        r'(\d{4})-(\d{1,2})-(\d{1,2})\s*(\d{1,2}):(\d{1,2})',
        r'(\d{4})/(\d{1,2})/(\d{1,2})\s*(\d{1,2}):(\d{1,2})'
    ]
    
    for pattern in patterns:
        match = re.search(pattern, date_str)
        if match:
            year, month, day, hour, minute = match.groups()
            return datetime(
                int(year), int(month), int(day), int(hour), int(minute)
            )
    return None

def main():
    # 定义数据存储列表
    data_list = []
    three_months_ago = datetime.now() - timedelta(days=90)
    # 增加缓冲，避免边界日期被过滤
    three_months_ago = three_months_ago - timedelta(days=1)

    with sync_playwright() as p:
        # 优化浏览器启动参数
        browser = p.chromium.launch(
            headless=False,  # 调试时设为False，生产设为True
            args=[
                "--disable-gpu",
                "--disable-extensions",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-images",  # 彻底禁用图片加载
                "--blink-settings=imagesEnabled=false"
            ],
            slow_mo=100  # 减缓操作速度，提高稳定性
        )
        
        # 创建上下文，设置更优的参数
        context = browser.new_context(
            viewport={"width": 1920, "height": 1080},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        page = context.new_page()
        
        # 优化超时设置
        page.set_default_timeout(10000)
        page.set_default_navigation_timeout(20000)
        
        # 阻止加载不必要的资源
        blocked_resources = ["image", "stylesheet", "font", "media"]
        page.route("**/*", lambda route: route.abort() if route.request.resource_type in blocked_resources else route.continue_())

        try:
            # 打开视频号后台
            print("正在打开视频号后台...")
            page.goto(
                "https://channels.weixin.qq.com/platform/post/list?",
                wait_until="networkidle"  # 等待网络空闲
            )
            
            print("请在浏览器中完成登录后按回车继续...")
            input()

            page_number = 1
            max_pages = 50  # 最大页数限制
            no_data_count = 0  # 空页面计数
            
            while page_number <= max_pages and no_data_count < 3:
                print(f"\n=== 正在爬取第{page_number}页数据 ===")
                
                # 等待页面加载完成
                try:
                    # 等待核心元素加载
                    page.wait_for_selector("div.center-info", timeout=15000)
                    # 等待页面完全渲染
                    time.sleep(1.2)
                except PlaywrightTimeoutError:
                    print(f"第{page_number}页加载超时，尝试重新加载...")
                    page.reload(wait_until="networkidle")
                    time.sleep(2)
                    continue
                
                # 获取当前页所有视频条目
                items = page.locator("div.center-info").all()
                if not items:
                    print(f"第{page_number}页未找到视频条目")
                    no_data_count += 1
                    break
                
                print(f"第{page_number}页找到{len(items)}个视频条目")
                current_page_valid = 0  # 当前页有效数据数
                
                # 遍历处理每个条目
                for index, item in enumerate(items):
                    try:
                        # ========== 优化日期提取 ==========
                        date_str = ""
                        # 尝试多个选择器提取日期
                        date_selectors = [
                            "div.post-time span[data-v-2cb4c025]",
                            "div.post-time span",
                            "div.post-time",
                            "//div[contains(@class, 'post-time')]//span[contains(text(), '年')]"
                        ]
                        
                        for selector in date_selectors:
                            try:
                                # 短超时快速尝试
                                date_elem = item.locator(selector)
                                if date_elem.count() > 0:
                                    date_str = safe_extract_text(date_elem, timeout=2000)
                                    if date_str and '年' in date_str:
                                        break
                            except:
                                continue
                        
                        if not date_str:
                            print(f"第{index+1}条：未提取到日期")
                            continue
                        
                        # 解析日期
                        date = parse_date_str(date_str)
                        if not date:
                            print(f"第{index+1}条：日期格式错误 - {date_str}")
                            continue
                        
                        # 过滤三个月前的数据
                        if date < three_months_ago:
                            print(f"第{index+1}条：日期{date_str}超过三个月，跳过")
                            # 如果当前页出现过期数据，后续条目也都是更早的，直接跳出
                            if index > 0:
                                no_data_count = 3  # 触发退出
                            break
                        
                        # ========== 提取标题 ==========
                        title = safe_extract_text(
                            item.locator("div.post-title"), 
                            fallback=f"无标题_{page_number}_{index+1}"
                        )
                        
                        # ========== 提取各项数据 ==========
                        data_items = item.locator("div.data-item")
                        data_count = data_items.count()
                        
                        # 初始化数据
                        play_count = recommend_count = comment_count = 0
                        forward_count = like_count = collect_count = 0
                        
                        if data_count >= 1:
                            play_count = extract_with_fallback(data_items.nth(0).locator("span.count"))
                        if data_count >= 2:
                            recommend_count = extract_with_fallback(data_items.nth(1).locator("span.count"))
                        if data_count >= 3:
                            comment_count = extract_with_fallback(data_items.nth(2).locator("span.count"))
                        if data_count >= 4:
                            forward_count = extract_with_fallback(data_items.nth(3).locator("span.count"))
                        if data_count >= 5:
                            like_count = extract_with_fallback(data_items.nth(4).locator("span.count"))
                        if data_count >= 6:
                            collect_count = extract_with_fallback(data_items.nth(5).locator("span.count"))
                        
                        # ========== 保存数据 ==========
                        data_list.append({
                            "日期": date_str,
                            "标题": title,
                            "播放量": play_count,
                            "推荐数": recommend_count,
                            "评论数": comment_count,
                            "转发量": forward_count,
                            "点赞数": like_count,
                            "收藏数": collect_count,
                            "爬取页数": page_number
                        })
                        
                        current_page_valid += 1
                        if (index + 1) % 5 == 0:
                            print(f"已解析第{index+1}条: {title[:30]}... (播放:{play_count})")
                    
                    except Exception as e:
                        error_msg = str(e)[:100]  # 截断长错误信息
                        print(f"解析第{index+1}条条目时出错: {error_msg}")
                        continue
                
                print(f"第{page_number}页解析完成，新增{current_page_valid}条有效数据")
                
                # ========== 处理翻页 ==========
                try:
                    # 定位下一页按钮
                    next_btn = page.locator(
                        "a.weui-desktop-btn:has-text('下一页')",
                        has_not_text="disabled"
                    )
                    
                    if next_btn.count() == 0 or not next_btn.is_enabled():
                        print("已到达最后一页（下一页按钮不可用）")
                        break
                    
                    # 点击下一页并等待加载
                    next_btn.click()
                    # 等待页面跳转
                    page.wait_for_url(re.compile(f"page={page_number + 1}"), timeout=10000)
                    page_number += 1
                    no_data_count = 0  # 重置空页面计数
                    time.sleep(1)  # 页面切换等待
                    
                except Exception as e:
                    print(f"翻页失败: {str(e)[:80]}")
                    # 尝试手动构造下一页URL
                    try:
                        current_url = page.url
                        if "page=" in current_url:
                            new_url = re.sub(r"page=\d+", f"page={page_number + 1}", current_url)
                        else:
                            new_url = current_url + ("/" if not current_url.endswith("?") else "") + f"&page={page_number + 1}"
                        
                        page.goto(new_url, wait_until="networkidle")
                        page_number += 1
                        no_data_count = 0
                        time.sleep(1)
                    except:
                        print("手动翻页也失败，停止爬取")
                        break
        
        except Exception as e:
            print(f"\n爬取过程中发生严重错误: {e}")
            import traceback
            traceback.print_exc()
        
        finally:
            # ========== 数据保存 ==========
            if data_list:
                print(f"\n=== 爬取完成，共获取{len(data_list)}条有效数据 ===")
                
                # 数据整理
                df = pd.DataFrame(data_list)
                # 转换日期格式
                df['标准日期'] = df['日期'].apply(lambda x: parse_date_str(x) if x else None)
                # 去重并按日期排序
                df = df.drop_duplicates(subset=['标题', '日期']).sort_values(by='标准日期', ascending=False)
                
                # 保存到Excel
                excel_filename = f"视频号数据_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
                with pd.ExcelWriter(excel_filename, engine='openpyxl') as writer:
                    df.to_excel(writer, sheet_name='视频数据', index=False)
                
                print(f"数据已保存到: {excel_filename}")
                
                # 输出统计信息
                print("\n=== 数据统计 ===")
                print(f"总记录数: {len(df)}")
                print(f"日期范围: {df['标准日期'].min()} 至 {df['标准日期'].max()}")
                print(f"平均播放量: {df['播放量'].mean():.0f}")
                print(f"最高播放量: {df['播放量'].max()}")
            else:
                print("\n未获取到任何有效数据")
            
            # 关闭浏览器
            browser.close()

if __name__ == "__main__":
    main()