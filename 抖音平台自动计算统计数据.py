import requests
import time
from datetime import datetime, timedelta
import pandas as pd
import re
import json
from playwright.sync_api import sync_playwright


def get_douyin_cookie_via_login():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)  # 打开真实浏览器
        context = browser.new_context()
        page = context.new_page()
        print("🌐 正在打开抖音首页，请手动登录...")
        page.goto("https://www.douyin.com")

        # 等待用户手动扫码或登录（延长至60秒，足够完成登录）
        page.wait_for_timeout(60000)

        # 获取登录后的 cookie
        cookies = context.cookies()
        cookie_str = '; '.join([f"{c['name']}={c['value']}" for c in cookies])
        print("\n✅ 登录完成，Cookie 获取成功！")
        browser.close()
        return cookie_str


def parse_date(date_str, default=None):
    """辅助函数：解析日期字符串为datetime对象，处理格式错误"""
    if date_str is None:
        return default
    try:
        return datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        print(f"⚠️ 日期格式错误（{date_str}），请使用 YYYY-MM-DD 格式，将使用默认时间！")
        return default


def scrape_douyin_by_time_range(
    cookie, 
    sec_uid, 
    start_date=None,  # 自定义开始时间（YYYY-MM-DD 字符串或datetime对象）
    end_date=None,    # 自定义结束时间（YYYY-MM-DD 字符串或datetime对象）
    max_pages=50
):
    """
    自定义时间范围爬取抖音用户视频数据
    :param cookie: 登录后的Cookie字符串
    :param sec_uid: 抖音用户的sec_uid
    :param start_date: 爬取开始时间（默认：结束时间往前90天）
    :param end_date: 爬取结束时间（默认：当前时间）
    :param max_pages: 最大爬取页数
    :return: 爬取的所有数据及统计信息
    """
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
        'Referer': f'https://www.douyin.com/user/{sec_uid}',
        'Cookie': cookie,
        'Accept': 'application/json, text/plain, */*',
        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
    }

    # 处理时间参数（默认值 + 格式转换）
    end_dt = parse_date(end_date, datetime.now()) if isinstance(end_date, str) else (end_date or datetime.now())
    start_dt = parse_date(start_date, end_dt - timedelta(days=90)) if isinstance(start_date, str) else (start_date or end_dt - timedelta(days=90))
    
    # 校验时间边界
    if start_dt >= end_dt:
        print(f"⚠️ 开始时间（{start_dt.strftime('%Y-%m-%d')}）晚于结束时间（{end_dt.strftime('%Y-%m-%d')}），自动调整为近90天！")
        start_dt = end_dt - timedelta(days=90)
    
    # 子统计范围：结束时间往前30天（保留原近一月统计逻辑）
    one_month_before_end = end_dt - timedelta(days=30)

    all_data = []
    stop_crawling = False
    max_cursor = 0

    print(f"\n📅 开始爬取时间范围：{start_dt.strftime('%Y-%m-%d')} 至 {end_dt.strftime('%Y-%m-%d')}")
    print(f"📌 子统计范围：{one_month_before_end.strftime('%Y-%m-%d')} 至 {end_dt.strftime('%Y-%m-%d')}\n")

    for page in range(1, max_pages + 1):
        if stop_crawling:
            break

        try:
            url = f"https://www.douyin.com/aweme/v1/web/aweme/post/?device_platform=webapp&aid=6383&channel=channel_pc_web&sec_user_id={sec_uid}&max_cursor={max_cursor}&count=20"
            response = requests.get(url, headers=headers, timeout=10)

            if response.status_code != 200:
                print(f"⚠️ 请求失败，状态码: {response.status_code}")
                print(f"响应内容: {response.text[:200]}")
                break

            data = response.json()
            if not data.get('aweme_list'):
                print("⛔ 无更多数据或账号受限")
                break

            print(f"📖 正在处理第 {page} 页数据，获取到 {len(data['aweme_list'])} 条视频...")
            max_cursor = data.get('max_cursor', max_cursor)

            for video in data['aweme_list']:
                create_time = datetime.fromtimestamp(video['create_time'])
                
                # 停止条件：视频发布时间早于自定义开始时间
                if create_time < start_dt:
                    stop_crawling = True
                    print(f"⏹️ 已爬取到早于开始时间的视频（{create_time.strftime('%Y-%m-%d')}），停止爬取")
                    break
                
                # 仅保留在时间范围内的视频
                if start_dt <= create_time <= end_dt:
                    video_data = {
                        'desc': video.get('desc', ''),
                        'video_id': video.get('aweme_id', ''),
                        'play_count': video.get('statistics', {}).get('play_count', 0),
                        'like_count': video.get('statistics', {}).get('digg_count', 0),
                        'comment_count': video.get('statistics', {}).get('comment_count', 0),
                        'share_count': video.get('statistics', {}).get('share_count', 0),
                        'collect_count': video.get('statistics', {}).get('collect_count', 0),
                        'publish_time': create_time.strftime('%Y-%m-%d %H:%M:%S'),
                        'video_url': f"https://www.douyin.com/video/{video.get('aweme_id', '')}",
                        'cover_url': video.get('video', {}).get('cover', {}).get('url_list', [''])[0],
                        'duration': video.get('duration', 0) / 1000,
                        'is_last_month': create_time >= one_month_before_end,  # 是否在近30天内
                        'music': video.get('music', {}).get('title', ''),
                        'hashtags': ', '.join([tag['hashtag_name'] for tag in video.get('text_extra', []) if 'hashtag_name' in tag])
                    }
                    all_data.append(video_data)

            if not data.get('has_more') or stop_crawling:
                break

            time.sleep(2 + page % 3)  # 随机延迟，避免风控

        except Exception as e:
            print(f"❌ 第 {page} 页爬取出错: {e}")
            import traceback
            traceback.print_exc()
            break

    if not all_data:
        print("📭 未获取到符合时间范围的视频数据")
        return None

    # 构建统计数据（适配自定义时间范围）
    df = pd.DataFrame(all_data)
    last_month_df = df[df['is_last_month']]
    total_range_df = df

    # 总时间范围统计
    total_stats = {
        '统计周期': f"{start_dt.strftime('%Y-%m-%d')}至{end_dt.strftime('%Y-%m-%d')}",
        '视频总数': len(total_range_df),
        '总播放量': total_range_df['play_count'].sum(),
        '总点赞量': total_range_df['like_count'].sum(),
        '总评论量': total_range_df['comment_count'].sum(),
        '总分享量': total_range_df['share_count'].sum(),
        '总收藏量': total_range_df['collect_count'].sum(),
        '平均播放量': round(total_range_df['play_count'].mean(), 2),
        '平均点赞量': round(total_range_df['like_count'].mean(), 2),
        '平均评论量': round(total_range_df['comment_count'].mean(), 2),
        '平均分享量': round(total_range_df['share_count'].mean(), 2),
        '平均收藏量': round(total_range_df['collect_count'].mean(), 2),
        '平均视频时长(秒)': round(total_range_df['duration'].mean(), 2)
    }

    # 近30天子范围统计
    last_month_stats = {
        '统计周期': f"{one_month_before_end.strftime('%Y-%m-%d')}至{end_dt.strftime('%Y-%m-%d')}",
        '视频总数': len(last_month_df),
        '总播放量': last_month_df['play_count'].sum(),
        '总点赞量': last_month_df['like_count'].sum(),
        '总评论量': last_month_df['comment_count'].sum(),
        '总分享量': last_month_df['share_count'].sum(),
        '总收藏量': last_month_df['collect_count'].sum(),
        '平均播放量': round(last_month_df['play_count'].mean(), 2) if not last_month_df.empty else 0,
        '平均点赞量': round(last_month_df['like_count'].mean(), 2) if not last_month_df.empty else 0,
        '平均评论量': round(last_month_df['comment_count'].mean(), 2) if not last_month_df.empty else 0,
        '平均分享量': round(last_month_df['share_count'].mean(), 2) if not last_month_df.empty else 0,
        '平均收藏量': round(last_month_df['collect_count'].mean(), 2) if not last_month_df.empty else 0,
        '平均视频时长(秒)': round(last_month_df['duration'].mean(), 2) if not last_month_df.empty else 0
    }

    # 按日期趋势统计
    total_range_df['date'] = pd.to_datetime(total_range_df['publish_time']).dt.date
    daily_trend = total_range_df.groupby('date').agg({
        'play_count': 'sum',
        'like_count': 'sum',
        'comment_count': 'sum',
        'share_count': 'sum',
        'collect_count': 'sum',
        'desc': 'count'
    }).reset_index().rename(columns={'desc': '视频数量'})

    # 按周趋势统计
    total_range_df['week'] = pd.to_datetime(total_range_df['publish_time']).dt.to_period('W')
    weekly_trend = total_range_df.groupby('week').agg({
        'play_count': 'sum',
        'like_count': 'sum',
        'comment_count': 'sum',
        'share_count': 'sum',
        'collect_count': 'sum',
        'desc': 'count'
    }).reset_index().rename(columns={'desc': '视频数量'})
    weekly_trend['week'] = weekly_trend['week'].astype(str)

    # 最佳视频统计（近30天）
    top_videos = None
    if not last_month_df.empty:
        top_videos = {
            '播放量最高': last_month_df.loc[last_month_df['play_count'].idxmax()],
            '点赞量最高': last_month_df.loc[last_month_df['like_count'].idxmax()],
            '评论量最高': last_month_df.loc[last_month_df['comment_count'].idxmax()],
            '分享量最高': last_month_df.loc[last_month_df['share_count'].idxmax()],
            '收藏量最高': last_month_df.loc[last_month_df['collect_count'].idxmax()]
        }

    # 热门标签统计
    hashtag_counts = {}
    for tags in df['hashtags']:
        if tags:
            for tag in tags.split(', '):
                if tag:
                    hashtag_counts[tag] = hashtag_counts.get(tag, 0) + 1
    top_hashtags = sorted(hashtag_counts.items(), key=lambda x: x[1], reverse=True)[:10]

    return {
        'raw_data': df,
        'total_stats': total_stats,  # 替换原three_month_stats为total_stats
        'last_month_stats': last_month_stats,
        'daily_trend': daily_trend,  # 替换原three_month_trend为daily_trend
        'weekly_trend': weekly_trend,
        'last_month_daily_stats': last_month_df.groupby(pd.to_datetime(last_month_df['publish_time']).dt.date).agg({
            'play_count': 'sum',
            'like_count': 'sum',
            'comment_count': 'sum',
            'share_count': 'sum',
            'collect_count': 'sum',
            'desc': 'count'
        }).reset_index().rename(columns={'desc': '视频数量', 'publish_time': 'date'}) if not last_month_df.empty else pd.DataFrame(),
        'top_videos': top_videos,
        'top_hashtags': top_hashtags
    }


