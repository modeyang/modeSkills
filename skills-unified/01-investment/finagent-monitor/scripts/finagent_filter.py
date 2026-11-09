import sys, json, time
from email.utils import parsedate_to_datetime

now_ms = int(time.time() * 1000)
thirty_min_ms = 30 * 60 * 1000
cutoff_ms = now_ms - thirty_min_ms

hard_blocks = [
    '我买了这个票怎么跌停了',
    '对不起我搞错了',
    '豆包',
    '主力正在建仓',
    '行情加速，适合买入',
    '那只票能买吗',
    '能买吗？',
    '翻车',
    'AI荐股',
    '荐股翻车',
]

soft_blocks = ['段子','笑话','调侃','笑死','哈哈哈','打脸','反转']

inv_keywords = ['ETF','基金','股票','AI','港股','A股','美股','研报','行情','大盘','指数','板块','财报','估值','PE','PB','ROE','收益','亏损','牛市','熊市','配置','仓位','对冲','期权','期货','质押','回购','定增','增持','减持','龙头','赛道','选股','量化','因子','组合','净值','分红','IPO','打新','北向','外资','主力','年报','季报','业绩','预告','调研','解禁','募资','融资','发行','上市','科技','半导体','芯片','大模型','算力','光模块','PCB','铜缆','连接器','汽车','锂电','光伏','储能','电力','电网','能源','原油','黄金','大宗','商品','汇率','美元','人民币','降息','加息','美联储','美债','国债','地方债','城投','化债','政策','宏观','经济','数据','CPI','PPI','GDP','就业','消费','出口','进口','贸易','关税','FED','ECB','央行','货币','信贷','社融','M2','流动性','风险','波动','市场','交易','策略','模型','预测','信号','期权OI','远期IV','LEAPS','晶圆','AI芯片','订单','营收','利润','超预期','财报','业绩','预测']

tweets = json.load(sys.stdin)
filtered = []
skipped = []

for t in tweets:
    created_at = t.get('created_at', '')
    tweet_ms = 0
    if created_at:
        try:
            dt = parsedate_to_datetime(created_at)
            tweet_ms = int(dt.timestamp() * 1000)
        except:
            continue
    
    if tweet_ms >= cutoff_ms:
        text = t.get('text', '')
        author = t.get('name', t.get('author', ''))
        url = t.get('url', '')
        
        # Hard block check
        if any(block in text for block in hard_blocks):
            skipped.append({'author': author, 'text': text[:80], 'reason': 'hard_block'})
            continue
        
        # Soft block: irony/joke patterns combined with investment keywords
        if any(sb in text for sb in soft_blocks) and any(kw in text for kw in ['股票','买入','买','卖','涨跌','跌停','涨停','荐股']):
            skipped.append({'author': author, 'text': text[:80], 'reason': 'soft_block'})
            continue
        
        score = sum(1 for kw in inv_keywords if kw in text)
        if score >= 2:
            preview = text[:200] + ('...' if len(text)>200 else '')
            filtered.append({'author': author, 'text': preview, 'url': url, 'score': score})

print(f'Total in window: {len(tweets)}, Investment hits: {len(filtered)}, Skipped: {len(skipped)}')

if filtered:
    for item in sorted(filtered, key=lambda x: -x['score']):
        print(f"[{item['score']}] **{item['author']}**: {item['text']}")
        print(f"   {item['url']}")
        print()
else:
    print("NO_HITS")

if skipped:
    print('--- Skipped ---')
    for s in skipped:
        print(f"  [{s['reason']}] {s['author']}: {s['text']}")
