#!/usr/bin/env python3
"""TurboQuant — MCP bridge for Hermes agent. Exposes trading analysis + portfolio tools."""
import json, sys, os, logging
from pathlib import Path

logging.basicConfig(level=logging.WARNING, format="%(levelname)s:%(name)s:%(message)s")
logger = logging.getLogger("turboquant-bridge")

# Add turboquant to path
TURBOQUANT_DIR = Path.home() / "projects" / "turboquant"
sys.path.insert(0, str(TURBOQUANT_DIR))

from turboquant.engine import TradingEngine


def _send(data):
    """Send JSON to stdout, flush immediately."""
    print(json.dumps(data), flush=True)


class TurboQuantBridge:
    def __init__(self):
        self.engine = TradingEngine()

    def handle_list_tools(self):
        return {
            "tools": [
                {
                    "name": "turboquant_analyze",
                    "description": "Analyze all configured pairs (BTC/USDT, ETH/USDT, SOL/USDT) and return buy/sell/hold signals with confidence scores and reasoning.",
                    "inputSchema": {"type": "object", "properties": {}},
                },
                {
                    "name": "turboquant_portfolio",
                    "description": "Return current portfolio status: balance, open positions with unrealized P&L, and performance stats (win rate, total P&L).",
                    "inputSchema": {"type": "object", "properties": {}},
                },
                {
                    "name": "turboquant_history",
                    "description": "Return recent trade history with entry/exit prices, P&L, and status.",
                    "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer", "description": "Number of recent trades to return (default: 20)"}}},
                },
                {
                    "name": "turboquant_cycle",
                    "description": "Run a full analysis + execution cycle. Reviews all pairs, executes paper trades for signals with confidence >= 60, and logs everything. Returns signals, positions, and portfolio summary.",
                    "inputSchema": {"type": "object", "properties": {}},
                },
            ]
        }

    def handle_call_tool(self, name, arguments):
        try:
            if name == "turboquant_analyze":
                results = self.engine.analyze()
                return {"content": [{"type": "text", "text": json.dumps(results, indent=2, default=str)}]}

            elif name == "turboquant_portfolio":
                data = self.engine.portfolio()
                return {"content": [{"type": "text", "text": json.dumps(data, indent=2, default=str)}]}

            elif name == "turboquant_history":
                limit = arguments.get("limit", 20) if arguments else 20
                data = self.engine.history(limit)
                return {"content": [{"type": "text", "text": json.dumps(data, indent=2, default=str)}]}

            elif name == "turboquant_cycle":
                data = self.engine.run_cycle()
                return {"content": [{"type": "text", "text": json.dumps(data, indent=2, default=str)}]}

            else:
                return {"isError": True, "content": [{"type": "text", "text": f"Unknown tool: {name}"}]}
        except Exception as e:
            logger.exception("Error handling %s", name)
            return {"isError": True, "content": [{"type": "text", "text": f"Error: {e}"}]}


def main():
    bridge = TurboQuantBridge()

    if len(sys.argv) > 1 and sys.argv[1] == "--list-tools":
        _send(bridge.handle_list_tools())
        return

    # MCP stdio mode: read JSON-RPC from stdin, respond to stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            msg_id = msg.get("id")
            method = msg.get("method", "")

            if method == "tools/list":
                response = {"jsonrpc": "2.0", "id": msg_id, "result": bridge.handle_list_tools()}
            elif method == "tools/call":
                params = msg.get("params", {})
                name = params.get("name", "")
                args = params.get("arguments", {})
                result = bridge.handle_call_tool(name, args)
                response = {"jsonrpc": "2.0", "id": msg_id, "result": result}
            elif method == "initialize":
                response = {"jsonrpc": "2.0", "id": msg_id, "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}}}
            elif method == "notifications/initialized":
                continue
            else:
                response = {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}

            _send(response)
        except json.JSONDecodeError:
            continue
        except Exception as e:
            logger.exception("Fatal error")
            error_response = {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32603, "message": str(e)}}
            _send(error_response)


if __name__ == "__main__":
    main()
