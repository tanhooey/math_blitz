"""Mental-arithmetic problem generation for MathBlitz.

Evaluation rule
---------------
Chained expressions use **standard operator precedence**:
Multiplication, division, modulo and percent-of bind before addition and
subtraction. Equal-precedence operations run left to right. ``evaluate_problem()`` and
``generate_problem()`` share this rule, so a generated answer always
matches a later re-evaluation of the same operands and operators.

Every division and percentage step must be an exact integer (no remainder, no division
by zero). Final answers are non-negative integers inside the difficulty
range: easy ``0..1000``, medium ``0..10000``, hard ``0..100000``.
"""

import random
from dataclasses import dataclass
from math import gcd
from typing import Optional, Sequence


DIFFICULTIES = ("easy", "medium", "hard")
DEFAULT_DIFFICULTY = "medium"
WIN_MODES = ("target_score", "timer")
DEFAULT_WIN_MODE = "target_score"
TARGET_SCORES = (15, 30)
DEFAULT_TARGET_SCORE = 15
TIME_LIMITS = (60, 120)
DEFAULT_TIME_LIMIT_SECONDS = 60
MAX_GENERATION_ATTEMPTS = 100

OPERATOR_SYMBOLS = {
    "+": "+",
    "-": "-",
    "*": "×",
    "/": "÷",
    "mod": "mod",
    "percent": "percent",
}
SYMBOL_TO_OPERATOR = {symbol: operator for operator, symbol in OPERATOR_SYMBOLS.items()}
SYMBOL_TO_OPERATOR.update({"*": "*", "/": "/"})

