from backtesting import Backtest,Strategy
from backtesting.lib import crossover
from backtesting.test import SMA

import ccxt
import pandas as pd

class SmaCross(Strategy):
    n1, n2 = 10, 30

    def __init__(self, broker, data, params):
        super().__init__(broker, data, params)
        self.sma2 = None
        self.sma1 = None

    def init(self):
        close = self.data.Close
        self.sma1 = self.I(SMA, close, self.n1)
        self.sma2 = self.I(SMA, close, self.n2)

    def next(self):
        if crossover(self.sma1,self.sma2):
            self.position.close()
            self.buy()
        elif crossover(self.sma2,self.sma1):
            self.position.close()
            self.sell()




def load_eth_ohlcv(symbol:str="ETH/USDT",timeframe:str="1h",limit:int=1000) -> pd.DataFrame:
    """
    使用 ccxt 从 Binance 拉取 ETH/USDT 历史K线，并转换为 backtesting 需要的 DataFrame：
    index=Datetime，列名为 Open/High/Low/Close/Volume
    """

    exchange = ccxt.okx({
        'httpsProxy': "http://localhost:10808"
    })
    ohlcv = exchange.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
    if not ohlcv:
        raise RuntimeError("无法获取到任何K线数据，请检查交易对/时间周期/网络。")

    df = pd.DataFrame(ohlcv, columns=["Timestamp", "Open", "High", "Low", "Close", "Volume"])
    df["Timestamp"] = pd.to_datetime(df["Timestamp"], unit="ms", utc=True)
    df.set_index("Timestamp", inplace=True)
    # backtesting 只需要 OHLCV 列，确保列顺序与名称正确
    return df
    # return df[["Open", "High", "Low", "Close", "Volume"]]


if __name__ == "__main__":
    data= load_eth_ohlcv()
    bt = Backtest(
        data,
        SmaCross,
        cash=10000,
        commission=.002,
        exclusive_orders=True,
        finalize_trades=True
    )
    stats= bt.optimize(n1=range(5,30),n2=range(10,70,5),maximize='Equity Final [$]',constraint=lambda param:param.n1<param.n2)
    bt._strategy

    output = bt.run()
    bt.plot()