import requests
import time
from datetime import datetime, timedelta
import pandas as pd

def scrape_weibo_three_months(cookie, uid, max_pages=50):
    """
    爬取近三个月的微博数据并统计，单独分析近一个月数据
    :param cookie: 微博登录cookie
    :param uid: 用户UID
    :param max_pages: 最大爬取页数(防止无限循环)
    """
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
        'Referer': f'https://weibo.com/u/{uid}',
        'Cookie': cookie
    }

    # 获取当前时间（带时区信息）
    now = datetime.now().astimezone()
    
    # 计算三个月前和一个月前的日期（带时区信息）
    three_months_ago = now - timedelta(days=90)
    one_month_ago = now - timedelta(days=30)
    
    all_data = []
    stop_crawling = False

    for page in range(1, max_pages + 1):
        if stop_crawling:
            break

        params = {
            'uid': uid,
            'page': page,
            'feature': 0
        }

        try:
            response = requests.get(
                'https://weibo.com/ajax/statuses/mymblog',
                headers=headers,
                params=params,
                timeout=10
            )
            
            if response.status_code != 200:
                print(f"⚠️ 请求失败，状态码: {response.status_code}")
                break

            data = response.json()
            if not data.get('data') or not data['data'].get('list'):
                print("⛔ 无更多数据或账号受限")
                break

            print(f"\n📖 正在处理第 {page} 页数据...")
            
            for blog in data['data']['list']:
                # 解析发布时间（保持时区信息）
                created_at = blog['created_at']
                publish_time = datetime.strptime(created_at, '%a %b %d %H:%M:%S %z %Y')
                
                # 如果博文发布时间早于三个月前，停止爬取
                if publish_time < three_months_ago:
                    stop_crawling = True
                    break
                
                # 收集数据
                blog_data = {
                    'text': blog.get('text_raw', ''),
                    'reads_count': blog.get('reads_count', 0),
                    'likes_count': blog.get('attitudes_count', 0),
                    'reposts_count': blog.get('reposts_count', 0),
                    'comments_count': blog.get('comments_count', 0),
                    'publish_time': publish_time.strftime('%Y-%m-%d %H:%M:%S'),
                    'blog_url': f"https://weibo.com/{uid}/{blog.get('id', '')}",
                    'is_last_month': publish_time >= one_month_ago  # 标记是否属于近一个月
                }
                all_data.append(blog_data)

            time.sleep(3)  # 避免请求过快被封

        except Exception as e:
            print(f"❌ 发生错误: {e}")
            break

    # 数据处理和分析
    if all_data:
        df = pd.DataFrame(all_data)
        
        # 分离近一个月和三个月的数据
        last_month_df = df[df['is_last_month']]
        three_month_df = df
        
        # 统计汇总数据 - 三个月
        three_month_stats = {
            '统计周期': f"{three_months_ago.strftime('%Y-%m-%d')}至{datetime.now().strftime('%Y-%m-%d')}",
            '博文总数': len(three_month_df),
            '总阅读量': three_month_df['reads_count'].sum(),
            '总点赞量': three_month_df['likes_count'].sum(),
            '总转发量': three_month_df['reposts_count'].sum(),
            '总评论量': three_month_df['comments_count'].sum(),
            '平均阅读量': three_month_df['reads_count'].mean(),
            '平均点赞量': three_month_df['likes_count'].mean(),
            '平均转发量': three_month_df['reposts_count'].mean(),
            '平均评论量': three_month_df['comments_count'].mean()
        }
        
        # 统计汇总数据 - 近一个月
        last_month_stats = {
            '统计周期': f"{one_month_ago.strftime('%Y-%m-%d')}至{datetime.now().strftime('%Y-%m-%d')}",
            '博文总数': len(last_month_df),
            '总阅读量': last_month_df['reads_count'].sum(),
            '总点赞量': last_month_df['likes_count'].sum(),
            '总转发量': last_month_df['reposts_count'].sum(),
            '总评论量': last_month_df['comments_count'].sum(),
            '平均阅读量': last_month_df['reads_count'].mean(),
            '平均点赞量': last_month_df['likes_count'].mean(),
            '平均转发量': last_month_df['reposts_count'].mean(),
            '平均评论量': last_month_df['comments_count'].mean()
        }
        
        # 按日期统计 - 三个月趋势
        three_month_df['date'] = pd.to_datetime(three_month_df['publish_time']).dt.date
        three_month_trend = three_month_df.groupby('date').agg({
            'reads_count': 'sum',
            'likes_count': 'sum',
            'reposts_count': 'sum',
            'comments_count': 'sum',
            'text': 'count'  # 统计每日博文数量
        }).reset_index().rename(columns={'text': '博文数量'})
        
        # 按周统计趋势（更平滑）
        three_month_df['week'] = pd.to_datetime(three_month_df['publish_time']).dt.to_period('W')
        weekly_trend = three_month_df.groupby('week').agg({
            'reads_count': 'sum',
            'likes_count': 'sum',
            'reposts_count': 'sum',
            'comments_count': 'sum',
            'text': 'count'  # 统计每周博文数量
        }).reset_index().rename(columns={'text': '博文数量'})
        weekly_trend['week'] = weekly_trend['week'].astype(str)
        
        # 按日期统计 - 近一个月每日数据
        if not last_month_df.empty:
            last_month_df['date'] = pd.to_datetime(last_month_df['publish_time']).dt.date
            daily_stats = last_month_df.groupby('date').agg({
                'reads_count': 'sum',
                'likes_count': 'sum',
                'reposts_count': 'sum',
                'comments_count': 'sum',
                'text': 'count'  # 统计每日博文数量
            }).reset_index().rename(columns={'text': '博文数量'})
        else:
            daily_stats = pd.DataFrame(columns=['date', 'reads_count', 'likes_count', 'reposts_count', 'comments_count', '博文数量'])
        
        # 找出近一个月各项指标最高的博文
        if not last_month_df.empty:
            top_posts = {
                '阅读量最高': last_month_df.loc[last_month_df['reads_count'].idxmax()],
                '点赞量最高': last_month_df.loc[last_month_df['likes_count'].idxmax()],
                '评论量最高': last_month_df.loc[last_month_df['comments_count'].idxmax()]
            }
        else:
            top_posts = None
        
        return {
            'raw_data': df,
            'three_month_stats': three_month_stats,
            'last_month_stats': last_month_stats,
            'three_month_trend': three_month_trend,
            'weekly_trend': weekly_trend,
            'daily_stats': daily_stats,  # 新增：近一个月每日数据
            'top_posts': top_posts
        }
    else:
        return None

