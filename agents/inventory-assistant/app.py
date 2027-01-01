"""CLI entrypoint for the read-only Inventory Assistant agent."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from agent import InventoryAgent
from db import DEFAULT_DB_PATH, ensure_database
from providers import BaseToolCallingProvider, OfflineMockProvider, OpenAIToolCallingProvider


def build_provider(mode: str) -> BaseToolCallingProvider:
    """Create the requested provider ('offline', 'openai', or 'auto')."""
    if mode == "offline":
        return OfflineMockProvider()
    if mode == "openai":
        return OpenAIToolCallingProvider()
    if os.getenv("OPENAI_API_KEY", "").strip():
        return OpenAIToolCallingProvider()
    return OfflineMockProvider()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Read-only tool-calling Inventory Management AI Agent."
    )
    parser.add_argument(
        "--query",
        "-q",
        type=str,
        default=None,
        help="Run a single inventory query and exit.",
    )
    parser.add_argument(
        "--provider",
        choices=("auto", "offline", "openai"),
        default="auto",
        help="LLM provider mode (default: auto, uses offline mock if OPENAI_API_KEY is unset).",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help="Path to the SQLite inventory database.",
    )
    parser.add_argument(
        "--reset-db",
        action="store_true",
        help="Reset and re-seed the synthetic SQLite database before running.",
    )
    parser.add_argument(
        "--show-tools",
        action="store_true",
        help="Print executed tool calls and raw JSON results.",
    )
    return parser.parse_args(argv)


def _print_result(query_result, show_tools: bool) -> None:
    if show_tools and query_result.tool_calls:
        print("\n[Tools Executed]")
        for tc in query_result.tool_calls:
            print(f"- {tc.name}({json.dumps(tc.arguments)})")
            print(f"  -> {json.dumps(tc.result)}")
    print(f"\nAssistant: {query_result.answer}\n")


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    args = parse_args(argv)
    db_path = ensure_database(args.db, reset=args.reset_db)
    provider = build_provider(args.provider)
    agent = InventoryAgent(db_path=db_path, provider=provider)

    if args.query is not None:
        result = agent.ask(args.query)
        _print_result(result, show_tools=args.show_tools)
        return 0

    provider_name = type(provider).__name__
    print(f"Inventory Assistant ready ({provider_name}, DB: {db_path.name}).")
    print("Type your inventory question, or 'exit' / 'quit' to stop.\n")
    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            return 0
        if user_input.lower() in {"exit", "quit", "q"}:
            print("Goodbye.")
            return 0
        if not user_input:
            continue
        try:
            result = agent.ask(user_input)
        except Exception as exc:
            print(f"\nAssistant error: Provider request failed ({exc}). Please try again.\n")
            continue
        _print_result(result, show_tools=args.show_tools)


if __name__ == "__main__":
    sys.exit(main())
