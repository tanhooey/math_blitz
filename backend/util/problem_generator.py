"""Mental-arithmetic problem generation for MathBlitz.

Evaluation rule
---------------
Chained expressions use **standard operator precedence**:
``×`` and ``÷`` are evaluated before ``+`` and ``-``. Operators with the
same precedence are evaluated left to right. ``evaluate_problem()`` and
``generate_problem()`` share this rule, so a generated answer always
matches a later re-evaluation of the same operands and operators.

Every division step must be an exact integer (no remainder, no division
by zero). Final answers are non-negative integers inside the difficulty
range: easy ``0..1000``, medium ``0..10000``, hard ``0..100000``.
"""

import random
from dataclasses import dataclass
from typing import Optional, Sequence


DIFFICULTIES = ("easy", "medium", "hard")
DEFAULT_DIFFICULTY = "medium"
DEFAULT_ROUND_COUNT = 10
MIN_ROUND_COUNT = 1
MAX_ROUND_COUNT = 20
MAX_GENERATION_ATTEMPTS = 100

OPERATOR_SYMBOLS = {
    "+": "+",
    "-": "-",
    "*": "×",
    "/": "÷",
}
SYMBOL_TO_OPERATOR = {symbol: operator for operator, symbol in OPERATOR_SYMBOLS.items()}
SYMBOL_TO_OPERATOR.update({"+": "+", "-": "-", "*": "*", "/": "/", "×": "*", "÷": "/"})

OPERATOR_SETS = {
    "easy": ("+", "-"),
    "medium": ("+", "-", "*", "/"),
    "hard": ("+", "-", "*", "/"),
}

OPERAND_COUNTS = {
    "easy": (2, 2),
    "medium": (3, 3),
    "hard": (4, 5),
}

ANSWER_BOUNDS = {
    "easy": (0, 1000),
    "medium": (0, 10000),
    "hard": (0, 100000),
}

OPERAND_RANGES = {
    "easy": (0, 40),
    "medium": (1, 24),
    "hard": (1, 16),
}


@dataclass(frozen=True)
class Problem:
    question_id: str
    round_number: int
    total_rounds: int
    operands: tuple[int, ...]
    operators: tuple[str, ...]
    answer: int

    @property
    def prompt(self) -> str:
        parts = [str(self.operands[0])]
        for operator, operand in zip(self.operators, self.operands[1:]):
            parts.append(OPERATOR_SYMBOLS[operator])
            parts.append(str(operand))
        return " ".join(parts)

    def public_payload(self) -> dict:
        return {
            "question_id": self.question_id,
            "round": self.round_number,
            "total_rounds": self.total_rounds,
            "prompt": self.prompt,
            "operands": list(self.operands),
            "operators": [OPERATOR_SYMBOLS[operator] for operator in self.operators],
        }


def normalize_difficulty(value: Optional[str]) -> str:
    if value is None:
        return DEFAULT_DIFFICULTY
    difficulty = str(value).strip().lower()
    if difficulty not in DIFFICULTIES:
        raise ValueError("difficulty must be easy, medium, or hard.")
    return difficulty


def normalize_round_count(value: Optional[int]) -> int:
    if value is None:
        return DEFAULT_ROUND_COUNT
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("round_count must be an integer.")
    if value < MIN_ROUND_COUNT or value > MAX_ROUND_COUNT:
        raise ValueError(f"round_count must be between {MIN_ROUND_COUNT} and {MAX_ROUND_COUNT}.")
    return value


def normalize_operator(operator: str) -> str:
    if operator not in SYMBOL_TO_OPERATOR:
        raise ValueError(f"Unknown operator {operator}")
    return SYMBOL_TO_OPERATOR[operator]


