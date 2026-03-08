#!/usr/bin/env python3
"""
Market Timing Accuracy Calculator

Calculates buy/sell timing accuracy and identifies trading patterns.

Usage:
    python3 calculate_timing_accuracy.py --trades trades.csv --prices prices.csv --days 10
    python3 calculate_timing_accuracy.py --trades trades.csv --prices prices.csv --analyze-patterns
"""

import argparse
import csv
import json
from datetime import datetime, timedelta
from typing import List, Dict, Tuple
import sys


def load_trades(csv_path: str) -> List[Dict]:
    """Load trade data from CSV file."""
    trades = []
    with open(csv_path, 'r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            trades.append({
                'date': datetime.strptime(row['date'], '%Y-%m-%d').date(),
                'stock_code': row['stock_code'],
                'action': row['action'].lower(),
                'price': float(row['price']),
                'quantity': int(row['quantity'])
            })
    return trades


def load_prices(csv_path: str) -> Dict[Tuple[str, datetime.date], float]:
    """Load price data from CSV file."""
    prices = {}
    with open(csv_path, 'r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            key = (row['stock_code'], datetime.strptime(row['date'], '%Y-%m-%d').date())
            prices[key] = float(row['close'])
    return prices


def find_future_price(stock_code: str, trade_date: datetime.date,
                     prices: Dict[Tuple[str, datetime.date], float],
                     days_ahead: int) -> float:
    """Find the price N days after the trade date."""
    target_date = trade_date + timedelta(days=days_ahead)
    key = (stock_code, target_date)

    if key in prices:
        return prices[key]

    # If exact date not found, find closest date within tolerance
    for day_offset in range(-2, 3):
        check_date = target_date + timedelta(days=day_offset)
        key = (stock_code, check_date)
        if key in prices:
            return prices[key]

    return None


def calculate_buy_accuracy(buys: List[Dict], prices: Dict, days: int) -> Dict:
    """Calculate buy timing accuracy."""
    successful_buys = 0
    total_buys = len(buys)
    buy_details = []

    for buy in buys:
        future_price = find_future_price(buy['stock_code'], buy['date'], prices, days)

        if future_price is not None:
            is_successful = future_price > buy['price']
            if is_successful:
                successful_buys += 1

            buy_details.append({
                'date': buy['date'].strftime('%Y-%m-%d'),
                'stock_code': buy['stock_code'],
                'buy_price': buy['price'],
                'future_price': future_price,
                'price_change_pct': ((future_price - buy['price']) / buy['price']) * 100,
                'successful': is_successful
            })

    accuracy = successful_buys / total_buys if total_buys > 0 else 0

    return {
        'accuracy': accuracy,
        'successful': successful_buys,
        'total': total_buys,
        'details': buy_details
    }


def calculate_sell_accuracy(sells: List[Dict], prices: Dict, days: int) -> Dict:
    """Calculate sell timing accuracy."""
    successful_sells = 0
    total_sells = len(sells)
    sell_details = []

    for sell in sells:
        future_price = find_future_price(sell['stock_code'], sell['date'], prices, days)

        if future_price is not None:
            is_successful = future_price < sell['price']
            if is_successful:
                successful_sells += 1

            sell_details.append({
                'date': sell['date'].strftime('%Y-%m-%d'),
                'stock_code': sell['stock_code'],
                'sell_price': sell['price'],
                'future_price': future_price,
                'price_change_pct': ((future_price - sell['price']) / sell['price']) * 100,
                'successful': is_successful
            })

    accuracy = successful_sells / total_sells if total_sells > 0 else 0

    return {
        'accuracy': accuracy,
        'successful': successful_sells,
        'total': total_sells,
        'details': sell_details
    }


def get_rating(accuracy: float) -> str:
    """Get rating based on accuracy."""
    if accuracy > 0.60:
        return 'Excellent'
    elif accuracy > 0.50:
        return 'Good'
    elif accuracy > 0.40:
        return 'Average'
    else:
        return 'Poor'


def identify_patterns(trades: List[Dict], prices: Dict, days: int) -> Dict:
    """Identify trading patterns based on timing behavior."""
    buys = [t for t in trades if t['action'] == 'buy']
    sells = [t for t in trades if t['action'] == 'sell']

    patterns = {
        'buy_patterns': [],
        'sell_patterns': [],
        'recommendations': []
    }

    # Analyze buy patterns
    buy_with_price_change = []
    for buy in buys:
        future_price = find_future_price(buy['stock_code'], buy['date'], prices, days)
        if future_price is not None:
            price_change = ((future_price - buy['price']) / buy['price']) * 100
            buy_with_price_change.append({
                'price_change': price_change,
                'success': price_change > 0
            })

    if buy_with_price_change:
        success_rate = sum(1 for b in buy_with_price_change if b['success']) / len(buy_with_price_change)

        if success_rate > 0.60:
            patterns['buy_patterns'].append('Dip buying detected - good accuracy on pullbacks')
            patterns['recommendations'].append('Continue current entry strategy, shows strength')
        elif success_rate < 0.40:
            patterns['buy_patterns'].append('Chasing highs detected - poor accuracy')
            patterns['recommendations'].append('Consider waiting for pullbacks before buying')
        else:
            patterns['buy_patterns'].append('Mixed entry timing - room for improvement')
            patterns['recommendations'].append('Focus on technical confirmation before entries')

    # Analyze sell patterns
    sell_with_price_change = []
    for sell in sells:
        future_price = find_future_price(sell['stock_code'], sell['date'], prices, days)
        if future_price is not None:
            price_change = ((future_price - sell['price']) / sell['price']) * 100
            sell_with_price_change.append({
                'price_change': price_change,
                'success': price_change < 0
            })

    if sell_with_price_change:
        success_rate = sum(1 for s in sell_with_price_change if s['success']) / len(sell_with_price_change)

        if success_rate > 0.60:
            patterns['sell_patterns'].append('Good exit timing - capturing profits before declines')
            patterns['recommendations'].append('Exit strategy working well, maintain discipline')
        elif success_rate < 0.40:
            patterns['sell_patterns'].append('Early exit detected - missing continued gains')
            patterns['recommendations'].append('Consider trailing stops to let winners run')
        else:
            patterns['sell_patterns'].append('Mixed exit timing - inconsistent')
            patterns['recommendations'].append('Implement systematic profit-taking rules')

    return patterns


def main():
    parser = argparse.ArgumentParser(description='Calculate market timing accuracy')
    parser.add_argument('--trades', required=True, help='Path to trades CSV file')
    parser.add_argument('--prices', required=True, help='Path to prices CSV file')
    parser.add_argument('--days', type=int, default=10, help='Days to look ahead (default: 10)')
    parser.add_argument('--analyze-patterns', action='store_true',
                       help='Analyze trading patterns')
    parser.add_argument('--output-format', choices=['json', 'text'], default='json',
                       help='Output format (default: json)')

    args = parser.parse_args()

    # Load data
    try:
        trades = load_trades(args.trades)
        prices = load_prices(args.prices)
    except FileNotFoundError as e:
        print(f"Error: File not found - {e}")
        sys.exit(1)
    except Exception as e:
        print(f"Error loading data: {e}")
        sys.exit(1)

    # Separate buys and sells
    buys = [t for t in trades if t['action'] == 'buy']
    sells = [t for t in trades if t['action'] == 'sell']

    if not buys and not sells:
        print("Error: No trades found in file")
        sys.exit(1)

    # Calculate accuracy
    buy_result = calculate_buy_accuracy(buys, prices, args.days)
    sell_result = calculate_sell_accuracy(sells, prices, args.days)

    # Build result
    result = {
        'evaluation_period_days': args.days,
        'buy_timing': {
            'accuracy': round(buy_result['accuracy'], 4),
            'accuracy_pct': round(buy_result['accuracy'] * 100, 2),
            'successful_trades': buy_result['successful'],
            'total_trades': buy_result['total'],
            'rating': get_rating(buy_result['accuracy'])
        },
        'sell_timing': {
            'accuracy': round(sell_result['accuracy'], 4),
            'accuracy_pct': round(sell_result['accuracy'] * 100, 2),
            'successful_trades': sell_result['successful'],
            'total_trades': sell_result['total'],
            'rating': get_rating(sell_result['accuracy'])
        }
    }

    # Calculate combined score
    if buys and sells:
        combined_accuracy = (buy_result['accuracy'] + sell_result['accuracy']) / 2
        result['combined_timing'] = {
            'accuracy': round(combined_accuracy, 4),
            'accuracy_pct': round(combined_accuracy * 100, 2),
            'rating': get_rating(combined_accuracy)
        }

    # Analyze patterns if requested
    if args.analyze_patterns:
        patterns = identify_patterns(trades, prices, args.days)
        result['patterns'] = patterns

    # Output result
    if args.output_format == 'json':
        print(json.dumps(result, indent=2))
    else:
        # Text format output
        print("=" * 60)
        print("MARKET TIMING ACCURACY ANALYSIS")
        print("=" * 60)
        print(f"\nEvaluation Period: {args.days} days\n")

        print("BUY TIMING:")
        print(f"  Accuracy: {result['buy_timing']['accuracy_pct']}%")
        print(f"  Successful: {result['buy_timing']['successful_trades']}/{result['buy_timing']['total_trades']}")
        print(f"  Rating: {result['buy_timing']['rating']}")

        print("\nSELL TIMING:")
        print(f"  Accuracy: {result['sell_timing']['accuracy_pct']}%")
        print(f"  Successful: {result['sell_timing']['successful_trades']}/{result['sell_timing']['total_trades']}")
        print(f"  Rating: {result['sell_timing']['rating']}")

        if 'combined_timing' in result:
            print(f"\nCOMBINED TIMING:")
            print(f"  Accuracy: {result['combined_timing']['accuracy_pct']}%")
            print(f"  Rating: {result['combined_timing']['rating']}")

        if args.analyze_patterns and 'patterns' in result:
            print("\nPATTERNS:")
            if result['patterns']['buy_patterns']:
                print("  Buy Patterns:")
                for pattern in result['patterns']['buy_patterns']:
                    print(f"    - {pattern}")
            if result['patterns']['sell_patterns']:
                print("  Sell Patterns:")
                for pattern in result['patterns']['sell_patterns']:
                    print(f"    - {pattern}")
            if result['patterns']['recommendations']:
                print("  Recommendations:")
                for rec in result['patterns']['recommendations']:
                    print(f"    - {rec}")


if __name__ == '__main__':
    main()
