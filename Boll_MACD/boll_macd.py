import ccxt, pandas as pd, talib
# from dataclasses import dataclass

# @dataclass
class BollMACDOKXTrader:
    def __init__(self,api_key,api_secret,passphrase,sandbox=True,symbol='BTC-USDT-SWAP',leverage=5,risk=0.01):
        self.exchange=ccxt.okx({
            'apiKey': api_key,
            'secret': api_secret,
            'password': passphrase,
            'httpsProxy': "http://localhost:7897",
            # 'options': {'defaultType': 'CASH'},
            'sandbox': sandbox,
        })
        self.symbol, self.lev, self.risk = symbol, leverage, risk
        self.exchange.set_leverage(leverage,symbol)
    # 取K线并计算
    def data(self, timeframe, limit=200):
        df=pd.DataFrame(self.exchange.fetch_ohlcv(self.symbol, timeframe, limit=limit),
                        columns=['time','open','high','low','close','volume']).astype(float)
        df['time'] = pd.to_datetime(df['time'], unit='ms')
        df['upperbond'],df['middlebond'],df['lowbond']=talib.BBANDS(df['close'],20,2,2)
        df['bbw']=(df['upperbond']-df['lowbond'])/df['lowbond']
        df['atr']=talib.ATR(df['high'],df['low'],df['close'],timeperiod=14)
        """ 第一个是MACD Line,反映的是两条EMA的差值
            第二个是信号线，反映的是9的EMA
            第三个是柱状图，反映前两个的差值，反映了动能的变化
        """
        _,_,df['macd_hist']=talib.MACD(df['close'],12,26,9)
        return df

    # 信号 1=多 -1=空 0=无
    @staticmethod
    def signal(df):
        # 获取最新数据，即数据库的最后一行
        last = df.iloc[-1]
        if last['bbw']<=0.1: return 0 #震荡市跳过
        if last['close']>last['upperbond'] and last['macd_hist']>0: return 1
        if last['close']<last['lowbond']   and last['macd_hist']<0: return -1
        return 0

    def run(self):
        h4=self.data('4h',50)
        if h4['bbw'].iloc[-1]<=0.1:
            print('H4 BBW<0.1,不交易'); return

        h1=self.data('1h',100)
        sig=self.signal(h1)
        if sig==0:
            print('无信号'); return

        price=h1['close'].iloc[-1]
        atr=h1['atr'].iloc[-1]
        sl=price-sig*atr
        risk_p=float(self.exchange.fetch_balance()['info']['total'])*self.risk
        qty=risk_p/(atr*self.lev)
        side='buy' if sig>0 else 'sell'

        print(f'{side} 入场={price:.2f} 止损={sl:.2f} 手数={qty:.3f}')
        # 市价 + 止损订单（略）

if __name__ == '__main__':
    trader=BollMACDOKXTrader(
        '3f784b4e-56ab-4daa-8ae4-c573c72191e9',
        'EC13A56A34AD22558FE6462D52B72044',
        '%oK!!QdobxGthWc^i7f1'
    )
    print(trader.exchange.fetch_balance()['total'])
    # print(trader.exchange.fetch_balance()['info']['total'])
    print(trader.exchange.fetch_balance())