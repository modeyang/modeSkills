import pandas as pd
import pandas_ta as ta

class TechnicalAnalysis:
    """
    Technical Analysis Wrapper using pandas-ta
    """
    
    @staticmethod
    def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
        """
        Add common technical indicators to the DataFrame.
        Expects columns: 'open', 'high', 'low', 'close', 'volume'
        """
        # Ensure column names are lowercase
        df.columns = [c.lower() for c in df.columns]
        
        # 1. Trend Indicators
        # MACD (12, 26, 9)
        df.ta.macd(append=True)
        
        # SMA / EMA
        df.ta.sma(length=5, append=True)
        df.ta.sma(length=10, append=True)
        df.ta.sma(length=20, append=True)
        df.ta.sma(length=60, append=True)
        
        # 2. Momentum Indicators
        # RSI (14)
        df.ta.rsi(length=14, append=True)
        
        # KDJ
        df.ta.kdj(append=True)
        
        # 3. Volatility Indicators
        # Bollinger Bands (20, 2)
        df.ta.bbands(length=20, std=2, append=True)
        
        # ATR
        df.ta.atr(append=True)
        
        return df

    @staticmethod
    def analyze_signals(df: pd.DataFrame) -> dict:
        """
        Analyze the latest signals from the dataframe
        """
        if df.empty: return {}
        
        last = df.iloc[-1]
        prev = df.iloc[-2] if len(df) > 1 else None
        
        signals = {
            "price": last['close'],
            "trend": "neutral",
            "signals": []
        }
        
        # MA Trend
        if last['SMA_5'] > last['SMA_20']:
            signals['trend'] = "bullish"
        elif last['SMA_5'] < last['SMA_20']:
            signals['trend'] = "bearish"
            
        # MACD Signal (Golden Cross)
        if prev is not None:
            if prev['MACD_12_26_9'] < prev['MACDs_12_26_9'] and last['MACD_12_26_9'] > last['MACDs_12_26_9']:
                signals['signals'].append("MACD_GOLDEN_CROSS")
            elif prev['MACD_12_26_9'] > prev['MACDs_12_26_9'] and last['MACD_12_26_9'] < last['MACDs_12_26_9']:
                signals['signals'].append("MACD_DEATH_CROSS")

        # RSI
        if last['RSI_14'] < 30:
            signals['signals'].append("RSI_OVERSOLD")
        elif last['RSI_14'] > 70:
            signals['signals'].append("RSI_OVERBOUGHT")
            
        return signals