OPERATORS = tuple(OPERATOR_SYMBOLS)
DEFAULT_OPERATORS = ("+", "-", "*", "/")
OPERAND_COUNTS = {"easy": 2, "medium": 3, "hard": 4}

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
    operands: tuple[int, ...]
    operators: tuple[str, ...]
    answer: int

    @property
    def prompt(self) -> str:
        # Group a compound percentage explicitly, e.g. (5 × 10)% of 30.
        parts = []
        term = str(self.operands[0])
        for index, operator in enumerate(self.operators):
            operand = self.operands[index + 1]
            if operator in ("+", "-"):
                parts.extend((term, operator))
                term = str(operand)
            elif operator == "percent":
                if " " in term:
                    term = f"({term})"
                term = f"{term}% of {operand}"
            else:
                if index and self.operators[index - 1] == "percent":
                    term = f"({term})"
                term = f"{term} {OPERATOR_SYMBOLS[operator]} {operand}"
        return " ".join([*parts, term])

    def public_payload(self) -> dict:
        return {
            "question_id": self.question_id,
            "round": self.round_number,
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


def normalize_target_score(value: Optional[int]) -> int:
    if value is None:
        return DEFAULT_TARGET_SCORE
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("target_score must be 15 or 30.")
    if value not in TARGET_SCORES:
        raise ValueError("target_score must be 15 or 30.")
    return value


def normalize_win_mode(value: Optional[str]) -> str:
    if value is None:
        return DEFAULT_WIN_MODE
    win_mode = str(value).strip().lower()
    if win_mode not in WIN_MODES:
        raise ValueError("win_mode must be target_score or timer.")
    return win_mode


def normalize_time_limit_seconds(value: Optional[int]) -> int:
    if value is None:
        return DEFAULT_TIME_LIMIT_SECONDS
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("time_limit_seconds must be 60 or 120.")
    if value not in TIME_LIMITS:
        raise ValueError("time_limit_seconds must be 60 or 120.")
    return value


def normalize_operators(value: Optional[Sequence[str]]) -> list[str]:
    if value is None:
        return list(DEFAULT_OPERATORS)
    if (
        not isinstance(value, (list, tuple))
        or not value
        or any(op not in OPERATORS for op in value)
        or len(set(value)) != len(value)
    ):
        raise ValueError("operators must be a nonempty selection of +, -, *, /, mod, percent without duplicates.")
    return list(value)


def normalize_operator(operator: str) -> str:
    if operator not in SYMBOL_TO_OPERATOR:
        raise ValueError(f"Unknown operator {operator}")
    return SYMBOL_TO_OPERATOR[operator]


def _apply_term_operator(left: int, operator: str, right: int) -> int:
    if operator == "*":
        return left * right
    if operator == "percent":
        if left * right % 100:
            raise ValueError("Percentage must be a whole number.")
        return left * right // 100
    if right == 0:
        raise ValueError("Division or modulo by zero is not allowed.")
    if operator == "mod":
        return left % right
    if left % right:
        raise ValueError("Division problem does not have an exact integer answer.")
    return left // right


def evaluate_expression(operands: Sequence[int], operators: Sequence[str]) -> int:
    """Evaluate a chained expression with standard operator precedence.

    Multiplication, division, modulo and percent-of bind tighter than
    addition and subtraction. Division and percentage must be exact.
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
        if operator in ("+", "-"):
            index += 1
            continue
        result = _apply_term_operator(values[index], operator, values[index + 1])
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


def _generate_operands(
    difficulty: str, operators: tuple[str, ...], rng: random.Random
) -> tuple[int, ...]:
    """Choose compatible operands so exactness doesn't bias the operator mix."""
    low, high = OPERAND_RANGES[difficulty]

    # Build repeated divisions and remainders backwards from a varied answer.
    # Forward generation can easily degenerate into repeated ÷ 1 or mod 2.
    if all(op == "/" for op in operators):
        left = rng.randint(2, 10)
        divisors = [rng.randint(2, 6) for _ in operators]
        for divisor in divisors:
            left *= divisor
        return (left, *divisors)
    if all(op == "mod" for op in operators):
        left = rng.randint(0, 9)
        moduli = []
        for _ in operators:
            modulus = left + rng.randint(2, 9)
            moduli.append(modulus)
            left += modulus
        return (left, *reversed(moduli))

    def start_term(index: int) -> int:
        upcoming = operators[index] if index < len(operators) else None
        if upcoming == "percent":
            if len(operators) > 1 and all(op == "percent" for op in operators):
                return rng.choice((20, 25, 40, 50, 60, 75, 80))
            return rng.choice((5, 10, 15, 20, 25, 30, 40, 50, 60, 75, 80, 90))
        if upcoming == "/":
            return rng.randint(2, 10) * rng.randint(2, 10)
        if upcoming == "mod":
            return rng.randint(10, 99)
        return rng.randint(low, high)

    term = start_term(0)
    operands = [term]
    for index, operator in enumerate(operators):
        if operator in ("+", "-"):
            term = start_term(index + 1)
            operands.append(term)
            continue
        if operator == "percent":
            # The smallest multiplier making term × right divisible by 100.
            step = 100 // gcd(term, 100)
            choices = range(step, 100, step)
            if index + 1 < len(operators) and operators[index + 1] == "percent":
                # Preserve enough multiples of five for subsequent percentages.
                multiple = 5 * (len(operators) - index - 1)
                friendly = [n for n in choices if term * n % (100 * multiple) == 0]
                choices = friendly or choices
            right = rng.choice(choices) if choices else 100
        elif operator == "/":
            divisors = [n for n in range(2, min(term, 13)) if term % n == 0]
            right = rng.choice(divisors) if divisors else 1
        elif operator == "mod":
            right = rng.randint(2, max(2, term - 1))
        else:
            right = rng.randint(low, high)
        term = _apply_term_operator(term, operator, right)
        operands.append(right)
    return tuple(operands)


def generate_problem(
    *,
    question_id: str,
    round_number: int,
    difficulty: str = DEFAULT_DIFFICULTY,
    operators: Optional[Sequence[str]] = None,
    rng: Optional[random.Random] = None,
) -> Problem:
    """Use only selected operators, with 2, 3 or 4 operands by difficulty."""
    rng = rng or random.Random()
    difficulty = normalize_difficulty(difficulty)
    allowed = normalize_operators(operators)
    count = OPERAND_COUNTS[difficulty]
    for _ in range(MAX_GENERATION_ATTEMPTS):
        ops = tuple(rng.choice(allowed) for _ in range(count - 1))
        operands = _generate_operands(difficulty, ops, rng)
        answer = evaluate_expression(operands, ops)
        if _answer_in_range(answer, difficulty):
            break
    else:
        # Every prefix of each fallback gives a valid answer for its difficulty.
        op = allowed[0]
        ops = (op,) * (count - 1)
        operands = {
            "+": (2, 3, 4, 5),
            "-": (15, 3, 4, 5),
            "*": (2, 3, 4, 5),
            "/": (24, 2, 3, 2),
            "mod": (29, 16, 7, 4),
            "percent": (50, 80, 50, 50),
        }[op][:count]
        answer = evaluate_expression(operands, ops)

    return Problem(question_id, round_number, operands, ops, answer)
