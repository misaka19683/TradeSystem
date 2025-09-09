#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
市场分析 → 入场管理 → 出场管理（三模块独立）
每次循环只干一件事，状态机驱动
"""
import ccxt, pandas as pd, talib, time, datetime as dt
from typing import Literal

# ---------- 参数 ----------
API_KEY    = '3f784b4e-56ab-4daa-8ae4-c573c72191e9'
API_SECRET = 'EC13A56A34AD22558FE6462D52B72044'
PASSPHRASE = '%oK!!QdobxGthWc^i7f1'
SANDBOX    = True
SYMBOL     = 'ETH-USDT-SWAP'
TIMEFRAME  = '1h'
LEV        = 5
RISK       = 0.01
PROXY      = 'http://localhost:7897'
SCAN_SEC   = 6          # 每十分钟扫一次
# --------------------------

exchange = ccxt.okx({
    'apiKey': API_KEY, 'secret': API_SECRET, 'password': PASSPHRASE,
    'sandbox': SANDBOX, 'httpsProxy':PROXY,
    'options': {'defaultType': 'swap'}
})
exchange.set_leverage(LEV, SYMBOL)

# ========== 1. 市场分析模块 ==========
def market_analysis():
    """
    仅返回市场环境与方向，不下单
    返回 dict：state='trend'/'range'  direction=1/-1/0  price/atr/upper/lower 等
    """
    h4 = fetch_data('4h', 50)
    h1 = fetch_data('1h', 100)
    last_h4 = h4.iloc[-1]

    # 1. 波动性过滤（H4）
    if last_h4['bbw'] <= 0.1:
        return {'state': 'range', 'direction': 0, 'reason': 'BBW≤0.1'}

    # 2. 方向（H1 突破+MACD）
    sig = signal(h1)
    if sig == 0:
        return {'state': 'trend', 'direction': 0, 'reason': '无突破+MACD'}

    return {
        'state': 'trend',
        'direction': sig,
        'price': h1['close'].iloc[-1],
        'atr': h1['atr'].iloc[-1],
        'upper': h1['upper'].iloc[-1],
        'lower': h1['lower'].iloc[-1],
    }

# --------- 数据工具 ---------
def fetch_data(tf, limit):
    df:pd.DataFrame = pd.DataFrame(
        exchange.fetch_ohlcv(SYMBOL, tf, limit=limit),
        columns=['t', 'o', 'h', 'l', 'c', 'v'],
        dtype=float,
    )
    df['upper'], _, df['lower'] = talib.BBANDS(df['c'].to_numpy(), 20, 2, 2)
    df['bbw'] = (df['upper'] - df['lower']) / df['lower']
    df['atr'] = talib.ATR(df['h'].to_numpy(), df['l'].to_numpy(), df['c'].to_numpy(), 14)
    _, _, df['macd_hist'] = talib.MACD(df['c'].to_numpy(), 12, 26, 9)
    return df

def signal(df):
    # 使用MACD来判断趋势方向
    last = df.iloc[-1]
    if last['c'] > last['upper'] and last['macd_hist'] > 0: return 1
    if last['c'] < last['lower'] and last['macd_hist'] < 0: return -1
    return 0

# ========== 2. 入场管理模块（修正版） ==========
def entry_management(info):
    if info['direction'] == 0:
        return {'status': 'no_entry'}

    price = info['price']
    atr   = info['atr']
    bal   = float(exchange.fetch_balance()['info']['total'])
    risk_dollar = bal * RISK
    qty   = risk_dollar / (atr * LEV)
    sl    = price - info['direction'] * atr
    side:Literal['buy','sell'] = 'buy' if info['direction'] > 0 else 'sell'


    # ① 市价入场
    market = exchange.create_order(SYMBOL, 'market', side, qty)

    # ② 初始止损：条件-市价（OKX 写法）
    stop_side:Literal['buy','sell'] = 'sell' if info['direction'] > 0 else 'buy'
    stop_order = exchange.create_order(
        SYMBOL, 'market', stop_side, qty, None,          # 触发后市价扫单
        params={
            'triggerPrice': sl,       # 触发价
            'reduceOnly': True,       # 仅减仓
            'tdMode': 'cross',        # 与仓位同模式
            'posSide': 'long' if side == 'buy' else 'short'
        }
    )

    print(f'{dt.datetime.now()} 入场完成 {side=} {price=} {sl=} {qty=:.4f}')
    return {
        'status': 'entered',
        'entry_id': market['id'],
        'stop_id': stop_order['id'],
        'qty': qty,
        'entry_price': price,
        'sl_price': sl,
        'direction': info['direction']
    }

# ========== 3. 出场管理模块 ==========
# ---------- 出场模块 ----------
def exit_management(pos):
    """
    pos = {'direction':1/-1, 'qty':xxx, 'entry_p':xxx, 'sl_price':xxx, 'atr':最新atr}
    返回 True=已平仓  False=继续持仓
    """
    direction = pos['direction']
    qty       = pos['qty']
    entry_p   = pos['entry_p']
    atr       = fetch_data('1h', 2)['atr'].iloc[-1]   # 当前 ATR
    last_p    = fetch_data('1h', 2)['close'].iloc[-1]
    macd_hist = fetch_data('1h', 2)['macd_hist'].iloc[-1]

    # ① 移动止损：盈利每 +1 ATR 上移 1 ATR（只进不退）
    profit_atr = (last_p - entry_p) * direction / atr
    if profit_atr >= 1:
        new_sl = entry_p + direction * int(profit_atr) * atr
        # 只上调/下调，永不回移
        if (direction > 0 and new_sl > pos['sl_price']) or (direction < 0 and new_sl < pos['sl_price']):
            pos['sl_price'] = new_sl
            cancel_all_stop()                       # 撤旧
            stop_side:Literal['buy','sell'] = 'sell' if direction > 0 else 'buy'
            exchange.create_order(SYMBOL, 'market', stop_side, qty, None,
                                  params={'triggerPrice': new_sl, 'reduceOnly': True})
            print(f'{dt.datetime.now()} 移动止损 → {new_sl:.2f}')

    # ② 拐点清仓：MACD 柱体反向穿越 0
    if (direction > 0 > macd_hist) or (direction < 0 < macd_hist):
        market_close_side:Literal['buy','sell'] = 'sell' if direction > 0 else 'buy'
        exchange.create_order(SYMBOL, 'market', market_close_side, qty)
        print(f'{dt.datetime.now()} 拐点清仓 MACD 反向')
        return True     # 已平仓

    # ③ 止损触发检测（可选：轮询订单状态，或价格触碰即平）
    if (direction > 0 and last_p <= pos['sl_price']) or (direction < 0 and last_p >= pos['sl_price']):
        print(f'{dt.datetime.now()} 止损触发')
        return True

    return False        # 继续持仓

# ---------- 辅助：撤全部旧条件止损 ----------
def cancel_all_stop():
    olds = exchange.fetch_open_orders(SYMBOL)
    for o in olds:
        # OKX 条件单：type='market' 且 info 里存在 triggerPrice
        if o['type'] == 'market' and o.get('info', {}).get('triggerPrice'):
            exchange.cancel_order(o['id'], SYMBOL)
            print(f'已撤条件止损 {o["id"]}')

# ========== 主线程状态机 ==========
def main():
    position = {'status': 'no_position'}   # 全局仓位字典
    while True:
        try:
            # Step1 市场分析
            info = market_analysis()
            if info['direction'] == 0:
                print(f'{dt.datetime.now()} {info["reason"]}'); time.sleep(SCAN_SEC); continue

            # Step2 入场（无仓位才执行）
            if position['status'] == 'no_position':
                position = entry_management(info)
                time.sleep(10)   # 给交易所成交时间
                continue

            # Step3 出场（有仓位才执行）
            if position['status'] == 'entered':
                exit_dict = exit_management(position)
                if exit_dict:      # 已平仓
                    position = {'status': 'no_position'}
                time.sleep(SCAN_SEC)

        except KeyboardInterrupt:
            print('用户中断'); break
        except Exception as e:
            print('异常:', e); time.sleep(60)

if __name__ == '__main__':
    main()