"""
Bollinger Bands + MACD + ATR 拖尾止损 回测策略（基于 backtesting.py）

- 功能：从 OKX 拉取 OHLCV 数据，使用 TA-Lib 计算 BBANDS、MACD、ATR 指标；
       以“价格突破布林带 + MACD 柱体方向一致”为入场条件，使用 ATR 作为初始止损并进行分层跟踪止损。
- 特点：以 ATR 进行风险预算（position sizing），可用于稳健控制单笔风险暴露。
- 依赖：ccxt、pandas、numpy、TA-Lib、backtesting
- 说明：本文件仅添加了丰富的中文注释与文档字符串，不改变任何原有逻辑与行为。
"""

import ccxt
import numpy as np
import pandas as pd
from backtesting import Strategy
from backtesting.lib import FractionalBacktest
from typing import Optional
import talib


class BollMacdAtrTrail(Strategy):
    """
    组合策略：布林带突破 + MACD 柱体方向判定 + ATR 初始止损与分层跟踪止损。

    属性（可调参数）:
        bb_period (int): 布林带均线周期，默认 20。
        bb_dev (float): 布林带标准差倍数（上下轨），默认 2.0。
        atr_period (int): ATR 计算周期，默认 14。
        risk_perc (float): 单笔交易风险占账户权益的比例（如 0.01 表示 1%），用于仓位 sizing。
        min_size (int): 最小下单数量下限（避免 size 四舍五入为 0）。

    注意:
        - 回测框架中并不实际使用杠杆，但可通过 ATR 控制仓位以近似风险控制。
        - 策略默认在收盘后给出下一 bar 的指令（backtesting 框架行为受 trade_on_close 等参数影响）。
    """
    # 参数可调
    bb_period: int = 15
    bb_dev: float = 1.8
    atr_period: int = 10
    risk_perc: float = 0.01  # 每笔风险占用权益比例
    min_size: int = 1        # 最小下单数量
    # 注意：回测中不实际用杠杆，但 sizing 仍可用 ATR 风控思想

    def init(self):
        """
        初始化指标序列：
        - 通过 TA-Lib 计算 BBANDS、ATR、MACD（三个输出中只用柱体）；
        - 将指标缓存在实例属性，供 next()/signal()/风控函数使用。
        """
        close = self.data.Close
        high = self.data.High
        low = self.data.Low

        # 计算布林带：上轨/中轨/下轨
        upper, middle, lower = self.I(
            lambda c: talib.BBANDS(c, timeperiod=self.bb_period, nbdevup=self.bb_dev, nbdevdn=self.bb_dev, matype=0),
            close, name="BBANDS"
        )
        self.upper = upper
        self.middle = middle
        self.lower = lower

        # 计算 ATR：用于初始止损与跟踪止损，以及仓位 sizing
        atr = self.I(lambda h, l, c: talib.ATR(h, l, c, timeperiod=self.atr_period), high, low, close, name="ATR")
        self.atr = atr

        # 计算 MACD 柱体（第三个返回值），用于判定趋势方向
        _, _, macd_hist = self.I(lambda c: talib.MACD(c, fastperiod=12, slowperiod=26, signalperiod=9), close, name="MACD")
        self.macd_hist = macd_hist

        # 记录入场价与当前止损价（用于跟踪止损）
        self.sl_price: Optional[float] = None
        self.entry_price: Optional[float] = None

    def signal(self, i: int) -> int:
        """
        生成入场信号（在第 i 根 bar）：
            返回 1 表示做多，-1 表示做空，0 表示无信号。

        逻辑：
            - 使用布林带宽度（BBW）过滤过度震荡/窄幅行情；
            - 做多：收盘价 > 上轨 且 MACD 柱 > 0；
            - 做空：收盘价 < 下轨 且 MACD 柱 < 0。
        """
        # 方向：1=多，-1=空，0=无
        c = self.data.Close[i]
        up = self.upper[i]
        lo = self.lower[i]
        hist = self.macd_hist[i]

        # 震荡过滤（以 BBW = (上轨-下轨)/下轨），避免 lo=0 时除零
        bbw = (up - lo) / lo if lo != 0 else 0
        if bbw <= 0.03 or np.isnan(bbw) or np.isnan(hist):
            return 0

        # 趋势方向与价格位置共振作为信号
        if c > up and hist > 0:
            return 1
        if c < lo and hist < 0:
            return -1
        return 0

    def position_size(self, i: int) -> int:
        """
        计算下单数量（以 ATR 风险预算）：
            - risk_dollar = equity * risk_perc
            - size ≈ risk_dollar / ATR
            - 至少为 min_size
        """
        # 风险金额 = 权益 * 风险比例
        equity = self.equity
        risk_dollar = equity * self.risk_perc
        atr = float(self.atr[i])

        if atr <= 0 or np.isnan(atr):
            return 0

        # 风险单位：ATR 价格波动，即每 1×ATR 亏损 risk_dollar
        size = int(max(self.min_size, risk_dollar / atr))
        return size

    def update_trailing_sl(self, i: int, direction: int):
        """
        分层跟踪止损（只进不退）：
            - 当浮动盈利超过 1、2、3... 个 ATR 时，顺势将止损抬高/下移到 entry + n*ATR 处。
        参数:
            i: 当前 bar 索引
            direction: 1 表多头，-1 表空头
        """
        # 必须在已入场的前提下更新
        if self.entry_price is None or self.sl_price is None:
            return

        atr = float(self.atr[i])
        last_p = float(self.data.Close[i])
        if atr <= 0 or np.isnan(atr):
            return

        # 计算以 ATR 为单位的浮动盈利
        profit_atr = (last_p - self.entry_price) * direction / atr
        if profit_atr >= 1:
            # 以整数 ATR 台阶抬升/下移止损
            new_sl = self.entry_price + direction * int(profit_atr) * atr
            if (direction > 0 and new_sl > self.sl_price) or (direction < 0 and new_sl < self.sl_price):
                self.sl_price = new_sl

    def exit_rules(self, i: int, direction: int) -> bool:
        """
        退出条件：
            1) MACD 柱体方向反转（多转空 / 空转多）→ 立即平仓；
            2) 触及（或越过）当前止损价 → 平仓。
        返回:
            True 表示已平仓；False 表示继续持有。
        """
        # MACD 柱体反向穿越 0 则清仓
        hist = float(self.macd_hist[i])
        if (direction > 0 > hist) or (direction < 0 < hist):
            self.position.close()
            self.sl_price = None
            self.entry_price = None
            return True

        # 价格触及（或越过）止损
        if self.sl_price is not None:
            last_p = float(self.data.Close[i])
            if (direction > 0 and last_p <= self.sl_price) or (direction < 0 and last_p >= self.sl_price):
                self.position.close()
                self.sl_price = None
                self.entry_price = None
                return True

        return False

    def next(self):
        """
        每根 bar 被调用一次：
            - 若有持仓：更新跟踪止损并评估退出条件；
            - 若无持仓：评估入场信号并计算仓位，设置初始止损。
        """
        i = len(self.data.Close) - 1

        # 有持仓 → 处理移动止损与退出
        if self.position:
            direction = 1 if self.position.is_long else -1
            self.update_trailing_sl(i, direction)
            self.exit_rules(i, direction)
            return

        # 无持仓 → 寻找入场
        dir_sig = self.signal(i)
        if dir_sig == 0:
            return

        size = self.position_size(i)
        if size <= 0:
            return

        # 入场与初始止损（以 1×ATR 为初始止损距离）
        price = float(self.data.Close[i])
        atr = float(self.atr[i])
        sl = price - dir_sig * atr

        if dir_sig > 0:
            self.buy(size=size)
        else:
            self.sell(size=size)

        # 记录入场价与初始止损价
        self.entry_price = price
        self.sl_price = sl


