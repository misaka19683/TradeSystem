import ccxt
import time

class OKXTrader:
    def __init__(self,api_key,api_secret,passphrase,sandbox=True):
        # 初始化并连接到OKX
        self.exchange = ccxt.okx({
            'apiKey': api_key,
            'secret': api_secret,
            'password': passphrase,
            'httpsProxy': "http://localhost:7897",
            # 'options': {'defaultType': 'CASH'},
            'sandbox': sandbox,
        })

    def get_balance(self):
        balance_inside = self.exchange.fetch_balance()
        return balance_inside['total']

    def get_market_data(self,symbol):
        ticker = self.exchange.fetch_ticker(symbol)
        return ticker

    def get_ticker(self,symbol):
        ticker = self.exchange.fetch_ticker(symbol)
        return ticker

    def place_order(self,symbol,side,amount,price=None):
        if price is None:
            order = self.exchange.create_order(symbol,'market',side,amount)
        else:
            order = self.exchange.create_order(symbol,'limit',side,amount,price)
        return order

    def cancel_order(self,order_id,symbol):
        self.exchange.cancel_order(order_id,symbol)

    def execute_order(self,symbol):
        raise NotImplementedError("Please implement the strategy logic")

    def run(self,symbol):
        while True:
            market_data = self.get_market_data(symbol)
            print(f"{market_data['symbol']} : {market_data}")

            self.execute_order(symbol)

            time.sleep(60)


# 按装订区域中的绿色按钮以运行脚本。
if __name__ == '__main__':
    trader = OKXTrader(
        '3f784b4e-56ab-4daa-8ae4-c573c72191e9',
        'EC13A56A34AD22558FE6462D52B72044',
        '%oK!!QdobxGthWc^i7f1'
    )

    balance = trader.get_balance()
    print("Account balance: ",balance)


# 访问 https://www.jetbrains.com/help/pycharm/ 获取 PyCharm 帮助
