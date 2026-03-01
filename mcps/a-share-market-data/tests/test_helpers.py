"""
Test helper functions for comprehensive accuracy testing.
Provides utilities to compare MCP tool outputs with AKShare raw data.
"""
import time
from typing import Dict, List, Any, Optional
import json


class PerformanceTracker:
    """Track API performance metrics."""

    def __init__(self):
        self.results = []

    def record(self, tool_name: str, test_case: str,
               duration: float, success: bool,
               error: Optional[str] = None):
        """Record a test result."""
        self.results.append({
            'tool': tool_name,
            'test_case': test_case,
            'duration': duration,
            'success': success,
            'error': error
        })

    def get_summary(self) -> Dict[str, Any]:
        """Get performance summary."""
        total = len(self.results)
        passed = sum(1 for r in self.results if r['success'])
        failed = total - passed

        durations = [r['duration'] for r in self.results if r['success']]
        avg_duration = sum(durations) / len(durations) if durations else 0
        max_duration = max(durations) if durations else 0

        return {
            'total': total,
            'passed': passed,
            'failed': failed,
            'pass_rate': (passed / total * 100) if total > 0 else 0,
            'avg_duration': avg_duration,
            'max_duration': max_duration
        }


def compare_dicts(result: Dict, expected: Dict,
                  ignore_fields: List[str] = None) -> tuple[bool, List[str]]:
    """
    Compare two dictionaries and return differences.

    Args:
        result: Result from MCP tool
        expected: Expected data from AKShare
        ignore_fields: Fields to ignore in comparison

    Returns:
        (is_match, list of differences)
    """
    if ignore_fields is None:
        ignore_fields = ['timestamp', 'data', 'count']

    differences = []

    for key in set(list(result.keys()) + list(expected.keys())):
        if key in ignore_fields:
            continue

        if key not in result:
            differences.append(f"Missing field in result: {key}")
            continue
        if key not in expected:
            differences.append(f"Extra field in result: {key}")
            continue

        result_val = result[key]
        expected_val = expected[key]

        # Handle numeric comparison with tolerance
        if isinstance(result_val, (int, float)) and isinstance(expected_val, (int, float)):
            if abs(result_val - expected_val) > 0.01:  # Tolerance for floating point
                differences.append(f"{key}: {result_val} != {expected_val}")
        elif result_val != expected_val:
            differences.append(f"{key}: {result_val} != {expected_val}")

    is_match = len(differences) == 0
    return is_match, differences


def normalize_stock_name(name: str) -> str:
    """Normalize stock name for comparison."""
    return name.strip().replace(' ', '')


def validate_kline_data(data: List[Dict]) -> tuple[bool, List[str]]:
    """
    Validate K-line data structure and values.

    Returns:
        (is_valid, list of issues)
    """
    issues = []

    if not data:
        return True, []  # Empty data is valid

    required_fields = ['date', 'open', 'high', 'low', 'close', 'volume']

    for i, record in enumerate(data):
        # Check required fields
        for field in required_fields:
            if field not in record:
                issues.append(f"Record {i}: Missing field '{field}'")

        # Validate OHLC relationships
        if all(field in record for field in ['open', 'high', 'low', 'close']):
            o, h, l, c = record['open'], record['high'], record['low'], record['close']

            if h < max(o, c):
                issues.append(f"Record {i}: High ({h}) < max(open, close)")
            if l > min(o, c):
                issues.append(f"Record {i}: Low ({l}) < min(open, close)")

            # Check for negative prices
            if any(val < 0 for val in [o, h, l, c]):
                issues.append(f"Record {i}: Negative price detected")

            # Check for zero volume
            if record.get('volume', 0) < 0:
                issues.append(f"Record {i}: Negative volume")

    is_valid = len(issues) == 0
    return is_valid, issues


def calculate_change_percent(prev_close: float, current_price: float) -> float:
    """Calculate change percentage."""
    if prev_close == 0:
        return 0.0
    return round((current_price - prev_close) / prev_close * 100, 2)


def format_duration(seconds: float) -> str:
    """Format duration in human-readable string."""
    if seconds < 1:
        return f"{seconds*1000:.0f}ms"
    elif seconds < 60:
        return f"{seconds:.1f}s"
    else:
        mins = int(seconds // 60)
        secs = seconds % 60
        return f"{mins}m {secs:.0f}s"


class TestContext:
    """Context manager for test execution with timing."""

    def __init__(self, tracker: PerformanceTracker, tool_name: str, test_case: str):
        self.tracker = tracker
        self.tool_name = tool_name
        self.test_case = test_case
        self.start_time = None
        self.success = False
        self.error = None

    def __enter__(self):
        self.start_time = time.time()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        duration = time.time() - self.start_time

        if exc_type is None:
            self.success = True
        else:
            self.error = str(exc_val)

        self.tracker.record(
            self.tool_name,
            self.test_case,
            duration,
            self.success,
            self.error
        )

        return False  # Don't suppress exceptions


def create_reports_dir():
    """Create reports directory if it doesn't exist."""
    import os
    os.makedirs('reports', exist_ok=True)


def get_test_timestamp() -> str:
    """Get current timestamp for report filenames."""
    from datetime import datetime
    return datetime.now().strftime('%Y%m%d_%H%M%S')