def load_eth_ohlcv(symbol: str = "ETH/USDT", timeframe: str = "1h", limit: int = 1000) -> pd.DataFrame:
    """
    使用 ccxt 从 OKX 拉取历史 K 线，并转换为 backtesting 需要的 DataFrame。

    参数:
        symbol (str): 交易对，现货如 "ETH/USDT"，合约如 "BTC-USDT-SWAP"。
        timeframe (str): K 线周期，例如 "1h"、"4h"、"15m"。
        limit (int): 拉取的条数上限（受交易所限制，会向交易所请求尽量多的记录）。

    返回:
        pd.DataFrame: 索引为 UTC DatetimeIndex，包含列 ["Open", "High", "Low", "Close", "Volume"]，float 类型。

    异常:
        RuntimeError: 若未获取到任何 K 线数据（网络/代理/交易对/周期异常等）。
    """
    # 如需代理，可改为本地代理：'http://127.0.0.1:xxxx'
    exchange = ccxt.okx({
        'httpsProxy': "http://localhost:10808"
    })
    ohlcv = exchange.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
    if not ohlcv:
        raise RuntimeError("无法获取到任何K线数据，请检查交易对/时间周期/网络。")

    # 转换为 backtesting 期望格式
    df = pd.DataFrame(ohlcv, columns=["Timestamp", "Open", "High", "Low", "Close", "Volume"])
    df["Timestamp"] = pd.to_datetime(df["Timestamp"], unit="ms", utc=True)
    df.set_index("Timestamp", inplace=True)
    # backtesting 只需要 OHLCV 列，确保列顺序与名称正确
    return df


if __name__ == "__main__":
    # 示例：拉取 BTC 永续合约 1 小时线，近 300 根
    data = load_eth_ohlcv(
        symbol="ETH-USDT-SWAP",
        timeframe="1h",
        limit=1000
    )

    # 使用 FractionalBacktest 可以支持非整数 size 的交易（此处仍返回 int，便于直观）
    bt = FractionalBacktest(
        data,
        BollMacdAtrTrail,
        cash=10000,            # 初始资金
        commission=0.0015,     # 交易费用（双边合计或单边视回测框架而定）
        exclusive_orders=True, # 同一时刻仅保持单方向持仓
        trade_on_close=False,  # 在下一根开盘成交（避免未来函数）
    )
    stats = bt.run()
    print(stats)

    # 可视化结果（在无 GUI/远程环境可能打印 GTK 提示，不影响结果）
    bt.plot(open_browser=True)
