#!/usr/bin/env python3
"""
Base Wave class - All waves inherit from this
"""
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
from datetime import datetime
import json
import asyncio

class WaveContext:
    """Context shared across all waves"""

    def __init__(self, user_request: str, request_type: str):
        self.user_request = user_request
        self.request_type = request_type
        self.data: Dict[str, Any] = {}
        self.timestamps: Dict[str, datetime] = {}
        self.metadata: Dict[str, Any] = {}

    def set(self, key: str, value: Any, metadata: Optional[Dict] = None):
        """Set context data with timestamp and optional metadata"""
        self.data[key] = value
        self.timestamps[key] = datetime.now()
        if metadata:
            self.metadata[key] = metadata

    def get(self, key: str, default=None) -> Any:
        """Get context data"""
        return self.data.get(key, default)

    def has(self, key: str) -> bool:
        """Check if key exists in context"""
        return key in self.data

    def get_timestamp(self, key: str) -> Optional[datetime]:
        """Get timestamp for a key"""
        return self.timestamps.get(key)

    def to_dict(self) -> Dict[str, Any]:
        """Convert context to dictionary"""
        return {
            "user_request": self.user_request,
            "request_type": self.request_type,
            "data": self.data,
            "timestamps": {k: v.isoformat() for k, v in self.timestamps.items()},
            "metadata": self.metadata
        }


class BaseWave(ABC):
    """Base class for all waves"""

    def __init__(self, name: str, wave_number: int):
        self.name = name
        self.wave_number = wave_number
        self.start_time: Optional[datetime] = None
        self.end_time: Optional[datetime] = None

    @abstractmethod
    async def execute(self, context: WaveContext) -> Dict[str, Any]:
        """
        Execute the wave logic

        Args:
            context: Shared context across waves

        Returns:
            Wave execution results
        """
        pass

    async def pre_execute(self, context: WaveContext):
        """Hook called before execution"""
        self.start_time = datetime.now()
        print(f"[{self.name}] Starting at {self.start_time.strftime('%H:%M:%S')}")

    async def post_execute(self, context: WaveContext, result: Dict[str, Any]):
        """Hook called after execution"""
        self.end_time = datetime.now()
        duration = (self.end_time - self.start_time).total_seconds()
        print(f"[{self.name}] Completed in {duration:.2f}s")

        # Store result in context
        context.set(f"wave{self.wave_number}_result", result, metadata={
            "duration": duration,
            "start_time": self.start_time.isoformat(),
            "end_time": self.end_time.isoformat()
        })

    def log(self, message: str, level: str = "INFO"):
        """Log message with wave name"""
        emoji = {
            "INFO": "ℹ️",
            "WARNING": "⚠️",
            "ERROR": "❌",
            "SUCCESS": "✅"
        }.get(level, "•")

        print(f"{emoji} [{self.name}] {message}")

    async def call_subagent(self, subagent_name: str, prompt: str) -> Dict[str, Any]:
        """
        Call a subagent with a prompt

        Args:
            subagent_name: Name of the subagent (e.g., "trading-analyst")
            prompt: Prompt to send to subagent

        Returns:
            Subagent response
        """
        # This would integrate with actual Subagent system
        # For now, return mock response
        self.log(f"Calling subagent: {subagent_name}", "INFO")

        return {
            "subagent": subagent_name,
            "prompt": prompt,
            "status": "success",
            "response": "Mock response from " + subagent_name
        }

    async def call_mcp_tool(self, server: str, tool: str, params: Dict) -> Dict[str, Any]:
        """
        Call an MCP server tool

        Args:
            server: MCP server name (e.g., "a-share-market-data")
            tool: Tool name (e.g., "get_realtime_quote")
            params: Tool parameters

        Returns:
            Tool response
        """
        # This would integrate with actual MCP system
        self.log(f"Calling MCP: {server}.{tool}", "INFO")

        return {
            "server": server,
            "tool": tool,
            "params": params,
            "status": "success",
            "data": {}
        }

    def format_error(self, error: Exception) -> Dict[str, Any]:
        """Format error for consistent error handling"""
        return {
            "status": "error",
            "error": str(error),
            "error_type": type(error).__name__,
            "wave": self.name
        }

    def validate_context(self, context: WaveContext, required_keys: list) -> bool:
        """Validate that context has required keys"""
        missing = [key for key in required_keys if not context.has(key)]
        if missing:
            self.log(f"Missing context keys: {missing}", "ERROR")
            return False
        return True