if __name__ == "__main__":
    # 1. 获取登录Cookie
    cookie = get_douyin_cookie_via_login()

    # 2. 配置爬取参数（可手动修改或通过交互输入）
    sec_uid = "MS4wLjABAAAAiu4UrtHQSIdXS5oFJEXY0jlwfgzml8mQ5m7cy93qoDI"  # 替换为目标用户sec_uid
    max_pages = 30  # 最大爬取页数

    # 3. 自定义时间范围交互（也可直接赋值，如 start_date="2025-01-01", end_date="2025-04-01"）
    print("\n🎯 请设置爬取时间范围（留空则使用默认：近90天）")
    start_date_input = input("请输入开始日期（YYYY-MM-DD）：").strip() or None
    end_date_input = input("请输入结束日期（YYYY-MM-DD）：").strip() or None

    # 4. 执行爬取
    result = scrape_douyin_by_time_range(
        cookie=cookie,
        sec_uid=sec_uid,
        start_date=start_date_input,
        end_date=end_date_input,
        max_pages=max_pages
    )

    # 5. 数据保存与展示
    if result:
        print("\n📊 自定义时间范围数据统计:")
        for k, v in result['total_stats'].items():
            print(f"{k}: {v}")

        print("\n📊 近30天子范围数据统计:")
        for k, v in result['last_month_stats'].items():
            print(f"{k}: {v}")

        # 保存到Excel
        with pd.ExcelWriter('douyin_custom_time_data.xlsx') as writer:
            result['raw_data'].to_excel(writer, sheet_name='原始数据', index=False)
            pd.DataFrame([result['total_stats']]).to_excel(writer, sheet_name='自定义范围统计', index=False)
            pd.DataFrame([result['last_month_stats']]).to_excel(writer, sheet_name='近30天统计', index=False)
            result['daily_trend'].to_excel(writer, sheet_name='每日趋势', index=False)
            result['weekly_trend'].to_excel(writer, sheet_name='每周趋势', index=False)
            result['last_month_daily_stats'].to_excel(writer, sheet_name='近30天每日数据', index=False)

            # 最佳视频
            if result['top_videos']:
                top_data = []
                for metric, video in result['top_videos'].items():
                    top_data.append({
                        '指标': metric,
                        '标题': video['desc'][:50],
                        '播放量': video['play_count'],
                        '点赞量': video['like_count'],
                        '评论量': video['comment_count'],
                        '分享量': video['share_count'],
                        '收藏量': video['collect_count'],
                        '发布时间': video['publish_time'],
                        '链接': video['video_url']
                    })
                pd.DataFrame(top_data).to_excel(writer, sheet_name='最佳视频', index=False)

            # 热门标签
            if result['top_hashtags']:
                pd.DataFrame(result['top_hashtags'], columns=['标签', '出现次数']).to_excel(writer, sheet_name='热门标签', index=False)
        
        print("\n✅ 数据已保存为 douyin_custom_time_data.xlsx")
        # 可选：打印前10条原始数据预览
        print("\n🔍 原始数据预览（前10条）:")
        print(result['raw_data'].head(10).to_string(index=False))

    else:
        print("❌ 未能获取数据")