# 使用示例
if __name__ == "__main__":
    cookie = "PC_TOKEN=891d0b9a41; SCF=Ahyg1i54Ry63rqtEqQfQMfzBrz-kpp1SxnmNWCn28eWgGHOc8hDdOpzF2n7Le7tDQPLgAfZRu4Tk4LMth95TnKk.; _s_tentry=weibo.com; Apache=2648859467449.2495.1753178296543; SINAGLOBAL=2648859467449.2495.1753178296543; ULV=1753178296545:1:1:1:2648859467449.2495.1753178296543:; XSRF-TOKEN=Dxq9Rh5VR0Q9g8ensMnkfvlh; SUB=_2A25FexYDDeRhGeVH7VQU9CrIzzmIHXVm-RfLrDV8PUNbmtANLRntkW9NTyFn0kvm3D90omdZ0SGTGcKnf9c5fmoC; SUBP=0033WrSXqPxfM725Ws9jqgMF55529P9D9WWcdz.e_cCK0fR6S-pBfOKP5JpX5KzhUgL.Foe4SoqfShBXSh-2dJLoI0qLxK.L1K.L1K-LxKnLBK-LB.qLxKMLBKML1K2LxKqL122L1h5LxK-LBKBLBKMLxK-LB-BLBKqt; ALF=02_1755771732; WBPSESS=Dt2hbAUaXfkVprjyrAZT_MY8esMUEJD2zgW7XgoK9SqoLZ0D37VbSwGMv4HFfMOJebVrHz5dpiQAw2ABEdarnrwqKP7d0zo--ttTiZ2PYVJ30a--jH-aDk_uEjP9qzdbXOC_4lYnKGo4V2rriK2RtSuuxrCLcth-6F4qPLaAAt65-1nd4iC2dzswrotuY5RH_d-0AgBiEtNWIFngULxhRA=="
    uid = "3966544445"
    
    result = scrape_weibo_three_months(cookie, uid, max_pages=50)
    
    if result:
        print("\n📊 近三个月微博数据统计:")
        print("="*50)
        for k, v in result['three_month_stats'].items():
            print(f"{k}: {v}")
        
        print("\n📊 近一个月微博数据统计:")
        print("="*50)
        for k, v in result['last_month_stats'].items():
            print(f"{k}: {v}")
        
        print("\n📈 三个月发展趋势(按周统计):")
        print(result['weekly_trend'])
        
        print("\n📅 近一个月每日数据统计:")
        print(result['daily_stats'])
        
        if result['top_posts']:
            print("\n🏆 近一个月表现最佳博文:")
            for metric, post in result['top_posts'].items():
                print(f"\n{metric}博文:")
                print(f"  标题: {post['text'][:30]}...")
                
                # 映射指标名称到DataFrame列名
                column_mapping = {
                    '阅读量': 'reads_count',
                    '点赞量': 'likes_count',
                    '评论量': 'comments_count'
                }
                
                metric_name = metric.split('最高')[0].strip()
                column_name = column_mapping.get(metric_name, metric_name.lower() + '_count')
                
                print(f"  数值: {post[column_name]}")
                print(f"  发布时间: {post['publish_time']}")
                print(f"  链接: {post['blog_url']}")
        
        # 保存数据到Excel
        with pd.ExcelWriter('weibo_data.xlsx') as writer:
            result['raw_data'].to_excel(writer, sheet_name='原始数据', index=False)
            pd.DataFrame([result['three_month_stats']]).to_excel(writer, sheet_name='三个月统计', index=False)
            pd.DataFrame([result['last_month_stats']]).to_excel(writer, sheet_name='近一月统计', index=False)
            result['three_month_trend'].to_excel(writer, sheet_name='三个月每日趋势', index=False)
            result['weekly_trend'].to_excel(writer, sheet_name='每周趋势', index=False)
            result['daily_stats'].to_excel(writer, sheet_name='近一月每日数据', index=False)
            
            if result['top_posts']:
                top_data = pd.DataFrame([
                    {
                        '指标': metric,
                        '标题': post['text'][:50],
                        '数值': post[column_mapping.get(metric.split('最高')[0].strip(), metric.split('最高')[0].strip().lower() + '_count')],
                        '发布时间': post['publish_time'],
                        '链接': post['blog_url']
                    }
                    for metric, post in result['top_posts'].items()
                ])
                top_data.to_excel(writer, sheet_name='最佳博文', index=False)
                
        print("\n✅ 数据已保存到 weibo_data.xlsx")
    else:
        print("❌ 未能获取数据")