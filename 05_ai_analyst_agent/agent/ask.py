"""Ask the agent from PowerShell.

One question:   ..\\.venv\\Scripts\\python.exe -m agent.ask "How many loans are in the warehouse?"
Several:        ..\\.venv\\Scripts\\python.exe -m agent.ask      (then type questions; empty line to stop)
"""
import sys

from agent.agent import ask


def show(question: str) -> None:
    print(f"\nQuestion: {question}")
    result = ask(question)
    print(f"\nAnswer: {result['answer']}")
    if result.get("unsupported_numbers"):
        shown = ", ".join(f"{v:,.2f}".rstrip("0").rstrip(".") for v in result["unsupported_numbers"])
        print(f"\nCHECK: these numbers appear in no query result, don't trust them: {shown}")
    if result["sql_used"]:
        print("\nSQL used:")
        for sql in result["sql_used"]:
            print(f"  {sql}")
    else:
        print("\nSQL used: none (no number was taken from the warehouse)")
    tokens = result["tokens"]
    print(f"\n[{result['status']} | {result['steps']} step(s) | {tokens['input']:,} tokens in, "
          f"{tokens['output']:,} out | {result['seconds']} s | log id {result['run_id']}"
          + (" | self-corrected once" if result.get("self_corrections") else "") + "]")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        show(" ".join(sys.argv[1:]))
    else:
        while True:
            question = input("\nYour question (empty to stop): ").strip()
            if not question:
                break
            show(question)
