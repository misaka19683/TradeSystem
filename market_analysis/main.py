from dataclasses import dataclass, field
from typing import List, Optional, Dict, Tuple

import pandas as pd
import ccxt
import time
import talib

from main import OKXTrader


# @dataclass
# class Config:
#     exchange: str
#     symbol: str
#     paper_trading: bool = field(default=True)
#
#     risk_per_trade: float


def fetch_data(exchange_inner, limit=100):
    """返回含布林带和开盘分布MACD，ATR的数据库"""
    ohlcv_inner=exchange_inner.fetch_ohlcv(symbol, timeframe, limit=limit)
    df = pd.DataFrame(ohlcv_inner, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
    df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')

    df['ema12'] = talib.EMA(df['close'], timeperiod=12)
    df['ema26'] = talib.EMA(df['close'], timeperiod=26)

    df['rsi'] = talib.RSI(df['close'], timeperiod=14)

    df['upperband'],df['middleband'],df['lowerband']=talib.BBANDS(df['close'],timeperiod=20, nbdevup=2,nbdevdn=2,matype=0)




if __name__=='__main__':

    exchange = ccxt.okx({'httpsProxy': "http://localhost:7897", })

    symbol = 'ETH/USDT'
    timeframe = '4h'
    limit = 1000

    ohlcv = exchange.fetch_ohlcv(symbol, timeframe, limit=limit)




    for i, candle in enumerate(ohlcv):
        timestamp, open_price, high_price, low_price, close_price, volume = candle
        # 打印K线数据
        print(f"Timestamp: {time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(timestamp / 1000))}")
        print(f"Open: {open_price}, High: {high_price}, Low: {low_price}, Close: {close_price}, Volume: {volume}")
        print("-----")
        print(i)

    print(df)