def evaluate_expression(operands: Sequence[int], operators: Sequence[str]) -> int:
    """Evaluate a chained expression with standard operator precedence.

    ``×`` and ``÷`` bind tighter than ``+`` and ``-``. Equal-precedence
    operators are applied left to right. Division must be exact.
    """
    if len(operands) < 2:
        raise ValueError("An expression needs at least two operands.")
    if len(operators) != len(operands) - 1:
        raise ValueError("Operator count must be one less than operand count.")

    values = [int(operand) for operand in operands]
    ops = [normalize_operator(operator) for operator in operators]

    index = 0
    while index < len(ops):
        operator = ops[index]
        if operator not in ("*", "/"):
            index += 1
            continue
        left = values[index]
        right = values[index + 1]
        if operator == "*":
            result = left * right
        else:
            if right == 0:
                raise ValueError("Division by zero is not allowed.")
            if left % right != 0:
                raise ValueError("Division problem does not have an exact integer answer.")
            result = left // right
        values[index:index + 2] = [result]
        ops.pop(index)

    result = values[0]
    for operator, value in zip(ops, values[1:]):
        if operator == "+":
            result += value
        elif operator == "-":
            result -= value
        else:
            raise ValueError(f"Unknown operator {operator}")
    if not isinstance(result, int):
        raise ValueError("Expression did not evaluate to an integer.")
    return result


def evaluate_problem(problem: Problem) -> int:
    return evaluate_expression(problem.operands, problem.operators)


def _answer_in_range(answer: int, difficulty: str) -> bool:
    low, high = ANSWER_BOUNDS[difficulty]
    return isinstance(answer, int) and low <= answer <= high


def _choose_operand_count(difficulty: str, rng: random.Random) -> int:
    low, high = OPERAND_COUNTS[difficulty]
    return rng.randint(low, high)


def _try_random_problem(difficulty: str, rng: random.Random) -> Optional[tuple[tuple[int, ...], tuple[str, ...], int]]:
    operand_count = _choose_operand_count(difficulty, rng)
    low, high = OPERAND_RANGES[difficulty]
    operands = tuple(rng.randint(low, high) for _ in range(operand_count))
    operators = tuple(rng.choice(OPERATOR_SETS[difficulty]) for _ in range(operand_count - 1))
    try:
        answer = evaluate_expression(operands, operators)
    except ValueError:
        return None
    if not _answer_in_range(answer, difficulty):
        return None
    return operands, operators, answer


def _fallback_problem(difficulty: str, rng: random.Random) -> tuple[tuple[int, ...], tuple[str, ...], int]:
    """Build a safe expression that always meets count, operator, and range rules.

    The fallback uses only ``+`` (allowed at every difficulty) and small
    non-negative operands so the sum stays inside the difficulty bounds.
    """
    operand_count = _choose_operand_count(difficulty, rng)
    _, high = ANSWER_BOUNDS[difficulty]
    max_operand = max(1, high // operand_count)
    operands = tuple(rng.randint(0, min(9, max_operand)) for _ in range(operand_count))
    operators = tuple("+" for _ in range(operand_count - 1))
    answer = evaluate_expression(operands, operators)
    if not _answer_in_range(answer, difficulty):
        operands = tuple(0 for _ in range(operand_count))
        answer = 0
    return operands, operators, answer


def generate_problem(
    *,
    question_id: str,
    round_number: int,
    total_rounds: int,
    difficulty: str = DEFAULT_DIFFICULTY,
    rng: Optional[random.Random] = None,
) -> Problem:
    """Build a mental-arithmetic problem with an exact integer answer.

    Easy problems have 2 operands, medium problems have 3, and hard
    problems have 4 or 5. Operands and operators are regenerated until
    the precedence evaluation yields a non-negative integer in range, or
    until ``MAX_GENERATION_ATTEMPTS`` is reached and the safe fallback is
    used.
    """
    rng = rng or random.Random()
    difficulty = normalize_difficulty(difficulty)

    chosen: Optional[tuple[tuple[int, ...], tuple[str, ...], int]] = None
    for _ in range(MAX_GENERATION_ATTEMPTS):
        chosen = _try_random_problem(difficulty, rng)
        if chosen is not None:
            break
    if chosen is None:
        chosen = _fallback_problem(difficulty, rng)

    operands, operators, answer = chosen
    if evaluate_expression(operands, operators) != answer:
        raise RuntimeError("Generated answer does not match evaluate_expression().")

    return Problem(
        question_id=question_id,
        round_number=round_number,
        total_rounds=total_rounds,
        operands=operands,
        operators=operators,
        answer=answer,
    )
